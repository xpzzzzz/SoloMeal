import hashlib
import json
from decimal import Decimal

from app.schemas.nutrition import FOOD_GROUPS, NUTRIENT_KEYS
from app.services import nutrition
from scripts.build_reference_foods import OUTPUT, SUBSET, build, render
from test_identity import account, auth

# The FDC subset is a verbatim extract of the public SR Legacy release; nobody edits it by hand.
SUBSET_SHA256 = {
    "food.csv": "3472c8530923f903230e49a396505d7ffb0e032af54b1aaf0076ce4a9197195c",
    "food_nutrient.csv": "b386a9714ecf230eb04d7f68a1a88d2bbc320a7db4fbac88df28704df69fe040",
    "food_portion.csv": "99e77447c1365a7602a9d20a6131903310da679d6c92162791579ea138d948ab",
    "nutrient.csv": "60b316aff497e98a07a6fd89d0713181a2ab1a70adf7a3bf326b7ba986f49c48",
}


def ingredient(client, headers, name, unit="g"):
    response = client.post("/api/v1/ingredients", json={"name": name, "unit": unit}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def recipe(client, headers, lines, servings=2):
    body = {
        "name": "番茄炒蛋",
        "servings": servings,
        "minutes": 15,
        "equipment": ["炒锅"],
        "steps": ["炒"],
        "source": "test fixture",
        "ingredients": [
            {"ingredient_id": item, "quantity": quantity, "unit": unit, "optional": optional}
            for item, quantity, unit, optional in lines
        ],
    }
    response = client.post("/api/v1/recipes", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def put_setting(client, headers, item, body, key):
    return client.put(f"/api/v1/ingredients/{item}/nutrition", json=body,
                      headers={**headers, "Idempotency-Key": key})


def test_reference_library_rebuilds_from_the_committed_fdc_subset():
    for name, digest in SUBSET_SHA256.items():
        assert hashlib.sha256((SUBSET / name).read_bytes()).hexdigest() == digest, name
    assert render(build(SUBSET)) == OUTPUT.read_text(encoding="utf-8")


def test_reference_library_is_consistent():
    data = json.loads(OUTPUT.read_text(encoding="utf-8"))
    assert data["dataset_version"] == "reference-foods-v1"
    assert data["source"]["license"].startswith("CC0")
    assert [entry["key"] for entry in data["nutrients"]] == list(NUTRIENT_KEYS)
    foods = data["foods"]
    assert len(foods) == 168
    for food in foods:
        assert food["food_group"] in FOOD_GROUPS
        assert set(food["per_100g"]) <= set(NUTRIENT_KEYS)
        # Every entry is usable for the headline figures.
        assert {"energy_kcal", "protein_g", "fat_g", "carbohydrate_g", "sodium_mg"} <= set(food["per_100g"])
        assert Decimal("0") < Decimal(food["edible_fraction"]) <= 1
    lib = nutrition.library()
    assert lib.match("西红柿") == "tomato"
    assert lib.match(" 鸡蛋 ") == "egg"
    assert lib.foods["egg"]["grams_per_piece"] == "50"
    assert lib.foods["pork-ribs"]["edible_fraction"] == "0.7"
    assert lib.foods["shrimp"]["per_100g"]["fiber_g"] == "0"
    assert lib.foods["shrimp"]["assumed_zero"] == ["fiber_g"]
    # Missing FDC values stay missing instead of becoming zero.
    assert "vitamin_c_mg" not in lib.foods["shiitake"]["per_100g"]


def test_search_ranks_exact_names_before_partial_matches(client):
    _, token = account(client, "searcher")
    found = client.get("/api/v1/nutrition/foods", params={"q": "米"}, headers=auth(token)).json()
    ids = [item["id"] for item in found["items"]]
    assert ids[0] == "rice-white-raw"
    assert "rice-white-cooked" in ids and "millet-raw" in ids
    tomato = client.get("/api/v1/nutrition/foods", params={"q": "西红柿"}, headers=auth(token)).json()
    assert tomato["items"][0]["id"] == "tomato"
    assert tomato["items"][0]["per_100g"]["vitamin_c_mg"] == "13.7"
    assert client.get("/api/v1/nutrition/foods", params={"q": "米"}).status_code == 401


def test_recipe_nutrition_per_serving_with_auto_matches(client):
    _, token = account(client, "cook")
    h = auth(token)
    tomato = ingredient(client, h, "番茄")
    egg = ingredient(client, h, "鸡蛋", "piece")
    oil = ingredient(client, h, "食用油")
    salt = ingredient(client, h, "盐")
    scallion = ingredient(client, h, "葱")
    recipe_id = recipe(client, h, [(tomato, "300", "g", False), (egg, "3", "piece", False),
                                   (oil, "10", "g", False), (salt, "2", "g", False),
                                   (scallion, "5", "g", True)])

    result = client.get(f"/api/v1/recipes/{recipe_id}/nutrition", headers=h).json()
    assert result["servings"] == 2 and result["portion"] == "1"
    # (300 g x 18 + 150 g x 143 + 10 g x 884 + 0) / 100 / 2 servings
    assert result["nutrients"]["energy_kcal"] == {"amount": "178.5", "coverage": "1"}
    # (300 x 5 + 150 x 142 + 0 + 2 x 38758) / 100 / 2
    assert result["nutrients"]["sodium_mg"] == {"amount": "501.6", "coverage": "1"}
    assert result["nutrients"]["protein_g"]["amount"] == "10.7"
    assert result["coverage"] == "1"
    assert result["grams"] == "231"
    assert result["food_groups"] == {"egg": "75", "oil": "5", "salt": "1", "vegetable": "150"}
    assert {item["name"]: item["status"] for item in result["items"]} == {
        "番茄": "auto", "鸡蛋": "auto", "食用油": "auto", "盐": "auto"}

    doubled = client.get(f"/api/v1/recipes/{recipe_id}/nutrition",
                         params={"portion": "2", "include_optional": "true"}, headers=h).json()
    assert doubled["nutrients"]["energy_kcal"]["amount"] == "358.5"  # + 5 g scallion x 32
    assert doubled["food_groups"]["vegetable"] == "305"


def test_unknown_items_lower_coverage_and_settings_fill_the_gap(client):
    _, token = account(client, "gaps")
    h = auth(token)
    tomato = ingredient(client, h, "番茄")
    sauce = ingredient(client, h, "神秘酱")
    scallion = ingredient(client, h, "葱", "piece")
    recipe_id = recipe(client, h, [(tomato, "300", "g", False), (sauce, "100", "g", False)], servings=1)

    partial = client.get(f"/api/v1/recipes/{recipe_id}/nutrition", headers=h).json()
    assert partial["coverage"] == "0.75"
    assert partial["nutrients"]["energy_kcal"] == {"amount": "54", "coverage": "0.75"}
    assert [item["reason"] for item in partial["items"] if item["name"] == "神秘酱"] == ["unmatched"]

    weighed = client.get(f"/api/v1/ingredients/{scallion}/nutrition", headers=h).json()
    assert weighed["status"] == "auto" and weighed["grams_per_piece"] is None
    piece_recipe = recipe(client, h, [(tomato, "300", "g", False), (scallion, "2", "piece", False)], servings=1)
    unknown = client.get(f"/api/v1/recipes/{piece_recipe}/nutrition", headers=h).json()
    assert unknown["coverage"] is None and unknown["grams"] is None
    assert unknown["nutrients"]["energy_kcal"]["coverage"] is None
    assert [item["reason"] for item in unknown["items"] if item["name"] == "葱"] == ["no_piece_weight"]

    saved = put_setting(client, h, scallion, {"mode": "reference", "reference_id": "scallion",
                                              "grams_per_piece": "15", "expected_version": 0}, "nutri-0001")
    assert saved.status_code == 200, saved.text
    assert saved.json()["status"] == "confirmed" and saved.json()["version"] == 1
    known = client.get(f"/api/v1/recipes/{piece_recipe}/nutrition", headers=h).json()
    assert known["coverage"] == "1" and known["grams"] == "330"
    assert known["nutrients"]["energy_kcal"]["amount"] == "63.6"  # 54 + 30 g x 32 / 100

    label = {"mode": "custom", "per_100": {"energy_kcal": "120", "sodium_mg": "2400"},
             "label": "包装营养成分表", "food_group": "condiment", "expected_version": 0}
    assert put_setting(client, h, sauce, label, "nutri-0002").status_code == 200
    custom = client.get(f"/api/v1/recipes/{recipe_id}/nutrition", headers=h).json()
    assert custom["coverage"] == "1"
    assert custom["nutrients"]["energy_kcal"] == {"amount": "174", "coverage": "1"}
    # The label gave no protein, so protein only covers the tomato's weight.
    assert custom["nutrients"]["protein_g"] == {"amount": "2.6", "coverage": "0.75"}


def test_setting_versions_idempotency_and_validation(client):
    _, token = account(client, "settings")
    h = auth(token)
    milk = ingredient(client, h, "燕麦奶", "ml")
    view = client.get(f"/api/v1/ingredients/{milk}/nutrition", headers=h).json()
    assert view["status"] == "unmatched" and view["version"] == 0

    body = {"mode": "custom", "basis": "ml", "per_100": {"energy_kcal": "50", "protein_g": "1"},
            "g_per_ml": "1.03", "expected_version": 0}
    first = put_setting(client, h, milk, body, "nutri-1001")
    assert first.status_code == 200 and first.json()["version"] == 1
    assert put_setting(client, h, milk, body, "nutri-1001").json() == first.json()
    assert put_setting(client, h, milk, body, "nutri-1002").json()["error"]["code"] == "VERSION_CONFLICT"
    changed = {**body, "per_100": {"energy_kcal": "60"}}
    assert put_setting(client, h, milk, changed, "nutri-1001").json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    recipe_id = recipe(client, h, [(milk, "250", "ml", False)], servings=1)
    result = client.get(f"/api/v1/recipes/{recipe_id}/nutrition", headers=h).json()
    assert result["nutrients"]["energy_kcal"]["amount"] == "125"
    assert result["grams"] == "257.5"

    unknown = put_setting(client, h, milk, {"mode": "reference", "reference_id": "no-such-food",
                                            "expected_version": 1}, "nutri-1003")
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "NUTRITION_REFERENCE_UNKNOWN"
    for invalid in (
        {"mode": "reference", "expected_version": 1},
        {"mode": "custom", "per_100": {}, "expected_version": 1},
        {"mode": "custom", "per_100": {"energy_kcal": "5000"}, "expected_version": 1},
        {"mode": "custom", "per_100": {"caffeine_mg": "5"}, "expected_version": 1},
        {"mode": "skip", "reference_id": "milk", "expected_version": 1},
        {"mode": "reference", "reference_id": "milk", "basis": "ml", "expected_version": 1},
        {"mode": "reference", "reference_id": "milk", "edible_fraction": "1.2", "expected_version": 1},
    ):
        assert put_setting(client, h, milk, invalid, "nutri-1004").status_code == 422, invalid

    skipped = put_setting(client, h, milk, {"mode": "skip", "expected_version": 1}, "nutri-1005")
    assert skipped.json()["status"] == "skip"
    water_only = client.get(f"/api/v1/recipes/{recipe_id}/nutrition", headers=h).json()
    assert water_only["coverage"] is None and water_only["items"][0]["reason"] == "skip"


def test_edible_fraction_aliases_and_owner_isolation(client):
    _, ta = account(client, "alice")
    _, tb = account(client, "bob")
    ha, hb = auth(ta), auth(tb)
    ribs = ingredient(client, ha, "排骨")
    named = ingredient(client, ha, "大番茄")
    assert client.post(f"/api/v1/ingredients/{named}/aliases", json={"alias": "西红柿"}, headers=ha).status_code == 201
    recipe_id = recipe(client, ha, [(ribs, "500", "g", False), (named, "100", "g", False)], servings=1)
    result = client.get(f"/api/v1/recipes/{recipe_id}/nutrition", headers=ha).json()
    assert {item["name"]: (item["status"], item["grams"]) for item in result["items"]} == {
        "排骨": ("auto", "350"), "大番茄": ("auto", "100")}

    listing = client.get("/api/v1/nutrition/ingredients", headers=ha).json()
    assert [entry["reference"]["id"] for entry in listing] == ["tomato", "pork-ribs"]
    assert client.get("/api/v1/nutrition/ingredients", headers=hb).json() == []
    assert client.get(f"/api/v1/ingredients/{ribs}/nutrition", headers=hb).status_code == 404
    assert client.get(f"/api/v1/recipes/{recipe_id}/nutrition", headers=hb).status_code == 404
    denied = put_setting(client, hb, ribs, {"mode": "skip", "expected_version": 0}, "nutri-2001")
    assert denied.status_code == 404
