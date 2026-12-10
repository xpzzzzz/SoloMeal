from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from ..schemas.food import VersionInput
from ..schemas.nutrition import IngredientNutritionInput, MealInput, MealUpdateInput, ProfileInput
from ..services import meals, nutrition, nutrition_fit, nutrition_report
from .food import Key
from .pagination import Page
from .routes import get_db, get_identity

router = APIRouter(prefix="/api/v1")


@router.get("/nutrition/foods")
def foods(
    q: Annotated[str, Query(min_length=1, max_length=40)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    current=Depends(get_identity),
):
    return nutrition.search_foods(q, limit)


@router.get("/nutrition/ingredients")
def ingredient_settings(page: Page = Depends(), current=Depends(get_identity), db=Depends(get_db)):
    return nutrition.list_ingredient_nutrition(db, current[0].id, limit=page.limit, offset=page.offset)


@router.get("/ingredients/{ingredient_id}/nutrition")
def ingredient_setting(ingredient_id: UUID, current=Depends(get_identity), db=Depends(get_db)):
    return nutrition.ingredient_nutrition(db, current[0].id, ingredient_id)


@router.put("/ingredients/{ingredient_id}/nutrition")
def update_ingredient_setting(ingredient_id: UUID, body: IngredientNutritionInput, key: Key,
                              current=Depends(get_identity), db=Depends(get_db)):
    return nutrition.update_ingredient_nutrition(db, current[0].id, key, ingredient_id, body)


@router.get("/recipes/{recipe_id}/nutrition")
def recipe_nutrition(
    recipe_id: UUID,
    portion: Annotated[Decimal, Query(gt=0, le=10, max_digits=5, decimal_places=2)] = Decimal(1),
    include_optional: bool = False,
    current=Depends(get_identity),
    db=Depends(get_db),
):
    return nutrition.recipe_nutrition(db, current[0].id, recipe_id, portion, include_optional)


@router.get("/nutrition/profile")
def profile(current=Depends(get_identity), db=Depends(get_db)):
    return nutrition_report.get_profile(db, current[0].id)


@router.put("/nutrition/profile")
def update_profile(body: ProfileInput, key: Key, current=Depends(get_identity), db=Depends(get_db)):
    return nutrition_report.update_profile(db, current[0].id, key, body)


@router.get("/nutrition/days/{day}")
def day(day: date, current=Depends(get_identity), db=Depends(get_db)):
    return nutrition_report.day_report(db, current[0].id, day)


@router.get("/nutrition/summary")
def summary(days: Annotated[int, Query(ge=1, le=nutrition_report.MAX_SUMMARY_DAYS)] = 7,
            current=Depends(get_identity), db=Depends(get_db)):
    return nutrition_report.period_summary(db, current[0].id, days)


@router.get("/nutrition/addons")
def addons(recipe_id: UUID | None = None, include_optional: bool = False,
           current=Depends(get_identity), db=Depends(get_db)):
    """Ready-to-eat things at home that fill this meal's gap, optionally after one portion of a dish."""
    return nutrition_fit.addons(db, current[0].id, recipe_id, include_optional)


@router.post("/meals", status_code=201)
def add_meal(body: MealInput, key: Key, current=Depends(get_identity), db=Depends(get_db)):
    return meals.add_meal(db, current[0].id, key, body)


@router.get("/meals/leftovers")
def leftovers(current=Depends(get_identity), db=Depends(get_db)):
    return meals.leftovers(db, current[0].id)


@router.patch("/meals/{meal_id}")
def update_meal(meal_id: UUID, body: MealUpdateInput, key: Key,
                current=Depends(get_identity), db=Depends(get_db)):
    return meals.update_meal(db, current[0].id, key, meal_id, body)


@router.delete("/meals/{meal_id}")
def delete_meal(meal_id: UUID, body: VersionInput, key: Key,
                current=Depends(get_identity), db=Depends(get_db)):
    return meals.delete_meal(db, current[0].id, key, meal_id, body)
