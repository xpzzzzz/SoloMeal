"""Arranging several meals: one stock and one budget for all of them, and what becomes of a kept
arrangement when a meal is cooked, missed or can no longer be made."""

from datetime import timedelta
from decimal import Decimal

import pytest
from app.core import clock
from app.models.food import CookingRecord
from app.models.shopping import ShoppingList
from app.services import schedule
from app.services.schedule import CannotArrange, Want
from sqlalchemy import select
from test_identity import account, auth
from test_starter_recipes import newcomer


class Home:
    """A kitchen with the starter dishes, seen at ten in the morning in China."""

    def __init__(self, client, monkeypatch, name="arranger"):
        self.client, self.patch = client, monkeypatch
        self.at(10)
        self.h = newcomer(client, name)
        self.user = self.get("me")["id"]
        self.foods = {item["name"]: item for item in self.get("ingredients")}
        self.dishes = {item["name"]: item for item in self.get("recipes")}
        self.calls = 0

    def at(self, hour, days=0):
        # Records are stamped by the real clock, so the story starts on the real day in China.
        moment = clock.datetime.now(clock.SHANGHAI).replace(hour=hour, minute=0, second=0, microsecond=0)
        moment += timedelta(days=days)
        self.patch.setattr(clock, "utc_now", lambda: moment.astimezone(clock.timezone.utc))
        self.now, self.today = moment, moment.date()

    def get(self, path):
        response = self.client.get(f"/api/v1/{path}", headers=self.h)
        assert response.status_code == 200, response.text
        return response.json()

    def post(self, path, body, status=None, key=None):
        self.calls += 1
        response = self.client.post(f"/api/v1/{path}", json=body, headers={
            **self.h, "Idempotency-Key": key or f"schedule-{self.calls:04}"})
        assert response.status_code == (status or response.status_code) and (status or response.status_code < 300), (
            response.text)
        return response.json()

    def stock(self, name, quantity, days=None):
        food = self.foods[name]
        due = {} if days is None else {
            "expires_on": (self.today + timedelta(days=days)).isoformat(), "expiry_source": "user"}
        return self.post("inventory", {
            "ingredient_id": food["id"], "quantity": str(quantity), "unit": food["unit"], **due})

    def quote(self, name, quantity, price):
        self.post("quotes", {
            "ingredient_id": self.foods[name]["id"], "package_quantity": str(quantity), "package_price": str(price),
            "source": "超市", "observed_on": self.today.isoformat(), "expected_version": 0})

    def day(self, days):
        return self.today + timedelta(days=days)

    def dinners(self, *days):
        return [(self.day(n), "dinner") for n in days]

    def arrange(self, *wants, **options):
        with self.client.app.state.sessions() as db:
            return schedule.arrange(db, self.user, self.now, wants=wants, **options)

    def body(self, draft, version=0, **more):
        return {"expected_version": version, "budget": draft.get("budget"), "prefer": draft.get("prefer"), "meals": [
            {"date": meal["date"], "slot": meal["slot"], "servings": meal["servings"], "conditions": meal["conditions"],
             "recipe_ids": [dish["recipe_id"] for dish in meal["dishes"]]} for meal in draft["meals"]], **more}

    def plain(self, *names, start=0, version=0, **more):
        """Keep exactly these dinners."""
        return self.post("schedule", {"expected_version": version, "meals": [
            {"date": self.day(start + n).isoformat(), "slot": "dinner", "servings": 1,
             "recipe_ids": [self.dishes[name]["id"]]} for n, name in enumerate(names)], **more})

    def cook(self, name, status=201):
        return self.post("cooking", {"recipe_id": self.dishes[name]["id"], "servings": 1,
                                     "expected_recipe_version": self.dishes[name]["version"],
                                     "already_cooked": True}, status)

    def delete(self, name):
        dish = self.dishes[name]
        response = self.client.request("DELETE", f"/api/v1/recipes/{dish['id']}", json={
            "expected_version": dish["version"]}, headers={**self.h, "Idempotency-Key": "delete-" + dish["id"]})
        assert response.status_code == 200, response.text


@pytest.fixture
def home(client, monkeypatch):
    return Home(client, monkeypatch)


def names(draft):
    return [dish["name"] for meal in draft["meals"] for dish in meal["dishes"]]


def states(view):
    return [dish["state"] for meal in view["meals"] for dish in meal["dishes"]]


# --- finding the dishes


def test_one_stock_is_shared_by_all_the_meals(home):
    home.stock("番茄", 200)
    home.stock("鸡蛋", 2)
    draft = home.arrange(Want(home.dinners(0, 1), uses=("番茄",), every=True))
    first, second = (meal["dishes"][0] for meal in draft["meals"])
    # The tomatoes are there once: whichever meal comes second has to buy them.
    lacking = [line["name"] for dish in (first, second) for line in dish["short"]]
    assert lacking.count("番茄") == 1
    line = next(line for line in draft["shopping"]["lines"] if line["name"] == "番茄")
    assert Decimal(line["required_quantity"]) - Decimal(line["missing_quantity"]) == 200
    assert len(line["contributions"]) == 2


def test_food_is_used_before_it_expires_and_not_after(home):
    home.stock("西兰花", 300, days=1)
    draft = home.arrange(Want(home.dinners(0, 1, 2, 3)))
    using = [meal["date"] for meal in draft["meals"] for dish in meal["dishes"]
             if any(line["name"] == "西兰花" for line in dish["due"])]
    assert using and max(using) <= home.day(1).isoformat()
    late = home.arrange(Want(home.dinners(2), uses=("西兰花",)))
    assert "西兰花" in [line["name"] for line in late["meals"][0]["dishes"][0]["short"]]


def test_a_week_does_not_repeat_a_dish_and_fits_the_budget(home):
    for name, quantity, price in (("大白菜", 500, 3), ("豆腐", 400, 4), ("鸡蛋", 10, 12), ("番茄", 500, 5),
                                  ("土豆", 500, 3), ("黄瓜", 300, 3), ("茄子", 500, 5), ("猪肉末", 300, 12)):
        home.quote(name, quantity, price)
    draft = home.arrange(Want(home.dinners(*range(7))), budget=Decimal(30))
    assert len(set(names(draft))) == 7
    assert Decimal(draft["shopping"]["known_purchase_cost"]) <= 30
    paid = [line for line in draft["shopping"]["lines"] if line["packages"]]
    assert sum(Decimal(line["estimated_cost"]) for line in paid) == Decimal(draft["shopping"]["known_purchase_cost"])


def test_a_budget_that_cannot_work_says_what_it_would_take(home):
    for name in set(home.dishes) - {"清蒸鲈鱼", "红烧鱼块"}:  # Only dishes that have to be bought.
        home.delete(name)
    for name in ("鲈鱼", "草鱼", "葱", "姜"):
        if name in home.foods:
            home.quote(name, 1000, 20)
    with pytest.raises(CannotArrange) as refused:
        home.arrange(Want(home.dinners(0)), budget=Decimal(5))
    assert refused.value.why.startswith("5元排不下这1顿，最省的排法也要买") and refused.value.why.endswith("？")


def test_every_wish_is_met_or_explained(home):
    fish = home.arrange(Want(home.dinners(0, 1, 2), uses=("鱼",)))
    assert len({"清蒸鲈鱼", "红烧鱼块"} & set(names(fish))) == 1 and not fish["notes"]
    noodles = home.arrange(Want(home.dinners(0, 1), uses=("面",), every=True))
    assert all("面" in name for name in names(noodles))
    hurried = home.arrange(Want(home.dinners(0), uses=("红烧鱼块",), max_minutes=20))
    assert "没排红烧鱼块" in hurried["notes"][0] and "超过20分钟的上限" in hurried["notes"][0]
    unknown = home.arrange(Want(home.dinners(0), uses=("榴莲",)), said=("想吃榴莲",))
    assert unknown["notes"] == ["菜谱里没有用到榴莲的菜"]
    # The model described the food instead of naming one; there is nothing to look for.
    assert home.arrange(Want(home.dinners(0), uses=("快坏的菜",)), said=("把要坏的吃掉",))["notes"] == []


def test_what_makes_the_dish_is_the_first_thing_said_to_be_missing(home):
    draft = home.arrange(Want(home.dinners(0), uses=("宫保鸡丁",)))
    short = [line["name"] for line in draft["meals"][0]["dishes"][0]["short"]]
    assert short[0] == "鸡胸肉" and short.index("葱") > short.index("花生"), short


def test_a_table_for_three_gets_dishes_with_and_without_meat(home):
    draft = home.arrange(Want(home.dinners(1), servings=3, dishes=3))
    meal = draft["meals"][0]
    assert meal["servings"] == 3 and len({dish["recipe_id"] for dish in meal["dishes"]}) == 3
    meat = [any(schedule.meant("荤", "", [food]) for food in dish["foods"]) for dish in meal["dishes"]]
    assert True in meat and False in meat
    limited = home.arrange(Want(home.dinners(1), dishes=2, max_minutes=30))
    assert sum(dish["minutes"] for dish in limited["meals"][0]["dishes"]) <= 30


def test_breakfast_looks_like_breakfast(home):
    draft = home.arrange(Want([(home.day(n), "breakfast") for n in (1, 2, 3)]))
    assert all(any(word in name for word in ("粥", "蛋", "面", "饼")) for name in names(draft))


def test_saved_exclusions_hold_for_every_meal(home):
    home.client.put("/api/v1/me/preferences", headers=home.h, json={
        "equipment": ["炒锅", "煮锅", "蒸锅", "电饭锅"], "excluded_ingredients": ["海鲜"]})
    draft = home.arrange(Want(home.dinners(*range(5))), Want(home.dinners(0), uses=("鱼",)))
    assert not {"清蒸鲈鱼", "红烧鱼块", "白灼虾", "西兰花炒虾仁", "辣炒花蛤"} & set(names(draft))
    assert "没排鱼" in draft["notes"][0]


def test_nothing_possible_is_a_question_and_not_an_empty_plan(home):
    with pytest.raises(CannotArrange) as refused:
        home.arrange(Want(home.dinners(0), max_minutes=1))
    assert "今天晚饭没有能做的菜" in refused.value.why and "超过1分钟" in refused.value.why


def test_a_change_leaves_the_other_meals_alone(home):
    home.stock("鸡蛋", 4)
    draft = home.arrange(Want(home.dinners(0, 1, 2, 3)))
    base = schedule.from_draft(draft)
    changed = home.arrange(Want(home.dinners(2), uses=("面",)), base=base)
    assert [meal["change"] for meal in changed["meals"]] == ["kept", "kept", "changed", "kept"]
    assert "面" in changed["meals"][2]["dishes"][0]["name"]
    assert changed["meals"][2]["was"] == [names(draft)[2]]
    other = home.arrange(Want(home.dinners(1), other=True), base=base)
    assert names(other)[1] != names(draft)[1] and names(other)[0::2] == names(draft)[0::2]
    without = home.arrange(base=base, cancelled=home.dinners(1))
    assert [meal["change"] for meal in without["meals"]] == ["kept"] * 3
    assert without["removed"] == [{"date": home.day(1).isoformat(), "slot": "dinner", "names": [names(draft)[1]]}]


def test_filling_a_week_keeps_what_is_arranged_already(home):
    base = schedule.from_draft(home.arrange(Want(home.dinners(1), uses=("青椒肉丝",))))
    full = home.arrange(Want(home.dinners(0, 1, 2)), base=base)
    assert [meal["change"] for meal in full["meals"]] == ["new", "kept", "new"]
    assert names(full)[1] == "青椒肉丝"


# --- keeping an arrangement


def test_an_arrangement_is_kept_once_and_only_from_the_version_on_the_page(home):
    draft = home.arrange(Want(home.dinners(0, 1)))
    empty = home.get("schedule")
    assert (empty["version"], empty["meals"]) == (0, [])
    body = home.body(draft)
    kept = home.post("schedule", body, key="keep-it-once")
    assert kept["version"] == 1 and names(kept) == names(draft)
    assert home.post("schedule", body, key="keep-it-once") == kept
    assert home.post("schedule", body, 409)["error"]["code"] == "SCHEDULE_CONFLICT"
    assert names(home.get("schedule")) == names(draft)
    # Nothing was taken from the stock and nothing is reserved.
    assert home.get("inventory") == []


def test_only_real_days_and_own_dishes_can_be_kept(home):
    draft = home.arrange(Want(home.dinners(0)))
    body = home.body(draft)
    for days in (-1, 14):
        moved = {**body, "meals": [{**body["meals"][0], "date": home.day(days).isoformat()}]}
        assert home.post("schedule", moved, 422)["error"]["code"] == "SCHEDULE_DATE"
    home.post("schedule", body, 200)
    twice = {**body, "expected_version": 1, "meals": body["meals"] * 2}
    home.post("schedule", twice, 422)
    _, token = account(home.client, "neighbour")
    other = {**auth(token), "Idempotency-Key": "not-my-dish"}
    assert home.client.post("/api/v1/schedule", json=body, headers=other).json()["error"]["code"] == "SCHEDULE_STALE"
    assert home.client.get("/api/v1/schedule", headers=auth(token)).json()["meals"] == []


def test_a_cooked_meal_is_done_and_an_undone_one_is_not(home):
    home.stock("番茄", 500)
    home.stock("鸡蛋", 6)
    home.plain("番茄炒蛋", "番茄鸡蛋汤")
    record = home.cook("番茄炒蛋")
    assert states(home.get("schedule")) == ["done", "ready"]
    home.post(f"cooking/{record['id']}/undo", {"expected_version": record["version"]} if "version" in record else {})
    assert states(home.get("schedule")) == ["ready", "ready"]


def test_what_was_cooked_before_the_arrangement_does_not_count(home):
    home.stock("番茄", 500)
    home.stock("鸡蛋", 6)
    record = home.cook("番茄炒蛋")
    with home.client.app.state.sessions() as db:
        db.get(CookingRecord, record["id"]).created_at -= timedelta(seconds=5)
        db.commit()
    home.plain("番茄炒蛋")
    assert states(home.get("schedule")) == ["ready"]


def test_food_that_is_gone_shows_and_can_be_repaired(home):
    batch = home.stock("鲈鱼", 700)
    home.stock("葱", 100)
    home.stock("番茄", 400)
    home.stock("鸡蛋", 4)
    kept = home.plain("清蒸鲈鱼", "番茄炒蛋")
    assert states(kept) == ["ready", "ready"]
    home.post(f"inventory/{batch['id']}/archive", {"expected_version": batch["version"], "archived": True})
    changed = home.get("schedule")
    assert states(changed) == ["short", "ready"]
    assert [meal["dishes"][0].get("changed") for meal in changed["meals"]] == [True, False]
    repaired = home.post("schedule/preview", {"change": {"type": "repair"}})
    assert [meal["change"] for meal in repaired["meals"]] == ["changed", "kept"]
    assert names(home.get("schedule")) == ["清蒸鲈鱼", "番茄炒蛋"], "a preview changes nothing"


def test_a_shortage_known_from_the_start_is_no_surprise(home):
    kept = home.plain("清蒸鲈鱼")
    assert states(kept) == ["short"] and kept["meals"][0]["dishes"][0]["changed"] is False


def test_a_deleted_dish_and_a_new_dislike_show_up(home):
    home.plain("清蒸鲈鱼", "红烧肉", "番茄炒蛋")
    home.client.put("/api/v1/me/preferences", headers=home.h, json={
        "equipment": ["炒锅", "煮锅", "蒸锅", "电饭锅"], "excluded_ingredients": ["鱼"]})
    home.delete("红烧肉")
    view = home.get("schedule")
    assert states(view)[:2] == ["refused", "gone"] and view["meals"][1]["dishes"][0]["name"] == "红烧肉"
    repaired = home.post("schedule/preview", {"change": {"type": "repair"}})
    assert repaired["meals"][2]["change"] == "kept" and not {"清蒸鲈鱼", "红烧肉", "红烧鱼块"} & set(names(repaired))


def test_a_missed_meal_moves_on_with_everything_after_it(home):
    home.plain("番茄炒蛋", "红烧肉", "拍黄瓜")
    home.at(10, days=1)
    view = home.get("schedule")
    assert states(view)[0] == "missed" and len(view["meals"]) == 3
    moved = home.post("schedule/preview", {"change": {"type": "postpone"}})
    assert [(meal["date"], meal["dishes"][0]["name"]) for meal in moved["meals"]] == [
        (home.day(0).isoformat(), "番茄炒蛋"), (home.day(1).isoformat(), "红烧肉"), (home.day(2).isoformat(), "拍黄瓜")]
    assert moved["clear_missed"] is True
    kept = home.post("schedule", home.body(moved, 1, clear_missed=True))
    assert "missed" not in states(kept) and len(kept["meals"]) == 3


def test_a_missed_meal_can_be_dropped_and_is_forgotten_after_two_days(home):
    home.plain("番茄炒蛋", "红烧肉")
    home.at(10, days=1)
    coming = home.get("schedule")["meals"][1]
    body = {"expected_version": 1, "meals": [{
        "date": coming["date"], "slot": "dinner", "servings": 1, "recipe_ids": [coming["dishes"][0]["recipe_id"]]}]}
    # Another change does not decide about the missed meal by itself.
    assert states(home.post("schedule", body))[0] == "missed"
    assert "missed" not in states(home.post("schedule", {**body, "expected_version": 2, "clear_missed": True}))
    home.at(10, days=4)
    assert home.get("schedule")["meals"] == []


def test_swapping_does_not_bring_back_what_was_turned_down(home):
    home.plain("番茄炒蛋", "红烧肉")
    seen, change = [home.dishes["番茄炒蛋"]["id"]], {"type": "swap", "date": home.today.isoformat(), "slot": "dinner", "index": 0}
    current = None
    for _ in range(3):
        body = {"change": {**change, "avoid": seen}, **({"current": current} if current else {})}
        draft = home.post("schedule/preview", body)
        dish = draft["meals"][0]["dishes"][0]
        assert dish["recipe_id"] not in seen and draft["meals"][1]["dishes"][0]["name"] == "红烧肉"
        seen.append(dish["recipe_id"])
        current = {key: value for key, value in home.body(draft).items() if key != "expected_version"}
    gone = {**change, "date": home.day(5).isoformat()}
    assert home.post("schedule/preview", {"change": gone}, 409)["error"]["code"] == "SCHEDULE_CONFLICT"


def test_one_dish_of_a_meal_is_swapped_and_the_other_stays(home):
    draft = home.arrange(Want(home.dinners(0), dishes=2))
    home.post("schedule", home.body(draft))
    swapped = home.post("schedule/preview", {
        "change": {"type": "swap", "date": home.today.isoformat(), "slot": "dinner", "index": 1}})
    assert names(swapped)[0] == names(draft)[0] and names(swapped)[1] != names(draft)[1]


# --- shopping for it


def test_one_list_for_all_the_meals_and_what_it_cost_counts_against_the_budget(home):
    home.quote("大白菜", 500, 4)
    kept = home.plain("醋溜白菜", "白菜豆腐汤", budget="50", budget_from_now=True)
    cabbage = next(line for line in kept["shopping"]["lines"] if line["name"] == "大白菜")
    assert (cabbage["packages"], Decimal(cabbage["missing_quantity"])) == (1, 500), "one head serves both meals"
    made = home.post("schedule/shopping", {"expected_version": 1})
    assert {item["name"] for item in made["items"]} >= {"大白菜", "豆腐"}
    again = home.post("schedule/shopping", {"expected_version": 1})
    assert again["id"] == made["id"] and home.get("schedule")["shopping_list_id"] == made["id"]
    assert home.post("schedule/shopping", {"expected_version": 7}, 409)["error"]["code"] == "SCHEDULE_CONFLICT"
    with home.client.app.state.sessions() as db:
        row = db.get(ShoppingList, made["id"])
        row.status, row.items = "completed", [{**item, "actual_cost": "6.00"} for item in row.items]
        db.commit()
    assert Decimal(home.get("schedule")["spent"]) == 6 * len(made["items"])


def test_a_changed_arrangement_replaces_its_open_list(home):
    home.plain("红烧肉")
    first = home.post("schedule/shopping", {"expected_version": 1})
    home.plain("清蒸鲈鱼", version=1)
    second = home.post("schedule/shopping", {"expected_version": 2})
    assert first["id"] != second["id"]
    with home.client.app.state.sessions() as db:
        rows = {row.id: row.status for row in db.scalars(select(ShoppingList))}
    assert rows == {first["id"]: "cancelled", second["id"]: "draft"}


def test_nothing_to_buy_makes_no_list(home):
    home.stock("番茄", 500)
    home.stock("鸡蛋", 6)
    home.plain("番茄炒蛋")
    assert home.post("schedule/shopping", {"expected_version": 1}, 409)["error"]["code"] == "NO_SHOPPING_NEEDED"
