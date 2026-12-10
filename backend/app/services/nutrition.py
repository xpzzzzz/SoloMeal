"""Nutrition estimates from the bundled reference library and per-ingredient settings.

All arithmetic is Decimal. A value that is not known is left out, never treated as zero,
and every total carries the share of weight whose value is known (coverage). Conversions
between count, mass and volume only use factors from the library or from the user.
"""
import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select

from ..core.errors import AppError
from ..models.food import Ingredient, IngredientAlias, Recipe, RecipeIngredient, utcnow
from ..models.nutrition import IngredientNutrition
from ..schemas.nutrition import NUTRIENT_KEYS
from .food import normalize, owned, run_operation
from .quantities import selected_lines

LIBRARY_PATH = Path(__file__).resolve().parents[1] / "data" / "nutrition" / "reference-foods-v1.json"
HUNDRED = Decimal(100)


@dataclass(frozen=True)
class Library:
    dataset_version: str
    source: dict
    foods: dict
    names: dict

    def match(self, label):
        return self.names.get(normalize(label))


@lru_cache(maxsize=1)
def library():
    data = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
    foods, names = {}, {}
    for food in data["foods"]:
        foods[food["id"]] = food
        for label in (food["name"], *food["aliases"]):
            names[normalize(label)] = food["id"]
    return Library(data["dataset_version"], data["source"], foods, names)


def _decimal(value):
    return None if value is None else Decimal(str(value))


def _text(value, places="0.001"):
    if value is None:
        return None
    return format(value.quantize(Decimal(places), rounding=ROUND_HALF_UP).normalize(), "f")


def food_view(food):
    return {
        "id": food["id"],
        "name": food["name"],
        "aliases": food["aliases"],
        "food_group": food["food_group"],
        "per_100g": food["per_100g"],
        "assumed_zero": food["assumed_zero"],
        "edible_fraction": food["edible_fraction"],
        "grams_per_piece": food["grams_per_piece"],
        "g_per_ml": food["g_per_ml"],
        "note": food["note"],
        "fdc_id": food["fdc_id"],
        "fdc_description": food["fdc_description"],
    }


def search_foods(query, limit=20):
    lib = library()
    label = normalize(query)
    ranked = []
    for order, food in enumerate(lib.foods.values()):
        names = [normalize(food["name"]), *(normalize(a) for a in food["aliases"])]
        if label in names:
            rank = 0
        elif any(name.startswith(label) for name in names):
            rank = 1
        elif any(label in name for name in names):
            rank = 2
        else:
            continue
        ranked.append((rank, order, food))
    ranked.sort(key=lambda entry: entry[:2])
    return {
        "dataset_version": lib.dataset_version,
        "items": [food_view(food) for _, _, food in ranked[:limit]],
    }


@dataclass(frozen=True)
class Setting:
    """What one ingredient's nutrition resolves to after overrides and auto-matching."""

    status: str  # auto | confirmed | custom | skip | unmatched
    version: int
    reference: dict | None
    per_100: dict
    basis: str
    label: str | None
    food_group: str | None
    grams_per_piece: Decimal | None
    g_per_ml: Decimal | None
    edible_fraction: Decimal
    row: IngredientNutrition | None


def _resolve(row, auto_reference):
    lib = library()
    if row is None:
        food = lib.foods.get(auto_reference) if auto_reference else None
        status = "auto" if food else "unmatched"
        row_values = {}
    else:
        food = lib.foods.get(row.reference_id) if row.mode == "reference" else None
        if row.mode == "reference" and food is None:
            # A reference id that a later library version dropped reads as unmatched.
            status = "unmatched"
        else:
            status = {"reference": "confirmed", "custom": "custom", "skip": "skip"}[row.mode]
        row_values = {
            "food_group": row.food_group,
            "grams_per_piece": row.grams_per_piece,
            "g_per_ml": row.g_per_ml,
            "edible_fraction": row.edible_fraction,
        }
    if row is not None and row.mode == "custom":
        per_100 = {key: Decimal(value) for key, value in (row.per_100 or {}).items()}
    elif food is not None:
        per_100 = {key: Decimal(value) for key, value in food["per_100g"].items()}
    else:
        per_100 = {}

    def pick(name, fallback):
        value = row_values.get(name)
        return value if value is not None else fallback

    return Setting(
        status=status,
        version=row.version if row is not None else 0,
        reference=food,
        per_100=per_100,
        basis=row.basis if row is not None and row.mode == "custom" else "g",
        label=row.label if row is not None else None,
        food_group=pick("food_group", food and food["food_group"]),
        grams_per_piece=pick("grams_per_piece", _decimal(food and food["grams_per_piece"])),
        g_per_ml=pick("g_per_ml", _decimal(food and food["g_per_ml"])),
        edible_fraction=pick("edible_fraction", _decimal(food and food["edible_fraction"]) or Decimal(1)),
        row=row,
    )


def settings_for(db, user_id, ingredients):
    """Resolve many ingredients with two queries, whatever their number."""
    ids = [item.id for item in ingredients]
    if not ids:
        return {}
    rows = {
        row.ingredient_id: row
        for row in db.scalars(
            select(IngredientNutrition).where(
                IngredientNutrition.user_id == user_id, IngredientNutrition.ingredient_id.in_(ids)
            )
        )
    }
    lib = library()
    auto = {item.id: lib.match(item.name) for item in ingredients if item.id not in rows}
    unmatched = [item_id for item_id, ref in auto.items() if ref is None]
    if unmatched:
        for alias in db.scalars(
            select(IngredientAlias)
            .where(IngredientAlias.user_id == user_id, IngredientAlias.ingredient_id.in_(unmatched))
            .order_by(IngredientAlias.alias)
        ):
            if auto[alias.ingredient_id] is None:
                auto[alias.ingredient_id] = lib.match(alias.alias)
    return {item.id: _resolve(rows.get(item.id), auto.get(item.id)) for item in ingredients}


def setting_view(item, setting):
    row = setting.row
    return {
        "ingredient_id": item.id,
        "name": item.name,
        "unit": item.unit,
        "status": setting.status,
        "version": setting.version,
        "dataset_version": library().dataset_version,
        "reference": food_view(setting.reference) if setting.reference else None,
        "per_100": {key: _text(value) for key, value in setting.per_100.items()},
        "basis": setting.basis,
        "label": setting.label,
        "food_group": setting.food_group,
        "grams_per_piece": _text(setting.grams_per_piece),
        "g_per_ml": _text(setting.g_per_ml),
        "edible_fraction": _text(setting.edible_fraction),
        "overrides": {
            "food_group": row.food_group if row else None,
            "grams_per_piece": _text(row.grams_per_piece) if row else None,
            "g_per_ml": _text(row.g_per_ml) if row else None,
            "edible_fraction": _text(row.edible_fraction) if row else None,
        },
    }


def ingredient_nutrition(db, user_id, ingredient_id):
    item = owned(db, Ingredient, ingredient_id, user_id)
    return setting_view(item, settings_for(db, user_id, [item])[item.id])


def list_ingredient_nutrition(db, user_id, *, limit=None, offset=0):
    items = db.scalars(
        select(Ingredient).where(Ingredient.user_id == user_id)
        .order_by(Ingredient.name, Ingredient.id).limit(limit).offset(offset)
    ).all()
    settings = settings_for(db, user_id, items)
    return [setting_view(item, settings[item.id]) for item in items]


def update_ingredient_nutrition(db, user_id, key, ingredient_id, body):
    def action(op):
        item = owned(db, Ingredient, ingredient_id, user_id, lock=True)
        row = db.scalar(
            select(IngredientNutrition)
            .where(IngredientNutrition.ingredient_id == item.id, IngredientNutrition.user_id == user_id)
            .with_for_update()
        )
        if (row.version if row else 0) != body.expected_version:
            raise AppError(409, "VERSION_CONFLICT", "Nutrition setting changed")
        if body.mode == "reference" and body.reference_id not in library().foods:
            raise AppError(422, "NUTRITION_REFERENCE_UNKNOWN", "Unknown reference food")
        if row is None:
            row = IngredientNutrition(ingredient_id=item.id, user_id=user_id, version=0)
            db.add(row)
        row.mode = body.mode
        row.reference_id = body.reference_id
        row.per_100 = (
            {key: _text(value) for key, value in body.per_100.items()} if body.per_100 else None
        )
        row.basis = body.basis
        row.label = body.label
        row.food_group = body.food_group
        row.grams_per_piece = body.grams_per_piece
        row.g_per_ml = body.g_per_ml
        row.edible_fraction = body.edible_fraction
        row.version += 1
        row.updated_at = utcnow()
        db.flush()
        return setting_view(item, _resolve(row, None))

    return run_operation(
        db, user_id, key, "ingredient_nutrition",
        {"ingredient_id": str(ingredient_id), **body.model_dump(mode="json")}, action,
    )


def measure(quantity, unit, setting):
    """Edible grams and nutrient amounts for a quantity in the ingredient's own unit.

    Returns (grams, values, reason). grams is None when the weight cannot be derived;
    values only holds nutrients that are known; reason explains a gap for the UI.
    """
    if setting.status == "skip":
        return None, {}, "skip"
    edible = setting.edible_fraction
    if unit == "g":
        grams = quantity * edible
    elif unit == "ml":
        grams = quantity * setting.g_per_ml * edible if setting.g_per_ml else None
    elif unit == "piece":
        # Piece weights from the library are already edible weight.
        grams = quantity * setting.grams_per_piece if setting.grams_per_piece else None
    else:
        raise ValueError(f"Unsupported ingredient unit {unit}")
    if setting.basis == "ml":
        if unit == "ml":
            amount = quantity * edible
        else:
            amount = grams / setting.g_per_ml if grams is not None and setting.g_per_ml else None
    else:
        amount = grams
    if setting.status == "unmatched" or not setting.per_100:
        reason = "unmatched"
    elif amount is None:
        reason = "no_piece_weight" if unit == "piece" else "no_density"
    else:
        reason = None
    values = {}
    if reason is None:
        values = {key: amount * value / HUNDRED for key, value in setting.per_100.items()}
    if grams is None and reason is None:
        # Nutrients are known (custom ml basis) but weight is not: coverage cannot be weighed.
        reason = "no_density"
    return grams, values, reason


def _weight(item):
    # Coverage is weighed by edible grams. A packaged item entered per 100 ml without a
    # density has known nutrients but no grams; its millilitres stand in for the weighing
    # only, never for any nutrient or food-group amount.
    return item.get("weight", item["grams"])


def summarize(items):
    """Totals and per-nutrient coverage over measured items (skipped items excluded)."""
    counted = [item for item in items if item["reason"] != "skip"]
    weighable = all(_weight(item) is not None for item in counted)
    total = sum((_weight(item) for item in counted if _weight(item) is not None), Decimal(0))
    nutrients = {}
    for key in NUTRIENT_KEYS:
        known = [item for item in counted if key in item["values"]]
        amount = sum((item["values"][key] for item in known), Decimal(0))
        known_weight = sum((_weight(item) for item in known if _weight(item) is not None), Decimal(0))
        coverage = known_weight / total if weighable and total > 0 else None
        nutrients[key] = {"amount": amount if known else None, "coverage": coverage}
    with_data = sum(
        (_weight(item) for item in counted if item["values"] and _weight(item) is not None), Decimal(0)
    )
    grams_known = all(item["grams"] is not None for item in counted)
    grams = sum((item["grams"] for item in counted if item["grams"] is not None), Decimal(0))
    groups = {}
    for item in counted:
        if item["food_group"] and item["grams"] is not None:
            groups[item["food_group"]] = groups.get(item["food_group"], Decimal(0)) + item["grams"]
    return {
        "grams": grams if grams_known else None,
        "coverage": with_data / total if weighable and total > 0 else None,
        "nutrients": nutrients,
        "food_groups": groups,
    }


def scale_summary(summary, factor):
    return {
        "grams": None if summary["grams"] is None else summary["grams"] * factor,
        "coverage": summary["coverage"],
        "nutrients": {
            key: {
                "amount": None if entry["amount"] is None else entry["amount"] * factor,
                "coverage": entry["coverage"],
            }
            for key, entry in summary["nutrients"].items()
        },
        "food_groups": {group: grams * factor for group, grams in summary["food_groups"].items()},
    }


def summary_view(summary):
    return {
        "grams": _text(summary["grams"], "0.1"),
        "coverage": _text(summary["coverage"], "0.01"),
        "nutrients": {
            key: {"amount": _text(entry["amount"], "0.1"), "coverage": _text(entry["coverage"], "0.01")}
            for key, entry in summary["nutrients"].items()
        },
        "food_groups": {group: _text(grams, "0.1") for group, grams in sorted(summary["food_groups"].items())},
    }


def measure_lines(db, user_id, lines):
    """lines: (ingredient, quantity) pairs in the ingredient's unit."""
    settings = settings_for(db, user_id, [item for item, _ in lines])
    measured = []
    for item, quantity in lines:
        setting = settings[item.id]
        grams, values, reason = measure(quantity, item.unit, setting)
        measured.append({
            "ingredient_id": item.id,
            "name": item.name,
            "unit": item.unit,
            "quantity": quantity,
            "status": setting.status,
            "food_group": setting.food_group,
            "grams": grams,
            "values": values,
            "reason": reason,
        })
    return measured


def item_view(item):
    return {
        "ingredient_id": item["ingredient_id"],
        "name": item["name"],
        "unit": item["unit"],
        "quantity": _text(item["quantity"]),
        "status": item["status"],
        "food_group": item["food_group"],
        "grams": _text(item["grams"], "0.1"),
        "reason": item["reason"],
    }


def recipe_nutrition(db, user_id, recipe_id, portion=Decimal(1), include_optional=False):
    recipe = owned(db, Recipe, recipe_id, user_id)
    rows = db.execute(
        select(RecipeIngredient, Ingredient)
        .join(Ingredient, RecipeIngredient.ingredient_id == Ingredient.id)
        .where(RecipeIngredient.recipe_id == recipe.id, RecipeIngredient.user_id == user_id)
        .order_by(Ingredient.id)
    ).all()
    wanted = {
        line["ingredient_id"]
        for line in selected_lines(
            {"ingredients": [{"ingredient_id": r.ingredient_id, "optional": r.optional} for r, _ in rows]},
            include_optional,
        )
    }
    lines = [(item, line.quantity) for line, item in rows if line.ingredient_id in wanted]
    measured = measure_lines(db, user_id, lines)
    whole = summarize(measured)
    return {
        "recipe_id": recipe.id,
        "recipe_version": recipe.version,
        "servings": recipe.servings,
        "portion": _text(portion),
        "include_optional": include_optional,
        "dataset_version": library().dataset_version,
        **summary_view(scale_summary(whole, portion / recipe.servings)),
        "items": [item_view(item) for item in measured],
    }
