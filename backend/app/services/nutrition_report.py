"""Daily targets and how a day, or the last few days, compare with them.

Targets come from a template (the generic GB 28050 NRV plus the 2022 dietary guidelines'
food-group amounts) or from the user's own numbers. Below 80% data coverage a target gets
no status at all: the day only says the data is not enough.
"""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from ..core.clock import shanghai_now
from ..core.errors import AppError
from ..models.food import utcnow
from ..models.nutrition import MealLog, NutritionProfile
from ..schemas.nutrition import FOOD_GROUP_TARGETS, TARGET_KEYS
from .food import run_operation
from .meals import leftovers, meal_view, measure_logs
from .nutrition import _text, summarize, summary_view

COVERAGE_THRESHOLD = Decimal("0.8")
DEFAULT_FOCUS = ["energy_kcal", "protein_g", "vegetable_g", "fiber_g", "sodium_mg"]
MAX_SUMMARY_DAYS = 30
COUNTED_DAY_SLOTS = 2

# GB 28050-2011 nutrient reference values for labels (adults), and the Chinese Dietary
# Guidelines 2022 lower bounds for vegetables, fruit and dairy. Energy and carbohydrate are
# reference amounts rather than limits, so they read as "around". Vitamin A is left out:
# the NRV is in retinol equivalents and the library is in RAE.
NRV_TARGETS = {
    "energy_kcal": ("around", "2000"),
    "protein_g": ("min", "60"),
    "fat_g": ("max", "60"),
    "saturated_fat_g": ("max", "20"),
    "carbohydrate_g": ("around", "300"),
    "fiber_g": ("min", "25"),
    "sodium_mg": ("max", "2000"),
    "calcium_mg": ("min", "800"),
    "iron_mg": ("min", "15"),
    "potassium_mg": ("min", "2000"),
    "vitamin_c_mg": ("min", "100"),
    "vegetable_g": ("min", "300"),
    "fruit_g": ("min", "200"),
    "dairy_g": ("min", "300"),
}
TEMPLATE_SOURCES = {
    "nrv": "GB 28050 营养素参考值（NRV）与《中国居民膳食指南（2022）》",
    "custom": "自定义",
}


def _profile_row(db, user_id, lock=False):
    query = select(NutritionProfile).where(NutritionProfile.user_id == user_id)
    if lock:
        query = query.with_for_update()
    return db.scalar(query)


def targets_of(row):
    if row is not None and row.template == "custom":
        stored = row.targets or {}
        return {key: (stored[key]["kind"], Decimal(stored[key]["value"])) for key in TARGET_KEYS if key in stored}
    return {key: (kind, Decimal(value)) for key, (kind, value) in NRV_TARGETS.items()}


def profile_view(row):
    targets = targets_of(row)
    return {
        "enabled": bool(row and row.enabled),
        "template": row.template if row else "nrv",
        "source": TEMPLATE_SOURCES[row.template if row else "nrv"],
        "targets": {key: {"kind": kind, "value": _text(value)} for key, (kind, value) in targets.items()},
        "focus": list(row.focus) if row else list(DEFAULT_FOCUS),
        "hide_energy": bool(row and row.hide_energy),
        "remind_gap": bool(row and row.remind_gap),
        "version": row.version if row else 0,
    }


def get_profile(db, user_id):
    return profile_view(_profile_row(db, user_id))


def update_profile(db, user_id, key, body):
    def action(op):
        row = _profile_row(db, user_id, lock=True)
        if (row.version if row else 0) != body.expected_version:
            raise AppError(409, "VERSION_CONFLICT", "Nutrition profile changed")
        if row is None:
            row = NutritionProfile(user_id=user_id, version=0)
            db.add(row)
        row.enabled = body.enabled
        row.template = body.template
        row.targets = (
            {key: {"kind": t.kind, "value": _text(t.value)} for key, t in body.targets.items()}
            if body.targets else None
        )
        row.focus = list(body.focus)
        row.hide_energy = body.hide_energy
        row.remind_gap = body.remind_gap
        row.version += 1
        row.updated_at = utcnow()
        db.flush()
        return profile_view(row)

    return run_operation(db, user_id, key, "nutrition_profile", body.model_dump(mode="json"), action)


def enabled(db, user_id):
    row = _profile_row(db, user_id)
    return bool(row and row.enabled)


def _amount(summary, key):
    if key in FOOD_GROUP_TARGETS:
        grams = summary["food_groups"].get(FOOD_GROUP_TARGETS[key], Decimal(0))
        return grams, summary["coverage"]
    entry = summary["nutrients"][key]
    return entry["amount"] if entry["amount"] is not None else Decimal(0), entry["coverage"]


def _status(kind, ratio):
    if kind == "max":
        return "over" if ratio > 1 else "within"
    if ratio < Decimal("0.5"):
        return "low"
    if ratio < Decimal("0.9"):
        return "near"
    if kind == "around" and ratio > Decimal("1.1"):
        return "above"
    return "met"


def evaluate(summary, targets):
    """One entry per target. Remaining is what is left to reach a minimum, or of a limit."""
    result = []
    for key in TARGET_KEYS:
        if key not in targets:
            continue
        kind, value = targets[key]
        amount, coverage = _amount(summary, key)
        enough = coverage is not None and coverage >= COVERAGE_THRESHOLD
        ratio = amount / value
        result.append({
            "key": key,
            "kind": kind,
            "target": _text(value, "0.1"),
            "amount": _text(amount, "0.1"),
            "coverage": _text(coverage, "0.01"),
            "ratio": _text(ratio, "0.01"),
            "remaining": _text(value - amount, "0.1"),
            "status": _status(kind, ratio) if enough else "insufficient_data",
        })
    return result


def _missing(measured_items):
    seen, result = set(), []
    for item in measured_items:
        if item["reason"] in (None, "skip"):
            continue
        marker = (item.get("ingredient_id"), item["name"], item["reason"])
        if marker not in seen:
            seen.add(marker)
            result.append({"ingredient_id": item.get("ingredient_id"), "name": item["name"],
                           "reason": item["reason"]})
    return result


SLOT_ORDER = {"breakfast": 0, "lunch": 1, "dinner": 2, "snack": 3}


def _logs(db, user_id, start, end):
    rows = db.scalars(
        select(MealLog)
        .where(MealLog.user_id == user_id, MealLog.status == "active",
               MealLog.eaten_on >= start, MealLog.eaten_on <= end)
    ).all()
    # Meals read in the order of the day; MySQL DATETIME has whole seconds, so ties are common.
    return sorted(rows, key=lambda log: (log.eaten_on, SLOT_ORDER[log.meal_slot], log.created_at, log.id))


def day_report(db, user_id, day):
    row = _profile_row(db, user_id)
    logs = _logs(db, user_id, day, day)
    measured = measure_logs(db, user_id, logs)
    items = [item for log in logs for item in measured[log.id]]
    summary = summarize(items)
    return {
        "date": day.isoformat(),
        "profile": profile_view(row),
        "meals": [meal_view(log, measured[log.id]) for log in logs],
        "totals": summary_view(summary),
        "targets": evaluate(summary, targets_of(row)),
        "missing": _missing(items),
    }


def period_summary(db, user_id, days, end=None):
    end = end or shanghai_now().date()
    start = end - timedelta(days=days - 1)
    row = _profile_row(db, user_id)
    logs = _logs(db, user_id, start, end)
    measured = measure_logs(db, user_id, logs)
    by_day = {}
    for log in logs:
        by_day.setdefault(log.eaten_on, []).append(log)
    daily, counted = [], []
    for offset in range(days):
        day = start + timedelta(days=offset)
        day_logs = by_day.get(day, [])
        summary = summarize([item for log in day_logs for item in measured[log.id]])
        slots = len({log.meal_slot for log in day_logs})
        # Days with fewer than two logged meals would mostly measure forgetting to log.
        is_counted = slots >= COUNTED_DAY_SLOTS
        if is_counted:
            counted.append(summary)
        daily.append({"date": day.isoformat(), "meals": len(day_logs), "slots": slots,
                      "counted": is_counted, **summary_view(summary)})
    average = _average(counted)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "counted_days": len(counted),
        "profile": profile_view(row),
        "days": daily,
        "average": summary_view(average) if counted else None,
        "targets": evaluate(average, targets_of(row)) if counted else [],
    }


def _average(summaries):
    """Mean per counted day; coverage is the weakest day's, so one bad day is not hidden."""
    if not summaries:
        return None
    count = Decimal(len(summaries))

    def weakest(values):
        return None if any(v is None for v in values) else min(values)

    nutrients = {}
    for key in summaries[0]["nutrients"]:
        amounts = [s["nutrients"][key]["amount"] for s in summaries]
        known = [a for a in amounts if a is not None]
        nutrients[key] = {
            "amount": sum(known, Decimal(0)) / count if known else None,
            "coverage": weakest([s["nutrients"][key]["coverage"] for s in summaries]),
        }
    groups = {}
    for summary in summaries:
        for group, grams in summary["food_groups"].items():
            groups[group] = groups.get(group, Decimal(0)) + grams
    grams = [s["grams"] for s in summaries]
    return {
        "grams": None if any(g is None for g in grams) else sum(grams, Decimal(0)) / count,
        "coverage": weakest([s["coverage"] for s in summaries]),
        "nutrients": nutrients,
        "food_groups": {group: total / count for group, total in groups.items()},
    }


def home_section(db, user_id):
    row = _profile_row(db, user_id)
    if not (row and row.enabled):
        return {"enabled": False}
    report = day_report(db, user_id, shanghai_now().date())
    focus = set(row.focus)
    return {
        "enabled": True,
        "date": report["date"],
        "hide_energy": row.hide_energy,
        "meals": len(report["meals"]),
        "coverage": report["totals"]["coverage"],
        "targets": [t for t in report["targets"] if t["key"] in focus],
        "missing": report["missing"][:5],
        "leftovers": leftovers(db, user_id)[:3],
    }
