"""What a word for a food or a dish means in one kitchen.

Two questions with opposite mistakes. "Which one do you mean?" must never pick the wrong one, so
anything short of a clear match is answered with the names the kitchen does have. "Does this
exclusion cover that food?" must never miss one, so it errs on the side of leaving a dish out."""

import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import select

from ..core.errors import AppError
from ..models.food import Ingredient, IngredientAlias, Recipe
from .food import normalize
from .nutrition import library

MAX_CHOICES = 30


@dataclass(frozen=True)
class Family:
    """What a group word reaches: food groups and ids of the bundled library (`pork-` stands for
    every id that starts so), and for foods it does not list, the parts of a name that tell."""

    ids: tuple
    parts: tuple


def _family(ids, parts=""):
    return Family(tuple(ids.split()), tuple(parts.split()))


MEAT = _family("meat lard", "肉 猪 五花 里脊 排骨 肠 火腿 培根 鸡 鸭 鹅 牛 羊")
SEAFOOD = _family("aquatic oyster-sauce", "鱼 虾 蟹 贝 蛤 螺 蛏 蚝 鱿 海参 海鲜")
DAIRY = _family("dairy butter", "奶 芝士 黄油")
CHILI = _family("chili-", "辣 剁椒 泡椒 小米椒 豆瓣酱")
FAMILIES = {
    **dict.fromkeys(("肉", "肉类"), MEAT),
    **dict.fromkeys(("荤", "荤菜", "荤腥"), Family(MEAT.ids + SEAFOOD.ids, MEAT.parts + SEAFOOD.parts)),
    **dict.fromkeys(("猪", "猪肉"), _family("pork- bacon lard", "猪 五花 里脊 排骨 肠 火腿 培根")),
    **dict.fromkeys(("牛", "牛肉"), _family("beef-", "牛")),
    **dict.fromkeys(("羊", "羊肉"), _family("lamb", "羊")),
    **dict.fromkeys(("鸡", "鸡肉"), _family("chicken-", "鸡")),
    **dict.fromkeys(("鸭", "鸭肉"), _family("duck", "鸭")),
    **dict.fromkeys(("海鲜", "水产", "鱼虾", "海产"), SEAFOOD),
    "鱼": _family("salmon sea-bass carp cod tuna-canned", "鱼"),
    **dict.fromkeys(("虾", "虾仁"), _family("shrimp shrimp-peeled", "虾")),
    **dict.fromkeys(("蛋", "蛋类"), _family("egg", "蛋")),
    **dict.fromkeys(("奶", "奶类", "乳制品", "奶制品"), DAIRY),
    **dict.fromkeys(("辣", "辣椒", "辣的", "辛辣"), CHILI),
    **dict.fromkeys(("菇", "菌菇", "蘑菇"), _family(
        "shiitake shiitake-dried enoki oyster-mushroom white-mushroom", "菇 菌")),
    **dict.fromkeys(("豆制品", "豆类"), _family(
        "soybean tofu- soymilk fermented-tofu miso mung-bean adzuki-bean edamame",
        "豆腐 豆干 豆皮 腐竹 千张 豆浆 黄豆 黑豆")),
    **dict.fromkeys(("主食", "米面"), _family(
        "rice- noodles- instant-noodles bread- oats-dry millet-raw wheat-flour cornmeal",
        "米饭 面条 挂面 拉面 乌冬 馒头 包子 面包 吐司 饼 年糕 河粉 米线 饺子 馄饨")),
    "坚果": _family("walnut almond cashew pistachio peanut peanut-butter",
                  "核桃 杏仁 腰果 榛 松子 开心果 花生 夏威夷果"),
}
# Names that merely contain the word. Everything else that contains it counts: 虾 covers 虾皮.
UNRELATED = {
    "葱": ("洋葱",), "米": ("玉米", "虾米", "花生米", "小米椒", "小米辣"), "豆": ("土豆",), "瓜": ("瓜子",), "茄": ("番茄",),
    "梨": ("凤梨",), "牛": ("牛油果", "牛奶"), "羊": ("羊奶",), "鸡": ("鸡蛋", "鸡精"), "鸭": ("鸭蛋", "鸭梨"),
    "鱼": ("鱼腥草", "鱿鱼"), "桃": ("核桃", "樱桃", "猕猴桃"), "菜": ("菜籽油", "菜油"), "椒": ("胡椒", "花椒"),
    "奶": ("豆奶", "椰奶"), "肠": ("肠粉",),
}


def covers(word, name):
    """Whether someone who does not eat `word` would refuse the food called `name`."""
    word, name = normalize(word), normalize(name)
    foods = library()
    known, other = foods.match(word), foods.match(name)
    if not word:
        return False
    if word == name or (known and known == other):
        return True
    family = FAMILIES.get(word)
    if family and other and (foods.foods[other]["food_group"] in family.ids or any(
            other == key or (key.endswith("-") and other.startswith(key)) for key in family.ids)):
        return True
    if family and not other and any(_contains(part, name) for part in family.parts):
        return True
    # 蛋液 is no library food, but 蛋 is one of the ways to say 鸡蛋.
    if known and not other and any(_contains(label, name) for label in _labels(foods.foods[known])):
        return True
    return _contains(word, name)


def _contains(part, name):
    return part in name and not any(other in name for other in UNRELATED.get(part, ()))


def _labels(food):
    return [normalize(label) for label in (food["name"], *food["aliases"])]


# Words for a kind of dish. Its name tells, not what is in it: a dish made with flour is no 面.
KINDS = {"汤": re.compile(r"汤(?!圆)"), "粥": re.compile("粥"), "面": re.compile(r"面(?![筋包粉])"),
         "饭": re.compile("饭"), "饼": re.compile("饼")}
# What people call their vegetables, and the ones that only season a dish.
GREENS = ("蔬菜", "青菜", "素菜")
SEASONING = ("scallion", "welsh-onion", "ginger", "garlic", "chili-dried", "chili-red", "chili-green")


def meant(word, dish, foods):
    """Whether the user's word is this dish or something in it. A single character such as 鱼 is
    always a food: 鱼香肉丝 has no fish."""
    word, dish = normalize(word), normalize(dish)
    if word in KINDS or word[:-1] in KINDS and word[-1:] in "类食菜条水":
        return bool(KINDS[word if word in KINDS else word[:-1]].search(dish))
    if word in GREENS and _greens(foods) and (word != "素菜" or not any(covers("荤", food) for food in foods)):
        return True
    return any(covers(word, food) and not _only_seasons(word, food) for food in foods) or len(word) > 1 and (
        word in dish or canonical(word) in canonical(dish))


def _only_seasons(word, food):
    """Whether the food is a sauce or an oil made of what the word names: 番茄酱 for 番茄."""
    foods = library()
    known, other = foods.foods.get(foods.match(word)), foods.foods.get(foods.match(normalize(food)))
    kinds = ("condiment", "oil")
    return bool(known and other) and other["food_group"] in kinds and known["food_group"] not in kinds


def _greens(foods):
    known = [library().foods.get(library().match(normalize(food))) for food in foods]
    return any(food and food["food_group"] == "vegetable" and food["id"] not in SEASONING for food in known)


def excluded_foods(db, user_id, words):
    """The ids of this user's ingredients that those words rule out, by name or by alias."""
    if not words:
        return set()
    rows = [*db.execute(select(Ingredient.id, Ingredient.name).where(Ingredient.user_id == user_id)),
            *db.execute(select(IngredientAlias.ingredient_id, IngredientAlias.alias).where(
                IngredientAlias.user_id == user_id))]
    return {key for key, name in rows if any(covers(word, name) for word in words)}


class NameNotFound(AppError):
    """No single food or dish is called that. `choices` are this kitchen's own names, the likeliest
    first; `ambiguous` says that several of them fit."""

    def __init__(self, what, said, choices, ambiguous):
        super().__init__(404, f"{what}_{'AMBIGUOUS' if ambiguous else 'NOT_FOUND'}",
                         "No single match for this name")
        self.said, self.choices, self.ambiguous = said, choices[:MAX_CHOICES], ambiguous


def find_food(db, user_id, said):
    """The user's own ingredient behind a name, or NameNotFound."""
    wanted = normalize(said)
    items = db.scalars(select(Ingredient).where(Ingredient.user_id == user_id).order_by(Ingredient.name)).all()
    aliased = set(db.scalars(select(IngredientAlias.ingredient_id).where(
        IngredientAlias.user_id == user_id, IngredientAlias.alias == wanted)))
    found = [i for i in items if i.name == wanted or i.id in aliased]
    if not found:
        meant = library().match(wanted)
        found = [i for i in items if meant and library().match(i.name) == meant]
        # A word the library does not know may still be a shorter way to write one name.
        if not meant and wanted:
            found = [i for i in items if wanted in i.name]
    if len(found) == 1:
        return found[0]
    raise NameNotFound("FOOD", said, [i.name for i in found] or _alike(wanted, [i.name for i in items]),
                       bool(found))


def find_recipe(db, user_id, said):
    """The id and name of the user's own recipe behind a name, or NameNotFound."""
    rows = db.execute(select(Recipe.id, Recipe.name).where(Recipe.user_id == user_id).order_by(Recipe.id)).all()
    own = sorted(db.execute(select(IngredientAlias.alias, Ingredient.name).join(
        Ingredient, Ingredient.id == IngredientAlias.ingredient_id).where(
            IngredientAlias.user_id == user_id)).all(), key=lambda pair: -len(pair[0]))
    labels = recipe_labels(rows)
    wanted = normalize(said)
    key, dishes = canonical(wanted, own), {row.id: canonical(normalize(row.name), own) for row in rows}
    ways = (lambda row: labels[row.id] == wanted, lambda row: normalize(row.name) == wanted,
            lambda row: dishes[row.id] == key, lambda row: sorted(dishes[row.id]) == sorted(key),
            lambda row: key in dishes[row.id])
    for matches in ways if wanted else ():
        found = [row for row in rows if matches(row)]
        if len(found) == 1:
            return found[0]
        if found:
            raise NameNotFound("RECIPE", said, [labels[row.id] for row in found], True)
    raise NameNotFound("RECIPE", said, _alike(wanted, list(labels.values())), False)


def recipe_labels(rows):
    """What to call each recipe: its name, with a number when several share it."""
    shared, seen, labels = Counter(normalize(row.name) for row in rows), Counter(), {}
    for row in rows:
        name = normalize(row.name)
        seen[name] += 1
        labels[row.id] = name if shared[name] == 1 else f"{name}（{seen[name]}）"
    return labels


def canonical(name, own=()):
    """西红柿炒鸡蛋 and 番茄炒蛋 come out the same: every food word is replaced by the food it names.

    `own` adds this user's own (alias, ingredient name) pairs."""
    for alias, food in own:
        name = name.replace(alias, food)
    for index, label in _library_words():
        name = name.replace(label, chr(0xE000 + index))
    return name


@lru_cache(maxsize=1)
def _library_words():
    foods = library()
    order = {key: index for index, key in enumerate(foods.foods)}
    return sorted(((order[key], label) for label, key in foods.names.items()), key=lambda pair: -len(pair[1]))


def _alike(wanted, names):
    """The likeliest first. The last character says what a food is: 大葱 is closer to 洋葱 than to 大米."""
    return sorted(names, key=lambda name: (name[-1:] != wanted[-1:], -len(set(wanted) & set(name))))
