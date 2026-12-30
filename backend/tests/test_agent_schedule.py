"""The assistant arranging meals: from the words the model copies to a draft that only the user can keep."""

import json

import pytest
from app.services import agent, agent_schedule, schedule_text
from sqlalchemy import select
from test_agent import Scripted, call
from test_schedule import Home, names


class Chat:
    """One conversation about a kitchen; `model` is what the scripted model answers to a message."""

    def __init__(self, home):
        self.home, self.session, self.runs = home, None, 0

    def say(self, message, *model, status="completed"):
        self.home.client.app.state.agent_model = self.model = Seen(*model)
        body = {"message": message, **({} if self.session is None else {
            "session_id": self.session["session_id"], "expected_session_version": self.session["session_version"]})}
        run = self.home.post("agent/runs", body, 201)
        while run["status"] == "ready":
            run = self.home.post(f"agent/runs/{run['id']}/advance", {}, 200)
        assert run["status"] == status, run["result"]
        assert not self.model.responses, "the run ended before the model was asked again"
        self.session = run
        return run

    def plan(self, message, status="completed", **args):
        """The draft after one plan_meals call."""
        run = self.say(message, call("plan_meals", args), status=status)
        assert "schedule" in run["events"][-1]["result"], run["result"]
        return run["events"][-1]["result"]["schedule"], run["result"]

    def keep(self, draft, status=200):
        return self.home.post("schedule", {
            **self.home.body(draft, draft["base_version"]), "budget_from_now": draft["budget_from_now"],
            "clear_missed": draft["clear_missed"]}, status)


class Seen(Scripted):
    def complete(self, messages, tools):
        self.messages = messages
        return super().complete(messages, tools)


@pytest.fixture
def chat(client, monkeypatch):
    return Chat(Home(client, monkeypatch))


def when(draft):
    return [(meal["date"], meal["slot"]) for meal in draft["meals"]]


def expected(chat, *days, slot="dinner"):
    return [(chat.home.day(n).isoformat(), slot) for n in days]


# --- which meals the words mean


def test_days_people_budget_and_wishes_come_from_one_sentence(chat):
    chat.home.quote("鲈鱼", 700, 28)
    chat.home.quote("葱", 100, 2)
    draft, result = chat.plan(
        "接下来四天的晚饭帮我安排，预算80，后天不在家，两个人吃，想吃鱼", budget=80, skip=["后天"],
        wanted=[{"days": ["四天"], "meals": ["晚餐"], "people": 2, "uses": ["鱼"]}])
    assert when(draft) == expected(chat, 0, 1, 3)
    assert {meal["servings"] for meal in draft["meals"]} == {2} and draft["budget"] == "80.00"
    assert {"清蒸鲈鱼", "红烧鱼块"} & set(names(draft))
    assert draft["base_version"] == 0 and draft["budget_from_now"] is True
    assert result["response_source"] == schedule_text.SOURCE and result["reason"].startswith("排好了3顿。")
    assert "就这么安排" in result["reason"] and all(name in result["message"] for name in names(draft))
    # Nothing is kept before the user agrees.
    assert chat.home.get("schedule")["version"] == 0


def test_the_answer_needs_one_model_call(chat):
    run = chat.say("明天中午两个人吃，想吃鱼，别超过30分钟", call("plan_meals", {"wanted": [
        {"days": ["明天中午"], "people": 2, "uses": ["鱼"], "max_minutes": 30}]}))
    assert run["steps"] == 1
    draft = run["events"][0]["result"]["schedule"]
    assert when(draft) == expected(chat, 1, slot="lunch")
    dish = draft["meals"][0]["dishes"][0]
    assert dish["name"] in ("清蒸鲈鱼", "红烧鱼块") and dish["minutes"] <= 30
    # Half an hour is enough for the fish, but not for a second dish that nobody asked for.
    assert len(draft["meals"][0]["dishes"]) == 1 and draft["meals"][0]["portion"] == 2
    assert run["result"]["reason"] == f"排好了明天午饭：{dish['name']}，配米饭。" + schedule_text.CONFIRM
    assert run["result"]["message"].startswith(f"排好了明天午饭：{dish['name']}，配米饭。要买")


@pytest.mark.parametrize("message,wanted,days,slots", [
    ("明天和后天吃什么，帮我排好", {"days": ["明天", "后天"]}, (1, 2), ["dinner"]),
    ("明天和后天的早饭排一下", {"days": ["明天", "后天"]}, (1, 2), ["breakfast"]),
    ("明天三餐帮我排", {"days": ["明天三餐"]}, (1,), ["breakfast", "lunch", "dinner"]),
    ("排五顿晚饭", {"count": 5, "meals": ["晚饭"]}, (0, 1, 2, 3, 4), ["dinner"]),
    ("帮我排几顿晚饭", {"meals": ["晚餐"]}, (0, 1, 2), ["dinner"]),
    ("接下来两天排四顿", {"days": ["两天"], "count": 4}, (0, 1), ["lunch", "dinner"]),
    ("三天的晚饭", {"days": "三天的晚饭"}, (0, 1, 2), ["dinner"]),
])
def test_meals_nobody_spelled_out(chat, message, wanted, days, slots):
    draft, _ = chat.plan(message, wanted=[wanted])
    assert when(draft) == [(chat.home.day(n).isoformat(), slot) for n in days for slot in slots]


def test_dinner_is_an_assumption_and_said_so(chat):
    _, result = chat.plan("明天帮我安排一下", wanted=[{"days": ["明天"]}])
    assert "没说哪一餐，先按晚饭排的" in result["reason"]


def test_without_any_day_the_user_is_asked_once(chat):
    run = chat.say("帮我规划一下吃饭", call("plan_meals", {"wanted": [{}]}))
    assert run["result"]["message"] == agent_schedule.WHICH_DAYS
    run = chat.say("晚饭帮我安排", call("plan_meals", {"wanted": [{"meals": ["晚餐"]}]}))
    assert run["result"]["message"].startswith("晚饭安排哪几天的？")


def test_a_day_nobody_can_place_goes_back_to_the_model_first(chat):
    run = chat.say("元旦假期帮我安排晚饭", call("plan_meals", {"wanted": [{"days": ["元旦假期"], "meals": ["晚餐"]}]}),
                   call("plan_meals", {"wanted": [{"days": ["明天"], "meals": ["晚餐"]}]}))
    told = [m for m in run["messages"] if m["role"] == "tool"][0]["content"]
    assert "看不出是哪几天" in told and "元旦假期" in told
    assert "schedule" in run["events"][1]["result"]


# --- as many meals as it takes


def test_food_about_to_expire_decides_how_many_meals_there_are(chat):
    chat.home.stock("番茄", 200, days=1)
    chat.home.stock("鸡蛋", 2, days=2)
    chat.home.stock("西兰花", 300, days=2)
    draft, result = chat.plan("冰箱里的菜快坏了，帮我排几顿用掉", prefer="先用掉快到期的")
    used = {line["name"] for meal in draft["meals"] for dish in meal["dishes"] for line in dish["due"]}
    assert used == {"番茄", "鸡蛋", "西兰花"} and len(draft["meals"]) == 2
    assert result["message"].startswith("排好了2顿。家里的食材就够，不用买菜。")


def test_what_no_dish_can_use_is_said(chat):
    chat.home.stock("番茄", 200, days=1)
    chat.home.stock("鸡蛋", 2, days=2)
    chat.home.stock("鲈鱼", 700, days=1)
    chat.home.delete("清蒸鲈鱼")
    _, result = chat.plan("冰箱里的菜快坏了，帮我排几顿用掉", prefer="先用掉快到期的")
    assert "鲈鱼也快到期了，没有菜能用上" in result["reason"]


# --- changing it


def test_a_follow_up_touches_only_the_meal_it_is_about(chat):
    first, _ = chat.plan("接下来四天的晚饭", wanted=[{"days": ["四天"], "meals": ["晚餐"]}])
    second, result = chat.plan("后天换成面", wanted=[{"days": ["后天"], "uses": ["面"]}])
    assert [meal["change"] for meal in second["meals"]] == ["kept", "kept", "changed", "kept"]
    noodles = names(second)[2]
    assert "面" in noodles and result["reason"].startswith(f"改好了：后天晚饭换成{noodles}，其他3顿没动。")
    third, result = chat.plan("明天不在家，不做了", skip=["明天"])
    assert when(third) == expected(chat, 0, 2, 3) and names(third) == [names(second)[n] for n in (0, 2, 3)]
    assert "取消了明天晚饭" in result["reason"]
    fourth, _ = chat.plan("大后天多一个人", wanted=[{"days": ["大后天"], "people": 2}])
    assert [meal["servings"] for meal in fourth["meals"]] == [1, 1, 2]
    assert names(fourth)[:2] == names(third)[:2] and names(first)[0] == names(fourth)[0]


def test_a_lower_budget_changes_as_little_as_it_has_to(chat):
    for name, price in (("猪里脊", 20), ("青椒", 4), ("大白菜", 3), ("黄瓜", 3)):
        chat.home.quote(name, 500, price)
    for name in set(chat.home.dishes) - {"青椒肉丝", "醋溜白菜", "拍黄瓜"}:
        chat.home.delete(name)
    first, _ = chat.plan("接下来两天的晚饭，明天吃青椒肉丝", wanted=[
        {"days": ["今天"], "meals": ["晚餐"], "uses": ["醋溜白菜"]}, {"days": ["明天"], "meals": ["晚餐"], "uses": ["青椒肉丝"]}])
    assert names(first) == ["醋溜白菜", "青椒肉丝"]
    second, result = chat.plan("预算降到10块", budget=10)
    assert names(second) == ["醋溜白菜", "拍黄瓜"] and "约6元，在10元预算内" in result["message"]
    run = chat.say("预算降到1块", call("plan_meals", {"budget": 1}))
    assert run["result"]["message"].startswith("1元排不下这2顿，最省的排法也要买3元的菜")
    # A refusal leaves the draft as it was, and the limit can be dropped again.
    third, _ = chat.plan("那算了，不限预算", no_budget=True)
    assert names(third) == names(second) and third["budget"] is None


def test_a_budget_for_each_meal_is_added_up_and_said(chat):
    draft, result = chat.plan("明后天的晚饭，每顿不超过15块", budget=15, budget_for="每顿",
                              wanted=[{"days": ["明后天"], "meals": ["晚餐"]}])
    assert draft["budget"] == "30.00" and "每顿15元，按一共30元算的" in result["reason"]


def test_a_day_with_several_meals_is_asked_about(chat):
    chat.plan("明天三餐", wanted=[{"days": ["明天三餐"]}])
    run = chat.say("明天那顿换一个", call("plan_meals", {"wanted": [{"days": ["明天"], "another": True}]}))
    assert run["result"]["message"] == "明天排了早饭、午饭、晚饭，要换哪一顿？"
    draft, _ = chat.plan("晚饭", wanted=[{"days": ["明天晚饭"], "another": True}])
    assert [meal["change"] for meal in draft["meals"]] == ["kept", "kept", "changed"]


def test_starting_over_forgets_the_dishes_there_were(chat):
    first, _ = chat.plan("接下来三天的晚饭", wanted=[{"days": ["三天"], "meals": ["晚餐"]}])
    second, _ = chat.plan("都不喜欢，全部重排", start_over=True)
    assert when(second) == when(first) and not set(names(first)) & set(names(second))


def test_conditions_of_the_conversation_hold_for_new_meals(chat):
    chat.say("今天两个人，20分钟以内", call("recommend_meal", {"servings": 2, "max_minutes": 20}),
             {"content": "可以做番茄炒蛋。"})
    draft, result = chat.plan("明后天的晚饭也排上", wanted=[{"days": ["明后天"], "meals": ["晚餐"]}])
    assert {meal["servings"] for meal in draft["meals"]} == {2}
    assert all(dish["minutes"] <= 20 for meal in draft["meals"] for dish in meal["dishes"])
    assert "按前面说的2人份、最多20分钟排的" in result["reason"]


def test_a_time_limit_the_user_never_spoke_of_is_not_used(chat):
    draft, _ = chat.plan("明天的晚饭", wanted=[{"days": ["明天"], "meals": ["晚餐"], "max_minutes": 5}])
    assert draft["meals"][0]["conditions"]["max_minutes"] is None


# --- wishes that no food can tell


def test_the_model_picks_what_is_light_and_the_program_arranges_it(chat):
    wanted = {"days": ["三天"], "meals": ["晚餐"], "wish": "清淡"}
    light = ["清蒸鲈鱼", "白灼虾", "蒸蛋羹", "白菜豆腐汤", "满汉全席"]
    run = chat.say("接下来三天晚饭要清淡点", call("plan_meals", {"wanted": [wanted]}),
                   call("plan_meals", {"wanted": [{**wanted, "fitting": light}]}))
    listed = json.loads([m for m in run["messages"] if m["role"] == "tool"][0]["content"])
    assert "fitting" in listed["说明"] and any(row.startswith("清蒸鲈鱼（") for row in listed["候选"][0]["菜"])
    draft = run["events"][1]["result"]["schedule"]
    assert set(names(draft)) <= set(light) and len(set(names(draft))) == 3 and not draft["notes"]


def test_too_few_fitting_dishes_are_not_hidden(chat):
    chat.say("后面三天晚饭要适合减脂", call("plan_meals", {"wanted": [
        {"days": ["三天"], "meals": ["晚餐"], "wish": "减脂", "fitting": ["没有这道"]}]}),
        call("plan_meals", {"wanted": [{"days": ["三天"], "meals": ["晚餐"], "wish": "减脂"}]}))
    assert "没挑出符合“减脂”的菜，先按库存排的" in chat.session["result"]["reason"]


# --- keeping it, and what the assistant knows afterwards


def test_only_the_user_keeps_a_draft_and_an_old_one_cannot_overwrite_a_newer(chat):
    draft, _ = chat.plan("今明两天的晚饭", wanted=[{"days": ["今明两天"], "meals": ["晚餐"]}])
    shown, result = chat.plan("就这么定", **{})
    assert shown == draft and result["reason"].startswith("现在排的是2顿。")
    kept = chat.keep(draft)
    assert names(kept) == names(draft)
    assert chat.keep(draft, 409)["error"]["code"] == "SCHEDULE_CONFLICT"
    # From now on the saved arrangement is what a change starts from.
    changed, _ = chat.plan("明天换一道", wanted=[{"days": ["明天"], "another": True}])
    assert changed["base_version"] == 1 and [meal["change"] for meal in changed["meals"]] == ["kept", "changed"]


def test_the_page_and_the_conversation_share_one_arrangement(chat):
    draft, _ = chat.plan("今明两天的晚饭", wanted=[{"days": ["今明两天"], "meals": ["晚餐"]}])
    chat.home.plain("红烧肉", "拍黄瓜")
    changed, _ = chat.plan("明天换成面", wanted=[{"days": ["明天"], "uses": ["面"]}])
    assert names(changed)[0] == "红烧肉" and changed["base_version"] == 1, "the draft was overtaken by the page"


def test_the_model_knows_that_something_is_arranged_and_can_look_it_up(chat):
    def situation():
        return chat.model.messages[1]["content"]

    chat.say("你好", {"content": "你好，想吃点什么？"})
    assert "安排" not in situation()
    draft, _ = chat.plan("今明两天的晚饭", wanted=[{"days": ["今明两天"], "meals": ["晚餐"]}])
    run = chat.say("明天吃什么来着", call("get_meal_plan", {}), {"content": f"明天晚饭是{names(draft)[1]}，还没有确认。"})
    assert "用户还没确认的安排：今天晚饭到明天晚饭共2顿" in situation()
    told = json.loads([m for m in run["messages"] if m["role"] == "tool"][0]["content"])
    assert names(draft)[1] in told["还没确认的安排"][1] and "已保存的安排" not in told
    chat.keep(draft)
    chat.say("还要买什么", call("get_meal_plan", {}), {"content": "看上面的清单。"})
    assert "用户已经定下的安排" in situation()
    assert chat.session["events"][0]["result"]["schedule"]["version"] == 1


def test_a_draft_belongs_to_its_user_and_its_conversation(chat, client, monkeypatch):
    chat.plan("今明两天的晚饭", wanted=[{"days": ["今明两天"], "meals": ["晚餐"]}])
    fresh = Chat(chat.home)
    run = fresh.say("换一道", call("plan_meals", {"wanted": [{"another": True}]}))
    assert run["result"]["message"] == agent_schedule.WHICH_DAYS
    neighbour = Chat(Home(client, monkeypatch, "neighbour"))
    run = neighbour.say("吃什么来着", call("get_meal_plan", {}), {"content": "还没有安排。"})
    assert run["events"][0]["result"]["schedule"]["meals"] == []


def test_the_draft_is_found_behind_a_few_other_questions(chat):
    draft, _ = chat.plan("今明两天的晚饭", wanted=[{"days": ["今明两天"], "meals": ["晚餐"]}])
    for _ in range(3):
        chat.say("谢谢", {"content": "不客气。"})
    changed, _ = chat.plan("明天换一道", wanted=[{"days": ["明天"], "another": True}])
    assert names(changed)[0] == names(draft)[0]


def test_every_fact_in_the_reply_is_the_planners(chat):
    chat.home.quote("大白菜", 500, "3.5")
    chat.home.stock("豆腐", 400)
    draft, result = chat.plan("今晚白菜豆腐汤，明晚醋溜白菜", wanted=[
        {"days": ["今晚"], "uses": ["白菜豆腐汤"]}, {"days": ["明晚"], "uses": ["醋溜白菜"]}])
    assert names(draft) == ["白菜豆腐汤", "醋溜白菜"]
    assert result["message"].splitlines() == [
        "排好了2顿。要买1样菜，约3.5元。", "今天晚饭（1人份）：白菜豆腐汤，配米饭",
        "明天晚饭（1人份）：醋溜白菜，配米饭",
        "还没有保存，点「就这么安排」才生效。"]


def test_a_stale_run_is_not_needed_to_read_the_arrangement(chat):
    """The tools keep their results in the run, where the page finds the card to draw."""
    chat.plan("今晚吃什么都行，排一顿晚饭", wanted=[{"days": ["今晚"]}])
    with chat.home.client.app.state.sessions() as db:
        logged = db.scalars(select(agent.ToolExecution).where(agent.ToolExecution.tool == "plan_meals")).one()
        assert logged.result["schedule"]["meals"] and logged.arguments == {"wanted": [{"days": ["今晚"]}]}
