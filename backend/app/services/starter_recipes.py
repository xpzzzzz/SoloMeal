"""The home dishes a new kitchen starts with: one serving each, recipes and food names only.

They become the user's own recipes, to edit or delete like any other. Nothing here touches stock,
and a kitchen that already has a dish, by whatever name, keeps its own version of it.

An id starts with the dish's place in the list, the best known first. It is kept as the recipe's
source_ref, so an id must not change once it has been released."""

import json
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select

from ..models.food import Ingredient, IngredientAlias, Recipe, RecipeIngredient
from ..models.identity import new_id
from .food import normalize, run_operation
from .food_names import canonical
from .nutrition import library

PACK_PATH = Path(__file__).resolve().parents[1] / "data" / "recipes" / "starter-v1.json"
SOURCE = "SoloMeal 自带菜谱"
SOURCE_TYPE = "starter"


@lru_cache(maxsize=1)
def pack():
    return json.loads(PACK_PATH.read_text(encoding="utf-8"))


def equipment():
    """Every tool the dishes need, the most used first."""
    uses = [tool for recipe in pack()["recipes"] for tool in recipe["equipment"]]
    return sorted(dict.fromkeys(uses), key=lambda tool: -uses.count(tool))


def missing(db, user_id):
    """The dishes this kitchen does not have, under any of the names it could go by."""
    rows = db.execute(select(Recipe.name, Recipe.source_ref, Recipe.source_type).where(
        Recipe.user_id == user_id)).all()
    own = db.execute(select(IngredientAlias.alias, Ingredient.name).join(
        Ingredient, Ingredient.id == IngredientAlias.ingredient_id).where(
            IngredientAlias.user_id == user_id)).all()
    own = sorted(own, key=lambda pair: -len(pair[0]))
    names = {canonical(normalize(row.name), own) for row in rows}
    # A renamed dish is still the one that came with the app.
    kept = {row.source_ref for row in rows if row.source_type == SOURCE_TYPE}
    return [recipe for recipe in pack()["recipes"]
            if recipe["id"] not in kept and canonical(recipe["name"], own) not in names]


def status(db, user_id):
    installed = db.scalar(select(Recipe.id).where(
        Recipe.user_id == user_id, Recipe.source_type == SOURCE_TYPE).limit(1))
    return {"total": len(pack()["recipes"]), "missing": len(missing(db, user_id)),
            "installed": installed is not None}


def add_missing(db, user_id):
    """Add them in the caller's transaction. `skipped` names the dishes this kitchen cannot take
    because it counts a food in a unit that the recipe's amount does not convert to."""
    wanted, lines, skipped = missing(db, user_id), [], []
    foods = _Foods(db, user_id)
    for recipe in wanted:
        amounts = _amounts(foods, recipe)
        if amounts is None:
            skipped.append(recipe["name"])
            continue
        row = Recipe(
            id=new_id(), user_id=user_id, name=recipe["name"], servings=1, minutes=recipe["minutes"],
            equipment=recipe["equipment"], steps=recipe["steps"], source=SOURCE,
            source_type=SOURCE_TYPE, source_ref=recipe["id"], cooking_methods=recipe["methods"])
        db.add(row)
        lines += [RecipeIngredient(user_id=user_id, recipe_id=row.id, ingredient_id=foods.keep(name).id,
                                   quantity=quantity, optional=optional)
                  for name, quantity, optional in amounts]
    db.flush()  # The lines point at both the recipes and the new foods.
    db.add_all(lines)
    db.flush()
    return {"added": len(wanted) - len(skipped), "skipped": skipped}


def install(db, user_id, key):
    return run_operation(db, user_id, key, "install_starter_recipes", {"version": 1},
                         lambda op: add_missing(db, user_id))


class _Foods:
    """The kitchen's own food behind each name in the pack, or a new one."""

    def __init__(self, db, user_id):
        self.db, self.user_id, self.found = db, user_id, {}
        items = db.scalars(select(Ingredient).where(
            Ingredient.user_id == user_id).order_by(Ingredient.name)).all()
        by_id = {item.id: item for item in items}
        self.named = {alias: by_id[item_id] for alias, item_id in db.execute(select(
            IngredientAlias.alias, IngredientAlias.ingredient_id).where(IngredientAlias.user_id == user_id))}
        self.named |= {item.name: item for item in items}
        # 西红柿 is this kitchen's 番茄. But its 生抽 is not its 老抽, though the library has one
        # soy sauce for both, so a food the pack knows by its own name stands for itself only.
        self.synonyms = {library().match(item.name): item for item in reversed(items)
                         if library().match(item.name) and item.name not in pack()["foods"]}

    def get(self, name):
        if name not in self.found:
            spec = pack()["foods"][name]
            self.found[name] = (self.named.get(name) or self.synonyms.get(library().match(name))
                                or Ingredient(id=new_id(), user_id=self.user_id, name=name,
                                              unit=spec["unit"], is_staple=spec.get("staple", False)))
        return self.found[name]

    def keep(self, name):
        """The same food, saved with the kitchen: one that only a skipped dish uses never is."""
        item = self.get(name)
        self.db.add(item)
        return item


def _amounts(foods, recipe):
    """One (name, quantity, optional) for each food of this kitchen; None when a needed one has no
    amount in the unit it is counted in."""
    amounts = {}
    for optional, lines in ((False, recipe["ingredients"]), (True, recipe.get("optional", {}))):
        for name, quantity in lines.items():
            item = foods.get(name)
            value = _convert(Decimal(quantity), name, pack()["foods"][name]["unit"], item.unit)
            if value is None and not optional:
                return None
            if value is None:
                continue
            if item.id not in amounts:
                amounts[item.id] = (name, value, optional)
            elif amounts[item.id][2] == optional:
                # Two names of the pack are one food here, as with a plain 酱油 for 生抽 and 老抽.
                amounts[item.id] = (amounts[item.id][0], amounts[item.id][1] + value, optional)
    return list(amounts.values())


def _convert(quantity, name, unit, target):
    if unit == target:
        return quantity
    food = library().foods.get(library().match(name)) or {}
    # The pack's liquids are close to water; only a piece needs a weight that somebody measured.
    grams = {"g": Decimal(1), "ml": _factor(food, "g_per_ml") or Decimal(1),
             "piece": _factor(food, "grams_per_piece")}
    if not grams[unit] or not grams[target]:
        return None
    return max(Decimal(1), (quantity * grams[unit] / grams[target]).quantize(Decimal(1), ROUND_HALF_UP))


def _factor(food, key):
    return Decimal(str(food[key])) if food.get(key) else None
