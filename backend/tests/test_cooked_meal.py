"""Recording a meal that is already made.

A real kitchen never matches the records to the gram: 140 g of tomato where the recipe says 150,
oil nobody ever entered, one more egg than planned. None of that may keep a cooked meal out of the
history. What is there is deducted, never below zero, and undoing gives back exactly that.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier

import pytest
from app.core import clock
from app.core.clock import shanghai_today
from app.schemas.food import CookedInput, CookingInput
from app.services.agent import tools
from test_food import quantities
from test_identity import account, auth
from test_meals import enable, meal, write
from test_nutrition import ingredient, recipe


def shelve(client, headers, item, quantity, key, unit="g", days=None):
    dated = {} if days is None else {
        "expires_on": (shanghai_today() + timedelta(days=days)).isoformat(), "expiry_source": "user"}
    response = write(client, "POST", "/api/v1/inventory", headers, key,
                     {"ingredient_id": item, "quantity": quantity, "unit": unit, **dated})
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture
def kitchen(client):
    """Two eggs and 150 g of tomato for one, plus oil and, if wanted, coriander."""
    _, token = account(client, "cook")
    h = auth(token)
    tomato, egg = ingredient(client, h, "番茄"), ingredient(client, h, "鸡蛋", "piece")
    oil, herb = ingredient(client, h, "食用油", "ml"), ingredient(client, h, "香菜")
    rid = recipe(client, h, [(tomato, "150", "g", False), (egg, "2", "piece", False),
                             (oil, "10", "ml", False), (herb, "5", "g", True)], servings=1)
    assert client.put("/api/v1/me/preferences", headers=h, json={"equipment": ["炒锅"]}).status_code == 200
    return {"h": h, "tomato": tomato, "egg": egg, "oil": oil, "herb": herb, "recipe": rid}


def record(client, kitchen, key="cooked-0001", **extra):
    return write(client, "POST", "/api/v1/cooking", kitchen["h"], key,
                 {"recipe_id": kitchen["recipe"], "servings": 1, **extra})


def undo(client, kitchen, cooking_id, key="undo-0001"):
    return write(client, "POST", f"/api/v1/cooking/{cooking_id}/undo", kitchen["h"], key, None)


def used(kitchen, **amounts):
    return [{"ingredient_id": kitchen[name], "quantity": amount} for name, amount in amounts.items()]


def test_a_cooked_meal_takes_what_is_there(client, kitchen):
    h = kitchen["h"]
    tomato = shelve(client, h, kitchen["tomato"], "140", "tomato-0001")
    egg = shelve(client, h, kitchen["egg"], "6", "egg-0001", "piece")
    # Checking before writing stays the default, as for the assistant.
    refused = record(client, kitchen, "strict-0001")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "INSUFFICIENT_STOCK"

    done = record(client, kitchen, already_cooked=True)
    assert done.status_code == 201, done.text
    assert record(client, kitchen, already_cooked=True).json() == done.json()
    assert quantities(client, h) == {tomato: Decimal(0), egg: Decimal(4)}
    assert {e["batch_id"]: Decimal(e["delta"]) for e in client.get("/api/v1/inventory/events", headers=h).json()
            if e["reason"] == "cooking"} == {tomato: Decimal(-140), egg: Decimal(-2)}
    assert len(client.get("/api/v1/cooking", headers=h).json()) == 1

    for key in ("undo-0001", "undo-0001", "undo-0002"):
        assert undo(client, kitchen, done.json()["id"], key).status_code == 200
    assert quantities(client, h) == {tomato: Decimal(140), egg: Decimal(6)}


def test_an_empty_kitchen_still_keeps_the_meal(client, kitchen):
    done = record(client, kitchen, already_cooked=True)
    assert done.status_code == 201, done.text
    assert client.get("/api/v1/inventory/events", headers=kitchen["h"]).json() == []
    assert undo(client, kitchen, done.json()["id"]).json()["status"] == "retracted"


def test_the_amounts_really_used_replace_the_recipes(client, kitchen):
    h = kitchen["h"]
    tomato = shelve(client, h, kitchen["tomato"], "500", "tomato-0001")
    egg = shelve(client, h, kitchen["egg"], "6", "egg-0001", "piece")
    oil = shelve(client, h, kitchen["oil"], "500", "oil-0001", "ml")
    herb = shelve(client, h, kitchen["herb"], "50", "herb-0001")
    # One more egg, no oil, and a little of the optional coriander; the tomato follows the recipe.
    done = record(client, kitchen, used=used(kitchen, egg="3", oil="0", herb="8"))
    assert done.status_code == 201, done.text
    assert quantities(client, h) == {tomato: Decimal(350), egg: Decimal(3), oil: Decimal(500),
                                     herb: Decimal(42)}

    # What was eaten follows what went in, so the nutrition is not the recipe's either.
    enable(client, h)
    eaten = meal(client, h, "meal-0001", {"type": "cooking", "cooking_id": done.json()["id"], "portion": "1"})
    assert {i["name"]: Decimal(i["quantity"]) for i in eaten["items"]} == {
        "番茄": Decimal(150), "鸡蛋": Decimal(3), "香菜": Decimal(8)}
    assert undo(client, kitchen, done.json()["id"]).status_code == 200
    assert quantities(client, h) == {tomato: Decimal(500), egg: Decimal(6), oil: Decimal(500),
                                     herb: Decimal(50)}


def test_wrong_amounts_are_refused_and_change_nothing(client, kitchen):
    h = kitchen["h"]
    rice = ingredient(client, h, "大米")
    egg = shelve(client, h, kitchen["egg"], "6", "egg-0001", "piece")
    for number, lines in enumerate((
            used(kitchen, egg="1.5"), used(kitchen, egg="-1"), used(kitchen, egg="2") * 2,
            [{"ingredient_id": rice, "quantity": "100"}])):
        refused = record(client, kitchen, f"wrong-000{number}", used=lines, already_cooked=True)
        assert refused.status_code == 422, refused.text
    # More than the shelf holds is refused too, unless the meal is already made.
    lines = used(kitchen, tomato="0", oil="0", egg="7")
    assert record(client, kitchen, "too-many-01", used=lines).json()["error"]["code"] == "INSUFFICIENT_STOCK"
    assert quantities(client, h) == {egg: Decimal(6)}
    assert client.get("/api/v1/cooking", headers=h).json() == []


def test_food_past_its_date_is_only_taken_after_the_rest(client, kitchen):
    h = kitchen["h"]
    old = shelve(client, h, kitchen["tomato"], "100", "tomato-0001", days=-7)
    yesterday = shelve(client, h, kitchen["tomato"], "100", "tomato-0002", days=-1)
    good = shelve(client, h, kitchen["tomato"], "50", "tomato-0003", days=2)
    assert record(client, kitchen, "strict-0001", used=used(kitchen, egg="0", oil="0")).status_code == 409
    done = record(client, kitchen, already_cooked=True, used=used(kitchen, tomato="120"))
    assert done.status_code == 201, done.text
    assert quantities(client, h) == {old: Decimal(100), yesterday: Decimal(30), good: Decimal(0)}


def test_archived_food_is_left_alone(client, kitchen):
    h = kitchen["h"]
    tomato = shelve(client, h, kitchen["tomato"], "500", "tomato-0001")
    assert write(client, "POST", f"/api/v1/inventory/{tomato}/archive", h, "archive-0001",
                 {"expected_version": 1, "archived": True}).status_code == 200
    assert record(client, kitchen, already_cooked=True).status_code == 201
    assert client.get(f"/api/v1/inventory/{tomato}", headers=h).json()["quantity"] == "500.000"


def test_a_saved_plan_can_be_closed_once_the_meal_is_made(client, kitchen, monkeypatch):
    h = kitchen["h"]
    # A budget without prices, food bought after planning, new preferences and a new day: each of
    # these stops a plan that is only being checked.
    saved = write(client, "POST", "/api/v1/plans", h, "plan-0001",
                  {"recipe_id": kitchen["recipe"], "constraints": {"budget": "10"}})
    assert saved.status_code == 201, saved.text
    plan = saved.json()
    egg = shelve(client, h, kitchen["egg"], "6", "egg-0001", "piece")
    assert client.put("/api/v1/me/preferences", headers=h,
                      json={"equipment": ["炒锅"], "excluded_ingredients": ["香菜"]}).status_code == 200
    tomorrow = clock.utc_now() + timedelta(days=1)
    monkeypatch.setattr(clock, "utc_now", lambda: tomorrow)

    def confirm(key, **extra):
        return write(client, "POST", f"/api/v1/plans/{plan['id']}/confirm", h, key,
                     {"expected_version": plan["version"], **extra})

    assert confirm("confirm-0001").json()["error"]["code"] == "PLAN_STALE"
    done = confirm("confirm-0002", already_cooked=True, used=used(kitchen, egg="3"))
    assert done.status_code == 200, done.text
    assert confirm("confirm-0002", already_cooked=True, used=used(kitchen, egg="3")).json() == done.json()
    assert quantities(client, h) == {egg: Decimal(3)}
    closed = client.get(f"/api/v1/plans/{plan['id']}", headers=h).json()
    assert closed["status"] == "completed" and closed["result"]["cooking_id"] == done.json()["id"]
    # The same plan is never eaten twice.
    assert confirm("confirm-0003", already_cooked=True).json()["error"]["code"] == "PLAN_CONFLICT"


def test_a_plan_for_a_recipe_that_changed_has_to_be_updated_first(client, kitchen):
    h = kitchen["h"]
    plan = write(client, "POST", "/api/v1/plans", h, "plan-0001", {"recipe_id": kitchen["recipe"]}).json()
    current = client.get(f"/api/v1/recipes/{kitchen['recipe']}", headers=h).json()
    body = {k: current[k] for k in ("name", "servings", "minutes", "equipment", "steps", "source")}
    body["ingredients"] = [{"ingredient_id": kitchen["egg"], "quantity": "4", "unit": "piece"}]
    assert write(client, "PUT", f"/api/v1/recipes/{kitchen['recipe']}", h, "recipe-0001",
                 {**body, "expected_version": current["version"]}).status_code == 200
    refused = write(client, "POST", f"/api/v1/plans/{plan['id']}/confirm", h, "confirm-0001",
                    {"expected_version": 1, "already_cooked": True})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "PLAN_STALE"
    assert client.get("/api/v1/cooking", headers=h).json() == []


def test_requests_without_the_new_fields_read_as_before(kitchen):
    """A confirmation sent before the update and retried after it must still find its answer."""
    body = {"recipe_id": kitchen["recipe"], "servings": 1, "actual_minutes": 5, "duration_source": "timer"}
    assert CookedInput(**body).model_dump(mode="json") == CookingInput(**body).model_dump(mode="json")


def test_the_assistant_cannot_skip_the_stock_check():
    cook = next(t["function"] for t in tools() if t["function"]["name"] == "prepare_cooking")
    assert not {"already_cooked", "used"} & set(cook["parameters"]["properties"])


def test_mysql_two_records_at_once_never_take_more_than_there_is(client, kitchen):
    if client.app.state.engine.dialect.name != "mysql":
        pytest.skip("Real MySQL required for concurrency evidence")
    h = kitchen["h"]
    tomato = shelve(client, h, kitchen["tomato"], "200", "tomato-0001")
    gate = Barrier(2)

    def run(number):
        gate.wait(timeout=10)
        return record(client, kitchen, f"race-000{number}", already_cooked=True).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(run, (1, 2))) == [201, 201]
    assert quantities(client, h) == {tomato: Decimal(0)}
    taken = [Decimal(e["delta"]) for e in client.get("/api/v1/inventory/events", headers=h).json()
             if e["reason"] == "cooking"]
    assert sorted(taken) == [Decimal(-150), Decimal(-50)]
