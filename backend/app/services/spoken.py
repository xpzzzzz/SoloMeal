"""Quantities the way people say them: 500克, 半斤, 两盒, 一斤半, 每盒250毫升.

The assistant's model copies what the user said into a tool call. Reading a unit, turning 斤 into
grams and telling a stated amount from a guessed one is done here, so none of it is a rule the
model has to remember."""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# Unit word: (what it measures, how many of the base unit). Bases are the ones stock is kept in.
MEASURES = {
    **dict.fromkeys(("克", "g"), ("g", Decimal(1))),
    **dict.fromkeys(("千克", "公斤", "kg"), ("g", Decimal(1000))),
    **dict.fromkeys(("斤", "市斤"), ("g", Decimal(500))),
    "两": ("g", Decimal(50)),
    **dict.fromkeys(("毫升", "ml"), ("ml", Decimal(1))),
    **dict.fromkeys(("升", "l"), ("ml", Decimal(1000))),
    **dict.fromkeys(("个", "只", "颗", "枚", "根", "条", "块", "片", "头", "棵", "粒", "瓣", "朵", "串",
                     "把", "piece"), ("piece", Decimal(1))),
    "打": ("piece", Decimal(12)),
}
# A package says nothing about how much is in it.
PACKAGES = ("袋", "包", "盒", "瓶", "罐", "箱", "桶", "听", "提", "板", "筐", "份", "碗", "杯", "勺", "捆", "扎", "管")
NAMES = {"g": "克", "ml": "毫升", "piece": "个"}
DIGITS = {**{word: n for n, word in enumerate("零一二三四五六七八九")}, "两": 2, "俩": 2, "仨": 3}
PLACES = {"十": 10, "百": 100, "千": 1000, "万": 10000}
_WORDS = "|".join(sorted((*MEASURES, *PACKAGES), key=len, reverse=True))
# 两 is a numeral in 两盒 and a unit in 三两, so the numeral takes as little as it can.
_STATED = re.compile(rf"(\d+(?:\.\d+)?|[零一二三四五六七八九两俩仨十百千万半]+?)\s*(?:来|多)?({_WORDS})(半)?", re.I)
_NUMBER = re.compile(r"\d+(?:\.\d+)?|[零一二三四五六七八九两俩仨十百千万半]+")
# 一点 and 一些 hold a numeral but state no amount.
_VAGUE = re.compile(r"一?点点?儿?|一[些下会样起共直定般]|[几若]干?")


@dataclass(frozen=True)
class Stated:
    """One amount found in the user's words, such as (2, 盒) or (250, 毫升)."""

    value: Decimal
    word: str

    @property
    def kind(self):
        return kind(self.word)


def number(text):
    """Digits or Chinese numerals; None for anything that is not one definite number."""
    text = str(text).strip()
    try:
        value = Decimal(text)
        return value if value.is_finite() else None
    except InvalidOperation:
        pass
    if text == "半":
        return Decimal("0.5")
    total, section, digit, place = 0, 0, None, 1
    for char in text:
        if char in DIGITS:
            if digit is not None and digit != 0:
                return None  # 两三 is a range, not a number.
            digit = DIGITS[char]
        elif char == "万":
            total, section, digit, place = (total + section + (digit or 0)) * 10000, 0, None, 10000
        elif char in PLACES:
            place = PLACES[char]
            section += (1 if digit is None else digit) * place
            digit = None
        else:
            return None
    if digit is None:
        return Decimal(total + section) if text else None
    # 一百五 means 150 and 一百零五 means 105.
    colloquial = place >= 100 and len(text) > 1 and text[-2] in PLACES
    return Decimal(total + section + digit * (place // 10 if colloquial else 1))


def unit(word):
    """The unit as these tables spell it, also from 每盒; None when no known unit was given."""
    word = re.sub(r"^[每一]", "", (word or "").strip().lower())
    return word if word in MEASURES or word in PACKAGES else None


def kind(word):
    """g, ml or piece for a measure, "package" for anything that needs its content stated."""
    return MEASURES[word][0] if word in MEASURES else "package"


def base(value, word):
    """An amount in the unit stock is kept in; only for a measure."""
    return Decimal(value) * MEASURES[word][1]


def stated(text):
    """Every amount with a unit in the text, left to right."""
    found = []
    for raw, word, half in _STATED.findall(_VAGUE.sub(" ", text)):
        value = number(raw)
        if value is not None:
            found.append(Stated(value + (Decimal("0.5") if half else 0), word.lower()))
    return found


def bare(value, text):
    """Whether this number appears without any unit behind it, as in 土豆500."""
    text = _VAGUE.sub(" ", text)
    spans = [match.span(1) for match in _STATED.finditer(text)]
    return any(number(match.group()) == value and not any(start <= match.start() < end for start, end in spans)
               for match in _NUMBER.finditer(text))


def plain(value):
    """250.000 reads as 250."""
    return format(Decimal(str(value)).normalize(), "f")
