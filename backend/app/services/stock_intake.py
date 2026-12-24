"""What the user bought: from their own words to one list to confirm, or to one question.

The assistant's model only copies the words. Units are converted here, and every number is held
against what the user really said, so a guessed amount or unit cannot get through. Whatever is
missing from any of the foods comes back as a single question."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import combinations

from sqlalchemy import select

from ..core.errors import AppError
from ..models.food import Ingredient, InventoryBatch
from ..schemas.agent import StockInput
from .food import normalize
from .food_names import NameNotFound, find_food
from .nutrition import library
from .spoken import NAMES, bare, base, kind, number, plain, stated, unit

ADD_FOOD = "库存页的「添加食材种类」"
EXAMPLES = {"g": "500克或1斤", "ml": "500毫升或1升", "piece": "6个"}
CHOICES = {"g": "克还是斤", "ml": "毫升还是升", "piece": "个还是盒"}
DATED = re.compile(r"[\d一二两三四五六七八九十半]\s*(?:年|月|号|日|天|周|个月)|\d{4}[-/.]\d|\d[-/]\d|到期|过期|保质"
                   r"|明天|后天|明年|[下本这]个?[周月]|[月年]底")
LONG_GONE = re.compile(r"过期|昨天|前天|上周|上个?月")
# Rice that is cooked, noodles that are fresh and butter do not keep in a cupboard as their kind does.
COLD = re.compile(r"熟|饭|鲜|湿|黄油|沙拉酱")
PLACED = {"冷藏": re.compile(r"冷藏|冰箱"), "冷冻": re.compile(r"冻"), "常温": re.compile(r"常温|室温|柜|阴凉|干货")}


@dataclass
class Food:
    """One food of the list. `quantity` is in `unit`, the one its stock is kept in."""

    name: str
    item: Ingredient | None
    unit: str
    quantity: Decimal | None = None
    question: str | None = None
    known: bool = True  # Of this kitchen, or to be listed with this purchase.


@dataclass
class Intake:
    batch: StockInput | None = None
    question: str | None = None
    note: str | None = None


class Said:
    """Everything the user wrote in this conversation, oldest first."""

    def __init__(self, texts):
        self.texts = [text for text in texts if text]
        self.pairs = [pair for text in self.texts for pair in stated(text)]

    def totals(self, measured):
        """Every amount of this kind that was stated, or follows from it: 3盒 of 250毫升 is 750."""
        amounts = [base(p.value, p.word) for p in self.pairs if p.kind == measured][:6]
        packs = [p.value for p in self.pairs if p.kind == "package"][:4]
        found = {*amounts, sum(amounts)}
        for size in range(1, len(packs) + 1):
            for group in combinations(packs, size):
                times = Decimal(1)
                for count in group:
                    times *= count
                found |= {times * amount for amount in amounts}
        return found

    def unit_of(self, value, word):
        """The unit the user gave this number. None when they gave none, whatever the model wrote."""
        measured = word is not None and kind(word) != "package"
        for pair in self.pairs:
            if pair.value == value and word is not None and pair.kind == kind(word) and (
                    not measured or base(1, pair.word) == base(1, word)):
                return pair.word
        if measured and base(value, word) in self.totals(kind(word)):
            return word
        for index, text in enumerate(self.texts):
            if bare(value, text):
                later = " ".join(self.texts[index + 1:])
                return word if word is not None and _names(word, later) else None
        return next((pair.word for pair in self.pairs if pair.value == value), None)

    def mentions(self, value):
        return any(pair.value == value for pair in self.pairs) or any(bare(value, text) for text in self.texts)


def _names(word, text):
    """Whether an answer such as 克 or 是按斤算的 names this unit or another way to say it."""
    return word in text or any(
        other in text for other in ("克", "斤", "公斤", "千克", "kg", "毫升", "升", "ml", "个")
        if kind(other) == kind(word) and base(1, other) == base(1, word))


def read(db, user_id, foods, texts, today):
    """An Intake with everything to confirm, or with the question that asks for all that is missing."""
    said = Said(texts)
    read_foods, unknown = [], []
    for entry in foods:
        item = missing = None
        try:
            item = find_food(db, user_id, entry.food)
        except NameNotFound as problem:
            if not _is_new(problem, texts):
                missing = problem
                unknown.append(missing)
        found = measure(entry, item, said, alone=len(foods) == 1, name=entry.food)
        found.known = missing is None
        read_foods.append(found)
    open_questions = [f.question for f in read_foods if f.question]
    if open_questions:
        text = "".join(open_questions)
        if unknown:
            text += (f"另外，食材目录里还没有{'、'.join(u.said for u in unknown if not u.ambiguous) or unknown[0].said}，"
                     f"要先在{ADD_FOOD}里加上，才能入库。")
        return Intake(question=text)
    ready = [_line(db, user_id, f, entry, said, today) for f, entry in zip(read_foods, foods) if f.known]
    if not ready:
        raise unknown[0]
    note = (f"食材目录里还没有{'、'.join(u.said for u in unknown)}，要先在{ADD_FOOD}里加上，这次没有一起记。"
            if unknown else None)
    return Intake(batch=StockInput(**ready[0], more=ready[1:]), note=note)


def _is_new(problem, texts):
    """Whether this is a food to list with its first purchase. Not when the name is close to one that is
    there: 猪里脊肉 next to 猪里脊 would be a second shelf for the same meat."""
    name = normalize(problem.said)
    return not problem.ambiguous and any(name in normalize(text) for text in texts) and not any(
        other in name or name in other for other in problem.choices)


def amount(entry, said, alone=False):
    """The number and the unit the user gave; None for either when they did not say it.

    `alone` means that nothing else was mentioned, so one stated amount can only be this one."""
    value, word = _number(entry.amount), unit(entry.unit)
    if value is None and entry.amount:
        inside = stated(entry.amount)  # "500克" written into the number field.
        value, word = (inside[0].value, inside[0].word) if len(inside) == 1 else (None, word)
    if value is None and alone and len(said.pairs) == 1:
        value, word = said.pairs[0].value, said.pairs[0].word  # The model left out what was said.
    if value is None or not (said.mentions(value) or (
            word and kind(word) != "package" and base(value, word) in said.totals(kind(word)))):
        return None, None
    return value, said.unit_of(value, word)


def measure(entry, item, said, *, alone=False, ask="要记多少", name=None):
    """A Food with its quantity in the unit stock is kept in, or with the question to ask first."""
    name = item.name if item else name
    value, word = amount(entry, said, alone)
    kept = item.unit if item else _usual(name, word, unit(getattr(entry, "each_unit", None)))
    result = Food(name, item, kept)
    if value is None:
        result.question = f"{name}{ask}？请带上单位，比如{EXAMPLES[kept]}。"
        return result
    if word is None:
        result.question = f"{name}{plain(value)}的单位是什么，{CHOICES[kept]}？"
        return result
    if kind(word) == "package":
        content = _content(entry, said, word, kept, alone)
        if content is None:
            result.question = f"{name}每{word}多少{NAMES[kept]}？"
            return result
        value, word = value * content, NAMES[kept]
    if kind(word) != kept:
        result.question = f"{name}按{NAMES[kept]}记库存，{plain(value)}{word}一共是多少{NAMES[kept]}？"
        return result
    result.quantity = base(value, word)
    if kept == "piece" and result.quantity != result.quantity.to_integral_value():
        result.quantity, result.question = None, f"{name}按个记库存，一共几个？"
    return result


def _content(entry, said, word, kept, alone):
    """How much one package holds, in the unit stock is kept in; None unless the user said it."""
    each, each_word = _number(getattr(entry, "each_amount", None)), unit(getattr(entry, "each_unit", None))
    measured = [pair for pair in said.pairs if pair.kind != "package"]
    if each is None and alone and len(measured) == 1 and len(said.pairs) == 2 and _per_package(said, word):
        each, each_word = measured[0].value, measured[0].word
    each_word = said.unit_of(each, each_word) if each is not None else None
    return base(each, each_word) if each_word is not None and kind(each_word) == kept else None


def _number(text):
    return None if text is None else number(text)


def _per_package(said, word):
    return any(re.search(rf"每(?:一)?{word}|[一1]{word}(?:装|是|有)?\s*\d|/\s*{word}", text) for text in said.texts)


def _usual(name, *words):
    """How a food this kitchen does not list yet is measured: as recipes do, or else as the user did."""
    food = library().foods.get(library().match(name))
    if food is None:
        return next((kind(word) for word in words if word and kind(word) != "package"), "g")
    return "ml" if food.get("g_per_ml") and food["food_group"] != "sugar" else (
        "piece" if food["food_group"] == "egg" else "g")


def _line(db, user_id, food, entry, said, today):
    text = " ".join(said.texts)
    expires = entry.expires_on if entry.expires_on and DATED.search(text) else None
    if expires and expires < today and not LONG_GONE.search(text):
        raise PastDate(expires, today)
    placed = entry.location and PLACED[entry.location].search(text)
    source = "unknown" if expires is None else "package" if re.search(r"包装|标签|写着|印着|保质期", text) else "user"
    which = {"ingredient_id": food.item.id} if food.item else {"name": food.name}
    place = entry.location if placed else _usual_place(db, user_id, food)
    return {**which, "quantity": food.quantity, "unit": food.unit, "expires_on": expires, "expiry_source": source,
            **({"location": place} if place else {})}


def _usual_place(db, user_id, food):
    """Where this food was put the last time, or where its kind keeps; None for the fridge."""
    last = food.item and db.scalar(select(InventoryBatch.location).where(
        InventoryBatch.user_id == user_id, InventoryBatch.ingredient_id == food.item.id,
    ).order_by(InventoryBatch.created_at.desc(), InventoryBatch.id.desc()).limit(1))
    if last:
        return last
    if "冻" in food.name:
        return "冷冻"
    known = library().foods.get(library().match(food.name))
    dry = known and known["food_group"] in ("grain", "tuber", "oil", "salt", "sugar") and not COLD.search(food.name)
    return "常温" if dry else None


class PastDate(AppError):
    def __init__(self, given: date, today: date):
        super().__init__(422, "EXPIRY_IN_PAST", "The expiry date has already passed")
        self.why = (f"到期日{given}已经过去，今天是{today}。对照用户的原话重新换算再试；"
                    "用户说的就是这一天时，先问是不是说错了。")
