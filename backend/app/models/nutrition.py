from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base
from .food import utcnow
from .identity import new_id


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


class NutritionProfile(Base):
    """Daily targets. Off by default: with no row or enabled false, nothing changes elsewhere."""

    __tablename__ = "nutrition_profiles"
    __table_args__ = (
        CheckConstraint("template IN ('nrv', 'custom')", name="ck_nutrition_template"),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    template: Mapped[str] = mapped_column(String(10), default="nrv", server_default="nrv")
    # Custom template only: target key -> {"kind": "min" | "max" | "around", "value": str}.
    targets: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    focus: Mapped[list] = mapped_column(JSON)
    hide_energy: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Opt-in afternoon reminder of what today's focus targets still lack (proactivity).
    remind_gap: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MealLog(Base):
    """One eaten meal or snack. Items keep what was eaten, not its nutrients: nutrition is
    computed when read, so fixing an ingredient's data also fixes the days already logged."""

    __tablename__ = "meal_logs"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_meal_owner"),
        ForeignKeyConstraint(
            ["cooking_id", "user_id"], ["cooking_records.id", "cooking_records.user_id"]
        ),
        ForeignKeyConstraint(["operation_id", "user_id"], ["operations.id", "operations.user_id"]),
        CheckConstraint(
            "meal_slot IN ('breakfast', 'lunch', 'dinner', 'snack')", name="ck_meal_slot"
        ),
        CheckConstraint(
            "source_type IN ('cooking', 'inventory', 'food', 'label', 'note')", name="ck_meal_source"
        ),
        CheckConstraint("status IN ('active', 'deleted', 'voided')", name="ck_meal_status"),
        CheckConstraint("portion IS NULL OR portion > 0", name="ck_meal_portion"),
        Index("ix_meal_logs_day", "user_id", "eaten_on"),
        Index("ix_meal_logs_cooking", "user_id", "cooking_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    eaten_on: Mapped[date] = mapped_column(Date)
    meal_slot: Mapped[str] = mapped_column(String(10))
    source_type: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(100))
    cooking_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # The operation that took food out of inventory; deleting the meal puts it back.
    operation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    portion: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    items: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(8), default="active", server_default="active")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
