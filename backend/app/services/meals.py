"""Meal logs: what was eaten, when, and from where.

A log keeps the eaten items (ingredient quantities, reference grams or label values), not
their nutrients, so the numbers follow the user's latest ingredient settings when read.
Eating straight from inventory deducts batches first-expiring-first in the same
transaction, and deleting that log puts the food back.
"""
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import func, select, update

from ..core.errors import AppError
from ..models.food import CookingRecord, Ingredient, InventoryBatch, InventoryEvent, utcnow
from ..models.nutrition import MealLog
from .food import convert, owned, run_operation
from .home import SHANGHAI
from .nutrition import (
    Setting,
    _resolve,
    _text,
    item_view,
    library,
    measure,
    settings_for,
    summarize,
    summary_view,
)
from .quantities import required_quantities

BACKFILL_DAYS = 30
LEFTOVER_DAYS = 3
STORAGE_LIMIT = Decimal("99999999999.999")


def shanghai_now():
    return datetime.now(timezone.utc).astimezone(SHANGHAI)


def default_slot(moment):
    hour = moment.hour
    if 4 <= hour < 10:
        return "breakfast"
    if 10 <= hour < 15:
        return "lunch"
    if 15 <= hour < 21:
        return "dinner"
    return "snack"


def check_day(day, today):
    if not today - timedelta(days=BACKFILL_DAYS) <= day <= today:
        raise AppError(422, "MEAL_DATE_OUT_OF_RANGE", "Meals can be logged for the last 30 days")


def eaten_portion(db, user_id, cooking_id, exclude=None):
    query = select(func.coalesce(func.sum(MealLog.portion), 0)).where(
        MealLog.user_id == user_id, MealLog.cooking_id == cooking_id, MealLog.status == "active"
    )
    if exclude is not None:
        query = query.where(MealLog.id != exclude)
    return Decimal(db.scalar(query))


def cooking_items(record, portion):
    snapshot = record.recipe_snapshot
    cooked = required_quantities(snapshot, record.servings, snapshot.get("include_optional", False))
    lines = {line["ingredient_id"]: line for line in snapshot["ingredients"]}
    return [
        {
            "ingredient_id": ingredient_id,
            "name": lines[ingredient_id]["name"],
            "unit": lines[ingredient_id]["unit"],
            "quantity": _text(quantity * portion / record.servings),
        }
        for ingredient_id, quantity in sorted(cooked.items())
    ]


def _cooking_log(db, user_id, source):
    record = owned(db, CookingRecord, source.cooking_id, user_id, lock=True)
    if record.status != "completed":
        raise AppError(409, "COOKING_RETRACTED", "Retracted cooking cannot be logged")
    remaining = record.servings - eaten_portion(db, user_id, record.id)
    if source.portion > remaining:
        raise AppError(409, "MEAL_PORTION_EXCEEDS", "More servings than remain from this cooking")
    return {
        "source_type": "cooking",
        "title": record.recipe_snapshot["name"][:100],
        "cooking_id": record.id,
        "portion": source.portion,
        "items": cooking_items(record, source.portion),
    }


def _inventory_log(db, user_id, op, source):
    item = owned(db, Ingredient, source.ingredient_id, user_id)
    quantity = convert(source.quantity, source.unit, item.unit)
    batches = db.scalars(
        select(InventoryBatch)
        .where(InventoryBatch.user_id == user_id, InventoryBatch.ingredient_id == item.id)
        .order_by(InventoryBatch.id)
        .with_for_update()
    ).all()
    usable = sorted(_usable_batches(batches), key=lambda b: (b.expires_on or date.max, b.created_at, b.id))
    remaining, consumed = quantity, []
    for batch in usable:
        taken = min(batch.quantity, remaining)
        if taken > 0:
            consumed.append((batch, taken))
            remaining -= taken
    if remaining > 0:
        raise AppError(409, "INSUFFICIENT_STOCK", "Not enough usable inventory")
    for batch, taken in consumed:
        batch.quantity -= taken
        batch.version += 1
        db.add(InventoryEvent(user_id=user_id, batch_id=batch.id, operation_id=op.id, delta=-taken,
                              reason="meal", batch_version=batch.version))
    return {
        "source_type": "inventory",
        "title": item.name[:100],
        "operation_id": op.id,
        "items": [{
            "ingredient_id": item.id,
            "name": item.name,
            "unit": item.unit,
            "quantity": _text(quantity),
            "consumed": [{"batch_id": b.id, "quantity": _text(t)} for b, t in consumed],
        }],
    }


def _source_log(db, user_id, op, source):
    if source.type == "cooking":
        return _cooking_log(db, user_id, source)
    if source.type == "inventory":
        return _inventory_log(db, user_id, op, source)
    if source.type == "food":
        food = library().foods.get(source.reference_id)
        if food is None:
            raise AppError(422, "NUTRITION_REFERENCE_UNKNOWN", "Unknown reference food")
        return {"source_type": "food", "title": food["name"],
                "items": [{"reference_id": food["id"], "name": food["name"], "grams": _text(source.grams)}]}
    if source.type == "label":
        return {"source_type": "label", "title": source.name, "items": [{
            "name": source.name,
            "per_100": {key: _text(value) for key, value in source.per_100.items()},
            "basis": source.basis,
            "amount": _text(source.amount),
            "g_per_ml": _text(source.g_per_ml),
            "food_group": source.food_group,
        }]}
    return {"source_type": "note", "title": source.name, "items": [{"name": source.name}]}


def add_meal(db, user_id, key, body, *, operation=None):
    def action(op):
        now = shanghai_now()
        day = body.eaten_on or now.date()
        check_day(day, now.date())
        fields = _source_log(db, user_id, op, body.source)
        log = MealLog(user_id=user_id, eaten_on=day, meal_slot=body.meal_slot or default_slot(now), **fields)
        db.add(log)
        db.flush()
        return meal_views(db, user_id, [log])[0]

    if operation is not None:
        return action(operation)
    return run_operation(db, user_id, key, "meal_log", body.model_dump(mode="json"), action)


def _usable_batches(batches):
    today = date.today()
    return [b for b in batches if not b.archived and (b.expires_on is None or b.expires_on >= today)]


def preview_meal(db, user_id, body):
    """Check a proposed meal without writing it: (state that must still hold, what to show).

    The same rules as logging it: a retracted cooking, more servings than are left or more than
    the usable stock all fail here, and the estimate shown is computed the way the log will be read.
    """
    source = body.source
    if source.type == "cooking":
        record = owned(db, CookingRecord, source.cooking_id, user_id)
        if record.status != "completed":
            raise AppError(409, "COOKING_RETRACTED", "Retracted cooking cannot be logged")
        eaten = eaten_portion(db, user_id, record.id)
        if source.portion > record.servings - eaten:
            raise AppError(409, "MEAL_PORTION_EXCEEDS", "More servings than remain from this cooking")
        title, entries = record.recipe_snapshot["name"], cooking_items(record, source.portion)
        state = {"cooking_id": record.id, "status": record.status, "eaten": _text(eaten)}
        detail = {"portion": _text(source.portion), "servings": record.servings}
    elif source.type == "inventory":
        item = owned(db, Ingredient, source.ingredient_id, user_id)
        quantity = convert(source.quantity, source.unit, item.unit)
        batches = db.scalars(select(InventoryBatch).where(
            InventoryBatch.user_id == user_id, InventoryBatch.ingredient_id == item.id)).all()
        usable = sum((b.quantity for b in _usable_batches(batches)), Decimal(0))
        if usable < quantity:
            raise AppError(409, "INSUFFICIENT_STOCK", "Not enough usable inventory")
        title = item.name
        entries = [{"ingredient_id": item.id, "name": item.name, "unit": item.unit, "quantity": _text(quantity)}]
        state = {"ingredient_id": item.id, "usable": _text(usable)}
        detail = {"quantity": _text(quantity), "unit": item.unit}
    else:
        food = library().foods.get(source.reference_id)
        if food is None:
            raise AppError(422, "NUTRITION_REFERENCE_UNKNOWN", "Unknown reference food")
        title = food["name"]
        entries = [{"reference_id": food["id"], "name": food["name"], "grams": _text(source.grams)}]
        state = {"reference_id": food["id"]}
        detail = {"grams": _text(source.grams)}
    draft = SimpleNamespace(id="preview", items=entries)
    summary = summarize(measure_logs(db, user_id, [draft])["preview"])
    nutrients = summary["nutrients"]
    return state, {
        "action": "记一餐",
        "name": title[:100],
        "meal": {
            "meal_slot": body.meal_slot,
            **detail,
            "energy_kcal": _text(nutrients["energy_kcal"]["amount"], "1"),
            "protein_g": _text(nutrients["protein_g"]["amount"], "0.1"),
            "coverage": _text(summary["coverage"], "0.01"),
        },
    }


def _active(db, user_id, meal_id, expected_version):
    log = owned(db, MealLog, meal_id, user_id, lock=True)
    if log.status != "active":
        raise AppError(409, "MEAL_NOT_ACTIVE", "This meal was deleted or its cooking was undone")
    if log.version != expected_version:
        raise AppError(409, "VERSION_CONFLICT", "Meal changed")
    return log


def update_meal(db, user_id, key, meal_id, body):
    def action(op):
        log = _active(db, user_id, meal_id, body.expected_version)
        allowed = {"cooking": "portion", "food": "grams", "label": "amount"}.get(log.source_type)
        amounts = body.model_fields_set & {"portion", "grams", "amount"}
        if amounts - {allowed}:
            raise AppError(422, "MEAL_FIELD_MISMATCH", "This kind of meal cannot change that amount")
        if "eaten_on" in body.model_fields_set:
            check_day(body.eaten_on, shanghai_now().date())
            log.eaten_on = body.eaten_on
        if "meal_slot" in body.model_fields_set:
            log.meal_slot = body.meal_slot
        if "portion" in amounts:
            record = owned(db, CookingRecord, log.cooking_id, user_id, lock=True)
            if body.portion > record.servings - eaten_portion(db, user_id, record.id, exclude=log.id):
                raise AppError(409, "MEAL_PORTION_EXCEEDS", "More servings than remain from this cooking")
            log.portion = body.portion
            log.items = cooking_items(record, body.portion)
        if "grams" in amounts:
            log.items = [{**log.items[0], "grams": _text(body.grams)}]
        if "amount" in amounts:
            log.items = [{**log.items[0], "amount": _text(body.amount)}]
        log.version += 1
        log.updated_at = utcnow()
        db.flush()
        return meal_views(db, user_id, [log])[0]

    return run_operation(db, user_id, key, "meal_update",
                         {"meal_id": str(meal_id), **body.model_dump(mode="json", exclude_unset=True)}, action)


def delete_meal(db, user_id, key, meal_id, body):
    def action(op):
        log = _active(db, user_id, meal_id, body.expected_version)
        if log.source_type == "inventory":
            for line in sorted(log.items[0]["consumed"], key=lambda entry: entry["batch_id"]):
                batch = owned(db, InventoryBatch, line["batch_id"], user_id, lock=True)
                restored = Decimal(line["quantity"])
                batch.quantity += restored
                if batch.quantity > STORAGE_LIMIT:
                    raise AppError(409, "QUANTITY_TOO_LARGE", "Restored quantity exceeds capacity")
                batch.version += 1
                db.add(InventoryEvent(user_id=user_id, batch_id=batch.id, operation_id=op.id,
                                      delta=restored, reason="meal_undo", batch_version=batch.version))
        log.status = "deleted"
        log.version += 1
        log.updated_at = utcnow()
        return {"id": log.id, "status": log.status, "version": log.version}

    return run_operation(db, user_id, key, "meal_delete",
                         {"meal_id": str(meal_id), **body.model_dump()}, action)


def void_for_cooking(db, user_id, cooking_id):
    """Undoing a cooking also takes back the meals eaten from it, in the same transaction."""
    db.execute(
        update(MealLog)
        .where(MealLog.user_id == user_id, MealLog.cooking_id == cooking_id, MealLog.status == "active")
        .values(status="voided", version=MealLog.version + 1, updated_at=utcnow())
    )


def measure_logs(db, user_id, logs):
    """Measured items per log, resolving every ingredient of every log in one pass."""
    ingredient_ids = {
        entry["ingredient_id"] for log in logs for entry in log.items if "ingredient_id" in entry
    }
    ingredients = {}
    if ingredient_ids:
        ingredients = {i.id: i for i in db.scalars(
            select(Ingredient).where(Ingredient.user_id == user_id, Ingredient.id.in_(sorted(ingredient_ids)))
        )}
    settings = settings_for(db, user_id, [ingredients[i] for i in sorted(ingredients)])
    return {log.id: [_measure_entry(entry, settings) for entry in log.items] for log in logs}


def _measure_entry(entry, settings):
    if "ingredient_id" in entry:
        setting = settings.get(entry["ingredient_id"]) or _resolve(None, None)
        quantity = Decimal(entry["quantity"])
        grams, values, reason = measure(quantity, entry["unit"], setting)
        return {"ingredient_id": entry["ingredient_id"], "name": entry["name"], "unit": entry["unit"],
                "quantity": quantity, "status": setting.status, "food_group": setting.food_group,
                "grams": grams, "values": values, "reason": reason}
    if "reference_id" in entry:
        setting = replace(_resolve(None, entry["reference_id"]), edible_fraction=Decimal(1))
        grams = Decimal(entry["grams"])
        measured_grams, values, reason = measure(grams, "g", setting)
        return {"reference_id": entry["reference_id"], "name": entry["name"], "unit": "g",
                "quantity": grams, "status": setting.status, "food_group": setting.food_group,
                "grams": measured_grams, "values": values, "reason": reason}
    if "per_100" in entry:
        setting = Setting(
            status="custom", version=0, reference=None,
            per_100={key: Decimal(value) for key, value in entry["per_100"].items()},
            basis=entry["basis"], label=entry["name"], food_group=entry["food_group"],
            grams_per_piece=None, g_per_ml=Decimal(entry["g_per_ml"]) if entry["g_per_ml"] else None,
            edible_fraction=Decimal(1), row=None,
        )
        amount = Decimal(entry["amount"])
        grams, values, reason = measure(amount, entry["basis"], setting)
        measured = {"name": entry["name"], "unit": entry["basis"], "quantity": amount, "status": "custom",
                    "food_group": entry["food_group"], "grams": grams, "values": values, "reason": reason}
        if grams is None:
            measured.update(reason=None, weight=amount)
        return measured
    return {"name": entry["name"], "unit": None, "quantity": None, "status": "note", "food_group": None,
            "grams": None, "values": {}, "reason": "note"}


def meal_view(log, measured):
    items = []
    for entry in measured:
        view = item_view({**entry, "ingredient_id": entry.get("ingredient_id")})
        view["reference_id"] = entry.get("reference_id")
        items.append(view)
    return {
        "id": log.id,
        "eaten_on": log.eaten_on.isoformat(),
        "meal_slot": log.meal_slot,
        "source_type": log.source_type,
        "title": log.title,
        "cooking_id": log.cooking_id,
        "portion": _text(log.portion),
        "status": log.status,
        "version": log.version,
        "created_at": log.created_at,
        **summary_view(summarize(measured)),
        "items": items,
    }


def meal_views(db, user_id, logs):
    measured = measure_logs(db, user_id, logs)
    return [meal_view(log, measured[log.id]) for log in logs]


def leftovers(db, user_id):
    since = utcnow() - timedelta(days=LEFTOVER_DAYS)
    records = db.scalars(
        select(CookingRecord)
        .where(CookingRecord.user_id == user_id, CookingRecord.status == "completed",
               CookingRecord.created_at >= since)
        .order_by(CookingRecord.created_at.desc(), CookingRecord.id)
    ).all()
    if not records:
        return []
    eaten = dict(db.execute(
        select(MealLog.cooking_id, func.sum(MealLog.portion))
        .where(MealLog.user_id == user_id, MealLog.status == "active",
               MealLog.cooking_id.in_([r.id for r in records]))
        .group_by(MealLog.cooking_id)
    ).all())
    result = []
    for record in records:
        portion = Decimal(eaten.get(record.id) or 0)
        if portion < record.servings:
            result.append({
                "cooking_id": record.id,
                "title": record.recipe_snapshot["name"],
                "servings": record.servings,
                "eaten": _text(portion),
                "remaining": _text(record.servings - portion),
                "created_at": record.created_at,
            })
    return result
