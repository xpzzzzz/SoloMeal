"""What the assistant's model may fill in: names, amounts and conditions, in the user's own words.

No field takes an internal id, a price or a nutrient amount. services/agent_tools.py turns these
into the id-based requests that the kitchen services take."""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, model_validator

from .food import Input, Label
from .planning import AgentPlanningInput, PlanningInput

NOTHING = ("", "null", "none", "无", "没有", "未知", "不知道", "没说", "未说明")


def _words(value):
    """500 and "500" are the same answer, and a model writes "not said" in many ways."""
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        value = str(value)
    if isinstance(value, str):
        value = value.strip()
        return None if value.lower() in NOTHING else value
    return value


def _day(value):
    value = _words(value)
    written = re.fullmatch(r"(\d{4})\D(\d{1,2})\D(\d{1,2})\D?", value) if isinstance(value, str) else None
    return "{}-{:0>2}-{:0>2}".format(*written.groups()) if written else value


def _place(value):
    value = _words(value)
    for place, words in (("冷冻", ("冷冻", "冻", "freezer")), ("常温", ("常温", "室温", "柜", "pantry")),
                         ("冷藏", ("冷藏", "冰箱", "fridge"))):
        if isinstance(value, str) and any(word in value.lower() for word in words):
            return place
    return value if value is None else None


Words = Annotated[Annotated[str, Field(max_length=40)] | None, BeforeValidator(_words)]


class BoughtFood(Input):
    food: Label = Field(description="食材名，照抄用户的叫法")
    amount: Words = Field(default=None, description="用户说的数字，如 500、1.5、两；没说就不填")
    unit: Words = Field(default=None, description="用户说的单位，如 克、斤、个、盒；没说就不填，不要猜")
    each_amount: Words = Field(default=None, description="单位是盒、袋这类包装时，用户说的每份含量，如 250")
    each_unit: Words = Field(default=None, description="每份含量的单位，如 毫升")
    expires_on: Annotated[date | None, BeforeValidator(_day)] = Field(
        default=None, description="用户说了到期日才填，YYYY-MM-DD")
    location: Annotated[Literal["冷藏", "冷冻", "常温"] | None, BeforeValidator(_place)] = Field(
        default=None, description="用户说了放哪里才填")


class StockUpInput(Input):
    foods: list[BoughtFood] = Field(
        min_length=1, max_length=20, description="用户这次提到的每一种食材，一种一项")


# What the user cares about most this time, as the planner's own scenarios. Its quick scenario also
# lowers the time limit, which the user did not ask for, so 快 only puts the quickest dishes first.
PREFERENCES = {"先用掉快到期的": "clear_fridge", "少买东西": "less_shopping", "换换口味": "variety",
               "补营养": "nutrition"}
QUICKEST = "快"


class RecommendInput(AgentPlanningInput):
    """The planner's conditions, and what counts for this one answer only."""

    uses: list[Label] = Field(default_factory=list, max_length=10)
    ready_only: bool = Field(default=False, strict=True)
    prefer: Literal[(QUICKEST, *PREFERENCES)] | None = None
    no_longer: list[Literal["servings", "max_minutes", "equipment", "excluded_ingredients", "budget"]] = Field(
        default_factory=list, max_length=5)

    def as_planning(self):
        conditions = self.model_dump(include=set(AgentPlanningInput.model_fields))
        scenario = PREFERENCES.get(self.prefer)
        return PlanningInput(**conditions, **({"scenario": scenario} if scenario else {}))


class CookInput(Input):
    recipe: Label = Field(description="菜名")
    servings: int | None = Field(default=None, ge=1, le=10, strict=True, description="几份；没说就不填")
    include_optional: bool = Field(default=False, strict=True, description="用了可选配料才填 true")


class PlanChoiceInput(Input):
    recipe: Label = Field(description="菜名")
    servings: int | None = Field(default=None, ge=1, le=10, strict=True, description="几份；没说就不填")


class UndoChoiceInput(Input):
    record: int = Field(ge=1, le=30, strict=True, description="get_cooking_history 返回的序号")


class EstimateInput(Input):
    food: Label = Field(description="食材名")
    amount: Words = Field(default=None, description="缺多少，用户说的数字")
    unit: Words = Field(default=None, description="用户说的单位，如 克")
    budget: Decimal | None = Field(default=None, ge=0, max_digits=8, decimal_places=2,
                                   description="用户说的预算，元")


class AteInput(Input):
    """A meal eaten today. No field carries a nutrient amount: those come from the food library
    and the user's own settings."""

    meal: Literal["早餐", "午餐", "晚餐", "加餐"] | None = Field(default=None, description="哪一餐；没说就不填")
    food: Label | None = Field(default=None, description="吃的食物，如 米饭")
    amount: Words = Field(default=None, description="用户说吃了多少，只写数字")
    unit: Words = Field(default=None, description="用户说的单位，如 克、个、碗")
    from_stock: bool = Field(default=False, strict=True, description="直接吃了库存里的食材、要扣库存时填 true")
    record: int | None = Field(default=None, ge=1, le=30, strict=True,
                               description="吃的是用本应用做的饭时，填 get_cooking_history 返回的序号")
    portion: Decimal | None = Field(default=None, gt=0, le=10, max_digits=4, decimal_places=2,
                                    description="做过的饭吃了几份")

    @model_validator(mode="after")
    def one_source(self):
        if (self.food is None) == (self.record is None):
            raise ValueError("Give a food or the number of a cooking record")
        return self
