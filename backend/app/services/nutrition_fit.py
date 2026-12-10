"""How well one portion of a dish, or something ready to eat, fills what is left of today.

For the focus targets the user chose, this meal's share of what is still missing is
r = remaining / meals left (3 before 10:00, 2 before 15:00, then 1), and likewise b is this
meal's share of what is left of a limit. With x the amount in one portion and T the daily target:

    nutrition_fit = mean over minimums of min(x, r) / r - mean over limits of max(0, x - b) / T

clamped to [-1, 1]. "Around" targets (energy, carbohydrate) take no part. There is no fit when
nutrition is off, when no focus target is a minimum or a limit, when today's records cover too
little to know what is missing, or when the portion's own data coverage is below 80%: an
unknown is never treated as zero.
"""
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from types import SimpleNamespace

from ..core.errors import AppError
from ..schemas.nutrition import FOOD_GROUP_TARGETS
from .nutrition import _text, measure, scale_summary, settings_for, summarize

ZERO = Decimal(0)

# Things that can be eaten as they are (or, for an egg, boiled), with a usual portion. Amounts
# are edible grams unless the unit says millilitres or pieces. Only reference foods are listed:
# a portion is a habit, not a nutrient value, so it is safe to keep in code.
READY_TO_EAT = {
    **{food: ("200", "g") for food in (
        "apple", "pear", "banana", "orange", "mandarin", "pomelo", "grape", "strawberry",
        "watermelon", "cantaloupe", "peach", "plum", "cherry", "kiwi", "mango", "pineapple",
        "blueberry", "lychee", "longan", "persimmon",
    )},
    "raisins": ("25", "g"),
    "jujube-dried": ("25", "g"),
    "tomato": ("150", "g"),
    "cucumber": ("150", "g"),
    "milk": ("250", "ml"),
    "milk-skim": ("250", "ml"),
    "soymilk": ("250", "ml"),
    "yogurt-plain": ("150", "g"),
    "cheese": ("20", "g"),
    **{food: ("15", "g") for food in (
        "peanut", "walnut", "almond", "cashew", "pistachio", "sunflower-seeds",
    )},
    "egg": ("1", "piece"),
    "duck-egg": ("1", "piece"),
}
ADDON_LIMIT = 3


def meals_left(moment):
    return 3 if moment.hour < 10 else 2 if moment.hour < 15 else 1


@dataclass
class MealGap:
    status: str  # ok | insufficient_data | no_targets
    meals_left: int
    entries: list  # dicts: key, kind, target, eaten, share
    logged: bool = False  # anything with nutrition recorded today

    def usable(self):
        return self.status == "ok"


def meal_gap(db, user_id, now=None):
    """What this meal should fill, or None when nutrition is off. A few queries, whatever follows."""
    from .meals import measure_logs, shanghai_now
    from .nutrition_report import COVERAGE_THRESHOLD, _amount, _logs, _profile_row, targets_of

    row = _profile_row(db, user_id)
    if row is None or not row.enabled:
        return None
    now = now or shanghai_now()
    targets = targets_of(row)
    focus = [key for key in row.focus if key in targets and targets[key][0] in ("min", "max")]
    logs = _logs(db, user_id, now.date(), now.date())
    measured = measure_logs(db, user_id, logs)
    items = [item for log in logs for item in measured[log.id]]
    summary = summarize(items)
    logged = any(item["reason"] != "skip" for item in items)
    left = meals_left(now)
    if not focus:
        status = "no_targets"
    elif logged and (summary["coverage"] is None or summary["coverage"] < COVERAGE_THRESHOLD):
        status = "insufficient_data"
    else:
        status = "ok"
    entries = []
    for key in focus:
        kind, target = targets[key]
        eaten, _ = _amount(summary, key)
        remaining = target - eaten
        entries.append({
            "key": key, "kind": kind, "target": target, "eaten": eaten,
            "share": max(remaining, ZERO) / left,
        })
    return MealGap(status=status, meals_left=left, entries=entries, logged=logged)


def gap_view(gap):
    return {
        "status": gap.status,
        "meals_left": gap.meals_left,
        "targets": [
            {"key": e["key"], "kind": e["kind"], "target": _text(e["target"], "0.1"),
             "eaten": _text(e["eaten"], "0.1"), "share": _text(e["share"], "0.1")}
            for e in gap.entries
        ],
    }


def amounts(summary):
    """Per-key amounts for every focus key; None where the data has nothing to say."""
    result = {}
    for key, entry in summary["nutrients"].items():
        result[key] = entry["amount"]
    for key, group in FOOD_GROUP_TARGETS.items():
        result[key] = summary["food_groups"].get(group, ZERO) if summary["grams"] is not None else None
    return result


def fit(gap, values, coverage):
    from .nutrition_report import COVERAGE_THRESHOLD

    if gap is None or not gap.usable() or coverage is None or coverage < COVERAGE_THRESHOLD:
        return None
    fills, overs = [], []
    for entry in gap.entries:
        x = values.get(entry["key"])
        if x is None:
            continue
        if entry["kind"] == "min":
            if entry["share"] > 0:
                fills.append(min(x, entry["share"]) / entry["share"])
        else:
            overs.append(max(ZERO, x - entry["share"]) / entry["target"])
    gain = sum(fills, ZERO) / len(fills) if fills else ZERO
    cost = sum(overs, ZERO) / len(overs) if overs else ZERO
    return float(max(Decimal(-1), min(Decimal(1), gain - cost)).quantize(Decimal("0.0001")))


def fit_view(gap, values, coverage):
    """What a card needs: the portion's amounts against this meal's share of each focus target."""
    score = fit(gap, values, coverage)
    items = []
    for entry in gap.entries if gap is not None else []:
        x = values.get(entry["key"])
        share = entry["share"]
        items.append({
            "key": entry["key"],
            "kind": entry["kind"],
            "amount": _text(x, "0.1"),
            "share": _text(share, "0.1"),
            # A minimum: how much of this meal's share the portion fills. A limit: how much of
            # what is left of it the portion uses. None when there is nothing left to compare.
            "ratio": _text(x / share, "0.01") if x is not None and share > 0 else None,
        })
    return {"fit": score, "coverage": _text(coverage, "0.01"), "items": items}


def lines_settings(db, user_id, lines):
    """Settings for recipe lines (dicts with ingredient_id and name) in two queries."""
    unique = {}
    for line in lines:
        unique.setdefault(line["ingredient_id"], SimpleNamespace(id=line["ingredient_id"], name=line["name"]))
    return settings_for(db, user_id, [unique[key] for key in sorted(unique)])


def recipe_portion(recipe, lines, settings):
    """One portion (the recipe's quantities over its servings): (amounts, coverage)."""
    measured = []
    for line in lines:
        setting = settings[line["ingredient_id"]]
        grams, values, reason = measure(Decimal(line["quantity"]), line["unit"], setting)
        measured.append({"grams": grams, "values": values, "reason": reason, "food_group": setting.food_group})
    summary = scale_summary(summarize(measured), Decimal(1) / recipe["servings"])
    return amounts(summary), summary["coverage"]


def _after(gap, values):
    """The gap that is left once a dish's portion is eaten in this same meal."""
    entries = []
    for entry in gap.entries:
        x = values.get(entry["key"]) or ZERO
        entries.append({**entry, "share": max(ZERO, entry["share"] - x)})
    return MealGap(status=gap.status, meals_left=gap.meals_left, entries=entries, logged=gap.logged)


def _portion_quantity(amount, unit, item_unit, setting):
    """A usual portion in the ingredient's own unit, or None when it cannot be converted."""
    amount = Decimal(amount)
    edible = setting.edible_fraction
    if unit == "piece":
        if item_unit == "piece":
            return amount
        if item_unit == "g" and setting.grams_per_piece:
            return amount * setting.grams_per_piece / edible
        return None
    grams = amount if unit == "g" else (amount * setting.g_per_ml if setting.g_per_ml else None)
    if item_unit == "ml":
        if unit == "ml":
            return amount
        return grams / setting.g_per_ml / edible if setting.g_per_ml else None
    if grams is None:
        return None
    if item_unit == "g":
        return grams / edible
    if item_unit == "piece" and setting.grams_per_piece:
        return max(Decimal(1), (grams / setting.grams_per_piece).quantize(Decimal(1), ROUND_HALF_UP))
    return None


def addons(db, user_id, recipe_id=None, include_optional=False, now=None):
    """Up to three ready-to-eat things from inventory that help this meal most."""
    from datetime import date

    from sqlalchemy import select

    from ..models.food import Ingredient, IngredientAlias, InventoryBatch
    from ..models.identity import UserPreference
    from .food import normalize, recipe_view
    from .quantities import selected_lines

    gap = meal_gap(db, user_id, now)
    if gap is None:
        raise AppError(409, "NUTRITION_DISABLED", "Nutrition is turned off")
    after = None
    # Next to a dish, nothing the dish itself needs is offered: eating it would leave the dish short.
    reserved = set()
    if recipe_id is not None:
        recipe = recipe_view(db, user_id, recipe_id)
        lines = selected_lines(recipe, include_optional)
        reserved = {str(line["ingredient_id"]) for line in lines}
        values, coverage = recipe_portion(recipe, lines, lines_settings(db, user_id, lines))
        after = {"recipe_id": recipe["id"], "name": recipe["name"], **fit_view(gap, values, coverage)}
        if fit(gap, values, coverage) is None:
            # Without the dish's own numbers there is no knowing what it leaves behind.
            return {**gap_view(gap), "after": after, "addons": [], "suggest_groups": [],
                    "status": gap.status if not gap.usable() else "recipe_insufficient_data"}
        gap = _after(gap, values)
    result = {**gap_view(gap), "after": after, "addons": [], "suggest_groups": []}
    if not gap.usable():
        return result
    today = date.today()
    available = {}
    for batch in db.scalars(select(InventoryBatch).where(InventoryBatch.user_id == user_id)):
        if batch.archived or (batch.expires_on is not None and batch.expires_on < today):
            continue
        if str(batch.ingredient_id) in reserved:
            continue
        available[batch.ingredient_id] = available.get(batch.ingredient_id, ZERO) + batch.quantity
    items = []
    if available:
        items = db.scalars(
            select(Ingredient).where(Ingredient.user_id == user_id, Ingredient.id.in_(sorted(available)))
            .order_by(Ingredient.id)
        ).all()
    # Kitchen exclusions hold here as they do for recipes, by name or by one of the user's aliases.
    preferences = db.get(UserPreference, user_id)
    excluded = {normalize(x) for x in (preferences.excluded_ingredients if preferences else [])}
    aliased = set()
    if excluded and items:
        aliased = set(db.scalars(select(IngredientAlias.ingredient_id).where(
            IngredientAlias.user_id == user_id, IngredientAlias.alias.in_(excluded))))
    items = [item for item in items if normalize(item.name) not in excluded and item.id not in aliased]
    settings = settings_for(db, user_id, items)
    options = []
    for item in items:
        setting = settings[item.id]
        reference = setting.reference["id"] if setting.reference else None
        if setting.status not in ("auto", "confirmed") or reference not in READY_TO_EAT:
            continue
        quantity = _portion_quantity(*READY_TO_EAT[reference], item.unit, setting)
        if quantity is None:
            continue
        quantity = min(quantity, available[item.id])
        quantity = quantity.quantize(Decimal(1), ROUND_FLOOR if item.unit == "piece" else ROUND_HALF_UP)
        if quantity <= 0:
            continue
        grams, values, reason = measure(quantity, item.unit, setting)
        if reason is not None:
            continue
        summary = summarize([{"grams": grams, "values": values, "reason": None, "food_group": setting.food_group}])
        portion = amounts(summary)
        score = fit(gap, portion, summary["coverage"])
        if score is None or score <= 0:
            continue
        options.append({
            "ingredient_id": item.id,
            "name": item.name,
            "unit": item.unit,
            "quantity": _text(quantity),
            "grams": _text(grams, "0.1"),
            "food_group": setting.food_group,
            **fit_view(gap, portion, summary["coverage"]),
        })
    options.sort(key=lambda option: (-option["fit"], option["name"], option["ingredient_id"]))
    result["addons"] = options[:ADDON_LIMIT]
    if not options:
        # Nothing at home helps: name the food groups still short, never add anything to a list.
        result["suggest_groups"] = [
            FOOD_GROUP_TARGETS[e["key"]] for e in gap.entries
            if e["kind"] == "min" and e["key"] in FOOD_GROUP_TARGETS and e["share"] > 0
        ]
    return result


# The opt-in afternoon reminder: after 16:00 Shanghai time, with today's records complete enough
# to judge, any minimum focus target still under 40% of the day's target.
REMIND_AFTER_HOUR = 16
REMIND_BELOW = Decimal("0.4")


def approx(key, value):
    """Rounded the way the pages round: energy to 10 kcal, otherwise two significant figures."""
    size = abs(value)
    if key == "energy_kcal" or size >= 100:
        value = (value / 10).quantize(Decimal(1), ROUND_HALF_UP) * 10
    elif size >= 10:
        value = value.quantize(Decimal(1), ROUND_HALF_UP)
    else:
        value = value.quantize(Decimal("0.1"), ROUND_HALF_UP)
    return format(value.normalize(), "f")


def gap_reminder(db, user_id, now):
    """What today still lacks, for the reminder, or None when there is nothing worth saying."""
    from .home import SHANGHAI
    from .nutrition_report import _profile_row

    row = _profile_row(db, user_id)
    if row is None or not row.enabled or not row.remind_gap:
        return None
    local = now.astimezone(SHANGHAI)
    if local.hour < REMIND_AFTER_HOUR:
        return None
    gap = meal_gap(db, user_id, local)
    # Nothing logged reads as "forgot to log", not "ate nothing"; thin records are not judged.
    if gap is None or not gap.usable() or not gap.logged:
        return None
    hidden = {"energy_kcal"} if row.hide_energy else set()
    low = [
        {**entry, "ratio": entry["eaten"] / entry["target"]}
        for entry in gap.entries
        if entry["kind"] == "min" and entry["key"] not in hidden and entry["target"] > 0
        and entry["eaten"] / entry["target"] < REMIND_BELOW
    ]
    if not low:
        return None
    low.sort(key=lambda entry: (entry["ratio"], entry["key"]))
    return {"profile": row, "local": local, "low": low,
            "addons": [option["name"] for option in addons(db, user_id, now=local)["addons"]]}
