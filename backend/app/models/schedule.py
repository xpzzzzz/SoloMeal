from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from ..core.database import Base
from .food import utcnow


class MealSchedule(Base):
    """The meals one user has arranged for the coming days; one row, edited as one version.

    What became of a meal is never written here: the page and the assistant read it off the cooking
    records and the stock, so undoing a meal or using up an egg elsewhere shows by itself."""

    __tablename__ = "meal_schedules"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    # See services/schedule.py for the shape of a meal.
    meals: Mapped[list] = mapped_column(JSON, default=list)
    prefer: Mapped[str] = mapped_column(String(20), default="", server_default="")
    budget: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    # New each time the user names a budget. Shopping lists carry it, so what was bought before
    # that moment does not count against it.
    budget_id: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
