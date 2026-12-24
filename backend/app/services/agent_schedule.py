"""From the user's wishes for the coming meals, as the assistant's model copied them, to a draft.

The model says which words belong together. Which dates they are, how many meals that makes, what
holds for a meal nobody said much about, and when only the user can go on, is settled here; the
dishes are found by schedule.arrange. Nothing is written: the draft waits on the page for the user."""

import re
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from ..core.clock import shanghai_now
from ..models.agent import AgentRun, ToolExecution
from ..schemas.agent_tools import MealsWanted
from . import schedule
from .agent_tools import TIMED, Ask
from .day_words import HORIZON, NAMES, SLOT_WORDS, SLOTS, is_open, meals, read
from .food import normalize
from .food_names import recipe_labels
from .model_view import settled
from .spoken import plain

MEALS = {"早餐": "breakfast", "午餐": "lunch", "晚餐": "dinner"}
# 帮我排几顿: a number of meals the user leaves open.
SOME = re.compile(r"[几多]\s*[顿餐天]")
A_FEW = 3
# How many meals are tried for using up what is about to expire.
MOST_TO_USE_UP = 5
USE_UP = "先用掉快到期的"
CHOICES = 40
EARLIER_RUNS = 10
WHICH_DAYS = "安排哪几天、哪几餐？比如“明天中午”“这周工作日的晚饭”，人数、预算、想吃什么也可以一起说。"


def last_draft(db, run, events):
    """The arrangement this conversation has worked out last, confirmed or not; None without one."""
    if not run.session_id or not db.scalar(select(ToolExecution.id).join(AgentRun, AgentRun.id == ToolExecution.run_id).where(
            AgentRun.session_id == run.session_id, AgentRun.user_id == run.user_id,
            ToolExecution.tool == "plan_meals").limit(1)):
        return None
    for _ in range(EARLIER_RUNS):
        found = next((event.result["schedule"] for event in reversed(events)
                      if event.tool == "plan_meals" and "schedule" in event.result), None)
        if found:
            return found
        earlier = (run.context_summary or {}).get("source_run_id")
        run = earlier and db.scalar(select(AgentRun).where(AgentRun.id == earlier, AgentRun.user_id == run.user_id))
        if not run:
            return None
        events = db.scalars(select(ToolExecution).where(
            ToolExecution.run_id == run.id, ToolExecution.user_id == run.user_id).order_by(ToolExecution.step)).all()
    return None


def current(db, user_id, draft, now):
    """(the draft while it still belongs to what is saved, the saved row, the meals to go on from)."""
    row = schedule.load(db, user_id)
    if draft and draft["base_version"] == schedule.version(row):
        return draft, row, [meal for meal in schedule.from_draft(draft) if meal.day >= now.date()]
    return None, row, schedule.split(db, user_id, row, now.date())[0]


def plan(db, user_id, body, *, conditions, said, draft=None, listed=False):
    """{"schedule": draft} or, for a wish that no food can tell, {"choices": ...} to pick from.

    `conditions` are those of the conversation, `said` what the user wrote in it, `draft` its last
    arrangement and `listed` whether this run has already shown the model the dishes to pick from."""
    now = shanghai_now()
    draft, row, base = current(db, user_id, draft, now)
    changes = body.model_dump(exclude_defaults=True)
    if not changes or changes == {"budget_for": body.budget_for}:
        if draft:
            return {"schedule": draft, "again": True}
        raise Ask(WHICH_DAYS)
    heard = said[-1] if said else ""
    words = _Words(now, heard, base, len(body.wanted) < 2)
    skipped = words.skipped(body.skip)
    before, notes = base, words.notes
    dishes = schedule.Dishes(db, user_id, body.prefer)
    wants = []
    for group in body.wanted or _everything(body):
        keys = [key for key in words.keys(group, body) if key not in skipped]
        if not keys and not skipped:
            raise Ask("这几顿的时间都已经过了。要安排哪一天的？")
        wants.append(schedule.Want(
            keys, servings=group.people, dishes=group.dishes, uses=tuple(group.uses), every=group.every_meal,
            excluded=tuple(group.excluded), equipment=body.equipment,
            max_minutes=group.max_minutes if TIMED.search("".join(said)) else None,
            other=group.another, review=bool(body.prefer), wish=group.wish or ""))
    if body.start_over:
        old = frozenset(one for meal in base for one in meal.dishes)
        base, wants = [], [replace(want, avoid=want.avoid | old) for want in wants]
    wishes = [(group, want) for group, want in zip(body.wanted, wants) if group.wish]
    for group, want in wishes:
        want.fitting = _fitting(group, want, dishes, conditions)
    if not listed and any(not want.fitting for _, want in wishes):
        return {"choices": [_choices(group, want, dishes, conditions) for group, want in wishes]}
    for group, want in wishes:
        if not want.fitting:  # The model had the list and found nothing in it.
            notes.append(f"没挑出符合“{want.wish}”的菜，先按库存排的")
            want.wish = ""
    keys = {meal.key for meal in base} - skipped | {key for want in wants for key in want.meals}
    if carried := _carried(body, conditions, keys - {meal.key for meal in before}):
        notes.append(f"按前面说的{carried}排的")
    budget, from_now = _budget(body, draft, row, base, keys, notes)
    left = budget if budget is None or from_now else max(Decimal(0), budget - schedule.spent(db, user_id, row))
    prefer = body.prefer or ((draft["prefer"] if draft else row and row.prefer or None) if base else None)
    options = {"base": base, "cancelled": skipped, "budget": left, "prefer": prefer, "before": before,
               "said": said, "defaults": conditions}
    if words.open_ended and body.prefer == USE_UP:
        made = _use_up(db, user_id, now, wants, options)
    else:
        made = schedule.arrange(db, user_id, now, wants=wants, **options)
    if not made["meals"] and not made["removed"]:
        raise Ask(WHICH_DAYS)
    return {"schedule": {
        **made, "notes": [*notes, *made["notes"]], "base_version": schedule.version(row),
        "budget": str(budget) if budget is not None else None, "budget_from_now": from_now,
        "clear_missed": False}}


def _everything(body):
    """One group for a wish that names no meals: 只能用电饭锅了, 少买点东西, 全部重排."""
    return [MealsWanted()] if body.equipment is not None or body.prefer or body.start_over else []


class _Words:
    """The meals that the user's words for days stand for, next to the meals there are."""

    def __init__(self, now, heard, base, alone):
        self.now, self.heard, self.alone = now, normalize(heard), alone
        self.there = {meal.key for meal in base}
        self.notes, self.open_ended = [], False

    def skipped(self, words):
        found = set()
        for word in words:
            said = read(word, self.now.date())
            days = said.days or [self.now.date() + timedelta(days=n) for n in range(said.run or HORIZON)]
            found |= {(day, slot) for day in days for slot in said.slots or SLOTS}
        return found

    def keys(self, group, body):
        today = self.now.date()
        named = tuple(slot for slot in SLOTS if slot in [MEALS[name] for name in group.meals])
        days = []
        for word in group.days:
            said = read(word, today)
            if said.days or said.run:
                days.append(word)
            else:  # 晚饭 is a meal and not a day.
                named = tuple(slot for slot in SLOTS if slot in named or slot in said.slots)
        slots = named or self._heard(days)
        if not days and group.count is None:
            return self._no_days(named or slots, body)
        if group.count is None:
            return self._on(days, slots, group.another)
        return self._first(group.count, days, slots)

    def _heard(self, days):
        """The meals named in the user's own message; with several groups only right after the day."""
        spots = [self.heard] if self.alone else [
            self.heard[at.end():at.end() + 4] for word in days for at in re.finditer(re.escape(normalize(word)), self.heard)]
        return tuple(slot for slot in SLOTS if any(
            words.search(spot) for spot in spots for words, meant in SLOT_WORDS if slot in meant))

    def _usual(self):
        """The meals of a day that the arrangement has already, else dinner."""
        there = tuple(slot for slot in SLOTS if any(slot == key[1] for key in self.there))
        if not there:
            self.notes.append("没说哪一餐，先按晚饭排的")
        return there or ("dinner",)

    def _on(self, days, slots, another):
        found = []
        for word in days:
            if slots or read(word, self.now.date()).slots:
                found += meals([word], slots, self.now)
                continue
            whole = meals([word], SLOTS, self.now)
            there = [key for key in whole if key in self.there]
            if another and len(there) > 1 and len({day for day, _ in whole}) == 1:
                raise Ask(f"{word}排了{'、'.join(NAMES[slot] for _, slot in there)}，要换哪一顿？")
            empty = {day for day, _ in whole} - {day for day, _ in there}
            found += there
            if empty or not whole:
                found += [key for key in meals([word], self._usual(), self.now) if key[0] in empty or not whole]
        return list(dict.fromkeys(sorted(found, key=schedule.order)))

    def _no_days(self, slots, body):
        if self.there:
            there = sorted((key for key in self.there if not slots or key[1] in slots), key=schedule.order)
            if there:
                return there
            return [(day, slot) for day in sorted({day for day, _ in self.there}) for slot in slots
                    if is_open(day, slot, self.now)]  # 午饭也排上: on the days that have a dinner.
        if SOME.search(self.heard) or body.prefer == USE_UP:
            self.open_ended = True
            return self._ahead(slots or ("dinner",), MOST_TO_USE_UP if body.prefer == USE_UP else A_FEW)
        if slots:
            raise Ask(f"{'、'.join(NAMES[slot] for slot in slots)}安排哪几天的？比如“明天”“这周工作日”“三天”。")
        raise Ask(WHICH_DAYS)

    def _ahead(self, slots, count):
        """The next free meals from now on."""
        free = [(day, slot) for day in (self.now.date() + timedelta(days=n) for n in range(HORIZON)) for slot in slots
                if is_open(day, slot, self.now) and (day, slot) not in self.there]
        return free[:count]

    def _first(self, count, days, slots):
        """五顿, or 周末三顿: as many meals of a day as that takes."""
        tries = [slots] if slots else [("dinner",), ("lunch", "dinner"), SLOTS]
        for wanted in tries:
            found = self._ahead(wanted, count) if not days else meals(days, wanted, self.now)
            if len(found) >= count:
                break
        if not slots and wanted == ("dinner",):
            self.notes.append("没说哪一餐，先按晚饭排的")
        if len(found) < count:
            self.notes.append(f"这段时间只剩{len(found)}顿可以排")
        return found[:count]


def _carried(body, conditions, new):
    """What the conversation settled earlier and the new meals now follow, in words."""
    if not new:
        return ""
    said = {name for name, field in (("servings", "people"), ("max_minutes", "max_minutes"))
            if all(getattr(group, field) for group in body.wanted)}
    return settled({name: conditions.get(name) for name in ("servings", "max_minutes", "equipment", "excluded_ingredients")
                    if name not in said and not (name == "equipment" and body.equipment is not None)}).replace("；", "、")


def _budget(body, draft, row, base, keys, notes):
    """(the budget for all the meals, whether it counts from now on)."""
    if body.no_budget:
        return None, False
    if body.budget is None:
        if not base:
            return None, False
        if draft:
            return Decimal(draft["budget"]) if draft["budget"] is not None else None, draft["budget_from_now"]
        return (row.budget if row else None), False
    times = {"一共": 1, "每顿": len(keys), "每天": len({day for day, _ in keys})}[body.budget_for]
    if times > 1:
        notes.append(f"{body.budget_for}{plain(body.budget)}元，按一共{plain(body.budget * times)}元算的")
    return (body.budget * times).quantize(Decimal("0.01")), True


def _use_up(db, user_id, now, wants, options):
    """As many meals as it takes to use what is about to expire, and no more."""
    best = None
    for count in range(1, len(wants[0].meals) + 1):
        made = schedule.arrange(db, user_id, now, wants=[replace(wants[0], meals=wants[0].meals[:count])], **options)
        used = {line["ingredient_id"] for meal in made["meals"] for dish in meal["dishes"] for line in dish["due"]}
        if best is not None and len(used) <= best[0]:
            break
        best = len(used), made
    left = schedule.about_to_expire(db, user_id, now.date(), best[1])
    if left:
        best[1]["notes"].append(f"{'、'.join(left)}也快到期了，没有菜能用上")
    return best[1]


def _for(want, conditions, dishes):
    """The conditions under which the dishes of a wish are looked up."""
    entry = {**schedule.CONDITIONS, **{key: conditions[key] for key in schedule.CONDITIONS if conditions.get(key)}}
    if want.max_minutes:
        entry["max_minutes"] = want.max_minutes
    if want.equipment is not None:
        entry["equipment"] = list(want.equipment)
    entry["excluded_ingredients"] = list(dict.fromkeys([*entry["excluded_ingredients"], *want.excluded]))
    return want.servings or conditions.get("servings") or dishes.preferences.default_servings, entry


def _named(want, dishes, conditions):
    options = dishes.options(*_for(want, conditions, dishes))
    labels = recipe_labels([_Dish(one.id, one.recipe["name"]) for one in options])
    return [(labels[one.id], one) for one in options]


class _Dish:
    def __init__(self, key, name):
        self.id, self.name = key, name


def _fitting(group, want, dishes, conditions):
    chosen = {normalize(name) for name in group.fitting}
    return frozenset(one.id for label, one in _named(want, dishes, conditions)
                     if chosen & {normalize(label), normalize(one.recipe["name"])})


def _choices(group, want, dishes, conditions):
    named = _named(want, dishes, conditions)
    return {"wish": want.wish, "meals": len(want.meals), "total": len(named), "dishes": [
        {"name": label, "minutes": one.minutes, "foods": [
            line["name"] for line in one.recipe["ingredients"] if line["ingredient_id"] in one.foods]}
        for label, one in named[:CHOICES]]}


def arranged(db, user_id, draft):
    """One line on what is arranged, for a model that would otherwise not know; "" without any."""
    now = shanghai_now()
    draft, row, base = current(db, user_id, draft, now)
    if not base:
        return ""
    first, last = (schedule.when(meal.key, now.date()) for meal in (base[0], base[-1]))
    which = first if len(base) == 1 else f"{first}到{last}共{len(base)}顿"
    return f"{'这次对话刚排好、用户还没确认的' if draft else '用户已经定下的'}安排：{which}。"


def report(db, user_id, draft):
    """What get_meal_plan answers: the draft the user has not confirmed yet, or what is saved."""
    draft = current(db, user_id, draft, shanghai_now())[0]
    return {"schedule": schedule.view(db, user_id), **({"unconfirmed": draft} if draft else {})}
