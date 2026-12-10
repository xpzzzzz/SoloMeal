"""The assistant's nutrition tools: only offered with nutrition on, and no nutrient comes from the model."""
from decimal import Decimal
from itertools import count

from app.services.agent import NUTRITION_SYSTEM, NUTRITION_TOOLS
from test_agent import Scripted, call, step
from test_identity import account, auth
from test_meals import enable, stock, today, write
from test_nutrition import ingredient


class Recording(Scripted):
    def __init__(self, *responses):
        super().__init__(*responses)
        self.seen = []

    def complete(self, messages, tools):
        self.seen.append((messages[0]["content"], [t["function"]["name"] for t in tools]))
        return super().complete(messages, tools)


def user(client, name):
    _, token = account(client, name)
    return auth(token)


KEYS = count()


def create(client, h):
    response = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": f"agent-food-{next(KEYS):04d}"},
                           json={"message": "我中午吃了鸡胸肉"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def action(client, h, rid, name):
    return client.post(f"/api/v1/agent/runs/{rid}/{name}",
                       headers={**h, "Idempotency-Key": f"agent-{name}-{rid}"})


def run_tool(client, h, name, args):
    client.app.state.agent_model = Scripted(call(name, args))
    rid = create(client, h)
    return rid, step(client, h, rid)


def test_nutrition_tools_appear_only_once_nutrition_is_on(client):
    h = user(client, "agent_nutrition_off")
    model = Recording(call("get_nutrition_status", {}), {"content": "好的"})
    client.app.state.agent_model = model
    rid = create(client, h)
    refused = step(client, h, rid)
    assert refused["events"][0]["result"]["error"]["code"] == "NUTRITION_DISABLED"
    system, names = model.seen[0]
    assert NUTRITION_SYSTEM not in system and not set(NUTRITION_TOOLS) & set(names)

    enable(client, h)
    step(client, h, rid)
    system, names = model.seen[1]
    assert system.endswith(NUTRITION_SYSTEM) and set(NUTRITION_TOOLS) <= set(names)


def test_status_and_food_search_read_the_same_numbers_as_the_page(client):
    h = user(client, "agent_nutrition_read")
    enable(client, h, focus=["energy_kcal", "protein_g", "sodium_mg"], hide_energy=True)
    write(client, "POST", "/api/v1/meals", h, "agent-read-meal",
          {"source": {"type": "food", "reference_id": "chicken-breast", "grams": "200"}, "meal_slot": "lunch"})
    _, result = run_tool(client, h, "get_nutrition_status", {})
    status = result["events"][0]["result"]
    assert status["date"] == today().isoformat() and status["advisory_only"] is True
    # Energy is hidden from the user, so the assistant does not see it either.
    assert status["focus"] == ["protein_g", "sodium_mg"]
    assert "energy_kcal" not in {t["key"] for t in status["today"]["targets"]}
    assert status["today"]["meals"] == [{"meal_slot": "lunch", "title": "鸡胸肉"}]
    protein = next(t for t in status["today"]["targets"] if t["key"] == "protein_g")
    assert protein["amount"] == "45" and protein["remaining"] == "15"
    assert status["this_meal"]["status"] == "ok"
    assert status["last_7_days"]["counted_days"] == 0

    _, found = run_tool(client, h, "search_foods", {"query": "鸡胸"})
    foods = found["events"][0]["result"]["foods"]
    assert foods[0]["id"] == "chicken-breast" and foods[0]["per_100g"]["protein_g"] == "22.5"
    _, blank = run_tool(client, h, "search_foods", {"query": "  "})
    assert blank["events"][0]["result"]["error"]["code"] == "INVALID_TOOL_ARGUMENTS"


def test_a_meal_is_only_written_after_the_user_confirms_it(client):
    h = user(client, "agent_nutrition_log")
    enable(client, h)
    # The model cannot hand over a nutrient amount: there is no field for one.
    _, invented = run_tool(client, h, "prepare_meal_log", {
        "source": {"type": "food", "reference_id": "chicken-breast", "grams": "200", "protein_g": "90"}})
    assert invented["events"][0]["result"]["error"]["code"] == "INVALID_TOOL_ARGUMENTS"

    rid, proposal = run_tool(client, h, "prepare_meal_log", {
        "meal_slot": "lunch", "source": {"type": "food", "reference_id": "chicken-breast", "grams": "200"}})
    assert proposal["status"] == "awaiting_confirmation"
    assert proposal["pending"]["preview"] == {"action": "记一餐", "name": "鸡胸肉", "meal": {
        "meal_slot": "lunch", "grams": "200", "energy_kcal": "240", "protein_g": "45", "coverage": "1"}}
    day = f"/api/v1/nutrition/days/{today()}"
    assert client.get(day, headers=h).json()["meals"] == []
    approved = action(client, h, rid, "approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["result"]["action"] == "prepare_meal_log"
    meals = client.get(day, headers=h).json()["meals"]
    assert [(m["title"], m["meal_slot"], m["source_type"]) for m in meals] == [("鸡胸肉", "lunch", "food")]
    assert action(client, h, rid, "approve").json() == approved.json()
    assert len(client.get(day, headers=h).json()["meals"]) == 1

    # A follow-up run is told what was confirmed, not that a plan was saved.
    class Remembering(Scripted):
        def complete(self, messages, tools):
            self.messages = messages
            return super().complete(messages, tools)

    client.app.state.agent_model = model = Remembering({"content": "好的"})
    follow = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "agent-food-follow"},
                         json={"message": "还差什么", "parent_run_id": rid})
    assert follow.status_code == 201, follow.text
    step(client, h, follow.json()["id"])
    assert "用户已确认完成操作：记一餐，鸡胸肉。" in [m.get("content") for m in model.messages]


def test_eating_from_inventory_rechecks_stock_at_confirmation(client):
    h = user(client, "agent_nutrition_stock")
    enable(client, h)
    milk = ingredient(client, h, "牛奶", "ml")
    batch = stock(client, h, milk, "300", "ml", "agent-milk-01")
    _, short = run_tool(client, h, "prepare_meal_log", {
        "source": {"type": "inventory", "ingredient_id": milk, "quantity": "500", "unit": "ml"}})
    assert short["events"][0]["result"]["error"]["code"] == "INSUFFICIENT_STOCK"
    _, unknown = run_tool(client, h, "prepare_meal_log", {
        "source": {"type": "inventory", "ingredient_id": "00000000-0000-0000-0000-000000000000",
                   "quantity": "1", "unit": "ml"}})
    error = unknown["events"][0]["result"]["error"]
    assert error["code"] == "NOT_FOUND" and error["recovery"]["tool"] == "get_inventory"

    rid, proposal = run_tool(client, h, "prepare_meal_log", {
        "source": {"type": "inventory", "ingredient_id": milk, "quantity": "0.25", "unit": "l"}})
    meal = proposal["pending"]["preview"]["meal"]
    # A meal slot is fixed when it is shown, so the one confirmed is the one previewed.
    assert meal["meal_slot"] in ("breakfast", "lunch", "dinner", "snack")
    assert (meal["quantity"], meal["unit"], meal["protein_g"]) == ("250", "ml", "8.1")
    adjusted = write(client, "PATCH", f"/api/v1/inventory/{batch}", h, "agent-milk-adjust",
                     {"quantity": "280", "expected_version": 1})
    assert adjusted.status_code == 200, adjusted.text
    stale = action(client, h, rid, "approve")
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "PLAN_STALE"
    rows = client.get("/api/v1/inventory", headers=h).json()
    assert Decimal(rows[0]["quantity"]) == 280

    rid, _ = run_tool(client, h, "prepare_meal_log", {
        "source": {"type": "inventory", "ingredient_id": milk, "quantity": "250", "unit": "ml"}})
    assert action(client, h, rid, "approve").status_code == 200
    assert Decimal(client.get("/api/v1/inventory", headers=h).json()[0]["quantity"]) == 30
