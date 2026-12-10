from datetime import datetime, timedelta, timezone
from decimal import Decimal

from test_identity import account, auth
from test_nutrition import ingredient, recipe

SHANGHAI = timezone(timedelta(hours=8))


def today():
    return datetime.now(SHANGHAI).date()


def write(client, method, url, headers, key, body):
    return client.request(method, url, json=body, headers={**headers, "Idempotency-Key": key})


def meal(client, headers, key, source, **extra):
    response = write(client, "POST", "/api/v1/meals", headers, key, {"source": source, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def enable(client, headers, key="profile-0001", **changes):
    body = {"enabled": True, "template": "nrv", "focus": ["energy_kcal", "protein_g", "vegetable_g"],
            "expected_version": 0, **changes}
    response = write(client, "PUT", "/api/v1/nutrition/profile", headers, key, body)
    assert response.status_code == 200, response.text
    return response.json()


def stock(client, headers, item, quantity, unit, key):
    body = {"ingredient_id": item, "quantity": quantity, "unit": unit}
    response = write(client, "POST", "/api/v1/inventory", headers, key, body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_profile_defaults_validation_and_versions(client):
    _, token = account(client, "profile")
    h = auth(token)
    default = client.get("/api/v1/nutrition/profile", headers=h).json()
    assert default["enabled"] is False and default["version"] == 0 and default["template"] == "nrv"
    assert default["targets"]["protein_g"] == {"kind": "min", "value": "60"}
    assert default["targets"]["sodium_mg"] == {"kind": "max", "value": "2000"}
    assert default["targets"]["energy_kcal"] == {"kind": "around", "value": "2000"}
    assert "vitamin_a_ug" not in default["targets"]
    assert default["focus"] == ["energy_kcal", "protein_g", "vegetable_g", "fiber_g", "sodium_mg"]

    saved = enable(client, h)
    assert saved["enabled"] is True and saved["version"] == 1
    stale = write(client, "PUT", "/api/v1/nutrition/profile", h, "profile-0002",
                  {"enabled": False, "template": "nrv", "focus": ["protein_g"], "expected_version": 0})
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    custom = {"enabled": True, "template": "custom", "focus": ["protein_g", "sodium_mg"],
              "targets": {"protein_g": {"kind": "min", "value": "90"}, "sodium_mg": {"kind": "max", "value": "1500"}},
              "hide_energy": True, "expected_version": 1}
    stored = write(client, "PUT", "/api/v1/nutrition/profile", h, "profile-0003", custom).json()
    assert stored["template"] == "custom" and stored["hide_energy"] is True
    assert stored["targets"] == {"protein_g": {"kind": "min", "value": "90"},
                                 "sodium_mg": {"kind": "max", "value": "1500"}}
    for invalid in (
        {**custom, "targets": {"energy_kcal": {"kind": "around", "value": "5000"}}},
        {**custom, "targets": None},
        {**custom, "template": "nrv"},
        {**custom, "focus": ["protein_g", "protein_g"]},
        {**custom, "focus": []},
    ):
        assert write(client, "PUT", "/api/v1/nutrition/profile", h, "profile-0004", invalid).status_code == 422


def test_day_report_targets_summary_and_home(client):
    _, token = account(client, "eater")
    h = auth(token)
    home = client.get("/api/v1/home", headers=h).json()
    assert "nutrition" not in home["sections"]
    assert client.get("/api/v1/home/nutrition", headers=h).json()["data"] == {"enabled": False}

    meal(client, h, "meal-0001", {"type": "food", "reference_id": "milk", "grams": "250"}, meal_slot="breakfast")
    lunch = meal(client, h, "meal-0002", {"type": "food", "reference_id": "chicken-breast", "grams": "200"},
                 meal_slot="lunch")
    assert lunch["title"] == "鸡胸肉" and lunch["eaten_on"] == today().isoformat()
    assert lunch["nutrients"]["protein_g"] == {"amount": "45", "coverage": "1"}

    report = client.get(f"/api/v1/nutrition/days/{today()}", headers=h).json()
    assert [m["meal_slot"] for m in report["meals"]] == ["breakfast", "lunch"]
    assert report["totals"]["coverage"] == "1"
    assert report["totals"]["food_groups"] == {"dairy": "250", "meat": "200"}
    targets = {t["key"]: t for t in report["targets"]}
    # Protein 250 x 3.15 / 100 + 200 x 22.5 / 100 = 52.875 g of a 60 g minimum.
    assert targets["protein_g"] | {} == {"key": "protein_g", "kind": "min", "target": "60", "amount": "52.9",
                                         "coverage": "1", "ratio": "0.88", "remaining": "7.1", "status": "near"}
    assert targets["energy_kcal"]["amount"] == "392.5" and targets["energy_kcal"]["status"] == "low"
    assert targets["sodium_mg"]["status"] == "within" and targets["sodium_mg"]["remaining"] == "1802.5"
    assert targets["dairy_g"]["status"] == "near"
    assert targets["vegetable_g"]["amount"] == "0" and targets["vegetable_g"]["status"] == "low"
    assert report["missing"] == []

    summary = client.get("/api/v1/nutrition/summary", headers=h).json()
    assert summary["counted_days"] == 1 and len(summary["days"]) == 7
    assert summary["end"] == today().isoformat()
    assert summary["average"]["nutrients"]["protein_g"]["amount"] == "52.9"
    assert {t["key"]: t["status"] for t in summary["targets"]}["protein_g"] == "near"

    enable(client, h)
    section = client.get("/api/v1/home", headers=h).json()["sections"]["nutrition"]
    assert section["status"] == "ok"
    assert [t["key"] for t in section["data"]["targets"]] == ["energy_kcal", "protein_g", "vegetable_g"]
    assert section["data"]["meals"] == 2

    # A meal logged only by name means the day's numbers cannot be trusted.
    meal(client, h, "meal-0003", {"type": "note", "name": "公司食堂"}, meal_slot="dinner")
    noted = client.get(f"/api/v1/nutrition/days/{today()}", headers=h).json()
    assert noted["totals"]["coverage"] is None
    assert {t["status"] for t in noted["targets"]} == {"insufficient_data"}
    assert noted["missing"] == [{"ingredient_id": None, "name": "公司食堂", "reason": "note"}]


def test_cooking_meals_leftovers_and_undo(client):
    _, token = account(client, "leftover")
    h = auth(token)
    tomato = ingredient(client, h, "番茄")
    egg = ingredient(client, h, "鸡蛋", "piece")
    stock(client, h, tomato, "500", "g", "stock-0001")
    stock(client, h, egg, "6", "piece", "stock-0002")
    recipe_id = recipe(client, h, [(tomato, "300", "g", False), (egg, "2", "piece", False)], servings=2)
    cooked = write(client, "POST", "/api/v1/cooking", h, "cook-0001", {"recipe_id": recipe_id, "servings": 2})
    assert cooked.status_code == 201, cooked.text
    cooking_id = cooked.json()["id"]

    first = meal(client, h, "meal-1001", {"type": "cooking", "cooking_id": cooking_id, "portion": "1"})
    assert first["title"] == "番茄炒蛋" and first["portion"] == "1"
    assert {i["name"]: i["quantity"] for i in first["items"]} == {"番茄": "150", "鸡蛋": "1"}
    # 150 g x 18 + 50 g x 143, per 100 g
    assert first["nutrients"]["energy_kcal"]["amount"] == "98.5"
    assert [(left["cooking_id"], left["remaining"]) for left in
            client.get("/api/v1/meals/leftovers", headers=h).json()] == [(cooking_id, "1")]

    too_much = write(client, "POST", "/api/v1/meals", h, "meal-1002",
                     {"source": {"type": "cooking", "cooking_id": cooking_id, "portion": "1.5"}})
    assert too_much.status_code == 409 and too_much.json()["error"]["code"] == "MEAL_PORTION_EXCEEDS"
    meal(client, h, "meal-1003", {"type": "cooking", "cooking_id": cooking_id, "portion": "0.5"})
    assert client.get("/api/v1/meals/leftovers", headers=h).json()[0]["remaining"] == "0.5"
    grown = write(client, "PATCH", f"/api/v1/meals/{first['id']}", h, "meal-1004",
                  {"portion": "1.5", "expected_version": 1})
    assert grown.status_code == 200, grown.text
    assert {i["name"]: i["quantity"] for i in grown.json()["items"]} == {"番茄": "225", "鸡蛋": "1.5"}
    assert client.get("/api/v1/meals/leftovers", headers=h).json() == []

    undone = write(client, "POST", f"/api/v1/cooking/{cooking_id}/undo", h, "undo-0001", None)
    assert undone.status_code == 200, undone.text
    report = client.get(f"/api/v1/nutrition/days/{today()}", headers=h).json()
    assert report["meals"] == []
    gone = write(client, "DELETE", f"/api/v1/meals/{first['id']}", h, "meal-1005", {"expected_version": 3})
    assert gone.json()["error"]["code"] == "MEAL_NOT_ACTIVE"
    retracted = write(client, "POST", "/api/v1/meals", h, "meal-1006",
                      {"source": {"type": "cooking", "cooking_id": cooking_id, "portion": "1"}})
    assert retracted.json()["error"]["code"] == "COOKING_RETRACTED"


def test_eating_from_inventory_deducts_and_delete_restores(client):
    _, token = account(client, "snacker")
    h = auth(token)
    milk = ingredient(client, h, "牛奶", "ml")
    older = stock(client, h, milk, "200", "ml", "stock-2001")
    newer = stock(client, h, milk, "1", "l", "stock-2002")
    logged = meal(client, h, "meal-2001", {"type": "inventory", "ingredient_id": milk, "quantity": "250", "unit": "ml"},
                  meal_slot="snack")
    # 250 ml x 1.031 g/ml from the library's cup weight
    assert logged["grams"] == "257.8" and logged["food_groups"] == {"dairy": "257.8"}
    assert logged["nutrients"]["calcium_mg"]["amount"] == "291.3"
    batches = {b["id"]: Decimal(b["quantity"]) for b in client.get("/api/v1/inventory", headers=h).json()}
    assert batches[older] + batches[newer] == Decimal(950)
    short = write(client, "POST", "/api/v1/meals", h, "meal-2002",
                  {"source": {"type": "inventory", "ingredient_id": milk, "quantity": "5", "unit": "l"}})
    assert short.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    mismatch = write(client, "PATCH", f"/api/v1/meals/{logged['id']}", h, "meal-2003",
                     {"grams": "100", "expected_version": 1})
    assert mismatch.status_code == 422 and mismatch.json()["error"]["code"] == "MEAL_FIELD_MISMATCH"

    deleted = write(client, "DELETE", f"/api/v1/meals/{logged['id']}", h, "meal-2004", {"expected_version": 1})
    assert deleted.json() == {"id": logged["id"], "status": "deleted", "version": 2}
    assert write(client, "DELETE", f"/api/v1/meals/{logged['id']}", h, "meal-2004",
                 {"expected_version": 1}).json() == deleted.json()
    restored = {b["id"]: Decimal(b["quantity"]) for b in client.get("/api/v1/inventory", headers=h).json()}
    assert restored == {older: Decimal(200), newer: Decimal(1000)}
    reasons = [e["reason"] for e in client.get("/api/v1/inventory/events", headers=h).json()]
    assert reasons.count("meal") == reasons.count("meal_undo") >= 1


def test_label_entries_dates_and_isolation(client):
    _, ta = account(client, "label")
    _, tb = account(client, "other")
    ha, hb = auth(ta), auth(tb)
    drink = meal(client, ha, "meal-3001", {"type": "label", "name": "燕麦奶", "basis": "ml", "amount": "250",
                                           "per_100": {"energy_kcal": "50", "protein_g": "1"}},
                 meal_slot="breakfast", eaten_on=(today() - timedelta(days=1)).isoformat())
    assert drink["eaten_on"] == (today() - timedelta(days=1)).isoformat()
    # No density: grams stay unknown, the label's own values still count as known.
    assert drink["grams"] is None and drink["coverage"] == "1"
    assert drink["nutrients"]["energy_kcal"] == {"amount": "125", "coverage": "1"}
    assert drink["nutrients"]["fat_g"] == {"amount": None, "coverage": "0"}

    for when in (today() + timedelta(days=1), today() - timedelta(days=31)):
        early = write(client, "POST", "/api/v1/meals", ha, "meal-3002",
                      {"eaten_on": when.isoformat(), "source": {"type": "note", "name": "零食"}})
        assert early.json()["error"]["code"] == "MEAL_DATE_OUT_OF_RANGE"
    moved = write(client, "PATCH", f"/api/v1/meals/{drink['id']}", ha, "meal-3003",
                  {"eaten_on": today().isoformat(), "amount": "500", "expected_version": 1})
    assert moved.status_code == 200, moved.text
    assert moved.json()["nutrients"]["energy_kcal"]["amount"] == "250"
    stale = write(client, "PATCH", f"/api/v1/meals/{drink['id']}", ha, "meal-3004",
                  {"meal_slot": "snack", "expected_version": 1})
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    unknown = write(client, "POST", "/api/v1/meals", ha, "meal-3005",
                    {"source": {"type": "food", "reference_id": "dragon-fruit", "grams": "100"}})
    assert unknown.json()["error"]["code"] == "NUTRITION_REFERENCE_UNKNOWN"

    assert client.get(f"/api/v1/nutrition/days/{today()}", headers=hb).json()["meals"] == []
    for method, body in (("PATCH", {"meal_slot": "snack", "expected_version": 2}), ("DELETE", {"expected_version": 2})):
        assert write(client, method, f"/api/v1/meals/{drink['id']}", hb, "meal-3006", body).status_code == 404
