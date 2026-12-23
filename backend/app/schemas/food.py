from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, get_args
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_serializer,
    model_validator,
)

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=11, decimal_places=3)]
# The only cooking method tags the app understands. Draft text is checked against this list,
# so deriving it from the type keeps the two paths from disagreeing.
CookingMethod = Literal["stir_fry", "steam", "boil", "stew", "bake", "pan_fry", "cold", "other"]
COOKING_METHODS: tuple[str, ...] = get_args(CookingMethod)
MAX_COOKING_METHODS = 3
Rating = Literal["neutral", "like", "dislike"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StapleInput(Input):
    is_staple: bool = Field(strict=True)


class IngredientInput(Input):
    name: Label
    unit: Literal["g", "ml", "piece"]
    is_staple: bool = Field(default=False, strict=True)


class AliasInput(Input):
    alias: Label


class BatchInput(Input):
    ingredient_id: UUID
    quantity: Quantity
    unit: Literal["g", "kg", "ml", "l", "piece"]
    expires_on: date | None = None
    expiry_source: Literal["user", "package", "estimate", "unknown"] = "unknown"
    location: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)
    ] = "fridge"

    @model_validator(mode="after")
    def validate_expiry(self):
        if (self.expires_on is None) != (self.expiry_source == "unknown"):
            raise ValueError("Date and its source must be supplied together")
        return self


class AdjustmentInput(Input):
    quantity: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=3)] | None = None
    expected_version: int = Field(ge=1, strict=True)
    expires_on: date | None = None
    expiry_source: Literal["user", "package", "estimate", "unknown"] | None = None
    location: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)
    ] | None = None

    @model_validator(mode="after")
    def validate_changes(self):
        fields = self.model_fields_set - {"expected_version"}
        if not fields:
            raise ValueError("Supply at least one change")
        for field in fields - {"expires_on"}:
            if getattr(self, field) is None:
                raise ValueError("Only the expiry date may be cleared")
        if fields & {"expires_on", "expiry_source"}:
            if not {"expires_on", "expiry_source"} <= fields:
                raise ValueError("Date and its source must be supplied together")
            if (self.expires_on is None) != (self.expiry_source == "unknown"):
                raise ValueError("Date and its source must be supplied together")
        return self


class VersionInput(Input):
    expected_version: int = Field(ge=1, strict=True)


class ArchiveInput(VersionInput):
    archived: bool = Field(strict=True)


class RecipeItem(Input):
    optional: bool = Field(default=False, strict=True)
    ingredient_id: UUID
    quantity: Quantity
    unit: Literal["g", "kg", "ml", "l", "piece"]


class RecipeInput(Input):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    servings: int = Field(ge=1, le=10, strict=True)
    minutes: int = Field(ge=1, le=480, strict=True)
    equipment: list[Label] = Field(min_length=1, max_length=15)
    steps: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    ] = Field(min_length=1, max_length=30)
    source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    ingredients: list[RecipeItem] = Field(min_length=1, max_length=40)
    cooking_methods: list[CookingMethod] = Field(
        default_factory=list, max_length=MAX_COOKING_METHODS
    )

    @model_validator(mode="after")
    def required_item(self):
        if not any(not item.optional for item in self.ingredients):
            raise ValueError("At least one required ingredient is needed")
        return self

    @model_validator(mode="after")
    def unique_methods(self):
        # A repeat is reported instead of merged, the way colliding ingredient lines are.
        if len(set(self.cooking_methods)) != len(self.cooking_methods):
            raise ValueError("Cooking methods must not repeat")
        return self


class RecipeUpdateInput(RecipeInput):
    expected_version: int = Field(ge=1, strict=True)


class RecipeFeedbackInput(Input):
    """Full state each time: saving never patches a field the caller left out."""

    favorite: bool = Field(strict=True)
    rating: Rating
    # Version 0 means this recipe has no feedback row yet, so the first save starts the counter.
    expected_version: int = Field(ge=0, strict=True)


class DurationInput(Input):
    actual_minutes: int | None = Field(default=None, ge=1, le=480, strict=True)
    duration_source: Literal["timer", "manual"] | None = None

    @model_validator(mode="after")
    def duration_pair(self):
        if (self.actual_minutes is None) != (self.duration_source is None):
            raise ValueError("Duration and source must be supplied together")
        return self


class UpdateDurationInput(DurationInput):
    expected_version: int = Field(ge=1, strict=True)


class CookingInput(DurationInput):
    expected_recipe_version: int | None = Field(default=None, ge=1, strict=True)
    include_optional: bool = Field(default=False, strict=True)
    recipe_id: UUID
    servings: int = Field(ge=1, le=10, strict=True)

    plan_id: UUID | None = None
    expected_plan_version: int | None = Field(default=None, ge=1, strict=True)

    @model_validator(mode="after")
    def plan_fields(self):
        if (self.plan_id is None) != (self.expected_plan_version is None):
            raise ValueError("Plan id and version must be supplied together")
        return self


class UsedIngredient(Input):
    ingredient_id: UUID
    # In the ingredient's own unit; zero means it was left out this time.
    quantity: Annotated[Decimal, Field(ge=0, max_digits=11, decimal_places=3)]


class CookedMeal(Input):
    """What only the person who cooked can say. The page sends these; the assistant's tools do not
    have them, so a meal it proposes is always checked against the stock first, and a refusal there
    says where the page records it."""

    # The amounts that differ from the recipe's.
    used: list[UsedIngredient] = Field(default_factory=list, max_length=40)
    # The meal exists: take what the stock has and keep the record, instead of refusing it because
    # the numbers here say otherwise.
    already_cooked: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def one_amount_each(self):
        if len({line.ingredient_id for line in self.used}) != len(self.used):
            raise ValueError("Give one amount for an ingredient")
        return self

    @model_serializer(mode="wrap")
    def _unused_fields(self, handler):
        # A request without them keeps its old fingerprint, so a retry from before still replays.
        data = handler(self)
        return {name: value for name, value in data.items()
                if value or name not in ("used", "already_cooked")}


class CookedInput(CookedMeal, CookingInput):
    pass
