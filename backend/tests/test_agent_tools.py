"""What the assistant's tools offer the model, and what they make of the words it fills in."""

import json
import re
from datetime import date
from decimal import Decimal

import pytest
from app.models.identity import UserPreference
from app.schemas.agent_tools import PREFERENCES, RecommendInput
from app.services import agent, agent_tools, food
from app.services.agent_tools import Ask
from app.services.food_names import NameNotFound
from sqlalchemy import select
from test_agent import Scripted, call, step
from test_food import create_ingredient, stock
from test_identity import account, auth
from test_planning import setup

ALL_TOOLS = agent.tools(memory_enabled=True, nutrition_enabled=True)


def fields(schema):
    """Every field name in a parameter schema, those of nested lists included."""
    names = set(schema.get("properties", {}))
    for value in schema.get("properties", {}).values():
        names |= fields(value) | fields(value.get("items", {}))
    return names


# --- what the model is offered


def test_no_tool_asks_the_model_for_an_id_a_price_or_a_nutrient():
    offered = {tool["function"]["name"]: fields(tool["function"]["parameters"]) for tool in ALL_TOOLS}
    assert set(offered) == set(agent_tools.TOOLS) == set(agent.SCHEMAS)
    for name, names in offered.items():
        assert not [field for field in names if re.search(
            r"(^|_)(id|version|quotes|price|cost)$|protein|energy|nutrient", field)], name


def test_the_offer_stays_short_and_every_field_is_explained():
    # plan_meals takes about a third of it: one call has to carry several days with different wishes.
    assert len(json.dumps(agent.tools(), ensure_ascii=False)) < 6300
    assert len(agent.SYSTEM) < 1400
    for tool in ALL_TOOLS:
        properties = tool["function"]["parameters"].get("properties", {})
        for name, field in properties.items():
            assert field.get("description") or tool["function"]["name"] in ("get_inventory", "list_recipes",
                                                                            "search_foods"), name


def test_every_tool_and_field_the_rules_mention_exists():
    from app.services.agent_prompt import MEMORY_SYSTEM, NUTRITION_SYSTEM

    known = set(agent_tools.TOOLS)
    for tool in ALL_TOOLS:
        known |= fields(tool["function"]["parameters"])
    rules = agent.SYSTEM + MEMORY_SYSTEM + NUTRITION_SYSTEM + "".join(text for _, text in agent_tools.TOOLS.values())
    mentioned = set(re.findall(r"[a-z]+(?:_[a-z]+)+", rules))
    assert mentioned and mentioned <= known, mentioned - known
    assert set(re.findall(r"“(补营养)”", NUTRITION_SYSTEM)) <= set(PREFERENCES)


def test_the_optional_tools_are_only_there_when_the_user_turned_them_on():
    names = {tool["function"]["name"] for tool in agent.tools()}
    assert "suggest_memory" not in names and not names & set(agent.NUTRITION_TOOLS)
    assert agent.system() == agent.SYSTEM and "营养" not in agent.system(memory=True)[len(agent.SYSTEM):]


# --- from words to a request


@pytest.fixture
def kitchen(client):
    """resolve() in a kitchen with a few foods and dishes; `said` is what the user wrote."""
    _, token = account(client, "worded")
    h = auth(token)
    ids = {name: create_ingredient(client, h, name, unit) for name, unit in (
        ("大米", "g"), ("鸡蛋", "piece"), ("番茄", "g"), ("牛奶", "ml"))}
    for name, lines in (("番茄炒蛋", (("番茄", "200", "g"), ("鸡蛋", "2", "piece"))), ("白米饭", (("大米", "80", "g"),))):
        created = client.post("/api/v1/recipes", headers=h, json={
            "name": name, "servings": 1, "minutes": 15, "equipment": ["炒锅"], "steps": ["做"], "source": "测试",
            "ingredients": [{"ingredient_id": ids[n], "quantity": q, "unit": u} for n, q, u in lines]})
        assert created.status_code == 201, created.text
        ids[name] = created.json()["id"]
    with client.app.state.sessions() as db:
        user = db.scalar(select(food.Ingredient.user_id).where(food.Ingredient.id == ids["大米"]))

        def resolve(name, args, *said, conditions=None, records=None, found=()):
            return agent_tools.resolve(db, user, name, args, conditions=conditions or {}, said=said,
                                       records=records, today=date(2026, 12, 23), found=found)

        resolve.ids, resolve.db, resolve.user = ids, db, user
        yield resolve


def test_a_dish_is_found_by_the_name_the_user_used(kitchen):
    for said in ("番茄炒蛋", "西红柿炒鸡蛋"):
        request, note = kitchen("prepare_cooking", {"recipe": said})
        assert request == {"recipe_id": kitchen.ids["番茄炒蛋"], "servings": 1, "include_optional": False}
        assert note is None
    with pytest.raises(NameNotFound) as missing:
        kitchen("prepare_cooking", {"recipe": "红烧肉"})
    told = agent_tools.why(missing.value)
    assert "没有「红烧肉」" in told and "番茄炒蛋" in told and "白米饭" in told


@pytest.mark.parametrize("args,conditions,saved,servings", [
    ({"servings": 3}, {"servings": 2}, 1, 3), ({}, {"servings": 2}, 1, 2), ({"servings": None}, {}, 4, 4)])
def test_servings_not_said_now_come_from_the_conversation_and_then_from_the_settings(
        kitchen, args, conditions, saved, servings):
    kitchen.db.get(UserPreference, kitchen.user).default_servings = saved
    request, _ = kitchen("prepare_cooking", {"recipe": "白米饭", **args}, conditions=conditions)
    assert request["servings"] == servings


def test_a_plan_keeps_the_conditions_that_led_to_it(kitchen):
    request, _ = kitchen("propose_plan", {"recipe": "白米饭", "servings": 2},
                         conditions={"servings": 1, "budget": "15"})
    assert request == {"recipe_id": kitchen.ids["白米饭"], "constraints": {"servings": 2, "budget": "15"}}


def test_a_record_is_picked_by_its_number_in_the_list_that_was_just_read(kitchen):
    records = [{"id": "first", "status": "completed"}, {"id": "second", "status": "undone"}]
    assert kitchen("prepare_undo", {"record": 2}, records=records)[0] == {"cooking_id": "second"}
    for args, known, code in (({"record": 1}, None, "HISTORY_REQUIRED"), ({"record": 3}, records, "RECORD_NOT_FOUND")):
        with pytest.raises(agent.AppError) as refused:
            kitchen("prepare_undo", args, records=known)
        assert refused.value.code == code and "序号" in agent_tools.why(refused.value)


COOKED = [{"id": "new", "name": "番茄炒蛋", "status": "completed", "created_at": "2026-12-23T03:10:00Z"},
          {"id": "gone", "name": "白米饭", "status": "undone", "created_at": "2026-12-22T11:00:00Z"},
          {"id": "rice", "name": "蛋炒饭", "status": "completed", "created_at": "2026-12-21T10:32:00Z"},
          {"id": "old", "name": "番茄炒蛋", "status": "completed", "created_at": "2026-12-20T10:00:00Z"}]


@pytest.mark.parametrize("said,record,undone", [
    ("撤销刚才做的饭", 1, "new"), ("把21号那条撤销掉", 3, "rice"), ("上次那顿不算", 1, "new"),
    ("蛋炒饭那条撤销掉", 3, "rice"), ("炒饭没做成，撤销吧", 3, "rice"), ("昨晚的白米饭撤销", 2, "gone")])
def test_a_time_or_a_dish_that_fits_one_record_is_enough_to_undo_it(kitchen, said, record, undone):
    assert kitchen("prepare_undo", {"record": record}, said, records=COOKED)[0] == {"cooking_id": undone}


def test_several_records_that_fit_are_put_to_the_user(kitchen):
    with pytest.raises(Ask) as asked:
        kitchen("prepare_undo", {"record": 1}, "撤销之前做的饭", records=COOKED)
    assert asked.value.question == ("可以撤销的做饭记录有：今天（12-23）11:10的番茄炒蛋；前天（12-21）18:32的蛋炒饭；"
                                    "12-20（3天前）18:00的番茄炒蛋。要撤销哪一条？说菜名或时间就行。")
    with pytest.raises(Ask) as asked:
        kitchen("prepare_undo", {"record": 1}, "番茄炒蛋不算了", records=COOKED)
    assert "蛋炒饭" not in asked.value.question and asked.value.question.count("番茄炒蛋") == 2
    # Only one is left to undo, so there is nothing to ask.
    assert kitchen("prepare_undo", {"record": 1}, "撤销之前做的饭", records=COOKED[:2])[0] == {"cooking_id": "new"}


def test_a_shortage_is_measured_in_the_unit_of_the_food(kitchen):
    request, _ = kitchen("estimate_purchase", {"food": "大米", "amount": "1.5", "unit": "斤", "budget": 20},
                         "我还缺1.5斤大米，20块够吗")
    assert request == {"ingredient_id": kitchen.ids["大米"], "quantity": "750.0", "unit": "g", "budget": "20"}
    with pytest.raises(Ask) as asked:
        kitchen("estimate_purchase", {"food": "大米", "amount": "500", "unit": "克"}, "大米不够了，要买多少")
    assert asked.value.question == "大米缺多少？请带上单位，比如500克或1斤。"
    # A shortage the planner has just worked out is as good as one the user states; a guess is not.
    planned = ['{"能做的菜": ["1. 白米饭 · 15分钟 · 缺大米190克"]}']
    request, _ = kitchen("estimate_purchase", {"food": "大米", "amount": "190", "unit": "克"}, "要花多少钱", found=planned)
    assert (Decimal(request["quantity"]), request["unit"]) == (190, "g")
    # The model has other results to go on, so its invented amount is not made the user's problem.
    with pytest.raises(agent.AppError) as refused:
        kitchen("estimate_purchase", {"food": "大米", "amount": "500", "unit": "克"}, "要花多少钱", found=planned)
    assert refused.value.code == "AMOUNT_NOT_FOUND" and "recommend_meal" in agent_tools.why(refused.value)


def test_what_was_eaten_is_weighed_from_the_library_and_never_guessed(kitchen):
    egg, _ = kitchen("prepare_meal_log", {"meal": "早餐", "food": "鸡蛋", "amount": "2", "unit": "个"}, "早上吃了两个鸡蛋")
    assert egg["meal_slot"] == "breakfast" and egg["source"]["type"] == "food"
    assert Decimal(egg["source"]["grams"]) == 100
    with pytest.raises(Ask) as asked:
        kitchen("prepare_meal_log", {"food": "米饭", "amount": "1", "unit": "碗"}, "中午吃了一碗米饭")
    assert "碗" in asked.value.question and "多少克" in asked.value.question
    with pytest.raises(Ask) as asked:
        kitchen("prepare_meal_log", {"food": "米饭", "amount": "200", "unit": "克"}, "中午吃了米饭")
    assert asked.value.question == "米饭吃了多少？请说克数，比如200克。"
    own, _ = kitchen("prepare_meal_log", {"food": "牛奶", "amount": "250", "unit": "毫升", "from_stock": True},
                     "喝了冰箱里的牛奶250毫升")
    assert own["source"] == {"type": "inventory", "ingredient_id": kitchen.ids["牛奶"], "quantity": "250", "unit": "ml"}
    cooked, _ = kitchen("prepare_meal_log", {"record": 1, "portion": 0.5}, "刚做的饭吃了半份", records=[{"id": "first"}])
    assert cooked == {"source": {"type": "cooking", "cooking_id": "first", "portion": "0.5"}}


# --- the conditions of a conversation

STORED = {"servings": 2, "max_minutes": 25, "equipment": None, "excluded_ingredients": ["鸡蛋"], "budget": "15",
          "include_optional": False}


def test_only_what_the_model_names_changes_a_condition():
    # A model writes null for what was not said; taking that for a value would drop the budget.
    said = {"servings": 3, "max_minutes": None, "budget": None}
    assert agent_tools.with_conditions("recommend_meal", said, STORED) == {**STORED, "servings": 3}
    dropped = agent_tools.with_conditions("recommend_meal", {"no_longer": ["budget"]}, STORED)
    assert "budget" not in dropped and dropped["excluded_ingredients"] == ["鸡蛋"]


@pytest.mark.parametrize("said,kept", [
    ("怎么没有红烧肉？我记得录过。", False), ("燃气停了，只剩电饭锅能用，晚饭怎么办？", False),
    ("20分钟内能上桌的有啥", True), ("半小时内", True), ("今天不急，慢慢做", True), ("多久都行", True), ("赶时间", True)])
def test_a_time_limit_counts_only_when_the_user_spoke_of_time(said, kept):
    # Asked why a dish was missing, the model lifted the limit that had ruled it out.
    args = {"max_minutes": 480, "servings": 2}
    assert agent_tools.as_said("recommend_meal", args, ["今晚吃什么？", said]) == (args if kept else {"servings": 2})
    assert agent_tools.as_said("recommend_meal", args, [said, "换一个"]) == (args if kept else {"servings": 2})


def test_wishes_for_one_answer_do_not_become_conditions():
    args = {**STORED, "uses": ["番茄"], "ready_only": True, "prefer": "快"}
    assert agent_tools.conditions("recommend_meal", args, STORED) == STORED
    assert agent_tools.conditions("propose_plan", {"recipe": "白米饭", "servings": 1}, STORED)["servings"] == 1
    assert agent_tools.conditions("propose_plan", {"recipe": "白米饭"}, STORED) == STORED


@pytest.mark.parametrize("word,scenario", [*PREFERENCES.items(), (None, "custom")])
def test_what_matters_most_this_time_reaches_the_planner(word, scenario):
    body = RecommendInput.model_validate({"servings": 2, "prefer": word}).as_planning()
    assert body.scenario == scenario and body.servings == 2


def test_quickest_orders_the_dishes_and_leaves_the_time_limit_alone():
    # The planner's own quick scenario would turn 半小时内越快越好 into a limit of 20 minutes.
    body = RecommendInput.model_validate({"max_minutes": 30, "prefer": "快"}).as_planning()
    assert body.scenario == "custom" and body.max_minutes == 30
    slow, quick, same = (option(name, ["番茄"]) for name in ("番茄牛腩", "番茄炒蛋", "番茄汤"))
    slow["time_estimate"], quick["time_estimate"] = {"estimated_minutes": 28}, {"estimated_minutes": 10}
    same["time_estimate"] = {"estimated_minutes": 10}
    listed = agent_tools.narrow({"candidates": [slow, quick, same]}, [], False, "快", [])["candidates"]
    assert [c["recipe"]["name"] for c in listed] == ["番茄炒蛋", "番茄汤", "番茄牛腩"]


def option(name, foods, ready=True):
    return {"recipe": {"id": name, "name": name}, "can_cook_now": ready,
            "required_ingredients": [{"name": one} for one in foods]}


def test_the_foods_and_the_readiness_the_user_asked_for_narrow_the_list():
    result = {"candidates": [option("白灼虾", ["虾仁"], False), option("番茄炒蛋", ["番茄", "鸡蛋"]),
                             option("番茄汤", ["番茄"], False)]}

    def names(uses, ready_only=False):
        kept = agent_tools.narrow(result, uses, ready_only, None, ["想吃番茄、海鲜或者牛肉"])
        return [c["recipe"]["name"] for c in kept["candidates"]], kept.get("asked")

    assert names([]) == (["白灼虾", "番茄炒蛋", "番茄汤"], None)
    assert names(["番茄"])[0] == ["番茄炒蛋", "番茄汤"] and names(["番茄"], True)[0] == ["番茄炒蛋"]
    assert names(["海鲜"])[0] == ["白灼虾"]  # A group word works as well.
    # What cannot be had is said, and the closest list is still there.
    shown, asked = names(["海鲜"], True)
    assert shown == ["白灼虾"] and asked["uses_met"] and not asked["ready_met"]
    shown, asked = names(["牛肉"], True)
    assert shown == ["番茄炒蛋"] and not asked["uses_met"] and asked["ready_met"]


def test_a_dish_is_wanted_by_its_name_as_well_as_by_its_foods():
    result = {"candidates": [option("白米饭", ["大米"]), option("番茄炒蛋", ["番茄", "鸡蛋"]),
                             option("鱼香肉丝", ["猪里脊"]), option("番茄汤", ["番茄"])]}

    def names(uses, said="今晚吃什么"):
        kept = agent_tools.narrow(result, uses, False, None, [said])
        return [c["recipe"]["name"] for c in kept["candidates"]], kept.get("asked", {})

    assert names(["西红柿炒鸡蛋"])[0] == ["番茄炒蛋"]
    assert names(["鱼"], "想吃鱼")[1]["uses_met"] is False  # 鱼香肉丝 has none.
    # Nothing has both: what has one of them comes first, and the note does not claim more.
    shown, asked = names(["番茄", "大米"])
    assert shown == ["白米饭", "番茄炒蛋", "番茄汤"] and asked["uses_met"] and not asked["uses_all"]
    assert names(["番茄", "鸡蛋"]) == (["番茄炒蛋"], {
        "uses": ["番茄", "鸡蛋"], "ready_only": False, "uses_met": True, "uses_all": True, "ready_met": True})
    # A description of the model's own is no food the user asked for, so nothing is said about it.
    assert names(["快到期的食材"]) == (["白米饭", "番茄炒蛋", "鱼香肉丝", "番茄汤"], {})
    assert names(["牛肉"], "想吃牛肉")[1]["uses"] == ["牛肉"]


# --- refusals the model can act on


def test_arguments_of_the_wrong_shape_are_explained_without_repeating_them(client):
    setup(client)
    result, pending = agent.dispatch(None, "unused", "prepare_inventory", {"foods": [{"food": "大米", "price": "private"}]})
    assert pending is None and result["error"]["why"] == (
        "参数没通过检查：有不认识的参数。改好以后重试，用户说过的条件一个都不能丢。")
    result, _ = agent.dispatch(None, "unused", "recommend_meal", {"servings": 99, "prefer": "便宜"})
    assert "servings太大了" in result["error"]["why"] and "prefer只能填列出的几种" in result["error"]["why"]
    assert agent.dispatch(None, "unused", "get_weather", {})[0]["error"]["code"] == "UNKNOWN_TOOL"


def test_a_name_that_fits_several_dishes_is_handed_back_with_the_choices(client):
    h, item, _ = setup(client)
    for name in ("蒜香rice", "葱香rice"):
        assert client.post("/api/v1/recipes", headers=h, json={
            "name": name, "servings": 1, "minutes": 15, "equipment": ["rice cooker"], "steps": ["做"], "source": "测试",
            "ingredients": [{"ingredient_id": item, "quantity": "80", "unit": "g"}]}).status_code == 201
    stock(client, h, item, qty="500")
    client.app.state.agent_model = Scripted(call("prepare_cooking", {"recipe": "香rice"}))
    created = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "ambiguous-01"},
                          json={"message": "做了香rice"}).json()
    result = step(client, h, created["id"])
    assert result["status"] == "ready" and result["pending"] == {}
    why = result["events"][0]["result"]["error"]["why"]
    assert "对得上好几个" in why and "蒜香rice" in why and "葱香rice" in why
