from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base
from .food import utcnow


class IngredientNutrition(Base):
    """A user's explicit nutrition choice for one ingredient.

    No row means the ingredient is matched to the bundled reference library by name at read
    time. Every override column left empty falls back to the reference food's value.
    """

    __tablename__ = "ingredient_nutrition"
    __table_args__ = (
        ForeignKeyConstraint(
            ["ingredient_id", "user_id"], ["ingredients.id", "ingredients.user_id"]
        ),
        CheckConstraint("mode IN ('reference', 'custom', 'skip')", name="ck_nutrition_mode"),
        CheckConstraint("basis IN ('g', 'ml')", name="ck_nutrition_basis"),
        CheckConstraint(
            "edible_fraction IS NULL OR (edible_fraction > 0 AND edible_fraction <= 1)",
            name="ck_nutrition_edible",
        ),
        CheckConstraint(
            "grams_per_piece IS NULL OR grams_per_piece > 0", name="ck_nutrition_piece"
        ),
        CheckConstraint("g_per_ml IS NULL OR g_per_ml > 0", name="ck_nutrition_density"),
    )
    ingredient_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    mode: Mapped[str] = mapped_column(String(10))
    reference_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Custom values per 100 g or 100 ml (basis), nutrient key -> decimal string.
    per_100: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    basis: Mapped[str] = mapped_column(String(2), default="g", server_default="g")
    label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    food_group: Mapped[str | None] = mapped_column(String(16), nullable=True)
    grams_per_piece: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    g_per_ml: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    edible_fraction: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
