from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from .food import Input, Label, VersionInput

MealTime = Literal["breakfast", "lunch", "dinner"]
Prefer = Literal["快", "先用掉快到期的", "少买东西", "换换口味", "补营养"]
MAX_MEALS = 21
MAX_DISHES = 4


class MealConditions(Input):
    """What this one meal has to respect besides the saved preferences."""

    max_minutes: int | None = Field(default=None, ge=1, le=480, strict=True)
    equipment: list[Label] | None = Field(default=None, max_length=15)
    excluded_ingredients: list[Label] = Field(default_factory=list, max_length=100)


class ScheduledMeal(Input):
    date: date
    slot: MealTime
    servings: int = Field(ge=1, le=10, strict=True)
    # How many servings each dish is made for, where several dishes are shared; as many as eat if left out.
    portion: int | None = Field(default=None, ge=1, le=10, strict=True)
    conditions: MealConditions = Field(default_factory=MealConditions)
    recipe_ids: list[UUID] = Field(min_length=1, max_length=MAX_DISHES)

    @model_validator(mode="after")
    def different_dishes(self):
        if len(set(self.recipe_ids)) != len(self.recipe_ids):
            raise ValueError("A meal lists each dish once")
        return self


class Meals(Input):
    meals: list[ScheduledMeal] = Field(max_length=MAX_MEALS)
    budget: Decimal | None = Field(default=None, ge=0, max_digits=8, decimal_places=2)
    # The user named this budget just now: what was bought before does not count against it.
    budget_from_now: bool = Field(default=False, strict=True)
    prefer: Prefer | None = None

    @model_validator(mode="after")
    def one_meal_each(self):
        if len({(meal.date, meal.slot) for meal in self.meals}) != len(self.meals):
            raise ValueError("Only one entry for a meal")
        return self


class ScheduleInput(Meals):
    # 0 means that nothing has been arranged yet.
    expected_version: int = Field(ge=0, strict=True)
    # Drop the meals of the last days that were not cooked.
    clear_missed: bool = Field(default=False, strict=True)


class SwapDish(Input):
    """Another dish in one place; `avoid` are those the user has already turned down."""

    type: Literal["swap"]
    date: date
    slot: MealTime
    index: int = Field(ge=0, lt=MAX_DISHES, strict=True)
    avoid: list[UUID] = Field(default_factory=list, max_length=200)


class RemoveMeal(Input):
    type: Literal["remove"]
    date: date
    slot: MealTime


class PostponeMissed(Input):
    """What was not cooked moves to the next meal, and everything after it one meal on."""

    type: Literal["postpone"]


class RepairMeals(Input):
    """Other dishes where the planned one can no longer be made as it was arranged."""

    type: Literal["repair"]


Change = Annotated[SwapDish | RemoveMeal | PostponeMissed | RepairMeals, Field(discriminator="type")]


class PreviewInput(Input):
    """A change to the arrangement on the page, which may not be saved yet; without `current` it
    is a change to the saved one."""

    current: Meals | None = None
    change: Change


class ScheduleShoppingInput(VersionInput):
    pass
