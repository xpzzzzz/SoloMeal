import json
from decimal import Decimal
from uuid import uuid4

from app.services import agent_tools
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from test_agent import Scripted, action, call, create, step
from test_food import cook, create_ingredient, stock
from test_planning import setup


def prepare(client, h, name, body):
    client.app.state.agent_model = Scripted(call(name, body))
    rid = create(client, h)
    result = step(client, h, rid)
    assert result["status"] == "awaiting_confirmation", result
    return rid, result


def test_inventory_approval_is_single_transaction(client):
    h, item, _ = setup(client)
    rid, proposal = prepare(client, h, "prepare_inventory", {
        "ingredient_id": item, "quantity": "0.1", "unit": "kg",
    })
    assert proposal["pending"]["preview"]["quantity"] == "100.0"
    assert client.get("/api/v1/inventory", headers=h).json() == []
    result = action(client, h, rid, "approve")
    assert result.status_code == 200, result.text
    assert result.json()["result"]["action"] == "prepare_inventory"
    assert action(client, h, rid, "approve").json() == result.json()
    rows = client.get("/api/v1/inventory", headers=h).json()
    assert len(rows) == 1 and Decimal(rows[0]["quantity"]) == 100
    assert len(client.get("/api/v1/inventory/events", headers=h).json()) == 1


def test_cooking_confirmation_stales_on_adjustment(client):
    h, item, recipe = setup(client)
    batch = stock(client, h, item)
    rid, _ = prepare(client, h, "prepare_cooking", {"recipe_id": recipe, "servings": 1})
    assert client.get("/api/v1/cooking", headers=h).json() == []
    assert client.patch(f"/api/v1/inventory/{batch['id']}", headers={
        **h, "Idempotency-Key": "adjust-after-prepare",
    }, json={"quantity": "99", "expected_version": 1}).status_code == 200
    result = action(client, h, rid, "approve")
    assert result.status_code == 409 and result.json()["error"]["code"] == "PLAN_STALE"
    assert client.get("/api/v1/cooking", headers=h).json() == []


def test_cooking_approval_and_undo_preview(client):
    h, item, recipe = setup(client)
    stock(client, h, item)
    rid, _ = prepare(client, h, "prepare_cooking", {"recipe_id": recipe, "servings": 1})
    result = action(client, h, rid, "approve")
    assert result.status_code == 200, result.text
    record = result.json()["result"]["operation_result"]
    assert Decimal(client.get("/api/v1/inventory", headers=h).json()[0]["quantity"]) == 20
    client.app.state.agent_model = Scripted(call("prepare_undo", {"cooking_id": record["id"]}))
    next_run = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "undo-run-01"},
                           json={"message": "刚才记错了", "parent_run_id": rid}).json()
    preview = step(client, h, next_run["id"])
    assert preview["pending"]["preview"]["ingredients"][0]["quantity"] == "80.000"
    assert Decimal(client.get("/api/v1/inventory", headers=h).json()[0]["quantity"]) == 20
    headers = {**h, "Idempotency-Key": "approve-undo-01"}
    url = f"/api/v1/agent/runs/{next_run['id']}/approve"
    for _ in range(2):
        assert client.post(url, headers=headers).status_code == 200
    assert Decimal(client.get("/api/v1/inventory", headers=h).json()[0]["quantity"]) == 100


def test_expired_or_cancelled_preparation_cannot_write(client, monkeypatch):
    from app.services import agent_actions

    h, item, _ = setup(client)
    rid, proposal = prepare(client, h, "prepare_inventory", {
        "ingredient_id": item, "quantity": "100", "unit": "g",
    })
    monkeypatch.setattr(agent_actions.time, "time", lambda: proposal["pending"]["expires_at"] + 1)
    result = action(client, h, rid, "approve")
    assert result.status_code == 409 and result.json()["error"]["code"] == "CONFIRMATION_EXPIRED"
    assert action(client, h, rid, "cancel").status_code == 200
    assert action(client, h, rid, "approve").status_code == 409
    assert client.get("/api/v1/inventory", headers=h).json() == []


def test_approval_failure_rolls_back_business_and_run(client):
    h, item, _ = setup(client)
    rid, _ = prepare(client, h, "prepare_inventory", {
        "ingredient_id": item, "quantity": "100", "unit": "g",
    })

    def fail(connection, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith("INSERT INTO INVENTORY_EVENTS"):
            raise IntegrityError(statement, {}, RuntimeError("injected"))

    engine = client.app.state.engine
    event.listen(engine, "before_cursor_execute", fail)
    try:
        assert action(client, h, rid, "approve").status_code == 409
    finally:
        event.remove(engine, "before_cursor_execute", fail)
    assert client.get("/api/v1/inventory", headers=h).json() == []
    assert client.get(f"/api/v1/agent/runs/{rid}", headers=h).json()["status"] == "awaiting_confirmation"
    assert action(client, h, rid, "approve").status_code == 200


def test_prepare_cooking_cannot_bypass_preferences(client):
    h, item, recipe = setup(client)
    stock(client, h, item)
    assert client.put("/api/v1/me/preferences", headers=h, json={
        "equipment": ["rice cooker"], "excluded_ingredients": ["rice"],
    }).status_code == 200
    client.app.state.agent_model = Scripted(call("prepare_cooking", {"recipe_id": recipe, "servings": 1}))
    result = step(client, h, create(client, h))
    assert result["status"] == "ready" and not result["pending"]
    assert result["events"][0]["result"]["error"]["code"] == "PLAN_INFEASIBLE"


# --- in the user's own words


def turn(client, h, message, *replies, previous=None):
    """One message of a conversation, played until the user has to act or gets an answer."""
    client.app.state.agent_model = Scripted(*replies)
    follow = {"session_id": previous["session_id"], "expected_session_version": previous["session_version"],
              } if previous else {}
    run = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": uuid4().hex},
                      json={"message": message, **follow})
    assert run.status_code == 201, run.text
    run = run.json()
    while run["status"] == "ready":
        run = step(client, h, run["id"])
    return run


def approve(client, h, run):
    return client.post(f"/api/v1/agent/runs/{run['id']}/approve", headers={**h, "Idempotency-Key": uuid4().hex})


def test_what_is_missing_is_asked_once_and_the_answer_completes_it(client):
    h, _, _ = setup(client)
    for name, unit in (("土豆", "g"), ("牛奶", "ml")):
        create_ingredient(client, h, name, unit)
    foods = [{"food": "土豆", "amount": "500", "unit": "克"}, {"food": "牛奶", "amount": "2", "unit": "盒"}]
    asked = turn(client, h, "买了土豆500和两盒牛奶，帮我记到库存。", call("prepare_inventory", {"foods": foods}))
    # The question is the answer of this turn: no second model call, and nothing to confirm.
    assert asked["status"] == "completed" and asked["pending"] == {} and asked["steps"] == 1
    assert asked["result"]["message"] == "土豆500的单位是什么，克还是斤？牛奶每盒多少毫升？"
    foods[1].update(each_amount="250", each_unit="毫升")
    both = turn(client, h, "克，一盒250毫升", call("prepare_inventory", {"foods": foods}), previous=asked)
    assert both["status"] == "awaiting_confirmation"
    assert shown(both) == [("土豆", 500), ("牛奶", 500)]
    approved = approve(client, h, both).json()
    # The next turn knows what was put in stock, because the confirmation told it.
    following = turn(client, h, "谢谢", {"content": "不客气。"},
                     previous={**approved, "session_version": both["session_version"]})
    assert "用户已确认完成操作：入库，土豆、牛奶。" in told(following)
    rows = client.get("/api/v1/inventory", headers=h).json()
    assert sorted(Decimal(row["quantity"]) for row in rows) == [500, 500]


def shown(run):
    card = run["pending"]["preview"]
    return [(row["name"], Decimal(row["quantity"])) for row in [card, *card.get("more", [])]]


def told(run):
    return " ".join(m["content"] for m in run["messages"] if m["role"] == "assistant" and m.get("content"))


SHOPPING = "买了土豆2斤、西兰花300克、速冻水饺1公斤和6个灯笼果"
BOUGHT = [{"food": "土豆", "amount": "2", "unit": "斤"}, {"food": "西兰花", "amount": "300", "unit": "克"},
          {"food": "速冻水饺", "amount": "1", "unit": "公斤"}, {"food": "灯笼果", "amount": "6", "unit": "个"}]


def test_a_whole_purchase_is_one_confirmation_and_lists_the_new_foods(client):
    h, _, _ = setup(client)
    create_ingredient(client, h, "土豆", "g")
    run = turn(client, h, SHOPPING, call("prepare_inventory", {"foods": BOUGHT}))
    assert shown(run) == [("土豆", 1000), ("西兰花", 300), ("速冻水饺", 1000), ("灯笼果", 6)]
    card = run["pending"]["preview"]
    assert [row.get("new", False) for row in [card, *card["more"]]] == [False, True, True, True]
    assert client.get("/api/v1/inventory", headers=h).json() == [], "nothing is written before the confirmation"
    assert "灯笼果" not in [i["name"] for i in client.get("/api/v1/ingredients", headers=h).json()]

    done = approve(client, h, run)
    assert done.status_code == 200, done.text
    result = done.json()["result"]["operation_result"]
    assert [result["name"], *(row["name"] for row in result["more"])] == ["土豆", "西兰花", "速冻水饺", "灯笼果"]
    rows = {row["name"]: row for row in client.get("/api/v1/inventory", headers=h).json()}
    assert {name: (Decimal(row["quantity"]), row["unit"], row["location"]) for name, row in rows.items()} == {
        "土豆": (1000, "g", "常温"), "西兰花": (300, "g", "fridge"), "速冻水饺": (1000, "g", "冷冻"),
        "灯笼果": (6, "piece", "fridge")}
    assert approve(client, h, run).status_code == 200  # Pressed twice, written once.
    assert len(client.get("/api/v1/inventory", headers=h).json()) == 4


def test_nothing_of_a_purchase_is_written_when_one_food_changed_meanwhile(client):
    h, _, _ = setup(client)
    create_ingredient(client, h, "土豆", "g")
    run = turn(client, h, SHOPPING, call("prepare_inventory", {"foods": BOUGHT}))
    create_ingredient(client, h, "灯笼果", "g")  # On the stock page, and in another unit.
    refused = approve(client, h, run)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "PLAN_STALE")
    assert client.get("/api/v1/inventory", headers=h).json() == []
    assert "西兰花" not in [i["name"] for i in client.get("/api/v1/ingredients", headers=h).json()]


def test_correcting_one_food_does_not_lose_the_others(client):
    h, _, _ = setup(client)
    create_ingredient(client, h, "土豆", "g")
    run = turn(client, h, SHOPPING, call("prepare_inventory", {"foods": BOUGHT}))
    cancelled = action(client, h, run["id"], "cancel").json()
    fixed = [*BOUGHT[:3], {**BOUGHT[3], "amount": "8"}]
    again = turn(client, h, "灯笼果是8个", call("prepare_inventory", {"foods": fixed}),
                 previous={**cancelled, "session_version": run["session_version"]})
    assert "什么都没有写入：土豆1000克、西兰花300克、速冻水饺1000克、灯笼果6个。" in told(again)
    assert shown(again)[3] == ("灯笼果", 8) and len(shown(again)) == 4


def test_a_dish_that_was_cooked_can_be_recorded_whatever_the_search_was_limited_to(client):
    h, item, _ = setup(client)
    stock(client, h, item, qty="200")
    limits = {"max_minutes": 5, "equipment": [], "budget": "0", "excluded_ingredients": ["rice"]}
    client.app.state.agent_model = Scripted(call("prepare_cooking", {"recipe": "rice bowl", "servings": 2}))
    run = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "over-limit-01"},
                      json={"message": "刚做了两份rice bowl", "constraints": limits}).json()
    done = step(client, h, run["id"])
    assert done["status"] == "awaiting_confirmation", done["events"]
    assert action(client, h, run["id"], "approve").status_code == 200
    assert Decimal(client.get("/api/v1/inventory", headers=h).json()[0]["quantity"]) == 40


def test_a_refusal_says_what_is_short_or_what_stands_in_the_way(client):
    h, item, _ = setup(client)
    stock(client, h, item, qty="100")

    def why(message, *replies):
        run = turn(client, h, message, *replies, {"content": "好的"})
        assert run["pending"] == {}
        return run["events"][0]["result"]["error"]["why"]

    assert why("做了两份rice bowl", call("prepare_cooking", {"recipe": "rice bowl", "servings": 2})) == (
        "库存不够做2份rice bowl：rice还差60克。"
        "已经做完的话，在「菜谱」页这道菜的「更多操作」里点「记录做完这道菜」，会按库存里有的扣；还没做就先买来入库。")
    # Passing that on is an honest answer, not a claim that the meal was recorded.
    said = "rice还差60克，没有记下来。已经做完的话，在「菜谱」页点「记录做完这道菜」，会按库存里有的扣。"
    run = turn(client, h, "做了两份rice bowl", call("prepare_cooking", {"recipe": "rice bowl", "servings": 2}),
               {"content": said})
    assert (run["status"], run["result"]["message"]) == ("completed", said)
    assert why("十分钟内做rice bowl，存成方案", call("propose_plan", {
        "recipe_id": client.get("/api/v1/recipes", headers=h).json()[0]["id"], "constraints": {"max_minutes": 10}},
    )) == "rice bowl要20分钟，超过10分钟的上限。"
    client.put("/api/v1/me/preferences", headers=h, json={"equipment": ["rice cooker"], "excluded_ingredients": ["rice"]})
    assert why("记一份rice bowl", call("prepare_cooking", {"recipe": "rice bowl"})) == (
        "rice bowl含有不吃的rice，忌口在厨房偏好里改。")


def test_undoing_is_offered_with_the_day_it_was_cooked(client):
    h, item, _ = setup(client)
    stock(client, h, item, qty="200")
    cooked = cook(client, h, client.get("/api/v1/recipes", headers=h).json()[0]["id"])
    assert cooked.status_code == 201, cooked.text
    # The number belongs to the list this same run has read; without one nothing can be picked.
    blind = turn(client, h, "撤销上一次做饭", call("prepare_undo", {"record": 1}), {"content": "好的"})
    assert blind["events"][0]["result"]["error"]["code"] == "HISTORY_REQUIRED"
    seen = turn(client, h, "撤销刚才那次做饭", call("get_cooking_history", {}), call("prepare_undo", {"record": 1}))
    preview = seen["pending"]["preview"]
    listed = client.get("/api/v1/cooking", headers=h).json()[0]
    assert preview["name"] == "rice bowl" and preview["cooked_at"] == listed["created_at"]
    assert approve(client, h, seen).status_code == 200
    again = turn(client, h, "再撤销一次", call("get_cooking_history", {}), call("prepare_undo", {"record": 1}),
                 {"content": "这条已经撤销过了。"})
    assert again["status"] == "completed" and "已经撤销过" in again["events"][1]["result"]["error"]["why"]


def test_a_question_after_a_recommendation_reaches_the_user(client):
    """estimate_purchase with an amount nobody gave ended the whole run as MODEL_PROTOCOL_ERROR."""
    h, _, _ = setup(client)
    guess = call("estimate_purchase", {"food": "rice", "amount": "12345", "unit": "克"})
    asked = turn(client, h, "rice要花多少钱？", guess)
    assert asked["status"] == "completed" and asked["steps"] == 1
    assert asked["result"]["message"] == "rice缺多少？请带上单位，比如500克或1斤。"
    # After a query the model is told instead, and still answers.
    done = turn(client, h, "吃什么？", call("recommend_meal", {}), guess, {"content": "推荐rice bowl。"}, previous=asked)
    assert done["status"] == "completed" and done["result"]["message"].startswith("推荐rice bowl。")


def test_a_dish_that_was_ruled_out_is_answered_by_its_reason(client):
    h, item, _ = setup(client)
    stock(client, h, item, qty="500")
    assert client.post("/api/v1/recipes", headers=h, json={
        "name": "红烧rice", "servings": 1, "minutes": 90, "equipment": ["rice cooker"], "steps": ["做"], "source": "测试",
        "ingredients": [{"ingredient_id": item, "quantity": "80", "unit": "g"}]}).status_code == 201
    done = turn(client, h, "半小时内想吃红烧rice", call("recommend_meal", {"max_minutes": 30, "uses": ["红烧rice"]}),
                {"content": "推荐rice bowl。"})
    assert "没有用到" not in done["result"]["message"]
    assert done["result"]["message"].startswith("红烧rice要90分钟，超过30分钟的上限")
    assert "超过30分钟的上限" in next(m["content"] for m in done["messages"] if m["role"] == "tool")


def test_a_time_limit_the_model_made_up_is_left_out_and_it_is_told_so(client):
    h, item, _ = setup(client)
    stock(client, h, item, qty="500")

    def told(message):
        done = turn(client, h, message, call("recommend_meal", {"max_minutes": 480}), {"content": "推荐rice bowl。"})
        assert done["status"] == "completed"
        return done["constraints"]["max_minutes"], json.loads(
            next(m["content"] for m in done["messages"] if m["role"] == "tool")).get("提醒")

    assert told("怎么没有红烧肉？") == (None, agent_tools.NOT_TIMED)
    assert told("今天不急，吃什么？") == (480, None)


def test_an_unknown_price_does_not_take_the_recommended_dishes_away(client):
    h, _, _ = setup(client)
    done = turn(client, h, "想吃rice，缺什么我去买", call("recommend_meal", {"uses": ["rice"]}),
                call("estimate_purchase", {"food": "rice", "amount": "80", "unit": "克"}),
                {"content": "rice没有报价，暂时算不出要花多少钱。"})
    assert len(done["result"]["cards"]) == 1 and "rice bowl" in done["result"]["message"]


def test_a_food_goes_where_it_was_put_the_last_time(client):
    h, _, _ = setup(client)
    potato = create_ingredient(client, h, "土豆", "g")
    client.post("/api/v1/inventory", headers={**h, "Idempotency-Key": uuid4().hex}, json={
        "ingredient_id": potato["id"] if isinstance(potato, dict) else potato, "quantity": "100", "unit": "g",
        "location": "阳台"})
    run = turn(client, h, "买了2斤土豆", call("prepare_inventory", {"foods": BOUGHT[:1]}))
    assert run["pending"]["preview"]["location"] == "阳台"
