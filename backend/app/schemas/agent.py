from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from .food import Input, Quantity
from .nutrition import CookingSource, FoodSource, InventorySource, MealSlot
from .planning import AgentPlanningInput


class RunInput(Input):
    message: str = Field(min_length=1, max_length=4000)
    parent_run_id: UUID | None = None
    session_id: UUID | None = None
    expected_session_version: int | None = Field(default=None, ge=1, strict=True)
    constraints: AgentPlanningInput | None = None

    @model_validator(mode="after")
    def validate_context(self):
        if not self.message.strip():
            raise ValueError("Message cannot be blank")
        if (self.session_id is None) != (self.expected_session_version is None):
            raise ValueError("Session and version must be supplied together")
        if self.session_id and self.parent_run_id:
            raise ValueError("Choose a session or a parent run")
        return self


class FeedbackInput(Input):
    """Whether the user finds an answer wrong, and in their own words why."""

    wrong: bool
    note: str = Field(default="", max_length=500)


class EmptyInput(Input):
    pass


class LookupInput(Input):
    """Read everything, or only what matches a name the user said."""

    query: str | None = Field(default=None, min_length=1, max_length=40)


class StockLookupInput(LookupInput):
    within_days: int | None = Field(default=None, ge=0, le=365)


class UndoInput(Input):
    cooking_id: UUID


class PurchaseEstimateInput(Input):
    """A user-stated shortage, priced from that ingredient's saved quote."""

    ingredient_id: UUID
    quantity: Quantity
    unit: Literal["g", "kg", "ml", "l", "piece"]
    budget: Decimal | None = Field(default=None, ge=0, max_digits=8, decimal_places=2)


class SearchFoodsInput(Input):
    query: str = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def not_blank(self):
        if not self.query.strip():
            raise ValueError("Query cannot be blank")
        return self


class AgentMealInput(Input):
    """A meal the assistant may propose for today. No field carries a nutrient amount: those come
    from the reference library and the user's own ingredient settings, never from the model."""

    meal_slot: MealSlot | None = None
    source: Annotated[CookingSource | InventorySource | FoodSource, Field(discriminator="type")]
