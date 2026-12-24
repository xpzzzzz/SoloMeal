"""The meals of the coming days: arranging them, keeping them, and seeing what became of them.

`arrange` turns wishes into a draft and writes nothing. The page shows the draft and `save` keeps it
once the user agrees, so the assistant never changes an arrangement by itself. `view` holds the kept
meals against today's kitchen: what was cooked, what was missed, and what can no longer be made as
planned."""

from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from pydantic import ValidationError
from sqlalchemy import select

from ..core.clock import day_start, shanghai_day, shanghai_now, shanghai_today
from ..core.errors import AppError
from ..models.food import CookingRecord, Ingredient, InventoryBatch, Recipe, utcnow
from ..models.identity import UserPreference, new_id
from ..models.schedule import MealSchedule
from ..models.shopping import ShoppingList
from ..schemas.agent_tools import PREFERENCES, QUICKEST
from ..schemas.planning import PlanningInput
from ..schemas.schedule import MAX_DISHES
from ..schemas.shopping import PurchaseItem
from . import food, shopping
from .day_words import HORIZON, NAMES, SLOTS, is_open
from .food_names import canonical, covers, excluded_foods, meant
from .meal_planner import (
    BREAKFAST, DUE_DAYS, MORNING_ONLY, Kitchen, Place, account, beside, cheapest, option, rice, solve, take)
from .nutrition import library
from .personal_time import duration_samples, estimate
from .planning import recommend
from .recommendation_reason import because
from .spoken import plain

# A meal that was not cooked is brought up for this long and then forgotten.
MISSED_DAYS = 2
CONDITIONS = {"max_minutes": None, "equipment": None, "excluded_ingredients": []}
# Dry rice for one person. Food that is there already is worth a second dish; a trip to the shop is not.
RICE = 75
NO_RICE = ("米", "大米", "米饭")


class CannotArrange(AppError):
    """No plan meets the wishes. `why` is said to the user, who has to decide what gives."""

    def __init__(self, why):
        super().__init__(409, "SCHEDULE_INFEASIBLE", "These meals cannot be arranged")
        self.why = why


@dataclass
class Meal:
    day: date
    slot: str
    servings: int
    conditions: dict = field(default_factory=lambda: dict(CONDITIONS))
    dishes: list = field(default_factory=list)  # recipe ids
    portion: int = 0  # How many servings each dish is made for; two dishes for two are one of each.

    def __post_init__(self):
        self.portion = self.portion or self.servings

    @property
    def key(self):
        return self.day, self.slot


@dataclass
class Want:
    """What the user wants of some meals. What is None or empty was not mentioned."""

    meals: list
    servings: int | None = None
    dishes: int | None = None
    uses: tuple = ()
    every: bool = False  # `uses` counts for each of the meals instead of once among them.
    excluded: tuple = ()
    max_minutes: int | None = None
    equipment: list | None = None
    other: bool = False  # Something else than what is there now.
    review: bool = False  # Look again at what is there; it may well stay.
    fitting: frozenset = frozenset()  # Recipe ids that suit a wish no food can tell, such as 清淡.
    wish: str = ""
    index: int | None = None  # Only this dish of the meal.
    avoid: frozenset = frozenset()

    def changes(self):
        return bool(self.servings or self.dishes or self.uses or self.excluded or self.max_minutes
                    or self.equipment is not None or self.other or self.review or self.fitting)


@dataclass
class Entry:
    """A meal on its way through `arrange`."""

    meal: Meal
    count: int
    auto: bool = False  # Nobody said how many dishes, so `count` may give way.
    settled: tuple = ()  # Dishes that must stay, by their index.
    open: bool = False
    avoid: frozenset = frozenset()
    wishes: tuple = ()  # (group, word)
    every: bool = False
    fitting: frozenset = frozenset()
    wish: str = ""
    places: list = field(default_factory=list)


def order(key):
    return key[0], SLOTS.index(key[1])


def usual(servings, slot):
    """How many dishes a table of this size has when nobody says."""
    return 1 if slot == "breakfast" else min(servings, MAX_DISHES)


def share(servings, count):
    return -(-servings // count)


def when(key, today):
    """今天晚饭, 周五午饭, 12-31晚饭: the way one says it at the table."""
    day, slot = key
    days = (day - today).days
    named = {0: "今天", 1: "明天", 2: "后天"}.get(days)
    if named is None:
        same_week = 0 < days < 7 - today.weekday()
        named = f"周{'一二三四五六日'[day.weekday()]}" if same_week else f"{day.month}月{day.day}日"
    return named + NAMES[slot]


class Dishes:
    """This user's dishes as candidates for a meal, read from the single-meal planner once per set
    of conditions."""

    def __init__(self, db, user_id, prefer=None):
        self.db, self.user_id, self.prefer = db, user_id, prefer
        self.preferences = db.get(UserPreference, user_id)
        self._results, self._options, self._samples, self._views = {}, {}, {}, None
        self._rice = self._counted_rice()

    def result(self, servings, conditions):
        key = (servings, repr(sorted(conditions.items())))
        if key not in self._results:
            scenario = PREFERENCES.get(self.prefer)
            self._results[key] = recommend(self.db, self.user_id, PlanningInput(
                servings=servings, **conditions, **({"scenario": scenario} if scenario else {})))
        return self._results[key]

    def options(self, servings, conditions):
        key = (servings, repr(sorted(conditions.items())))
        if key not in self._options:
            self._options[key] = [self._option(c, servings) for c in self.result(servings, conditions)["candidates"]]
        return self._options[key]

    def _option(self, candidate, servings):
        parts, weights = candidate["score_components"], candidate["score_weights"]
        minutes = candidate["time_estimate"]["estimated_minutes"]
        # The stock is counted again for each day, so only the rest of the score is taken over.
        score = (candidate["score"] - weights["inventory"] * parts["inventory_coverage"]
                 - weights["expiry"] * parts["expiry_coverage"] - (minutes if self.prefer == QUICKEST else 0))
        return option(candidate["recipe"], servings, minutes, score)

    def weights(self):
        found = next((c["score_weights"] for r in self._results.values() for c in r["candidates"]), None)
        return (found["inventory"], found["expiry"]) if found else (60, 40)

    def views(self):
        if self._views is None:
            ids = self.db.scalars(select(Recipe.id).where(Recipe.user_id == self.user_id)).all()
            self._views = {view["id"]: view for view in food.recipe_views(self.db, self.user_id, ids)}
            self._refused = excluded_foods(self.db, self.user_id, self.preferences.excluded_ingredients)
        return self._views

    def planned(self, recipe_id, servings):
        """A dish that is already arranged, or None when it is gone or no longer eaten. Time and
        equipment were settled when it was arranged."""
        view = self.views().get(recipe_id)
        if view is None or self.refused(view):
            return None
        return option(view, servings, self.minutes(view, servings), 0.0)

    def _counted_rice(self):
        """The rice of a kitchen that keeps count of it. Most do not, and then it is simply there."""
        rows = self.db.scalars(select(Ingredient).where(
            Ingredient.user_id == self.user_id, Ingredient.unit == "g", Ingredient.is_staple.is_(False),
            select(InventoryBatch.id).where(InventoryBatch.ingredient_id == Ingredient.id).exists(),
        ).order_by(Ingredient.name, Ingredient.id))
        return next((row for row in rows if library().match(row.name) == "rice-white-raw"
                     or food.normalize(row.name).endswith(("大米", "香米"))), None)

    def rice(self, meal):
        """What goes with the dishes of this meal; None for a breakfast and for who does not eat rice."""
        words = [*self.preferences.excluded_ingredients, *meal.conditions["excluded_ingredients"]]
        if meal.slot == "breakfast" or any(food.normalize(word) in NO_RICE or covers(word, "大米") for word in words):
            return None
        return rice(self._rice, Decimal(RICE * meal.servings))

    def refused(self, view):
        return [line["name"] for line in view["ingredients"]
                if line["ingredient_id"] in self._refused and not line.get("optional")]

    def minutes(self, view, servings):
        if servings not in self._samples:
            self._samples[servings] = duration_samples(self.db, self.user_id, servings)
        samples = self._samples[servings].get((view["id"], view["version"]), [])
        return estimate(view, servings, samples, personal_time_enabled=bool(
            self.preferences.personal_time_enabled))["estimated_minutes"]

    def name(self, recipe_id):
        view = self.views().get(recipe_id)
        return view["name"] if view else "删掉的菜"

    def blocked(self, meal, allowed=None):
        """Why no dish is possible for this meal, in the terms of its conditions."""
        result = self.result(meal.portion, meal.conditions)
        if not result["rejected"] and not result["candidates"]:
            return "还没有菜谱"
        counts = {code: n for code, n in result["rejection_counts"].items() if n}
        limits = result["constraints"]
        texts = {"TIME_LIMIT": f"{counts.get('TIME_LIMIT')}道超过{limits['max_minutes']}分钟",
                 "MISSING_EQUIPMENT": f"{counts.get('MISSING_EQUIPMENT')}道缺厨具",
                 "EXCLUDED_INGREDIENT": f"{counts.get('EXCLUDED_INGREDIENT')}道有不吃的食材"}
        return "、".join(texts[code] for code in counts if code in texts)


def arrange(db, user_id, now, *, base=(), wants=(), cancelled=(), budget=None, prefer=None, before=None, said=(),
            defaults=None):
    """A draft of the coming meals: `base` with the wishes worked in, `cancelled` meals taken out.

    What no wish mentions stays as it is, unless the budget leaves no other way. `before` is what
    the draft is compared with, `said` what the user wrote, to tell their words from the model's, and
    `defaults` the conditions that hold for a meal that was not there yet."""
    today = now.date()
    dishes = Dishes(db, user_id, prefer)
    entries = {meal.key: Entry(meal, len(meal.dishes), settled=tuple(range(len(meal.dishes)))) for meal in base}
    before = {meal.key: meal for meal in (base if before is None else before)}
    for key in cancelled:
        entries.pop(key, None)
    for group, want in enumerate(wants):
        _wish(entries, group, want, dishes, defaults or {})
    if len(entries) > 21:
        raise CannotArrange(f"一次最多安排21顿，现在有{len(entries)}顿。先排近的几天？")
    kitchen = Kitchen.read(db, user_id, today)
    notes, unfilled, given = [], [], set()
    heard = canonical(food.normalize("".join(said)))
    for key in sorted(entries, key=order):
        problem = _fill(entries[key], dishes, kitchen, heard, notes, today, given)
        if problem:
            unfilled.append({"date": key[0].isoformat(), "slot": key[1], "why": problem})
            old = before.get(key)
            if old is None or any(dishes.planned(one, old.servings) is None for one in old.dishes):
                del entries[key]
            else:  # Nothing fits the new wish, so what was there stays.
                entries[key] = Entry(old, len(old.dishes), settled=tuple(range(len(old.dishes))))
                _fill(entries[key], dishes, kitchen, heard, [], today, given)
    if unfilled and all(key not in entries for want in wants for key in want.meals):
        raise CannotArrange(_nothing_fits(unfilled, today))
    kitchen = replace(kitchen, weights=dishes.weights())
    ordered = [entries[key] for key in sorted(entries, key=order)]
    places = [place for entry in ordered for place in entry.places]
    state = solve(kitchen, places, budget)
    while state is None:  # Fewer dishes on every table before anybody goes without.
        large = [entry for entry in ordered if entry.auto and entry.count > max(1, len(entry.settled))]
        if not large:
            break
        for entry in large:
            entry.count -= 1
            _fill(entry, dishes, kitchen, heard, [], today, given)
        places = [place for entry in ordered for place in entry.places]
        state = solve(kitchen, places, budget)
    if state is None and budget is not None:
        for entry in ordered:  # Give up what nobody mentioned, as little of it as possible.
            for place in entry.places:
                if len(place.options) == 1:
                    kept = place.options[0]
                    others = [one for one in dishes.options(entry.meal.portion, entry.meal.conditions)
                              if one.id != kept.id]
                    place.options, place.keep = [kept, *others], kept.id
        state = solve(kitchen, places, budget)
    if state is None:
        least = cheapest(kitchen, places)
        raise CannotArrange(
            f"{plain(budget)}元排不下这{len(ordered)}顿"
            + (f"，最省的排法也要买{plain(least)}元的菜" if least is not None else "")
            + "。要加一点预算，还是少排几顿？")
    chosen = iter(state.chosen)
    planned = [[next(chosen) for _ in entry.places] for entry in ordered]
    for entry, meal in zip(ordered, planned):
        if entry.open and not entry.settled:  # What was asked for first, and meat before greens.
            meal.sort(key=lambda one: (not (one.wishes or one.fits), not one.meat, not one.filling))
    if prefer != QUICKEST:
        _round_off(ordered, planned, state.stock)
    plain_rice = [beside(meal, dishes.rice(entry.meal)) for entry, meal in zip(ordered, planned)]
    details, bill = account(kitchen, [(entry.meal.day, [*meal, *([with_rice] if with_rice else [])])
                                      for entry, meal, with_rice in zip(ordered, planned, plain_rice)], budget)
    details = iter(details)
    meals = []
    for entry, options, with_rice in zip(ordered, planned, plain_rice):
        meal, old = entry.meal, before.get(entry.meal.key)
        ids = [one.id for one in options]
        change = "new" if old is None else (
            "kept" if sorted(old.dishes) == sorted(ids) and old.servings == meal.servings else "changed")
        meals.append({
            "date": meal.day.isoformat(), "slot": meal.slot, "servings": meal.servings, "portion": meal.portion,
            "conditions": meal.conditions, "change": change,
            **({"was": [dishes.name(one) for one in old.dishes if one not in ids]} if change == "changed" else {}),
            "dishes": [{"recipe_id": one.id, "name": one.recipe["name"], "minutes": one.minutes,
                        "foods": [line["name"] for line in one.recipe["ingredients"] if line["ingredient_id"] in one.foods],
                        **next(details)} for one in options],
            "rice": {"short": bool(next(details)["short"])} if with_rice else None})
    notes += _unmet(ordered, state.met, dishes) + _unfitting(ordered, planned)
    return {
        "as_of": today.isoformat(), "meals": meals, "shopping": bill,
        "budget": str(budget) if budget is not None else None, "prefer": prefer,
        "removed": [{"date": key[0].isoformat(), "slot": key[1], "names": [dishes.name(one) for one in before[key].dishes]}
                    for key in sorted(before, key=order) if key not in entries],
        "unfilled": unfilled, "notes": list(dict.fromkeys(notes)),
    }


def _wish(entries, group, want, dishes, defaults):
    """Open the meals that a wish is about."""
    fills = any(key not in entries for key in want.meals)
    for key in want.meals:
        old = entries.get(key)
        if old and fills and not want.changes():
            continue  # 把这周排满 leaves alone what is there already.
        conditions = dict(old.meal.conditions) if old else {**CONDITIONS, **{
            name: value for name, value in defaults.items() if name in CONDITIONS and value}}
        if want.max_minutes:
            conditions["max_minutes"] = want.max_minutes
        if want.equipment is not None:
            conditions["equipment"] = list(want.equipment)
        conditions["excluded_ingredients"] = list(dict.fromkeys([*conditions["excluded_ingredients"], *want.excluded]))
        servings = want.servings or (
            old.meal.servings if old else defaults.get("servings") or dishes.preferences.default_servings)
        current = list(old.meal.dishes) if old else []
        # A table that is set for as many people keeps its number of dishes.
        kept = bool(current) and servings == old.meal.servings
        count = want.dishes or (len(current) if kept else max(len(current), usual(servings, key[1])))
        portion = old.meal.portion if kept and count == len(current) else share(servings, count)
        # A meal named without saying what about it is one the user wants to be different.
        renew = want.other or not want.changes()
        settled = tuple(n for n in range(len(current)) if want.index is not None and n != want.index)
        gone = {current[n] for n in range(len(current)) if n not in settled} if renew else set()
        entries[key] = Entry(
            Meal(key[0], key[1], servings, conditions, current, portion), count, not want.dishes and not kept,
            settled, True, frozenset(gone | set(want.avoid)), tuple((group, word) for word in want.uses), want.every,
            want.fitting, want.wish)


def _fill(entry, dishes, kitchen, heard, notes, today, given):
    """Set entry.places, with fewer dishes where nobody asked for that many and they do not fit.
    Returns why the meal cannot be filled, or None."""
    fewest = max(1, len(entry.settled)) if entry.auto else entry.count
    for entry.count in range(entry.count, fewest - 1, -1):
        if entry.auto:
            entry.meal.portion = share(entry.meal.servings, entry.count)
        problem = _places(entry, dishes, kitchen, heard, notes, today, given)
        if not problem:
            return None
    return problem


def _places(entry, dishes, kitchen, heard, notes, today, given):
    meal, entry.places = entry.meal, []
    fixed = {}
    for n in entry.settled:
        one = dishes.planned(meal.dishes[n], meal.portion)
        if one is None:
            view = dishes.views().get(meal.dishes[n])
            notes.append(f"{when(meal.key, today)}的{view['name']}里有不吃的{'、'.join(dishes.refused(view))}，换掉了"
                         if view else f"{when(meal.key, today)}原来那道菜的菜谱已经删掉，换了一道")
            entry.open, entry.avoid = True, entry.avoid | {meal.dishes[n]}
        else:
            fixed[n] = one
    possible = []
    if entry.open:
        possible = dishes.options(meal.portion, meal.conditions)
        words = [(group, word) for group, word in entry.wishes if any(
            _has(word, one) for one in possible) or canonical(food.normalize(word)) in heard or not heard]
        entry.wishes = tuple(words)
        possible = [replace(one, wishes=frozenset(pair for pair in words if _has(pair[1], one)),
                            fits=one.id in entry.fitting) for one in possible]
        if entry.every and words:
            possible = ([one for one in possible if len(one.wishes) == len(words)]
                        or [one for one in possible if one.wishes] or possible)
        possible = _suitable(entry, possible, notes, given)
        if possible is None:  # Noodles for two are noodles for two, not one bowl and a dish beside it.
            entry.count, meal.portion = 1, meal.servings
            return _places(entry, dishes, kitchen, heard, notes, today, given)
        # A dish that is turned down does not come back, unless it is the very one that was asked for.
        left = [one for one in possible if one.id not in entry.avoid or one.wishes and one.id not in meal.dishes]
        possible = left or [one for one in possible if one.id not in meal.dishes] or possible
    known = {one.id: one for one in possible}
    for n in range(entry.count):
        keep = meal.dishes[n] if n < len(meal.dishes) else None
        end = {"last": n == entry.count - 1, "rice": dishes.rice(meal)}
        if n in fixed:
            entry.places.append(Place(meal.day, meal.slot, [fixed[n]], **end))
        else:
            entry.places.append(Place(meal.day, meal.slot, possible, meal.conditions["max_minutes"],
                                      keep if keep in known else None, **end))
    if not all(place.options for place in entry.places):
        return dishes.blocked(meal)
    if entry.count > 1 and entry.open:
        found = solve(kitchen, entry.places)
        # The dish that was asked for comes before a second one that nobody mentioned.
        if found is None or entry.auto and solve(kitchen, entry.places[-1:]).met - found.met:
            return f"没有能在{meal.conditions['max_minutes']}分钟里一起做完的{entry.count}道菜"
    return None


def _suitable(entry, possible, notes, given):
    """The dishes that belong on this table, among those that could be made; None when it should have
    one big dish instead of several. What the user asked for always belongs."""
    def asked(one):
        return bool(one.wishes) or one.fits

    if entry.meal.slot == "breakfast":
        found = [one for one in possible if asked(one) or BREAKFAST.search(one.recipe["name"])]
        if possible and not found:
            notes.append("菜谱里没有适合早饭的菜，先按库存排的")
        return found or possible
    found = [one for one in possible if asked(one) or not MORNING_ONLY.search(one.recipe["name"])] or possible
    if entry.count == 1 or not entry.auto:
        return found
    # One table has the noodles that were wished for; the others of the same wish get dishes to share.
    for pair in entry.wishes:
        bowls = [one for one in found if pair in one.wishes]
        if bowls and all(one.grain for one in bowls):
            if entry.every or pair not in given:
                given.add(pair)
                return None
            found = [replace(one, wishes=one.wishes - {pair}) for one in found]
    shared = [one for one in found if asked(one) or not one.grain]
    return shared if len(shared) >= entry.count else found


def _round_off(entries, planned, stock):
    """A plate of greens and rice is little for a dinner: add a dish that makes it a meal, where the
    food for it is there and no other meal needs it."""
    used = {one.id for meal in planned for one in meal}
    for entry, meal in zip(entries, planned):
        named = {canonical(food.normalize(word)) for _, word in entry.wishes}
        if (entry.meal.slot == "breakfast" or not entry.open or entry.count > 1 or entry.meal.dishes or meal[0].filling
                or canonical(food.normalize(meal[0].recipe["name"])) in named):
            continue
        limit = entry.meal.conditions["max_minutes"]
        found = []
        for one in entry.places[0].options:
            if (not one.filling or one.grain or one.id in used or one.foods & meal[0].foods
                    or limit and one.minutes + meal[0].minutes > limit or entry.fitting and not one.fits):
                continue
            taken = {iid: take(stock.get(iid, ()), needed, entry.meal.day) for iid, needed in one.needs}
            if all(taken[iid][1] >= needed for iid, needed in one.needs):
                found.append((one.minutes, one.id, one, {iid: left for iid, (left, _, _) in taken.items()}))
        if found:
            _, _, one, left = min(found, key=lambda row: row[:2])
            meal.append(one)
            used.add(one.id)
            stock = {**stock, **left}


def _has(word, one):
    return meant(word, one.recipe["name"], [line["name"] for line in one.recipe["ingredients"] if not line.get("optional")])


def _nothing_fits(unfilled, today):
    first = unfilled[0]
    key = (date.fromisoformat(first["date"]), first["slot"])
    if first["why"] == "还没有菜谱":
        return "还没有菜谱，没法安排。先在菜谱页加入几道菜，再来问我。"
    return f"{when(key, today)}没有能做的菜：{first['why']}。要放宽哪一条？"


def _unmet(entries, met, dishes):
    """What the user wished for and did not get, with the reason where there is one."""
    notes, seen = [], set()
    for entry in entries:
        for group, word in entry.wishes:
            if (group, word) in met or (group, word) in seen:
                continue
            seen.add((group, word))
            result = dishes.result(entry.meal.portion, entry.meal.conditions)
            rows = {row["recipe_id"]: row for row in result["rejected"]}
            why = [view["name"] + because(rows[key], {"minutes": view["minutes"]}, result["constraints"])
                   for key, view in dishes.views().items() if key in rows and meant(
                       word, view["name"], [line["name"] for line in view["ingredients"]])]
            if why:
                notes.append(f"没排{word}：{'；'.join(why[:2])}")
            elif any(_has(word, one) for place in entry.places for one in place.options):
                notes.append(f"{word}没能排进去")
            else:
                notes.append(f"菜谱里没有用到{word}的菜")
    return notes


def _unfitting(entries, planned):
    """How many meals had to do without a dish for a wish such as 清淡."""
    short = {}
    for entry, options in zip(entries, planned):
        if entry.wish and entry.open:
            short[entry.wish] = short.get(entry.wish, 0) + (not any(one.id in entry.fitting for one in options))
    return [f"“{wish}”的菜不够，有{count}顿是按库存排的" for wish, count in short.items() if count]


def about_to_expire(db, user_id, today, draft):
    """The names of the foods that run out in the next days and that no meal of the draft uses."""
    used = {line["ingredient_id"] for meal in draft["meals"] for dish in meal["dishes"] for line in dish["due"]}
    rows = db.execute(select(Ingredient.id, Ingredient.name).join(
        InventoryBatch, InventoryBatch.ingredient_id == Ingredient.id).where(
            InventoryBatch.user_id == user_id, InventoryBatch.archived.is_(False), InventoryBatch.quantity > 0,
            InventoryBatch.expires_on >= today, InventoryBatch.expires_on <= today + timedelta(days=DUE_DAYS),
            Ingredient.is_staple.is_(False)).order_by(InventoryBatch.expires_on, Ingredient.name)).all()
    return list(dict.fromkeys(name for iid, name in rows if iid not in used))


# --- the kept arrangement


def load(db, user_id):
    return db.get(MealSchedule, user_id, populate_existing=True)


def version(row):
    return row.version if row else 0


def _stored(meal):
    return Meal(date.fromisoformat(meal["date"]), meal["slot"], meal["servings"],
                {**CONDITIONS, **meal.get("conditions", {})}, [dish["recipe_id"] for dish in meal["dishes"]],
                meal.get("portion", 0))


def from_draft(draft):
    return [_stored(meal) for meal in draft["meals"]]


def from_input(meals):
    return [Meal(meal.date, meal.slot, meal.servings, meal.conditions.model_dump(),
                 [str(one) for one in meal.recipe_ids], meal.portion or 0) for meal in meals]


def cooked(db, user_id, meals):
    """{(meal, dish): cooking record id}: a dish is done once it was cooked on its day, and after it
    was arranged. An undone cooking no longer counts."""
    if not meals:
        return {}
    first = min(date.fromisoformat(meal["date"]) for meal in meals)
    rows = db.scalars(select(CookingRecord).where(
        CookingRecord.user_id == user_id, CookingRecord.status == "completed",
        CookingRecord.created_at >= day_start(first)).order_by(CookingRecord.created_at, CookingRecord.id)).all()
    found = {}
    for row in rows:
        day, recipe_id = shanghai_day(row.created_at).isoformat(), (row.recipe_snapshot or {}).get("id")
        place = next(((m, d) for m, meal in enumerate(meals) if meal["date"] == day
                      and datetime.fromisoformat(meal["added_at"]) <= row.created_at
                      for d, dish in enumerate(meal["dishes"])
                      if dish["recipe_id"] == recipe_id and (m, d) not in found), None)
        if place:
            found[place] = row.id
    return found


def split(db, user_id, row, today):
    """(meals still to cook, meals that were not cooked in the last days) of the kept arrangement.
    Of a meal that is half done only the rest is listed."""
    if row is None:
        return [], []
    done = cooked(db, user_id, row.meals)
    coming, missed = [], []
    for m, stored in enumerate(row.meals):
        meal = _stored(stored)
        meal.dishes = [one for d, one in enumerate(meal.dishes) if (m, d) not in done]
        if not meal.dishes:
            continue
        if meal.day >= today:
            coming.append(meal)
        elif (today - meal.day).days <= MISSED_DAYS:
            missed.append(meal)
    return sorted(coming, key=lambda m: order(m.key)), sorted(missed, key=lambda m: order(m.key))


def spent(db, user_id, row):
    """What the lists made for this arrangement cost since its budget was named."""
    if row is None or row.budget_id is None:
        return Decimal(0)
    lists = db.scalars(select(ShoppingList).where(
        ShoppingList.user_id == user_id, ShoppingList.status == "completed")).all()
    return sum((Decimal(item["actual_cost"]) for one in lists if one.origin.get("budget_id") == row.budget_id
                for item in one.items if item.get("actual_cost") is not None), Decimal(0))


def left_to_spend(db, user_id, row):
    if row is None or row.budget is None:
        return None
    return max(Decimal(0), row.budget - spent(db, user_id, row))


def view(db, user_id, now=None):
    """The kept meals as they stand in today's kitchen, and what is still to be bought for them."""
    today = (now or shanghai_now()).date()
    row = load(db, user_id)
    empty = {"version": version(row), "today": today.isoformat(), "meals": [], "budget": None, "spent": "0",
             "prefer": None, "shopping": None, "shopping_list_id": None}
    if row is None:
        return empty
    dishes, done = Dishes(db, user_id), cooked(db, user_id, row.meals)
    meals, waiting = [], []
    for m, stored in sorted(enumerate(row.meals), key=lambda pair: order((date.fromisoformat(pair[1]["date"]), pair[1]["slot"]))):
        day = date.fromisoformat(stored["date"])
        finished = all((m, d) in done for d in range(len(stored["dishes"])))
        if (today - day).days > MISSED_DAYS or (day < today and finished):
            continue
        shown, meal, table = [], _stored(stored), []
        for d, dish in enumerate(stored["dishes"]):
            one = dishes.planned(dish["recipe_id"], meal.portion)
            table += [one] if one else []
            line = {"recipe_id": dish["recipe_id"], "name": one.recipe["name"] if one else dish["name"],
                    "minutes": one.minutes if one else None, "short": [], "due": []}
            if (m, d) in done:
                line["state"] = "done"
            elif day < today:
                line["state"] = "missed"
            elif one is None:
                line["state"] = "refused" if dish["recipe_id"] in dishes.views() else "gone"
            else:
                line["state"] = "planned"
                waiting.append((day, one, line, set(dish.get("missing", ()))))
            shown.append(line)
        with_rice = beside(table, dishes.rice(meal)) if day >= today and not finished else None
        if with_rice:
            waiting.append((day, with_rice, {}, set()))
        meals.append({"date": stored["date"], "slot": stored["slot"], "servings": meal.servings,
                      "portion": meal.portion, "conditions": meal.conditions, "dishes": shown,
                      "rice": waiting[-1][2] if with_rice else None})
    if not meals:
        return empty
    left = left_to_spend(db, user_id, row)
    details, bill = account(Kitchen.read(db, user_id, today), [(day, [one]) for day, one, _, _ in waiting], left)
    for (_, _, line, expected), detail in zip(waiting, details):
        line |= detail
        line["state"] = "short" if detail["short"] else "ready"
        # Something that was there, or that nobody knew was needed, when the meal was arranged.
        line["changed"] = any(lack["ingredient_id"] not in expected for lack in detail["short"])
    for meal in meals:
        meal["rice"] = meal["rice"] and {"short": bool(meal["rice"]["short"])}
    made = next((one for one in _lists(db, user_id) if one.origin.get("schedule_version") == row.version), None)
    return {**empty, "meals": meals, "budget": str(row.budget) if row.budget is not None else None,
            "spent": str(spent(db, user_id, row)), "prefer": row.prefer or None, "shopping": bill,
            "shopping_list_id": made.id if made else None}


def save(db, user_id, key, body):
    def action(op):
        now = shanghai_now()
        today, row = now.date(), load(db, user_id)
        if version(row) != body.expected_version:
            raise AppError(409, "SCHEDULE_CONFLICT", "The arrangement changed; reload before saving")
        dishes, meals = Dishes(db, user_id), from_input(body.meals)
        before = {(meal["date"], meal["slot"]): meal for meal in (row.meals if row else ())}
        options = []
        for meal in meals:
            if not 0 <= (meal.day - today).days < HORIZON:
                raise AppError(422, "SCHEDULE_DATE", "Meals can be arranged for today and the next two weeks")
            options.append([dishes.planned(one, meal.portion) for one in meal.dishes])
            if None in options[-1]:
                raise AppError(409, "SCHEDULE_STALE", "A dish was deleted or is no longer eaten")
        meals = sorted(zip(meals, options), key=lambda pair: order(pair[0].key))
        details = iter(account(Kitchen.read(db, user_id, today), [(meal.day, chosen) for meal, chosen in meals])[0])
        # Without fractions, so that a meal cooked in the same second is not taken for an older one.
        moment = utcnow().replace(microsecond=0).isoformat()
        rows = []
        for meal, chosen in meals:
            old = before.get((meal.day.isoformat(), meal.slot))
            same = old and {dish["recipe_id"] for dish in old["dishes"]} == set(meal.dishes)
            rows.append({
                "date": meal.day.isoformat(), "slot": meal.slot, "servings": meal.servings, "portion": meal.portion,
                "conditions": meal.conditions, "added_at": old["added_at"] if same else moment,
                "dishes": [{"recipe_id": one.id, "name": one.recipe["name"],
                            "missing": [lack["ingredient_id"] for lack in next(details)["short"]]} for one in chosen]})
        rows += _carried(db, user_id, row, {(meal["date"], meal["slot"]) for meal in rows}, today, body.clear_missed)
        if row is None:
            row = MealSchedule(user_id=user_id, version=0, meals=[])
            db.add(row)
        if body.budget is None:
            row.budget_id = None
        elif body.budget_from_now or row.budget_id is None:
            row.budget_id = new_id()
        row.version, row.meals, row.budget, row.prefer = row.version + 1, rows, body.budget, body.prefer or ""
        db.flush()
        return view(db, user_id, now)

    return food.run_operation(db, user_id, key, "save_schedule", body.model_dump(mode="json"), action)


def _carried(db, user_id, row, taken, today, clear_missed):
    """What a new version keeps by itself: the meals already cooked today, and those that were missed
    until the user has decided about them."""
    if row is None:
        return []
    done, kept = cooked(db, user_id, row.meals), []
    for m, meal in enumerate(row.meals):
        finished = all((m, d) in done for d in range(len(meal["dishes"])))
        days = (today - date.fromisoformat(meal["date"])).days
        if (meal["date"], meal["slot"]) not in taken and (
                (days == 0 and finished) or (0 < days <= MISSED_DAYS and not finished and not clear_missed)):
            kept.append(meal)
    return kept


# --- changes made on the page


def preview(db, user_id, body):
    """The draft after one change on the page, compared with what is saved."""
    now = shanghai_now()
    today, row = now.date(), load(db, user_id)
    saved, missed = split(db, user_id, row, today)
    current = body.current
    base = from_input(current.meals) if current else saved
    budget = current.budget if current else row.budget if row else None
    prefer = current.prefer if current else (row.prefer or None) if row else None
    from_now = bool(current and current.budget_from_now)
    wants, cancelled, change = [], [], body.change
    if change.type == "swap":
        meal = next((meal for meal in base if meal.key == (change.date, change.slot)), None)
        if meal is None or change.index >= len(meal.dishes):
            raise AppError(409, "SCHEDULE_CONFLICT", "This meal is no longer arranged")
        wants.append(Want([meal.key], other=True, index=change.index, avoid=frozenset(map(str, change.avoid))))
    elif change.type == "remove":
        cancelled.append((change.date, change.slot))
    elif change.type == "postpone":
        base = postponed(base, missed, now)
    else:
        broken = [(date.fromisoformat(meal["date"]), meal["slot"]) for meal in view(db, user_id, now)["meals"]
                  if any(dish["state"] in ("gone", "refused") or dish.get("changed") for dish in meal["dishes"])]
        wants.append(Want([meal.key for meal in base if meal.key in broken], other=True))
    remaining = budget if budget is None or from_now else max(Decimal(0), budget - spent(db, user_id, row))
    draft = arrange(db, user_id, now, base=base, wants=wants, cancelled=cancelled, budget=remaining, prefer=prefer,
                    before=saved)
    return {**draft, "base_version": version(row), "budget": str(budget) if budget is not None else None,
            "budget_from_now": from_now, "clear_missed": change.type == "postpone"}


def postponed(coming, missed, now):
    """The missed dishes take the next meals, every later dish moves on by as many meals, and the
    arrangement gets longer at its end. How many people eat stays with the day."""
    if not missed:
        raise AppError(409, "SCHEDULE_CONFLICT", "Nothing was missed")
    ahead = [meal for meal in coming if is_open(*meal.key, now)]
    early = [meal for meal in coming if meal not in ahead]
    moving = [*missed, *ahead]
    slots = [(meal.key, meal.servings, meal.conditions) for meal in ahead]
    taken = {meal.key for meal in coming}
    day = max((meal.day for meal in ahead), default=now.date())
    for meal in moving[len(slots):] if len(slots) < len(moving) else ():
        while (day, meal.slot) in taken or not is_open(day, meal.slot, now):
            day += timedelta(days=1)
        taken.add((day, meal.slot))
        slots.append(((day, meal.slot), meal.servings, meal.conditions))
    slots.sort(key=lambda one: order(one[0]))
    return [*early, *(Meal(*key, servings, conditions, meal.dishes, meal.portion if servings == meal.servings
                           else share(servings, len(meal.dishes)))
                      for (key, servings, conditions), meal in zip(slots, moving))]


def _lists(db, user_id):
    return [one for one in db.scalars(select(ShoppingList).where(
        ShoppingList.user_id == user_id, ShoppingList.status == "draft")) if "schedule_version" in one.origin]


def shop(db, user_id, key, body):
    """One shopping list for everything the kept meals still need. Asking again gives the same list."""
    def action(op):
        row = load(db, user_id)
        if version(row) != body.expected_version:
            raise AppError(409, "SCHEDULE_CONFLICT", "The arrangement changed; reload before shopping")
        now = view(db, user_id)
        needed = [line for line in (now["shopping"] or {}).get("lines", ()) if Decimal(line["missing_quantity"]) > 0]
        if not needed:
            raise AppError(409, "NO_SHOPPING_NEEDED", "No missing ingredients")
        for one in _lists(db, user_id):
            if one.origin["schedule_version"] == row.version and one.origin["shopping"] == needed:
                return shopping.view(one)
            if one.checked_ingredient_ids:
                raise AppError(409, "SCHEDULE_SHOPPING_OPEN", "Finish the list that is already in use first")
            one.status, one.version = "cancelled", one.version + 1
        items = []
        try:
            for line in needed:
                item = PurchaseItem(ingredient_id=line["ingredient_id"], unit=line["unit"], location="fridge",
                                    quantity=line["purchase_quantity"] or line["missing_quantity"])
                items.append({**item.model_dump(mode="json"), "name": line["name"]})
        except ValidationError as exc:
            raise AppError(422, "QUANTITY_TOO_LARGE", "Suggested purchase exceeds input capacity") from exc
        left = left_to_spend(db, user_id, row)
        made = ShoppingList(user_id=user_id, items=items, origin={
            # The page treats it like any other list for several dishes.
            "kind": "recipe_combination", "recipe_name": "这几天的饭", "schedule_version": row.version,
            "budget_id": row.budget_id, "budget": str(left) if left is not None else None,
            "as_of": shanghai_today().isoformat(), "shopping": needed,
            **{name: now["shopping"][name] for name in ("lines", "known_purchase_cost", "price_complete", "budget_status")}})
        db.add(made)
        db.flush()
        return shopping.view(made)

    return food.run_operation(db, user_id, key, "schedule_shopping", body.model_dump(mode="json"), action)
