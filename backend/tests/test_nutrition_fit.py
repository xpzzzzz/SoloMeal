from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import event

from app.services import meals, nutrition_fit
from app.services.nutrition_fit import MealGap
from test_identity import account, auth
from test_meals import meal, stock, write
from test_nutrition import ingredient

SHANGHAI = timezone(timedelta(hours=8))


@pytest.fixture
def noon(monkeypatch):
    """12:00 in Shanghai today: two meals left, so each share is half of what is missing."""
    moment = datetime.now(SHANGHAI).replace(hour=12, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(meals, "shanghai_now", lambda: moment)
    return moment


def custom(client, headers, targets, focus, key="fit-profile-01", version=0, enabled=True):
    body = {"enabled": enabled, "template": "custom", "focus": focus, "expected_version": version,
            "targets": {k: {"kind": kind, "value": value} for k, (kind, value) in targets.items()}}
    response = write(client, "PUT", "/api/v1/nutrition/profile", headers, key, body)
    assert response.status_code == 200, response.text


def dish(client, headers, name, lines, servings=2):
    body = {"name": name, "servings": servings, "minutes": 10, "equipment": ["锅"], "steps": ["做"],
            "source": "test fixture",
            "ingredients": [{"ingredient_id": i, "quantity": q, "unit": u, "optional": False} for i, q, u in lines]}
    response = client.post("/api/v1/recipes", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def recommend(client, headers, **body):
    response = client.post("/api/v1/recommendations", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def gap(*entries, status="ok"):
    return MealGap(status=status, meals_left=2, entries=[
        {"key": key, "kind": kind, "target": Decimal(target), "eaten": Decimal(0), "share": Decimal(share)}
        for key, kind, target, share in entries
    ])


def test_fit_rewards_filling_minimums_and_charges_going_over_limits():
    meal_gap = gap(("protein_g", "min", "60", "20"), ("vegetable_g", "min", "300", "100"),
                   ("sodium_mg", "max", "2000", "600"))
    values = {"protein_g": Decimal(30), "vegetable_g": Decimal(50), "sodium_mg": Decimal(900)}
    # Protein fills its share (capped at 1), vegetables half: 0.75. Sodium 300 mg past what is
    # left for this meal, over a 2000 mg day: 0.15.
    assert nutrition_fit.fit(meal_gap, values, Decimal(1)) == 0.6
    # An unknown amount is left out rather than counted as zero.
    assert nutrition_fit.fit(meal_gap, {**values, "vegetable_g": None}, Decimal(1)) == 0.85
    assert nutrition_fit.fit(meal_gap, {**values, "sodium_mg": Decimal(5000)}, Decimal(1)) == -1
    # A minimum already met has nothing left to fill and drops out.
    met = gap(("protein_g", "min", "60", "0"), ("sodium_mg", "max", "2000", "600"))
    assert nutrition_fit.fit(met, {"protein_g": Decimal(30), "sodium_mg": Decimal(100)}, Decimal(1)) == 0
    assert nutrition_fit.fit(meal_gap, values, Decimal("0.79")) is None
    assert nutrition_fit.fit(meal_gap, values, None) is None
    assert nutrition_fit.fit(gap(("protein_g", "min", "60", "20"), status="insufficient_data"),
                             values, Decimal(1)) is None
    assert nutrition_fit.fit(None, values, Decimal(1)) is None
    assert [nutrition_fit.meals_left(datetime(2026, 12, 10, hour)) for hour in (7, 9, 10, 14, 15, 22)] == [
        3, 3, 2, 2, 1, 1]


def kitchen(client, h):
    assert client.put("/api/v1/me/preferences", headers=h, json={"equipment": ["锅"]}).status_code == 200
    chicken = ingredient(client, h, "鸡胸肉")
    tomato = ingredient(client, h, "番茄")
    sauce = ingredient(client, h, "酱油", "ml")
    mystery = ingredient(client, h, "神秘酱料")
    for n, (item, quantity, unit) in enumerate(
        ((chicken, "1000", "g"), (tomato, "1000", "g"), (sauce, "500", "ml"), (mystery, "500", "g"))
    ):
        stock(client, h, item, quantity, unit, f"fit-stock-{n:02d}")
    return {
        "chicken": dish(client, h, "白灼鸡胸", [(chicken, "200", "g")]),
        "tomato": dish(client, h, "拌番茄", [(tomato, "300", "g")]),
        "salty": dish(client, h, "酱油鸡", [(chicken, "200", "g"), (sauce, "100", "ml")], servings=1),
        "unknown": dish(client, h, "神秘拌菜", [(mystery, "100", "g"), (tomato, "10", "g")], servings=1),
    }


def test_recommendations_look_the_same_while_nutrition_is_off(client, noon):
    _, token = account(client, "fit_off")
    h = auth(token)
    kitchen(client, h)
    plain = recommend(client, h)
    assert "nutrition" not in plain
    for candidate in plain["candidates"]:
        assert "nutrition" not in candidate and "nutrition_fit" not in candidate["score_components"]
        assert candidate["score_weights"] == {"inventory": 60, "expiry": 40, "repetition": 10, "purchase_cost": 0}
    # Asking for nutrition points without turning nutrition on changes nothing but the echo.
    weighted = recommend(client, h, score_weights={"inventory": 60, "expiry": 40, "nutrition": 50})
    assert [c["score"] for c in weighted["candidates"]] == [c["score"] for c in plain["candidates"]]
    assert weighted["candidates"][0]["score_weights"]["nutrition"] == 50
    custom(client, h, {"protein_g": ("min", "60")}, ["protein_g"], enabled=False)
    assert recommend(client, h) == plain


def test_nutrition_scene_ranks_by_what_one_portion_fills(client, noon):
    _, token = account(client, "fit_scene")
    h = auth(token)
    ids = kitchen(client, h)
    custom(client, h, {"protein_g": ("min", "60"), "sodium_mg": ("max", "2000"), "energy_kcal": ("around", "2000")},
           ["protein_g", "sodium_mg", "energy_kcal"])
    result = recommend(client, h, scenario="nutrition")
    assert result["nutrition"]["status"] == "ok" and result["nutrition"]["meals_left"] == 2
    assert [(t["key"], t["share"]) for t in result["nutrition"]["targets"]] == [
        ("protein_g", "30"), ("sodium_mg", "1000")]
    order = [c["recipe"]["id"] for c in result["candidates"]]
    # Chicken: 100 g a portion, 22.5 g protein of a 30 g share. Tomato: 150 g, 1.3 g protein.
    # Soy-sauce chicken: protein filled, but 107.8 g of soy sauce is about 5900 mg of sodium.
    # The mystery dish has under 80% data, so like an unknown price it follows the rest.
    assert order == [ids["chicken"], ids["tomato"], ids["salty"], ids["unknown"]]
    by_id = {c["recipe"]["id"]: c for c in result["candidates"]}
    chicken = by_id[ids["chicken"]]
    assert chicken["score_weights"] == {"inventory": 40, "expiry": 30, "repetition": 10, "purchase_cost": 0,
                                        "nutrition": 60}
    assert chicken["score_components"]["nutrition_fit"] == 0.75
    assert chicken["score"] == 40 + 60 * 0.75
    assert chicken["nutrition"] == {"fit": 0.75, "coverage": "1", "items": [
        {"key": "protein_g", "kind": "min", "amount": "22.5", "share": "30", "ratio": "0.75"},
        {"key": "sodium_mg", "kind": "max", "amount": "45", "share": "1000", "ratio": "0.05"},
    ]}
    assert by_id[ids["salty"]]["score_components"]["nutrition_fit"] == -1
    assert by_id[ids["unknown"]]["nutrition"]["fit"] is None
    assert by_id[ids["unknown"]]["nutrition"]["coverage"] == "0.09"

    # The default scene shows the same numbers but gives them no points.
    default = recommend(client, h, scenario="default")
    assert {c["score"] for c in default["candidates"]} == {60}
    assert {c["recipe"]["id"]: c["score_components"]["nutrition_fit"] for c in default["candidates"]} == {
        ids["chicken"]: 0.75, ids["tomato"]: 0.044, ids["salty"]: -1, ids["unknown"]: None}

    # Eating counts: after 200 g of chicken breast, 15 g of protein is left, 7.5 g for this meal.
    meal(client, h, "fit-meal-01", {"type": "food", "reference_id": "chicken-breast", "grams": "200"},
         meal_slot="lunch")
    after = recommend(client, h, scenario="nutrition")
    assert after["nutrition"]["targets"][0]["share"] == "7.5"
    assert {c["recipe"]["id"]: c["score_components"]["nutrition_fit"] for c in after["candidates"]}[
        ids["chicken"]] == 1
    # A meal logged by name only leaves the day unknown, so nothing is scored at all.
    meal(client, h, "fit-meal-02", {"type": "note", "name": "公司食堂"}, meal_slot="lunch")
    unknown = recommend(client, h, scenario="nutrition")
    assert unknown["nutrition"]["status"] == "insufficient_data"
    assert {c["score_components"]["nutrition_fit"] for c in unknown["candidates"]} == {None}
    assert {c["score"] for c in unknown["candidates"]} == {40}


def test_nutrition_reads_do_not_grow_with_the_number_of_recipes(client, noon):
    _, token = account(client, "fit_queries")
    h = auth(token)
    assert client.put("/api/v1/me/preferences", headers=h, json={"equipment": ["锅"]}).status_code == 200
    item = ingredient(client, h, "鸡胸肉")
    stock(client, h, item, "5000", "g", "fit-queries-stock")
    custom(client, h, {"protein_g": ("min", "60")}, ["protein_g"])
    counts = []
    for n in range(2):
        for i in range(4):
            dish(client, h, f"鸡胸 {n}-{i}", [(item, str(100 + i), "g")])
        with client.app.state.sessions() as db:
            from app.schemas.planning import PlanningInput
            from app.services import planning

            user = client.get("/api/v1/me", headers=h).json()["id"]
            statements = []
            listener = lambda *args: statements.append(args[2])  # noqa: E731
            event.listen(db.bind, "before_cursor_execute", listener)
            try:
                result = planning.recommend(db, user, PlanningInput(scenario="nutrition"))
            finally:
                event.remove(db.bind, "before_cursor_execute", listener)
            assert len(result["candidates"]) == 4 * (n + 1)
            counts.append(len(statements))
    assert counts[0] == counts[1]


def test_addons_pick_ready_to_eat_food_from_inventory(client, noon):
    _, token = account(client, "fit_addons")
    h = auth(token)
    off = client.get("/api/v1/nutrition/addons", headers=h)
    assert off.status_code == 409 and off.json()["error"]["code"] == "NUTRITION_DISABLED"
    custom(client, h, {"protein_g": ("min", "60"), "dairy_g": ("min", "300"), "fiber_g": ("min", "25")},
           ["protein_g", "dairy_g", "fiber_g"])
    empty = client.get("/api/v1/nutrition/addons", headers=h).json()
    assert empty["addons"] == [] and empty["suggest_groups"] == ["dairy"]

    milk = ingredient(client, h, "牛奶", "ml")
    banana = ingredient(client, h, "香蕉", "piece")
    walnut = ingredient(client, h, "核桃")
    chicken = ingredient(client, h, "鸡胸肉")
    snack = ingredient(client, h, "神秘零食")
    for n, (item, quantity, unit) in enumerate(
        ((milk, "1000", "ml"), (banana, "2", "piece"), (walnut, "100", "g"), (chicken, "500", "g"),
         (snack, "100", "g"))
    ):
        stock(client, h, item, quantity, unit, f"addon-stock-{n:02d}")
    result = client.get("/api/v1/nutrition/addons", headers=h).json()
    assert result["status"] == "ok" and result["suggest_groups"] == []
    # Shares at noon: protein 30 g, dairy 150 g, fiber 12.5 g. A glass of milk (257.75 g) fills the
    # dairy share and 8.1 g of protein: (0.27 + 1 + 0) / 3. Two bananas (236 g): fibre 6.1 g, 0.19.
    # Walnuts, 15 g: 0.05. Raw chicken is not something to eat as it is, and the snack has no data.
    assert [(a["name"], a["quantity"], a["unit"], a["fit"]) for a in result["addons"]] == [
        ("牛奶", "250", "ml", 0.4235), ("香蕉", "2", "piece", 0.1922), ("核桃", "15", "g", 0.0522)]
    assert result["addons"][0]["items"][1] == {"key": "dairy_g", "kind": "min", "amount": "257.8",
                                               "share": "150", "ratio": "1.72"}

    # Eating one is an ordinary meal from inventory: the batch goes down.
    first = result["addons"][0]
    meal(client, h, "addon-eat-01", {"type": "inventory", "ingredient_id": first["ingredient_id"],
                                     "quantity": first["quantity"], "unit": first["unit"]})
    batch = next(b for b in client.get("/api/v1/inventory", headers=h).json() if b["ingredient_id"] == milk)
    assert Decimal(batch["quantity"]) == 750
    later = client.get("/api/v1/nutrition/addons", headers=h).json()
    assert later["targets"][1]["share"] == "21.1"  # 300 - 257.75 = 42.25 g of dairy left, half now

    # Next to a dish, the addons answer what the dish leaves behind.
    dish_id = dish(client, h, "白灼鸡胸", [(chicken, "200", "g")])
    paired = client.get(f"/api/v1/nutrition/addons?recipe_id={dish_id}", headers=h).json()
    assert paired["after"]["name"] == "白灼鸡胸" and paired["after"]["fit"] is not None
    # Protein left for this meal was (60 - 8.12) / 2 = 25.94 g; a portion of the dish takes 22.5 g.
    assert paired["targets"][0]["share"] == "3.4"
    # A dish that needs the milk is never paired with a glass of it: the dish would come up short.
    latte = dish(client, h, "牛奶香蕉", [(milk, "200", "ml"), (banana, "1", "piece")])
    beside = client.get(f"/api/v1/nutrition/addons?recipe_id={latte}", headers=h).json()
    assert beside["after"]["fit"] is not None
    assert {a["name"] for a in beside["addons"]} <= {"核桃"}
    assert {a["name"] for a in client.get("/api/v1/nutrition/addons", headers=h).json()["addons"]} >= {"牛奶"}
    # Nor is anything the kitchen preferences exclude.
    assert client.put("/api/v1/me/preferences", headers=h,
                      json={"equipment": ["锅"], "excluded_ingredients": ["牛奶"]}).status_code == 200
    assert "牛奶" not in {a["name"] for a in client.get("/api/v1/nutrition/addons", headers=h).json()["addons"]}
    missing = client.get("/api/v1/nutrition/addons?recipe_id=00000000-0000-0000-0000-000000000000", headers=h)
    assert missing.status_code == 404


def test_a_raw_egg_is_not_offered_as_something_to_eat_without_cooking(client, noon):
    _, token = account(client, "fit_raw_egg")
    h = auth(token)
    custom(client, h, {"protein_g": ("min", "60")}, ["protein_g"])
    egg = ingredient(client, h, "鸡蛋", "piece")
    stock(client, h, egg, "6", "piece", "raw-egg-stock-01")
    result = client.get("/api/v1/nutrition/addons", headers=h).json()
    assert result["status"] == "ok" and result["addons"] == []
