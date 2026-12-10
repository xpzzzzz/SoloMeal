from decimal import Decimal
from typing import Annotated, Literal, get_args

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
