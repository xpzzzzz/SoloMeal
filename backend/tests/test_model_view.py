"""What the model reads of a tool result, and that a full kitchen no longer stops the assistant."""

import json
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from app.core.clock import shanghai_today
from app.models.agent import AgentRun
from app.models.food import InventoryBatch
from app.schemas.food import IngredientInput, RecipeInput
from app.services import agent_tools, food, model_view
from test_agent import Scripted, action, call, create, step
from test_food import create_ingredient, stock
from test_identity import account, auth
from test_planning import setup

STEPS = ["食材洗净切好，蛋液打散备用，腌料拌匀静置十分钟。",
         "锅烧热后放油，下蒜末和葱白小火炒香，再放主料中火翻炒到变色。",
         "加入配菜和两勺清水，盖盖焖三分钟，中途翻动一次避免粘锅。",
         "调入生抽和盐，大火收汁到汤汁浓稠，出锅前撒葱花。"]


class Recording(Scripted):
    """A scripted model that keeps what it was sent."""

    def __init__(self, *responses):
        super().__init__(*responses)
        self.inputs = []

    def complete(self, messages, tools):
        self.inputs.append(messages)
        return super().complete(messages, tools)


def size(value):
    return len(json.dumps(value, ensure_ascii=False))


def tool_results(messages):
    return [json.loads(m["content"]) for m in messages if m["role"] == "tool"]


def owner_of(client, run_id):
    with client.app.state.sessions() as db:
        return db.get(AgentRun, run_id).user_id


def kitchen(client, recipes, *, batches=0, stocked=True):
    """A signed-in kitchen with that many ordinary recipes of six ingredients each."""
    _, token = account(client, "big_kitchen")
    h = auth(token)
    assert client.put("/api/v1/me/preferences", headers=h, json={"equipment": ["炒锅"]}).status_code == 200
    names = ["番茄", "鸡蛋", "青菜", "豆腐", "大米", "生抽"]
    items = [create_ingredient(client, h, name) for name in names]
    if stocked:
        for n, item in enumerate(items):
            stock(client, h, item, qty="5000", key=f"big-stock-{n}")
    with client.app.state.sessions() as db:
        user = db.get(food.Ingredient, items[0]).user_id
        for n in range(recipes):
            food.add_recipe(db, user, RecipeInput(
                name=f"家常菜{n:03d}", servings=1, minutes=20, equipment=["炒锅"], steps=STEPS,
                source="自己记的", ingredients=[
                    {"ingredient_id": item, "quantity": "50", "unit": "g"} for item in items]))
        for _ in range(batches):
            db.add(InventoryBatch(user_id=user, ingredient_id=items[0], quantity=Decimal(0)))
        db.commit()
    return h, items


@pytest.mark.parametrize("count", [15, 60])
def test_recommendation_with_many_cookable_recipes_reaches_an_answer(client, count):
    h, _ = kitchen(client, count)
    model = Recording(call("recommend_meal", {}), {"content": "先做家常菜000。"})
    client.app.state.agent_model = model
    rid = create(client, h)
    first = step(client, h, rid)
    # The stored result stays complete: the page and the evaluation read it.
    assert len(first["events"][0]["result"]["candidates"]) == count
    assert first["events"][0]["result"]["candidates"][0]["recipe"]["steps"] == STEPS
    assert step(client, h, rid)["status"] == "completed"
    seen = tool_results(model.inputs[-1])[0]
    assert len(seen["符合条件的菜"]) == model_view.DETAILED
    assert len(seen["其他符合条件的菜"]) == count - model_view.DETAILED
    assert size(seen) <= model_view.RESULT_LIMIT
    assert size(model.inputs[-1]) < model_view.MESSAGE_LIMIT


def test_two_hundred_used_up_batches_do_not_stop_an_inventory_question(client):
    h, _ = kitchen(client, 1, batches=210)
    model = Recording(call("get_inventory", {}), {"content": "库存已查询。"})
    client.app.state.agent_model = model
    rid = create(client, h)
    # Every batch row, used up or not, is still in the stored result.
    assert len(step(client, h, rid)["events"][0]["result"]["batches"]) == 216
    assert step(client, h, rid)["status"] == "completed"
    seen = tool_results(model.inputs[-1])[0]
    assert {row["食材"]: row["能用的"] for row in seen["库存"]} == dict.fromkeys(
        ("番茄", "鸡蛋", "青菜", "豆腐", "大米", "生抽"), "5000克")
    assert "没有库存的食材" not in seen


def test_recipe_directory_stays_small_and_a_named_recipe_brings_its_steps(client):
    h, _ = kitchen(client, 80)
    model = Recording(call("list_recipes", {}), call("list_recipes", {"query": "家常菜042"}),
                      {"content": "步骤见菜谱。"})
    client.app.state.agent_model = model
    rid = create(client, h)
    assert len(step(client, h, rid)["events"][0]["result"]["recipes"]) == 80
    second = step(client, h, rid)
    assert [r["name"] for r in second["events"][1]["result"]["recipes"]] == ["家常菜042"]
    assert step(client, h, rid)["status"] == "completed"
    directory, one = tool_results(model.inputs[-1])
    assert directory["共"] == "80道" and len(directory["菜谱"]) == 80
    assert size(directory) <= model_view.RESULT_LIMIT
    names = {"番茄", "鸡蛋", "青菜", "豆腐", "大米", "生抽"}
    line = next(line for line in directory["菜谱"] if line.startswith("家常菜042（20分钟）："))
    assert set(line.partition("：")[2].split("、")) == names
    assert one["菜谱"][0]["步骤"] == STEPS
    assert set(one["菜谱"][0]["用料"]) == {f"{name}50克" for name in names}


def test_long_run_drops_the_oldest_tool_results_instead_of_failing(client, monkeypatch):
    h, _ = kitchen(client, 60)
    # Two of these results fit, three do not.
    monkeypatch.setattr(model_view, "MESSAGE_LIMIT", 9000)
    model = Recording(*[call("recommend_meal", {})] * 6, {"content": "先做家常菜000。"})
    client.app.state.agent_model = model
    rid = create(client, h)
    for _ in range(6):
        assert step(client, h, rid)["status"] == "ready"
    final = step(client, h, rid)
    assert final["status"] == "completed", final["result"]
    # The system prompt and the settled conditions come on top of the conversation.
    assert all(size(m[2:]) <= 9000 for m in model.inputs)
    results = tool_results(model.inputs[-1])
    assert results[0] == json.loads(model_view.OMITTED) and results[-1]["符合条件的菜"]
    # Every call keeps its paired result, so the transport never sees an unanswered call.
    calls = [m for m in model.inputs[-1] if m.get("tool_calls")]
    assert len(calls) == len(results) == 6
    # The archive of the run is not rewritten.
    assert all(r["符合条件的菜"] for r in tool_results(final["messages"]))


def test_a_run_that_failed_on_an_old_oversized_result_can_be_resumed(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = Scripted({"content": "已重新查询。"})
    rid = create(client, h)
    with client.app.state.sessions() as db:
        run = db.get(AgentRun, rid)
        run.messages = [*run.messages, {"role": "assistant", "content": None, "tool_calls": [
            {"id": "old", "type": "function", "function": {"name": "recommend_meal", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "old", "content": json.dumps({"candidates": ["x" * 70000]})}]
        run.status, run.result = "failed", {"error": {"code": "CONTEXT_LIMIT"}}
        db.commit()
    assert action(client, h, rid, "retry").status_code == 200
    assert step(client, h, rid)["status"] == "completed"


def test_text_alone_over_the_limit_still_stops_the_run(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = Scripted({"content": "不会用到"})
    rid = create(client, h)
    with client.app.state.sessions() as db:
        run = db.get(AgentRun, rid)
        run.messages = [{"role": "user", "content": "长" * 70000}]
        db.commit()
    assert step(client, h, rid)["result"] == {"error": {"code": "CONTEXT_LIMIT"}}


def test_recommendation_view_says_the_planners_facts_in_words(client):
    h, item, _ = setup(client)
    egg = create_ingredient(client, h, "鸡蛋")
    soon = shanghai_today() + timedelta(days=1)
    stock(client, h, item, qty="100", expires=soon.isoformat())
    with client.app.state.sessions() as db:
        user = db.get(food.Ingredient, item).user_id
        food.add_recipe(db, user, RecipeInput(
            name="蛋炒饭", servings=1, minutes=15, equipment=["rice cooker"], steps=STEPS,
            source="自己记的", ingredients=[{"ingredient_id": item, "quantity": "80", "unit": "g"},
                                          {"ingredient_id": egg, "quantity": "12", "unit": "g"}]))
        food.add_recipe(db, user, RecipeInput(
            name="烤饼", servings=1, minutes=90, equipment=["烤箱"], steps=STEPS, source="自己记的",
            ingredients=[{"ingredient_id": item, "quantity": "80", "unit": "g"}]))
    quote = client.post("/api/v1/quotes", headers={**h, "Idempotency-Key": "view-quote-01"}, json={
        "ingredient_id": egg, "package_quantity": "10", "package_price": "9.90", "source": "菜场",
        "observed_on": shanghai_today().isoformat(), "expected_version": 0})
    assert quote.status_code == 200, quote.text
    model = Recording(call("recommend_meal", {}), {"content": "好的"})
    client.app.state.agent_model = model
    run_id = create(client, h)
    stored = step(client, h, run_id)["events"][0]["result"]
    step(client, h, run_id)
    seen = tool_results(model.inputs[-1])[0]
    limit = stored["constraints"]["max_minutes"]
    assert seen["按这些条件算"] == {"人数": 1, "最多": f"{limit}分钟", "厨具": "rice cooker", "不吃": "没有忌口"}
    rows = {row["菜名"]: row for row in seen["符合条件的菜"]}
    assert set(rows) == {c["recipe"]["name"] for c in stored["candidates"]} == {"rice bowl", "蛋炒饭"}
    due = f"明天（{soon.isoformat()[5:] if soon.year == shanghai_today().year else soon.isoformat()}）"
    # The amounts are for this meal, and what is about to expire is named with its day.
    assert rows["rice bowl"] == {"菜名": "rice bowl", "用时": "20分钟", "食材": "齐了，现在就能做",
                                 "1人份用量": ["rice80克"], "快到期": [f"rice{due}到期"]}
    # A recipe's foods come in the order of their ids, which is a different one in every run.
    assert rows["蛋炒饭"]["食材"] == "不齐，要先买" and set(rows["蛋炒饭"]["1人份用量"]) == {"rice80克", "鸡蛋12克"}
    assert rows["蛋炒饭"]["要买"] == ["鸡蛋缺12克，买2包共20克，19.8元"] and rows["蛋炒饭"]["买齐共"] == "19.8元"
    # A dish that was ruled out is named with its reasons, so explaining it needs no second query.
    assert seen["不符合条件的菜"] == [f"烤饼：要90分钟，超过{limit}分钟的上限；缺厨具烤箱"]


def test_no_result_shows_the_model_an_id(client):
    h, item, _ = setup(client)
    stock(client, h, item, qty="300", expires=(shanghai_today() + timedelta(days=9)).isoformat())
    cooked = client.post("/api/v1/cooking", headers={**h, "Idempotency-Key": "view-cook-01"}, json={
        "recipe_id": client.get("/api/v1/recipes", headers=h).json()[0]["id"], "servings": 1})
    assert cooked.status_code == 201, cooked.text
    names = [("get_inventory", {}), ("list_recipes", {}), ("recommend_meal", {}), ("get_cooking_history", {}),
             ("estimate_purchase", {"food": "rice", "amount": "50", "unit": "克"})]
    model = Recording(*[call(*one) for one in names], {"content": "好的"})
    client.app.state.agent_model = model
    created = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "view-ids-01"},
                          json={"message": "还缺50克rice，要买多少"}).json()["id"]
    for _ in range(len(names) + 1):
        final = step(client, h, created)
    assert final["status"] == "completed"
    sent = json.dumps(model.inputs[-1], ensure_ascii=False)
    assert item not in sent and not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", sent)
    # It is told the same in the words an answer would use.
    inventory, recipes, _, history, estimate = tool_results(model.inputs[-1])
    assert inventory["库存"][0]["食材"] == "rice" and inventory["库存"][0]["能用的"] == "220克"
    assert inventory["库存"][0]["到期"].endswith("（9天后）") and inventory["库存"][0]["位置"] == "冷藏"
    assert recipes["菜谱"][0]["用料"] == ["rice80克"]
    assert [(row["序号"], row["菜名"], row["几份"], row["状态"]) for row in history["做饭记录"]] == [
        (1, "rice bowl", 1, "已记录")]
    assert estimate == {"食材": "rice", "缺": "50克", "报价": "没有报价"}


def test_a_dish_the_user_names_is_detailed_even_when_it_ranks_low(client):
    h, _ = kitchen(client, 30)
    model = Recording(call("recommend_meal", {}), {"content": "好的"})
    client.app.state.agent_model = model
    created = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "named-dish-01"},
                          json={"message": "家常菜027缺什么？"}).json()
    ranked = [c["recipe"]["name"] for c in
              step(client, h, created["id"])["events"][0]["result"]["candidates"]]
    step(client, h, created["id"])
    seen = tool_results(model.inputs[-1])[0]
    detailed = [c["菜名"] for c in seen["符合条件的菜"]]
    assert detailed[:model_view.DETAILED] == ranked[:model_view.DETAILED]
    assert "家常菜027" in detailed
    assert len(detailed) + len(seen["其他符合条件的菜"]) == 30
    assert not any(name in line for name in detailed for line in seen["其他符合条件的菜"])


@pytest.mark.parametrize("shopping,budget,complete,line", [
    ([], "within_estimate", True, "白灼虾（15分钟，食材齐了）"),
    (["虾仁"], "not_requested", True, "白灼虾（15分钟，缺虾仁）"),
    (["虾仁", "姜"], "within_estimate", True, "白灼虾（15分钟，缺虾仁、姜，买齐共18.5元）"),
    (["虾仁"], "unknown", False, "白灼虾（15分钟，缺虾仁，有的食材没有可用报价）"),
])
def test_a_dish_further_down_the_list_still_says_its_price_when_there_is_a_budget(shopping, budget, complete, line):
    assert model_view._line({
        "recipe": {"name": "白灼虾"}, "time_estimate": {"estimated_minutes": 15}, "budget_status": budget,
        "price_complete": complete, "known_purchase_cost": "18.50",
        "shopping": [{"name": name} for name in shopping]}) == line


def test_inventory_view_totals_usable_stock_and_puts_the_soonest_first(client):
    h, item, _ = setup(client)
    egg, milk = create_ingredient(client, h, "鸡蛋"), create_ingredient(client, h, "牛奶")
    today = shanghai_today()
    stock(client, h, item, qty="100", key="view-batch-1")
    stock(client, h, item, qty="50.5", key="view-batch-2", expires=(today + timedelta(days=2)).isoformat())
    stock(client, h, item, qty="30", key="view-batch-3", expires=(today - timedelta(days=1)).isoformat())
    stock(client, h, milk, qty="500", key="view-batch-4", expires=today.isoformat())
    model = Recording(call("get_inventory", {}), {"content": "好的"})
    client.app.state.agent_model = model
    rid = create(client, h)
    step(client, h, rid)
    step(client, h, rid)
    seen = tool_results(model.inputs[-1])[0]
    assert [row["食材"] for row in seen["库存"]] == ["rice", "牛奶"]
    rice, one = seen["库存"]
    # Expired food is listed apart from the total, so that nobody takes it off once more.
    assert rice["能用的一共"] == "150.5克"
    assert [row["数量"] for row in rice["能用的分批"]] == ["50.5克", "100克"]
    assert rice["能用的分批"][0]["到期"].startswith("后天") and rice["能用的分批"][1]["到期"] == "没有记"
    assert [row["数量"] for row in rice["另有已过期"]] == ["30克"] and rice["另有已过期"][0]["到期"].startswith("昨天")
    assert one["能用的"] == "500克" and one["到期"].startswith("今天") and "能用的分批" not in one
    assert seen["没有库存的食材"] == ["鸡蛋"] and egg


def test_what_is_due_within_some_days_includes_the_last_of_them(client):
    h, item, _ = setup(client)
    today = shanghai_today()
    foods = {name: create_ingredient(client, h, name) for name in ("茄子", "豆腐", "冬瓜", "菠菜", "大米")}
    for n, (name, days) in enumerate((("茄子", 3), ("豆腐", 0), ("冬瓜", 4), ("菠菜", -1), ("大米", None))):
        stock(client, h, foods[name], qty="300", key=f"due-batch-{n}",
              expires=None if days is None else (today + timedelta(days=days)).isoformat())
    model = Recording(call("get_inventory", {"within_days": 3}), call("get_inventory", {"within_days": 0}),
                      call("get_inventory", {"within_days": 1, "query": "冬瓜"}), {"content": "好的"})
    client.app.state.agent_model = model
    rid = create(client, h)
    for _ in range(4):
        step(client, h, rid)
    three, zero, melon = tool_results(model.inputs[-1])
    assert [line.split("，")[0] for line in three["今天到3天后到期的"]] == ["豆腐300克", "茄子300克"]
    assert len(three["已经过期的"]) == 1 and three["已经过期的"][0].startswith("菠菜300克，昨天")
    assert [line.split("，")[0] for line in zero["今天到期的"]] == ["豆腐300克"]
    assert melon == {"今天到1天后到期的": "没有"}


def test_a_recipe_that_cannot_be_cooked_says_what_stands_in_the_way(client):
    h, item, _ = setup(client)
    for name, minutes, tools in (("清蒸鱼", 20, ["steamer"]), ("快手饭", 10, ["rice cooker"])):
        assert client.post("/api/v1/recipes", headers=h, json={
            "name": name, "servings": 1, "minutes": minutes, "equipment": tools, "steps": ["做"], "source": "测试",
            "ingredients": [{"ingredient_id": item, "quantity": "80", "unit": "g"}]}).status_code == 201
    model = Recording(call("list_recipes", {"query": "清蒸鱼"}), call("list_recipes", {"query": "快手饭"}),
                      call("list_recipes", {}), {"content": "好的"})
    client.app.state.agent_model = model
    rid = create(client, h)
    for _ in range(4):
        step(client, h, rid)
    fish, quick, everything = tool_results(model.inputs[-1])
    assert fish["现在做不了"] == ["清蒸鱼缺厨具steamer"]
    assert "现在做不了" not in quick and "现在做不了" not in everything


def test_lookup_by_name_or_alias_finds_an_ingredient_without_the_whole_directory(client):
    h, item, _ = setup(client)
    create_ingredient(client, h, "鸡蛋")
    assert client.post(f"/api/v1/ingredients/{item}/aliases", headers=h,
                       json={"alias": "米饭"}).status_code == 201
    model = Recording(call("get_inventory", {"query": "米饭"}), call("get_inventory", {"query": "火龙果"}),
                      {"content": "好的"})
    client.app.state.agent_model = model
    rid = create(client, h)
    found = step(client, h, rid)["events"][0]["result"]
    assert [i["id"] for i in found["ingredients"]] == [item] and found["matched"] == 1
    # A word nothing matches may be another name for something at home, so everything comes back.
    missed = step(client, h, rid)["events"][1]["result"]
    assert len(missed["ingredients"]) == 2 and missed["matched"] == 0
    step(client, h, rid)
    seen = tool_results(model.inputs[-1])
    assert seen[0] == {"库存": "没有库存", "没有库存的食材": ["rice"]}
    assert seen[1]["说明"].startswith("没有叫「火龙果」的食材")
    assert set(seen[1]["没有库存的食材"]) == {"rice", "鸡蛋"}


@pytest.mark.parametrize("value,words", [
    ("2026-12-21", "前天（12-21）"), ("2026-12-22", "昨天（12-22）"), ("2026-12-23", "今天（12-23）"),
    ("2026-12-24", "明天（12-24）"), ("2026-12-25", "后天（12-25）"), ("2026-12-30", "12-30（7天后）"),
    ("2026-12-18", "12-18（5天前）"), ("2027-03-01", "2027-03-01（68天后）"),
])
def test_a_day_is_written_so_that_nobody_has_to_count(value, words):
    assert model_view.day(value, date(2026, 12, 23)) == words


def test_the_context_line_repeats_only_what_was_settled():
    today = date(2026, 12, 23)
    empty = dict.fromkeys(("servings", "max_minutes", "equipment", "excluded_ingredients", "budget"))
    assert model_view.situation({}, today).startswith("今天是2026-12-23，星期三。这次对话还没有定下别的条件")
    assert model_view.settled({**empty, "include_optional": False}) == ""
    assert model_view.situation({
        "servings": 2, "max_minutes": 25, "equipment": ["电饭煲"], "excluded_ingredients": ["鸡蛋", "海鲜"],
        "budget": "15.00", "include_optional": True}, today) == (
        "今天是2026-12-23，星期三。这次对话已经定下的条件：2人份；最多25分钟；只用这些厨具：电饭煲；"
        "这次不吃鸡蛋、海鲜；预算15元；要用可选配料。没有变化的不用再填，会自动沿用。")


def test_an_error_reaches_the_model_as_one_sentence_it_can_act_on():
    refused = {"error": {"code": "COOKING_RETRACTED", "message": "Already undone", "why": "这条记录已经撤销过。"}}
    assert model_view.for_model("prepare_undo", refused) == {"error": "这条记录已经撤销过。"}
    # A tool that was stopped from outside has no words of its own for it.
    assert model_view.for_model("get_inventory", {"error": {"code": "TOOL_TIMEOUT", "message": "库存读取暂时超时"}}) == {
        "error": "库存读取暂时超时"}


@pytest.mark.parametrize("tool", sorted(agent_tools.TOOLS))
def test_a_question_to_the_user_and_an_error_have_a_view_for_every_tool(tool):
    assert model_view.for_model(tool, {"question": "大米缺多少？"}) == {"已经问用户": "大米缺多少？"}
    assert model_view.for_model(tool, {"error": {"code": "NOT_FOUND", "message": "没有"}}) == {"error": "没有"}


def test_fit_keeps_messages_that_are_already_small():
    messages = [{"role": "user", "content": "你好"}, {"role": "tool", "tool_call_id": "a", "content": "{}"}]
    assert model_view.fit(messages) == messages


def test_ingredient_directory_is_cut_from_the_end_and_says_so(client):
    h, _ = kitchen(client, 1)
    with client.app.state.sessions() as db:
        user = db.scalar(food.select(food.Ingredient.user_id))
        for n in range(400):
            food.add_ingredient(db, user, IngredientInput(name=f"没有库存的食材{n:03d}", unit="g"))
    model = Recording(call("get_inventory", {}), {"content": "好的"})
    client.app.state.agent_model = model
    rid = create(client, h)
    assert len(step(client, h, rid)["events"][0]["result"]["ingredients"]) == 406
    assert step(client, h, rid)["status"] == "completed"
    seen = tool_results(model.inputs[-1])[0]
    assert size(seen) <= model_view.RESULT_LIMIT
    listed = len(seen["没有库存的食材"])
    assert listed == 400 or seen["没有库存的食材：没列出的"] == f"{400 - listed}条"
    # Whatever is in stock is always listed; only empty entries are cut.
    assert {row["食材"] for row in seen["库存"]} == {"番茄", "鸡蛋", "青菜", "豆腐", "大米", "生抽"}
