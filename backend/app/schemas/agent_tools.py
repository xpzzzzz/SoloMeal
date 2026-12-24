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


def _several(value):
    """One word instead of a list of one is what a model writes now and then."""
    value = [value] if isinstance(value, str) else value
    return [] if value is None else value


def _meal_names(value):
    return [re.sub(r"^中", "午", str(one)).replace("饭", "餐") for one in _several(value)]


Several = Annotated[list[Annotated[str, Field(min_length=1, max_length=40)]], BeforeValidator(_several),
                    Field(max_length=20)]


class MealsWanted(Input):
    """Some of the coming meals, and what the user wants of them."""

    days: Several = Field(default_factory=list, description="哪几天，照抄原话，如 周三、三天、这周工作日；没说不填")
    meals: Annotated[list[Literal["早餐", "午餐", "晚餐"]], BeforeValidator(_meal_names)] = Field(
        default_factory=list, max_length=3, description="哪几餐；没说不填")
    count: int | None = Field(default=None, ge=1, le=21, strict=True, description="一共几顿；没说不填")
    people: int | None = Field(default=None, ge=1, le=10, strict=True, description="几个人吃")
    dishes: int | None = Field(default=None, ge=1, le=4, strict=True, description="每顿几道菜")
    uses: Several = Field(default_factory=list, description="想吃的菜、想用掉的食材")
    every_meal: bool = Field(default=False, strict=True, description="每顿都要有 uses 时填 true")
    excluded: Several = Field(default_factory=list, description="不吃的食材")
    max_minutes: int | None = Field(default=None, ge=1, le=480, strict=True, description="每顿最多几分钟")
    wish: Words = Field(default=None, description="用食材说不清的要求，如 清淡、招待客人")
    fitting: Several = Field(default_factory=list, description="先不填；系统列出候选后，填其中符合 wish 的菜名")
    another: bool = Field(default=False, strict=True, description="要换一道时填 true")


class PlanMealsInput(Input):
    """What becomes of the coming meals. Everything that is not mentioned stays as it is."""

    wanted: list[MealsWanted] = Field(default_factory=list, max_length=8,
                                      description="要安排或要改的几顿；要求不同的分开写")
    skip: Several = Field(default_factory=list, description="不做饭或要取消的，如 周三、周五晚饭")
    budget: Decimal | None = Field(default=None, ge=0, max_digits=8, decimal_places=2, description="预算，元")
    budget_for: Literal["一共", "每顿", "每天"] = Field(default="一共", description="这个预算管多少")
    no_budget: bool = Field(default=False, strict=True, description="用户说不限预算了填 true")
    equipment: Several | None = Field(default=None, description="用户说只能用某些厨具时，列出这些厨具")
    prefer: Literal[(QUICKEST, *PREFERENCES)] | None = Field(default=None, description="用户最看重的一点")
    start_over: bool = Field(default=False, strict=True, description="用户要全部重排时填 true")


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
