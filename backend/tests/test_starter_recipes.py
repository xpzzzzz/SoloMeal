"""The built-in home dishes: what a new kitchen gets, and what an existing one keeps."""

from decimal import Decimal

import pytest
from app.schemas.food import RecipeInput
from app.services import model_view, starter_recipes
from app.services.food_names import canonical, covers
from app.services.nutrition import library
from test_agent import call, create, step
from test_food import create_ingredient, quantities, stock
from test_identity import account, auth
from test_model_view import Recording, size, tool_results

PASSWORD = "long-enough-password"


def newcomer(client, name="newcook"):
    """Someone who registers on the page, which asks for the dishes."""
    body = {"username": name, "password": PASSWORD}
    made = client.post("/api/v1/auth/register", json={**body, "starter_recipes": True})
    assert made.status_code == 201, made.text
    return auth(client.post("/api/v1/auth/login", json=body).json()["access_token"])


def add(client, h, key="starter-add-01"):
    response = client.post("/api/v1/recipes/starter", headers={**h, "Idempotency-Key": key})
    assert response.status_code == 200, response.text
    return response.json()


def read(client, h, path):
    response = client.get("/api/v1/" + path, headers=h)
    assert response.status_code == 200, response.text
    return response.json()


def shelve(client, h, **foods):
    items = {item["name"]: item for item in read(client, h, "ingredients")}
    for name, quantity in foods.items():
        response = client.post("/api/v1/inventory", headers={**h, "Idempotency-Key": items[name]["id"]}, json={
            "ingredient_id": items[name]["id"], "quantity": str(quantity), "unit": items[name]["unit"]})
        assert response.status_code == 201, response.text
    return {name: item["id"] for name, item in items.items()}


def save_recipe(client, h, name, lines):
    response = client.post("/api/v1/recipes", headers=h, json={
        "name": name, "servings": 1, "minutes": 9, "equipment": ["炒锅"], "steps": ["我的做法"], "source": "外婆",
        "ingredients": [{"ingredient_id": i, "quantity": q, "unit": u} for i, q, u in lines]})
    assert response.status_code == 201, response.text
    return response.json()


def test_every_dish_could_have_been_typed_in_by_a_person():
    pack = starter_recipes.pack()
    dishes = pack["recipes"]
    assert len(dishes) == 60
    assert len({dish["id"] for dish in dishes}) == 60
    assert len({canonical(dish["name"]) for dish in dishes}) == 60
    used = set()
    for dish in dishes:
        optional = dish.get("optional", {})
        lines = [*dish["ingredients"].items(), *optional.items()]
        used |= {name for name, _ in lines}
        assert not set(dish["ingredients"]) & set(optional), dish["name"]
        # The same rules as the editor, so a dish can be opened there and saved unchanged.
        RecipeInput.model_validate({
            "name": dish["name"], "servings": 1, "minutes": dish["minutes"], "equipment": dish["equipment"],
            "steps": dish["steps"], "source": starter_recipes.SOURCE, "cooking_methods": dish["methods"],
            "ingredients": [{"ingredient_id": f"00000000-0000-4000-8000-{n:012d}", "quantity": q,
                             "unit": pack["foods"][name]["unit"], "optional": name in optional}
                            for n, (name, q) in enumerate(lines)]})
        # A dish made of staples alone would always look ready to cook.
        assert any(not pack["foods"][name].get("staple") for name in dish["ingredients"]), dish["name"]
    assert used == set(pack["foods"])


def test_the_foods_have_nutrition_and_answer_to_exclusions():
    foods = starter_recipes.pack()["foods"]
    unknown = {name for name in foods if not library().match(name)}
    assert unknown == {"料酒", "花椒", "八角", "豆瓣酱", "咖喱块", "皮蛋", "韭菜", "紫菜"}
    assert {name for name in foods if covers("猪肉", name)} == {"猪里脊", "猪肉末", "五花肉", "排骨"}
    assert {name for name in foods if covers("海鲜", name)} == {"鲈鱼", "草鱼", "虾", "虾仁", "花蛤", "蚝油"}
    assert {name for name in foods if covers("蛋", name)} == {"鸡蛋", "皮蛋"}
    assert {name for name in foods if covers("辣", name)} == {"干辣椒", "尖椒", "豆瓣酱"}


def test_a_new_kitchen_has_the_dishes_and_can_choose_one_at_once(client):
    h = newcomer(client)
    recipes = read(client, h, "recipes")
    assert len(recipes) == 60 and all(r["servings"] == 1 for r in recipes)
    assert {r["source_type"] for r in recipes} == {"starter"}
    assert read(client, h, "inventory") == [] and read(client, h, "cooking") == []
    assert read(client, h, "me/preferences")["equipment"] == ["炒锅", "煮锅", "蒸锅", "电饭锅"]
    assert read(client, h, "recipes/starter") == {"total": 60, "missing": 0, "installed": True}

    shelve(client, h, 番茄=400, 鸡蛋=6)
    home = read(client, h, "home")["sections"]["recommendations"]["data"]
    ready = [c["recipe"]["name"] for c in home["candidates"] if c["can_cook_now"]]
    # Nobody has to write down oil and salt first.
    assert set(ready) == {"番茄炒蛋", "番茄鸡蛋汤", "蒸蛋羹"}
    assert {c["recipe"]["name"] for c in home["candidates"][:3]} == set(ready)


def test_only_the_page_asks_for_them(client):
    _, token = account(client, "scripted")
    h = auth(token)
    assert read(client, h, "recipes") == [] and read(client, h, "ingredients") == []
    assert read(client, h, "me/preferences")["equipment"] == []
    assert read(client, h, "recipes/starter") == {"total": 60, "missing": 60, "installed": False}
    refused = client.post("/api/v1/auth/login", json={
        "username": "scripted", "password": PASSWORD, "starter_recipes": True})
    assert refused.status_code == 422


def test_a_taken_name_leaves_the_first_kitchen_alone(client):
    h = newcomer(client)
    again = client.post("/api/v1/auth/register", json={
        "username": "newcook", "password": PASSWORD, "starter_recipes": True})
    assert again.status_code == 409 and again.json()["error"]["code"] == "USERNAME_TAKEN"
    assert len(read(client, h, "recipes")) == 60


def test_an_existing_kitchen_keeps_its_own_dishes_foods_and_settings(client):
    _, token = account(client, "oldcook")
    h = auth(token)
    tomato = create_ingredient(client, h, "西红柿", "piece")
    egg = create_ingredient(client, h, "鸡蛋", "g")
    oil = create_ingredient(client, h, "食用油", "g")
    soy = create_ingredient(client, h, "酱油", "ml")
    mine = save_recipe(client, h, "西红柿炒鸡蛋", [(tomato, "3", "piece"), (egg, "110", "g")])

    assert add(client, h) == {"added": 59, "skipped": []}
    recipes = {r["name"]: r for r in read(client, h, "recipes")}
    assert len(recipes) == 60 and "番茄炒蛋" not in recipes
    kept = {k: v for k, v in recipes["西红柿炒鸡蛋"].items() if k != "feedback"}
    assert kept == mine
    # Its own foods are used, in the units it counts them in, and none is added a second time.
    names = [item["name"] for item in read(client, h, "ingredients")]
    assert not {"番茄", "生抽", "老抽"} & set(names) and len(names) == len(set(names))
    soup = {line["name"]: line for line in recipes["番茄鸡蛋汤"]["ingredients"]}
    assert (Decimal(soup["西红柿"]["quantity"]), soup["西红柿"]["unit"]) == (1, "piece")
    assert (Decimal(soup["鸡蛋"]["quantity"]), soup["鸡蛋"]["unit"]) == (50, "g")
    assert (Decimal(soup["食用油"]["quantity"]), soup["食用油"]["ingredient_id"]) == (5, oil)
    # 生抽 10 and 老抽 5 are one bottle here.
    pork = {line["ingredient_id"]: line for line in recipes["红烧肉"]["ingredients"]}
    assert Decimal(pork[soy]["quantity"]) == 15
    # A food it already had is not turned into a staple behind the user's back.
    staples = {item["name"] for item in read(client, h, "ingredients") if item["is_staple"]}
    assert "盐" in staples and not {"食用油", "酱油"} & staples
    assert read(client, h, "me/preferences")["equipment"] == []
    assert read(client, h, "inventory") == []


def test_adding_again_brings_back_only_what_is_gone(client):
    h = newcomer(client)
    recipes = {r["name"]: r for r in read(client, h, "recipes")}
    renamed = recipes["麻婆豆腐"]
    changed = client.put("/api/v1/recipes/" + renamed["id"], headers={**h, "Idempotency-Key": "rename-01"}, json={
        **{k: renamed[k] for k in ("servings", "minutes", "equipment", "steps", "source", "cooking_methods")},
        "name": "我的豆腐", "expected_version": 1,
        "ingredients": [{k: line[k] for k in ("ingredient_id", "quantity", "unit", "optional")}
                        for line in renamed["ingredients"]]})
    assert changed.status_code == 200, changed.text
    gone = client.request("DELETE", "/api/v1/recipes/" + recipes["红烧肉"]["id"],
                          headers={**h, "Idempotency-Key": "delete-01"}, json={"expected_version": 1})
    assert gone.status_code == 200, gone.text
    assert read(client, h, "recipes/starter") == {"total": 60, "missing": 1, "installed": True}
    assert add(client, h) == {"added": 1, "skipped": []}
    assert add(client, h) == {"added": 1, "skipped": []}  # The same request, answered again.
    assert add(client, h, "starter-add-02") == {"added": 0, "skipped": []}
    names = [r["name"] for r in read(client, h, "recipes")]
    assert len(names) == 60 and {"我的豆腐", "红烧肉"} <= set(names) and "麻婆豆腐" not in names


def test_a_dish_without_a_known_amount_is_left_out_and_named(client):
    _, token = account(client, "bycount")
    h = auth(token)
    create_ingredient(client, h, "排骨", "piece")
    create_ingredient(client, h, "葱", "piece")
    result = add(client, h)
    # Nobody knows what one 排骨 weighs. A spring onion on top is only left off.
    assert result["skipped"] == ["宫保鸡丁", "糖醋排骨", "清蒸鲈鱼", "玉米排骨汤", "葱油拌面", "冬瓜排骨汤", "葱花鸡蛋饼"]
    assert result["added"] == 53
    recipes = {r["name"]: r for r in read(client, h, "recipes")}
    assert "葱" not in {line["name"] for line in recipes["番茄炒蛋"]["ingredients"]}
    assert not {"冬瓜", "鲈鱼"} & {item["name"] for item in read(client, h, "ingredients")}


@pytest.mark.parametrize("key", ["", "short"])
def test_adding_needs_a_request_key(client, key):
    _, token = account(client, "nokey")
    response = client.post("/api/v1/recipes/starter", headers={**auth(token), "Idempotency-Key": key})
    assert response.status_code == 422


def test_a_staple_is_used_up_but_never_waited_for(client):
    """常备 covers the planner, the shopping list and the strict record alike."""
    h = newcomer(client)
    ids = shelve(client, h, 番茄=150, 鸡蛋=2, 食用油=4)
    dish = next(r for r in read(client, h, "recipes") if r["name"] == "番茄炒蛋")

    def candidate():
        rows = client.post("/api/v1/recommendations", headers=h, json={}).json()["candidates"]
        return next(c for c in rows if c["recipe"]["id"] == dish["id"])

    before = candidate()
    assert [line["name"] for line in before["shopping"]] == ["番茄"]
    # One of the two foods that decide it is there, and most of the other.
    assert before["score_components"]["inventory_coverage"] == pytest.approx((1 + 150 / 200) / 2)
    body = {"recipes": [{"recipe_id": dish["id"], "version": 1, "servings": 1, "include_optional": False}]}
    preview = client.post("/api/v1/shopping/combined-preview", headers=h, json=body)
    assert preview.status_code == 200, preview.text
    wanted = {line["name"]: Decimal(line["missing_quantity"]) for line in preview.json()["lines"]}
    assert {name for name, missing in wanted.items() if missing} == {"番茄"} and "盐" in wanted

    cook = {"recipe_id": dish["id"], "servings": 1}
    refused = client.post("/api/v1/cooking", headers={**h, "Idempotency-Key": "short-0001"}, json=cook)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    stock(client, h, ids["番茄"], qty="50", key="more-tomato")
    assert candidate()["can_cook_now"]
    done = client.post("/api/v1/cooking", headers={**h, "Idempotency-Key": "enough-001"}, json=cook)
    assert done.status_code == 201, done.text
    # The oil there was is gone, and nothing went below zero.
    assert set(quantities(client, h).values()) == {Decimal(0)}
    undone = client.post(f"/api/v1/cooking/{done.json()['id']}/undo", headers={**h, "Idempotency-Key": "undo-00001"})
    assert undone.status_code == 200
    assert sorted(quantities(client, h).values()) == [2, 4, 50, 150]


def test_a_staple_about_to_expire_still_counts(client):
    h = newcomer(client)
    ids = {item["name"]: item["id"] for item in read(client, h, "ingredients")}
    from app.core.clock import shanghai_today

    stock(client, h, ids["姜"], qty="50", key="old-ginger", expires=shanghai_today().isoformat())
    rows = client.post("/api/v1/recommendations", headers=h, json={"max_minutes": 480}).json()["candidates"]
    using = [c for c in rows if "姜" in {line["name"] for line in c["recipe"]["ingredients"]}]
    assert len(using) > 10 and all(c["score_components"]["expiry_coverage"] > 0 for c in using)
    assert {c["recipe"]["id"] for c in rows[:len(using)]} == {c["recipe"]["id"] for c in using}


def test_the_assistant_reads_the_whole_kitchen_and_does_not_send_for_salt(client):
    h = newcomer(client)
    shelve(client, h, 番茄=400, 鸡蛋=6, 土豆=500)
    model = Recording(call("get_inventory", {}), call("list_recipes", {}),
                      call("recommend_meal", {"max_minutes": 480}), {"content": "先做番茄炒蛋。"})
    client.app.state.agent_model = model
    rid = create(client, h)
    for _ in range(3):
        assert step(client, h, rid)["status"] == "ready"
    assert step(client, h, rid)["status"] == "completed"
    stocked, recipes, advice = tool_results(model.inputs[-1])
    assert {row["食材"] for row in stocked["库存"]} == {"番茄", "鸡蛋", "土豆"}
    assert {"盐", "食用油"} <= set(stocked["家里常备、没记数量的"])
    assert "盐" not in stocked["没有库存的食材"] and "五花肉" in stocked["没有库存的食材"]
    assert recipes["共"] == "60道" and len(recipes["菜谱"]) == 60
    assert advice["符合条件的菜"][0]["食材"] == "齐了，现在就能做"
    assert not any("盐" in line for line in advice["其他符合条件的菜"])
    assert all(size(seen) <= model_view.RESULT_LIMIT for seen in (stocked, recipes, advice))
    assert size(model.inputs[-1]) < model_view.MESSAGE_LIMIT / 2

    model = Recording(call("prepare_cooking", {"recipe": "番茄炒蛋"}))
    client.app.state.agent_model = model
    made = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "agent-create-02"},
                       json={"message": "番茄炒蛋做好了，记一下"}).json()["id"]
    assert step(client, h, made)["status"] == "awaiting_confirmation"
