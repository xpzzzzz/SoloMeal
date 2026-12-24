"""Read-only previews for explicitly approved inventory mutations."""

import time
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ..core.errors import AppError
from ..models.food import CookingConsumption, CookingRecord, Ingredient, InventoryBatch, Recipe
from ..schemas.agent import AgentMealInput, StockInput, UndoInput
from ..schemas.food import CookingInput
from ..schemas.planning import PlanningInput
from . import food, plans
from .planning import recommend
from .quantities import required_quantities, staple_ids
from .recommendation_reason import because
from .spoken import NAMES, plain

SCHEMAS = {"prepare_inventory": StockInput, "prepare_cooking": CookingInput, "prepare_undo": UndoInput,
           "prepare_meal_log": AgentMealInput}


class Refused(AppError):
    """A refusal whose reason the assistant can pass on as it stands."""

    def __init__(self, code, message, why):
        super().__init__(409, code, message)
        self.why = why


def infeasible(db, user_id, result, recipe_id):
    """Why the planner ruled out the dish that was asked for."""
    row = next(row for row in result["rejected"] if row["recipe_id"] == recipe_id)
    recipe = food.owned(db, Recipe, recipe_id, user_id)
    reason = because(row, {"minutes": recipe.minutes}, result["constraints"])
    return Refused("PLAN_INFEASIBLE", "Recipe does not satisfy current constraints", f"{recipe.name}{reason}。")


def _bought(db, user_id, line):
    """What one food of a purchase rests on, and what the card says about it."""
    if line.ingredient_id is not None:
        item = food.owned(db, Ingredient, line.ingredient_id, user_id)
        state = {"ingredient_id": item.id, "name": item.name, "unit": item.unit}
    else:
        state = {"ingredient_id": None, "name": food.normalize(line.name), "unit": line.unit}
        if food.listed(db, user_id, state["name"]):  # Added on the stock page in the meantime.
            raise AppError(409, "PLAN_STALE", "This food is listed now; prepare the action again")
    return state, {
        "name": state["name"], "quantity": str(food.convert(line.quantity, line.unit, state["unit"])),
        "unit": state["unit"], "location": line.location,
        "expires_on": line.expires_on.isoformat() if line.expires_on else None,
        **({"new": True} if state["ingredient_id"] is None else {})}


def preview(db, user_id, name, body):
    if name == "prepare_inventory":
        (state, display), *more = [_bought(db, user_id, line) for line in body.lines]
        display = {"action": "入库", **display}
        if more:
            state = {**state, "more": [row for row, _ in more]}
            display["more"] = [row for _, row in more]
    elif name == "prepare_cooking":
        recipe = food.recipe_view(db, user_id, body.recipe_id)
        # Time, equipment, budget and what to leave out this once are for choosing a dish. Here the user
        # has chosen one, and may well have cooked it already; only a saved exclusion still stands.
        options = recommend(db, user_id, PlanningInput(
            servings=body.servings, include_optional=body.include_optional, max_minutes=480,
            equipment=recipe["equipment"]))
        candidate = next((c for c in options["candidates"] if c["recipe"]["id"] == str(body.recipe_id)), None)
        if candidate is None:
            raise infeasible(db, user_id, options, str(body.recipe_id))
        if body.plan_id:
            plans.validate_confirmation(db, user_id, body)
        state = plans.state(db, user_id, recipe, candidate["time_estimate"])
        needed = required_quantities(recipe, body.servings, body.include_optional)
        available = {}
        for batch in food.list_batches(db, user_id):
            if batch["expiry_status"] != "expired":
                iid = batch["ingredient_id"]
                available[iid] = available.get(iid, Decimal(0)) + Decimal(batch["quantity"])
        lines = {line["ingredient_id"]: line for line in recipe["ingredients"]}
        short = [f"{lines[iid]['name']}还差{plain(qty - available.get(iid, Decimal(0)))}"
                 f"{NAMES.get(lines[iid]['unit'], lines[iid]['unit'])}"
                 for iid, qty in needed.items()
                 if available.get(iid, Decimal(0)) < qty and iid not in staple_ids(recipe)]
        if short:
            raise Refused("INSUFFICIENT_STOCK", "Not enough usable inventory",
                          f"库存不够做{body.servings}份{recipe['name']}：{'、'.join(short)}。"
                          # The page can take what is there and the real amounts; a proposal here cannot.
                          "已经做完的话，在「菜谱」页这道菜的「更多操作」里点「记录做完这道菜」，会按库存里有的扣；"
                          "还没做就先买来入库。")
        display = {"action": "记录做饭", "name": recipe["name"], "servings": body.servings,
                   "ingredients": [{"name": line["name"], "quantity": str(needed[line["ingredient_id"]]),
                                    "unit": line["unit"]} for line in recipe["ingredients"]
                                   if line["ingredient_id"] in needed]}
    elif name == "prepare_meal_log":
        # Imported here: meals reaches the home module, which imports the planner.
        from . import meals

        if body.meal_slot is None:
            # Fix the meal now, so the one confirmed is the one that was shown.
            body = body.model_copy(update={"meal_slot": meals.default_slot(meals.shanghai_now())})
        state, display = meals.preview_meal(db, user_id, body)
    else:
        record = food.owned(db, CookingRecord, body.cooking_id, user_id)
        if record.status != "completed":
            raise AppError(409, "COOKING_RETRACTED", "Cooking record was already retracted")
        lines = db.scalars(select(CookingConsumption).where(
            CookingConsumption.cooking_id == record.id, CookingConsumption.user_id == user_id,
        ).order_by(CookingConsumption.batch_id)).all()
        batches = [food.owned(db, InventoryBatch, line.batch_id, user_id) for line in lines]
        state = {"cooking_id": record.id, "status": record.status,
                 "batches": [{"id": b.id, "version": b.version, "archived": b.archived,
                              "quantity": str(b.quantity)} for b in batches]}
        display = {"action": "撤销做饭并恢复食材", "name": record.recipe_snapshot["name"],
                   "cooked_at": record.created_at.isoformat(),
                   "ingredients": [{"name": food.owned(db, Ingredient, b.ingredient_id, user_id).name,
                                    "quantity": str(line.quantity),
                                    "unit": food.owned(db, Ingredient, b.ingredient_id, user_id).unit,
                                    "archived": b.archived} for line, b in zip(lines, batches)]}
    return {"kind": name, "request": body.model_dump(mode="json"), "state": state,
            "preview": display, "expires_at": int(time.time()) + 900}


def approve(db, user_id, key, pending, operation):
    name = pending["kind"]
    if int(time.time()) > pending["expires_at"]:
        raise AppError(409, "CONFIRMATION_EXPIRED", "Confirmation expired; prepare the action again")
    body = SCHEMAS[name].model_validate(pending["request"])
    current = preview(db, user_id, name, body)
    if current["state"] != pending["state"]:
        raise AppError(409, "PLAN_STALE", "Action targets changed; prepare the action again")
    if name == "prepare_inventory":
        first, *more = food.add_batches(db, user_id, key, body.lines, operation)
        return {**first, "more": more} if more else first
    if name == "prepare_cooking":
        return food.cook(db, user_id, key, body, operation=operation)
    if name == "prepare_meal_log":
        from . import meals
        from ..schemas.nutrition import MealInput

        meal = MealInput.model_validate({"meal_slot": body.meal_slot,
                                         "source": body.source.model_dump(mode="json")})
        # The run keeps the result in a JSON column; the meal view carries a timestamp.
        return jsonable_encoder(meals.add_meal(db, user_id, key, meal, operation=operation))
    return food.undo(db, user_id, key, body.cooking_id, operation=operation)
