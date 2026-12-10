from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from ..schemas.nutrition import IngredientNutritionInput
from ..services import nutrition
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
