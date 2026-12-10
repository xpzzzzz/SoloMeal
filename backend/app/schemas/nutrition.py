from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, get_args
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from .food import Input

NutrientKey = Literal[
    "energy_kcal",
    "protein_g",
    "fat_g",
    "carbohydrate_g",
    "fiber_g",
    "sugars_g",
    "sodium_mg",
    "saturated_fat_g",
    "calcium_mg",
    "iron_mg",
    "potassium_mg",
    "vitamin_c_mg",
    "vitamin_a_ug",
]
NUTRIENT_KEYS: tuple[str, ...] = get_args(NutrientKey)
FoodGroup = Literal[
    "grain", "tuber", "vegetable", "fruit", "meat", "aquatic", "egg", "dairy",
    "soy_nut", "oil", "salt", "sugar", "condiment", "other",
]
FOOD_GROUPS: tuple[str, ...] = get_args(FoodGroup)
ReferenceId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
NutrientValue = Annotated[Decimal, Field(ge=0, max_digits=9, decimal_places=3)]

# Per 100 g or 100 ml. Pure fat is 900 kcal and table salt about 38.8 g sodium per 100 g;
# 100 ml of a dense syrup can hold a little more, so the caps leave room above both.
CUSTOM_LIMITS = {"kcal": Decimal(1300), "g": Decimal(200), "mg": Decimal(60000), "ug": Decimal(100000)}


class IngredientNutritionInput(Input):
    """Full state each time, like recipe feedback: a field left out is cleared."""

    mode: Literal["reference", "custom", "skip"]
    reference_id: ReferenceId | None = None
    per_100: dict[NutrientKey, NutrientValue] | None = None
    basis: Literal["g", "ml"] = "g"
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None
    food_group: FoodGroup | None = None
    grams_per_piece: Annotated[Decimal, Field(gt=0, le=100000, max_digits=10, decimal_places=3)] | None = None
    g_per_ml: Annotated[Decimal, Field(gt=0, le=5, max_digits=6, decimal_places=3)] | None = None
    edible_fraction: Annotated[Decimal, Field(gt=0, le=1, max_digits=4, decimal_places=3)] | None = None
    # Version 0 means the ingredient has no saved setting yet.
    expected_version: int = Field(ge=0, strict=True)

    @model_validator(mode="after")
    def mode_fields(self):
        if self.mode == "reference":
            if self.reference_id is None or self.per_100 is not None or self.label is not None:
                raise ValueError("A reference setting needs reference_id and no custom values")
        elif self.mode == "custom":
            if self.reference_id is not None or not self.per_100:
                raise ValueError("A custom setting needs per_100 values and no reference_id")
            for key, value in self.per_100.items():
                if value > CUSTOM_LIMITS[key.rsplit("_", 1)[1]]:
                    raise ValueError(f"{key} is too large for 100 {self.basis}")
        elif (self.reference_id, self.per_100, self.label) != (None, None, None):
            raise ValueError("A skipped ingredient has no nutrition values")
        if self.basis == "ml" and self.mode != "custom":
            raise ValueError("Only custom values can be per 100 ml")
        return self


TargetKey = Literal[
    "energy_kcal",
    "protein_g",
    "fat_g",
    "carbohydrate_g",
    "fiber_g",
    "sugars_g",
    "sodium_mg",
    "saturated_fat_g",
    "calcium_mg",
    "iron_mg",
    "potassium_mg",
    "vitamin_c_mg",
    "vitamin_a_ug",
    "vegetable_g",
    "fruit_g",
    "dairy_g",
]
TARGET_KEYS: tuple[str, ...] = get_args(TargetKey)
FOOD_GROUP_TARGETS = {"vegetable_g": "vegetable", "fruit_g": "fruit", "dairy_g": "dairy"}
MealSlot = Literal["breakfast", "lunch", "dinner", "snack"]
Portion = Annotated[Decimal, Field(gt=0, le=10, max_digits=4, decimal_places=2)]
EatenGrams = Annotated[Decimal, Field(gt=0, le=5000, max_digits=7, decimal_places=1)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class Target(Input):
    kind: Literal["min", "max", "around"]
    value: Annotated[Decimal, Field(gt=0, le=100000, max_digits=7, decimal_places=1)]


class ProfileInput(Input):
    """Full state each time. Targets are only stored for the custom template."""

    enabled: bool = Field(strict=True)
    template: Literal["nrv", "custom"]
    targets: dict[TargetKey, Target] | None = None
    focus: list[TargetKey] = Field(min_length=1, max_length=5)
    hide_energy: bool = Field(default=False, strict=True)
    remind_gap: bool = Field(default=False, strict=True)
    expected_version: int = Field(ge=0, strict=True)

    @model_validator(mode="after")
    def template_targets(self):
        if len(set(self.focus)) != len(self.focus):
            raise ValueError("Focus items must not repeat")
        if self.template == "custom":
            if not self.targets:
                raise ValueError("A custom template needs targets")
            energy = self.targets.get("energy_kcal")
            if energy is not None and not Decimal(1200) <= energy.value <= Decimal(4000):
                raise ValueError("Energy target must be between 1200 and 4000 kcal")
        elif self.targets is not None:
            raise ValueError("Only the custom template stores targets")
        return self


class CookingSource(Input):
    type: Literal["cooking"]
    cooking_id: UUID
    portion: Portion


class InventorySource(Input):
    type: Literal["inventory"]
    ingredient_id: UUID
    quantity: Annotated[Decimal, Field(gt=0, max_digits=11, decimal_places=3)]
    unit: Literal["g", "kg", "ml", "l", "piece"]


class FoodSource(Input):
    type: Literal["food"]
    reference_id: ReferenceId
    grams: EatenGrams


class LabelSource(Input):
    type: Literal["label"]
    name: Name
    per_100: dict[NutrientKey, NutrientValue] = Field(min_length=1)
    basis: Literal["g", "ml"] = "g"
    amount: EatenGrams
    g_per_ml: Annotated[Decimal, Field(gt=0, le=5, max_digits=6, decimal_places=3)] | None = None
    food_group: FoodGroup | None = None

    @model_validator(mode="after")
    def limits(self):
        for key, value in self.per_100.items():
            if value > CUSTOM_LIMITS[key.rsplit("_", 1)[1]]:
                raise ValueError(f"{key} is too large for 100 {self.basis}")
        return self


class NoteSource(Input):
    type: Literal["note"]
    name: Name


MealSource = Annotated[
    CookingSource | InventorySource | FoodSource | LabelSource | NoteSource,
    Field(discriminator="type"),
]


class MealInput(Input):
    eaten_on: date | None = None
    meal_slot: MealSlot | None = None
    source: MealSource


class MealUpdateInput(Input):
    expected_version: int = Field(ge=1, strict=True)
    eaten_on: date | None = None
    meal_slot: MealSlot | None = None
    portion: Portion | None = None
    grams: EatenGrams | None = None
    amount: EatenGrams | None = None

    @model_validator(mode="after")
    def changes(self):
        fields = self.model_fields_set - {"expected_version"}
        if not fields:
            raise ValueError("Supply at least one change")
        if any(getattr(self, field) is None for field in fields):
            raise ValueError("Fields cannot be cleared")
        return self
