"""The tools as the model sees them, and the way from its words to a request on the kitchen.

The model writes names, amounts and conditions the way the user said them. `resolve` finds the
food, the dish or the record behind a name and returns the id-based request that agent.dispatch
runs; an id is never shown to the model and never expected from it. The id-based form itself stays
valid input: it is what a pending operation stores and what the evaluation references use."""

from decimal import Decimal

from ..core.errors import AppError
from ..models.identity import UserPreference
from ..schemas.agent import EmptyInput, LookupInput, SearchFoodsInput
from ..schemas.agent_tools import (
    QUICKEST,
    AteInput,
    CookInput,
    EstimateInput,
    PlanChoiceInput,
    RecommendInput,
    StockUpInput,
    UndoChoiceInput,
)
from ..schemas.memory import SuggestMemoryInput
from ..schemas.planning import AgentPlanningInput
from . import stock_intake
from .food_names import NameNotFound, covers, find_food, find_recipe
from .nutrition import library
from .spoken import base, kind, plain

# What each tool is for, in the language the model answers in.
TOOLS = {
    "get_inventory": (LookupInput, "查库存：每种食材还有多少、哪天到期、放在哪里。query 填食材名只查这一种，不填查全部。"),
    "list_recipes": (LookupInput, "查菜谱：有哪些菜、一份的用料和做法步骤。query 填菜名只查这一道，不填列出全部菜名。"),
    "recommend_meal": (RecommendInput, "按库存、忌口、厨具、用时和保存的报价，算出能做哪些菜、缺什么、要买多少、花多少钱，"
                                       "以及其他菜为什么不行。"),
    "estimate_purchase": (EstimateInput, "用户只说某种食材缺多少时，按保存的报价算要买几包、共多少、多少钱。"),
    "get_cooking_history": (EmptyInput, "查做饭记录：最近做过什么、几份、哪天、有没有撤销过。"),
    "prepare_inventory": (StockUpInput, "把买来的食材记进库存。照抄用户说的，没说的留空，不用先查库存；"
                                        "缺的信息由系统一次问清。"),
    "prepare_cooking": (CookInput, "记录做了一道菜并扣减食材。"),
    "prepare_undo": (UndoChoiceInput, "撤销一条做饭记录并恢复食材。先查做饭记录，再填它的序号。"),
    "propose_plan": (PlanChoiceInput, "把一道菜存成这一餐的方案，不扣库存。"),
    "suggest_memory": (SuggestMemoryInput, "用户明确说出长期饮食偏好时，提出一条要记住的偏好。"),
    "get_nutrition_status": (EmptyInput, "查今天吃了什么、各项营养吃了多少、还差多少，以及近 7 天的情况。"),
    "search_foods": (SearchFoodsInput, "查一种食物每 100 克的营养。"),
    "prepare_meal_log": (AteInput, "记录今天吃了什么。只填用户说的，不填营养数字；说不清吃了多少时由系统来问。"),
}
# Where the schema's own words are for other readers. A field that is not listed here is accepted
# from older callers but not offered to the model.
FIELDS = {
    "recommend_meal": {
        "servings": "几个人吃", "max_minutes": "最多几分钟；说不限时间填 480",
        "equipment": "用户说只能用某些厨具时，列出这些厨具",
        "excluded_ingredients": "这次不吃的，如 鸡蛋、海鲜；要写全，会替换上次的", "budget": "预算，元",
        "uses": "用户想吃或想用掉的食材，如 鸡胸肉、肉；不会沿用到下一次",
        "ready_only": "用户只要食材齐全、现在就能做的菜时填 true；不会沿用到下一次",
        "prefer": "用户这次最看重的一点", "include_optional": "要用可选配料才填 true",
        "no_longer": "用户说不再限制的条件，如 budget"},
    "suggest_memory": {
        "category": "ingredient 食材，cooking_method 烹饪方式，time 用时",
        "target": "食材名；烹饪方式用 stir_fry steam boil stew bake pan_fry cold 之一；用时填分钟数",
        "polarity": "1 喜欢，-1 不喜欢", "source_quote": "用户这句话的原文，一字不改"},
}
BY_ID = ("ingredient_id", "recipe_id", "cooking_id", "source")
WORDED = ("prepare_inventory", "prepare_cooking", "prepare_undo", "propose_plan", "estimate_purchase",
          "prepare_meal_log")
SLOTS = {"早餐": "breakfast", "午餐": "lunch", "晚餐": "dinner", "加餐": "snack"}


class Ask(AppError):
    """Only the user can tell what is missing, so the run ends with this question."""

    def __init__(self, question):
        super().__init__(422, "DETAILS_MISSING", "The user has to complete the request")
        self.question = question


def definitions(names):
    return [{"type": "function", "function": {
        "name": name, "description": TOOLS[name][1], "parameters": _shape(name, TOOLS[name][0])}}
        for name in names]


def _shape(name, model):
    """The parameters in as few characters as they need: the server validates every call anyway."""
    schema = model.model_json_schema()
    shape = _short(schema, schema.get("$defs", {}))
    shape.pop("description", None)
    if name in FIELDS:  # In the order of the table, because a model fills the first fields first.
        shape["properties"] = {field: {**shape["properties"][field], "description": text}
                               for field, text in FIELDS[name].items()}
    return shape


def _short(node, defs):
    choices = [option for option in node.get("anyOf", ()) if option.get("type") != "null"]
    if choices:
        # A decimal is written as a number; its string form is only there for other clients.
        chosen = next((option for option in choices if option.get("type") == "number"), choices[0])
        node = {**chosen, **{key: value for key, value in node.items() if key != "anyOf"}}
    if "$ref" in node:
        return _short(defs[node["$ref"].rpartition("/")[2]], defs)
    short = {key: node[key] for key in ("type", "description", "enum", "minimum", "maximum", "required")
             if key in node}
    if "properties" in node:
        short["properties"] = {key: _short(value, defs) for key, value in node["properties"].items()}
    if "items" in node:
        short["items"] = _short(node["items"], defs)
    return short


def in_words(name, args):
    """Whether these are the model's own words rather than a request that already carries ids."""
    return name in WORDED and not any(key in args for key in BY_ID)


def resolve(db, user_id, name, args, *, conditions, said, records, today):
    """(the id-based request, a note for the confirmation card) behind what the model wrote.

    `said` is what the user wrote in this conversation, oldest first; `records` is the cooking
    history this same run has read, so a number in it still means the record that was shown."""
    body = TOOLS[name][0].model_validate(args)
    if name == "prepare_inventory":
        intake = stock_intake.read(db, user_id, body.foods, said, today)
        if intake.question:
            raise Ask(intake.question)
        return intake.batch.model_dump(mode="json"), intake.note
    if name == "prepare_cooking":
        servings = body.servings or conditions.get("servings") or db.get(UserPreference, user_id).default_servings
        return {"recipe_id": find_recipe(db, user_id, body.recipe).id, "servings": servings,
                "include_optional": body.include_optional}, None
    if name == "propose_plan":
        changed = {"servings": body.servings} if body.servings else {}
        return {"recipe_id": find_recipe(db, user_id, body.recipe).id,
                "constraints": {**conditions, **changed}}, None
    if name == "prepare_undo":
        return {"cooking_id": _record(records, body.record)["id"]}, None
    if name == "estimate_purchase":
        item = find_food(db, user_id, body.food)
        short = stock_intake.measure(body, item, stock_intake.Said(said), ask="缺多少", alone=True)
        if short.question:
            raise Ask(short.question)
        return {"ingredient_id": item.id, "quantity": str(short.quantity), "unit": item.unit,
                **({"budget": str(body.budget)} if body.budget is not None else {})}, None
    return _eaten(db, user_id, body, stock_intake.Said(said), records), None


def _record(records, number):
    if records is None:
        raise AppError(409, "HISTORY_REQUIRED", "Read the cooking history first")
    if number > len(records):
        raise AppError(404, "RECORD_NOT_FOUND", "No record with this number")
    return records[number - 1]


def _eaten(db, user_id, body, said, records):
    slot = {"meal_slot": SLOTS[body.meal]} if body.meal else {}
    if body.record is not None:
        return {**slot, "source": {"type": "cooking", "cooking_id": _record(records, body.record)["id"],
                                   "portion": str(body.portion or 1)}}
    if body.from_stock:
        item = find_food(db, user_id, body.food)
        eaten = stock_intake.measure(body, item, said, ask="吃了多少", alone=True)
        if eaten.question:
            raise Ask(eaten.question)
        return {**slot, "source": {"type": "inventory", "ingredient_id": item.id,
                                   "quantity": str(eaten.quantity), "unit": item.unit}}
    foods = library()
    food = foods.foods.get(foods.match(body.food))
    if food is None:
        raise NameNotFound("FOOD", body.food, _similar(body.food, foods), False)
    return {**slot, "source": {"type": "food", "reference_id": food["id"],
                               "grams": plain(_grams(body, food, said))}}


def _grams(body, food, said):
    value, word = stock_intake.amount(body, said, alone=True)
    if value is None:
        raise Ask(f"{body.food}吃了多少？请说克数，比如200克。")
    if word is None:
        raise Ask(f"{body.food}{plain(value)}是多少克？")
    weight = {"g": Decimal(1), "ml": food.get("g_per_ml"), "piece": food.get("grams_per_piece")}.get(kind(word))
    if weight is None:
        raise Ask(f"{body.food}每{word}大约多少克？")
    return (base(value, word) * Decimal(str(weight))).quantize(Decimal("0.1"))


def _similar(said, foods):
    names = sorted(foods.names, key=lambda name: (-len(set(said) & set(name)), len(name)))
    return [name for name in names if set(said) & set(name)][:10]


def with_conditions(name, args, stored):
    """The arguments with what this conversation has already settled. Only what the model names
    changes; null is its way to leave a field out, and no_longer the way to drop a condition."""
    if name == "recommend_meal":
        dropped = args.get("no_longer") if isinstance(args.get("no_longer"), list) else []
        kept = {key: value for key, value in stored.items() if key not in dropped}
        return {**kept, **{key: value for key, value in args.items() if value is not None}}
    if name == "propose_plan" and not in_words(name, args) and isinstance(args.get("constraints", {}), dict):
        return {**args, "constraints": {**stored, **args.get("constraints", {})}}
    return args


def conditions(name, args, stored):
    """The run's planning conditions after a successful recommend_meal or propose_plan."""
    if name == "recommend_meal":
        return {key: value for key, value in args.items() if key in AgentPlanningInput.model_fields}
    if not in_words(name, args):
        return args.get("constraints", {})
    return {**stored, **({"servings": args["servings"]} if args.get("servings") else {})}


def narrow(result, uses, ready_only, prefer=None):
    """Only the dishes with the foods the user named, and only what can be cooked now if they said so.

    When nothing fits, the closest list stays and `asked` says how far it goes."""
    if prefer == QUICKEST:
        result = {**result, "candidates": sorted(
            result["candidates"], key=lambda c: c["time_estimate"]["estimated_minutes"])}
    if not uses and not ready_only:
        return result

    def fits(candidate, foods, ready):
        names = [line["name"] for line in candidate["required_ingredients"]]
        return (not foods or all(any(covers(word, name) for name in names) for word in uses)) and (
            candidate["can_cook_now"] or not ready)

    for foods, ready in dict.fromkeys(((bool(uses), ready_only), (bool(uses), False), (False, ready_only))):
        kept = [c for c in result["candidates"] if fits(c, foods, ready)]
        if kept and (foods or ready):
            break
    else:
        foods, ready, kept = False, False, result["candidates"]
    return {**result, "candidates": kept, "asked": {
        "uses": uses, "ready_only": ready_only, "uses_met": foods or not uses, "ready_met": ready or not ready_only}}


def invalid(fields):
    """The same for arguments that do not have the shape of the tool. It never repeats a value."""
    texts = []
    for field in fields:
        name = next((part for part in reversed(field["location"]) if isinstance(part, str)), None)
        texts.append("有不认识的参数" if name == "unknown_field" else
                     f"{name or '参数'}{SHAPES.get(field['type'], '不符合要求')}")
    problem = "；".join(dict.fromkeys(texts)) or "不是一个 JSON 对象"
    return f"参数没通过检查：{problem}。改好以后重试，用户说过的条件一个都不能丢。"


def why(error):
    """What the model should know about a refusal, in words it can pass on."""
    return getattr(error, "why", None) or _naming(error) or WHY.get(error.code) or error.message


def _naming(error):
    if not isinstance(error, NameNotFound):
        return None
    what, page = (("食材", stock_intake.ADD_FOOD) if error.code.startswith("FOOD") else ("菜谱", "菜谱页"))
    names = "、".join(error.choices)
    if error.ambiguous:
        return f"「{error.said}」对得上好几个：{names}。用户的原话能分清就用全名重试，分不清就问用户是哪一个。"
    listed = f"现有的{what}：{names}。" if names else f"还没有任何{what}。"
    return (f"{what}里没有「{error.said}」。{listed}用户说的就是其中一个时，用那个名字重试；"
            f"不是就告诉用户还没有，可以在{page}里加上。")


SHAPES = {
    "missing": "没有填", "int_type": "要写整数，不带引号", "bool_type": "要写 true 或 false，不带引号",
    "list_type": "要写成数组", "string_type": "要写文字", "literal_error": "只能填列出的几种",
    "greater_than_equal": "太小了", "less_than_equal": "太大了", "greater_than": "太小了",
    "too_short": "不能是空的", "string_too_short": "不能是空的", "string_too_long": "太长了",
}
WHY = {
    "NOT_FOUND": "这里不填编号。食材和菜填名字，做饭记录填 get_cooking_history 列表里的序号。",
    "HISTORY_REQUIRED": "先用 get_cooking_history 查记录，再填列表里的序号。",
    "RECORD_NOT_FOUND": "没有这个序号的记录，对照刚查到的列表。",
    "COOKING_RETRACTED": "这条记录已经撤销过，不能再撤销，库存也不会再变。",
    "NUTRITION_DISABLED": "用户没有开启营养功能，可以在营养页开启。",
    "MEAL_PORTION_EXCEEDS": "超过了这次做饭还没吃的份数。",
    "UNIT_AMBIGUOUS": "这个单位和这种食材记库存的单位对不上，问用户换算后的数量。",
    "MEMORY_SUGGESTION_UNSUPPORTED": "这句话不算长期偏好，不能记住。按这次的要求处理就好。",
}
