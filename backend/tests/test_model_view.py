"""What the model reads of a tool result, and that a full kitchen no longer stops the assistant."""

import json
from datetime import timedelta
from decimal import Decimal

import pytest
from app.core.clock import shanghai_today
from app.models.agent import AgentRun
from app.models.food import InventoryBatch
from app.schemas.food import IngredientInput, RecipeInput
from app.services import food, model_view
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
    assert seen["candidates_total"] == count
    assert size(seen) <= model_view.RESULT_LIMIT
    assert size(model.inputs[-1]) < model_view.MESSAGE_LIMIT


def test_two_hundred_used_up_batches_do_not_stop_an_inventory_question(client):
    h, items = kitchen(client, 1, batches=210)
    model = Recording(call("get_inventory", {}), {"content": "库存已查询。"})
    client.app.state.agent_model = model
    rid = create(client, h)
    # Every batch row, used up or not, is still in the stored result.
    assert len(step(client, h, rid)["events"][0]["result"]["batches"]) == 216
    assert step(client, h, rid)["status"] == "completed"
    seen = tool_results(model.inputs[-1])[0]
    assert len(seen["batches"]) == 6 and all(b["quantity"] == "5000" for b in seen["batches"])
    assert {i["id"] for i in seen["ingredients"]} == set(items)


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
    assert len(directory["recipes"]) == 80 and size(directory) <= model_view.RESULT_LIMIT
    assert all("steps" not in r and r["id"] and "番茄" in r["ingredients"] for r in directory["recipes"])
    assert one["recipes"][0]["steps"] == STEPS
    assert {(i["name"], i["quantity"], i["unit"]) for i in one["recipes"][0]["ingredients"]} >= {
        ("番茄", "50", "g"), ("生抽", "50", "g")}


def test_long_run_drops_the_oldest_tool_results_instead_of_failing(client, monkeypatch):
    h, _ = kitchen(client, 60)
    # Two of these results fit, three do not.
    monkeypatch.setattr(model_view, "MESSAGE_LIMIT", 24000)
    model = Recording(*[call("recommend_meal", {})] * 6, {"content": "先做家常菜000。"})
    client.app.state.agent_model = model
    rid = create(client, h)
    for _ in range(6):
        assert step(client, h, rid)["status"] == "ready"
    final = step(client, h, rid)
    assert final["status"] == "completed", final["result"]
    # The system prompt and the structured conditions come on top of the conversation.
    assert all(size(m[2:]) <= 24000 for m in model.inputs)
    results = tool_results(model.inputs[-1])
    assert results[0].get("omitted") is True and results[-1]["candidates"]
    # Every call keeps its paired result, so the transport never sees an unanswered call.
    calls = [m for m in model.inputs[-1] if m.get("tool_calls")]
    assert len(calls) == len(results) == 6
    # The archive of the run is not rewritten.
    assert all("omitted" not in r for r in tool_results(final["messages"]))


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


def test_recommendation_view_repeats_the_planners_facts_and_names_what_was_left_out(client):
    h, item, rid = setup(client)
    egg = create_ingredient(client, h, "鸡蛋")
    soon = (shanghai_today() + timedelta(days=1)).isoformat()
    stock(client, h, item, qty="100", expires=soon)
    user = None
    with client.app.state.sessions() as db:
        user = db.get(food.Ingredient, item).user_id
        food.add_recipe(db, user, RecipeInput(
            name="蛋炒饭", servings=1, minutes=15, equipment=["rice cooker"], steps=STEPS,
            source="自己记的", ingredients=[{"ingredient_id": item, "quantity": "80", "unit": "g"},
                                          {"ingredient_id": egg, "quantity": "2", "unit": "g"}]))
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
    assert seen["constraints"] == stored["constraints"]
    assert seen["advisory_only"] is True
    for row in seen["candidates"]:
        full = next(c for c in stored["candidates"] if c["recipe"]["id"] == row["recipe_id"])
        assert row["name"] == full["recipe"]["name"]
        assert row["servings"] == full["servings"] and row["can_cook_now"] is full["can_cook_now"]
        assert row["minutes"] == full["time_estimate"]["estimated_minutes"]
        assert {(i["name"], Decimal(i["quantity"]), i["unit"]) for i in row["required_ingredients"]} == {
            (i["name"], Decimal(i["quantity"]), i["unit"]) for i in full["required_ingredients"]}
        assert {(i["name"], Decimal(i["missing_quantity"])) for i in row["shopping"]} == {
            (i["name"], Decimal(i["missing_quantity"])) for i in full["shopping"]}
        # The recipe's own lines are for its own serving count; only the amounts for this meal go out.
        assert "recipe" not in row and "steps" not in row and "score" not in row
    # The rejected dish is named, so explaining it needs no second query.
    assert seen["rejected"] == [{**stored["rejected"][0], "name": "烤饼", "minutes": 90}]
    assert stored["rejected"][0]["reasons"] == ["TIME_LIMIT", "MISSING_EQUIPMENT"]
    # What is about to expire is named with its date rather than hidden in a score.
    bowl = next(c for c in seen["candidates"] if c["recipe_id"] == rid)
    assert bowl["expiring_ingredients"] == [{"name": "rice", "expires_on": soon}]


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
    detailed = [c["name"] for c in seen["candidates"]]
    assert detailed[:model_view.DETAILED] == ranked[:model_view.DETAILED]
    assert "家常菜027" in detailed
    rest = {c["name"] for c in seen["other_candidates"]}
    assert not rest & set(detailed)


def test_inventory_view_totals_usable_stock_and_puts_the_soonest_first(client):
    h, item, _ = setup(client)
    egg = create_ingredient(client, h, "鸡蛋")
    today = shanghai_today()
    stock(client, h, item, qty="100", key="view-batch-1")
    stock(client, h, item, qty="50.5", key="view-batch-2", expires=(today + timedelta(days=2)).isoformat())
    stock(client, h, item, qty="30", key="view-batch-3", expires=(today - timedelta(days=1)).isoformat())
    model = Recording(call("get_inventory", {}), {"content": "好的"})
    client.app.state.agent_model = model
    rid = create(client, h)
    step(client, h, rid)
    step(client, h, rid)
    seen = tool_results(model.inputs[-1])[0]
    assert [b["quantity"] for b in seen["batches"]] == ["30", "50.5", "100"]
    assert [b["expiry_status"] for b in seen["batches"]] == ["expired", "expiring_soon", "unknown"]
    # Expired food is listed but never counted as something to cook with.
    assert {i["id"]: i["in_stock"] for i in seen["ingredients"]} == {item: "150.5", egg: "0"}


def test_lookup_by_name_or_alias_finds_an_ingredient_without_the_whole_directory(client):
    h, item, _ = setup(client)
    create_ingredient(client, h, "鸡蛋")
    assert client.post(f"/api/v1/ingredients/{item}/aliases", headers=h,
                       json={"alias": "米饭"}).status_code == 201
    model = Recording(call("get_inventory", {"query": "米饭"}), call("get_inventory", {"query": "西红柿"}),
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
    assert "message" not in seen[0] and "没有名称或别名" in seen[1]["message"]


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
    assert seen["ingredients_not_listed"] == 406 - len(seen["ingredients"])
    # Whatever is in stock is always listed; only empty entries are cut.
    assert {"番茄", "鸡蛋", "青菜", "豆腐", "大米", "生抽"} <= {i["name"] for i in seen["ingredients"]}
