"""Which food or dish a word means, and which foods an exclusion reaches."""

import pytest
from app.schemas.food import RecipeInput
from app.services import food
from app.services.food_names import NameNotFound, covers, excluded_foods, find_food, find_recipe
from test_food import create_ingredient
from test_identity import account, auth

FOODS = ["鸡蛋", "皮蛋", "虾仁", "鲈鱼", "葱", "洋葱", "猪里脊", "五花肉", "牛腩", "牛奶", "酸奶", "鸡胸肉", "鸡精",
         "花生油", "豆腐", "土豆", "大米", "玉米", "干辣椒", "青椒", "香菇", "蚝油", "腊肠"]


@pytest.mark.parametrize("word,refused", [
    ("鸡蛋", ["鸡蛋", "皮蛋"]), ("蛋", ["鸡蛋", "皮蛋"]), ("虾", ["虾仁"]), ("葱", ["葱"]),
    ("海鲜", ["虾仁", "鲈鱼", "蚝油"]), ("猪肉", ["猪里脊", "五花肉", "腊肠"]), ("牛肉", ["牛腩"]),
    ("肉", ["猪里脊", "五花肉", "牛腩", "鸡胸肉", "腊肠"]), ("鸡肉", ["鸡胸肉"]), ("奶制品", ["牛奶", "酸奶"]),
    ("花生", ["花生油"]), ("豆", ["豆腐"]), ("米", ["大米"]), ("马铃薯", ["土豆"]), ("辣", ["干辣椒"]),
    ("蘑菇", ["香菇"]), ("里脊", ["猪里脊"]), ("香菜", []), ("", []),
])
def test_an_exclusion_reaches_everything_the_word_means(word, refused):
    assert [name for name in FOODS if covers(word, name)] == refused


@pytest.fixture
def kitchen(client):
    """(db, user id, name to id) of a small kitchen."""
    _, token = account(client, "names")
    h = auth(token)
    ids = {name: create_ingredient(client, h, name)
           for name in ("番茄", "鸡蛋", "大米", "葱", "洋葱", "去皮花生碎", "老式香肠", "台湾香肠")}
    assert client.post(f"/api/v1/ingredients/{ids['大米']}/aliases", headers=h,
                       json={"alias": "东北米"}).status_code == 201
    with client.app.state.sessions() as db:
        user = db.get(food.Ingredient, ids["番茄"]).user_id
        for name in ("番茄炒蛋", "白米饭", "酸辣土豆丝", "青椒土豆丝", "番茄蛋汤", "番茄蛋汤"):
            food.add_recipe(db, user, RecipeInput(
                name=name, servings=1, minutes=10, equipment=["炒锅"], steps=["做"], source="自己记的",
                ingredients=[{"ingredient_id": ids["番茄"], "quantity": "1", "unit": "g"}]))
        db.commit()
        yield db, user, ids


@pytest.mark.parametrize("said,name", [
    ("番茄", "番茄"), ("西红柿", "番茄"), ("米", "大米"), ("东北米", "大米"), ("蛋", "鸡蛋"), ("小葱", "葱"),
    ("花生碎", "去皮花生碎"), (" 洋葱 ", "洋葱")])
def test_a_food_is_found_by_the_words_people_use(kitchen, said, name):
    db, user, ids = kitchen
    assert find_food(db, user, said).id == ids[name]


def test_a_food_that_is_not_clear_is_never_guessed(kitchen):
    db, user, _ = kitchen
    with pytest.raises(NameNotFound) as several:
        find_food(db, user, "香肠")
    assert several.value.code == "FOOD_AMBIGUOUS" and set(several.value.choices) == {"老式香肠", "台湾香肠"}
    # 大葱 is another food than 葱, however alike the names are.
    with pytest.raises(NameNotFound) as none:
        find_food(db, user, "大葱")
    assert none.value.code == "FOOD_NOT_FOUND" and set(none.value.choices[:2]) == {"葱", "洋葱"}
    with pytest.raises(NameNotFound):
        find_food(db, "somebody-else", "番茄")


@pytest.mark.parametrize("said,name", [
    ("番茄炒蛋", "番茄炒蛋"), ("西红柿炒鸡蛋", "番茄炒蛋"), ("米饭", "白米饭"), ("番茄蛋汤（2）", "番茄蛋汤")])
def test_a_dish_is_found_by_the_words_people_use(kitchen, said, name):
    db, user, _ = kitchen
    assert find_recipe(db, user, said).name == name


@pytest.mark.parametrize("said,code,choices", [
    ("土豆丝", "RECIPE_AMBIGUOUS", {"酸辣土豆丝", "青椒土豆丝"}),
    ("番茄蛋汤", "RECIPE_AMBIGUOUS", {"番茄蛋汤（1）", "番茄蛋汤（2）"}),
    ("番茄炒蛋盖饭", "RECIPE_NOT_FOUND", {"番茄炒蛋"}),
])
def test_a_dish_that_is_not_clear_is_never_guessed(kitchen, said, code, choices):
    db, user, _ = kitchen
    with pytest.raises(NameNotFound) as failure:
        find_recipe(db, user, said)
    assert failure.value.code == code
    assert choices <= set(failure.value.choices)


def test_excluded_foods_also_follow_the_users_own_aliases(kitchen):
    db, user, ids = kitchen
    assert excluded_foods(db, user, ["东北米"]) == {ids["大米"]}
    assert excluded_foods(db, user, ["蛋", "葱"]) == {ids["鸡蛋"], ids["葱"]}
    assert excluded_foods(db, user, []) == set()
