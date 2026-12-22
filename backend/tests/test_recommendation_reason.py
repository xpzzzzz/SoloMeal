"""The model's sentence above the cards: what may be shown, and what replaces it."""

from datetime import date, timedelta

import pytest
from app.services.recommendation_reason import MAX_CARDS, fallback, summary, write

TODAY = date(2026, 12, 22)
FOODS = ("番茄", "鸡蛋", "大米", "青菜", "挂面", "豆腐", "牛肉", "香菇", "生抽")


def dish(name, minutes, lines, *, short=(), due=(), cost=None, budget="not_requested"):
    """One planner candidate; `short` rows are (name, missing, unit, packages, bought, price)."""
    ingredients = [{"ingredient_id": n, "name": n, "quantity": q, "unit": u, "optional": False}
                   for n, q, u in lines]
    shopping = [{"name": n, "missing_quantity": m, "unit": u, "packages": p, "purchase_quantity": b,
                 "estimated_cost": c, "price_status": "estimate" if c else "unknown"}
                for n, m, u, p, b, c in short]
    return {
        "recipe": {"id": "id-" + name, "name": name, "minutes": minutes, "ingredients": ingredients},
        "servings": 1, "time_estimate": {"estimated_minutes": minutes},
        "required_ingredients": [{"name": n, "quantity": q, "unit": u} for n, q, u in lines],
        "shopping": shopping, "can_cook_now": not shopping, "budget_status": budget,
        "known_purchase_cost": cost or "0", "price_complete": all(row[5] for row in short),
        **({"expiring_ingredients": [
            {"name": n, "expires_on": (TODAY + timedelta(days=d)).isoformat()} for n, d in due]} if due else {}),
    }


def outcome(*candidates, rejected=(), minutes=30, budget=None, nutrition=None):
    counts = {code: sum(code in reasons for _, reasons in rejected)
              for code in ("TIME_LIMIT", "MISSING_EQUIPMENT", "EXCLUDED_INGREDIENT", "BUDGET_EXCEEDED")}
    return {"as_of": TODAY.isoformat(), "candidates": list(candidates),
            "constraints": {"servings": 1, "max_minutes": minutes, "budget": budget},
            "rejected": [{"recipe_id": key, "reasons": list(reasons)} for key, reasons in rejected],
            "rejection_counts": counts, **({"nutrition": nutrition} if nutrition else {})}


TOMATO_EGG = dish("番茄炒蛋", 15, [("番茄", "200.000", "g"), ("鸡蛋", "2.000", "piece")], due=[("番茄", 1)])
NOODLES = dish("青菜鸡蛋面", 20, [("青菜", "100.000", "g"), ("鸡蛋", "1.000", "piece"), ("挂面", "100.000", "g")],
               short=[("挂面", "100.000", "g", 1, "500.000", "9.90")], cost="9.90")
FRIED_RICE = dish("蛋炒饭", 10, [("大米", "150.000", "g"), ("鸡蛋", "2.000", "piece")])
TOFU = dish("香菇豆腐", 25, [("豆腐", "300.000", "g"), ("香菇", "50.000", "g")],
            short=[("香菇", "50.000", "g", None, None, None)])
KITCHEN = outcome(TOMATO_EGG, NOODLES, FRIED_RICE, TOFU,
                  rejected=[("r1", ["TIME_LIMIT"]), ("r2", ["MISSING_EQUIPMENT"])])
REJECTED = {"r1": {"name": "红烧牛肉", "minutes": 90}, "r2": {"name": "烤红薯", "minutes": 25}}


def names(cards):
    return [c["recipe"]["name"] for c in cards]


@pytest.mark.parametrize("text, cards", [
    ("先做番茄炒蛋：番茄明天到期，食材也齐了。", ["番茄炒蛋"]),
    ("番茄炒蛋最合适，番茄12月23日到期，15分钟就好。", ["番茄炒蛋"]),
    ("番茄炒蛋和蛋炒饭都不用再买东西，十分钟到十五分钟能做好。", ["番茄炒蛋", "蛋炒饭"]),
    ("想快一点就做蛋炒饭，10分钟，是这几道里最快的。", ["蛋炒饭"]),
    ("青菜鸡蛋面还缺挂面100克，买1包500克约9.9元。", ["青菜鸡蛋面"]),
    ("青菜鸡蛋面只差挂面，买齐大约10元。", ["青菜鸡蛋面"]),
    ("**番茄炒蛋**\n番茄这两天到期，先用掉。", ["番茄炒蛋"]),
    ("香菇豆腐要先买香菇，25分钟。", ["香菇豆腐"]),
    ("番茄炒蛋、青菜鸡蛋面、蛋炒饭这三道都用得上鸡蛋。", ["番茄炒蛋", "青菜鸡蛋面", "蛋炒饭"]),
])
def test_a_sentence_the_planner_can_back_is_shown_with_the_dishes_it_names(text, cards):
    sentence, source, shown = write(KITCHEN, text, foods=FOODS, rejected=REJECTED)
    assert source == "model", sentence
    assert names(shown) == cards
    assert "*" not in sentence and "\n" not in sentence


@pytest.mark.parametrize("text", [
    "",
    "缺鸡蛋也可以立即生成做饭预览。",                       # an action the shortage forbids
    "番茄炒蛋已为你下单，稍后就到。",                         # something that never happened
    "番茄炒蛋已经扣减库存。",
    "番茄炒蛋食材齐了，点击确认就能开始。",
    "先做番茄炒蛋，鸡蛋明天到期。",                           # the wrong food
    "先做番茄炒蛋，番茄后天到期。",                           # the wrong day
    "番茄炒蛋里的番茄12月25日到期。",
    "蛋炒饭要先做，大米快到期了。",                           # nothing in it is expiring
    "番茄炒蛋只要8分钟。",                                   # the wrong number
    "番茄炒蛋要用三个鸡蛋。",
    "青菜鸡蛋面食材都齐了。",                                 # it is missing noodles
    "青菜鸡蛋面不用再买东西。",
    "番茄炒蛋还缺鸡蛋。",                                     # nothing is missing
    "青菜鸡蛋面还缺青菜。",
    "番茄炒蛋只差鸡蛋了。",
    "家里没有鸡蛋，番茄炒蛋先放一放。",
    "青菜鸡蛋面缺挂面，买齐约5元。",                           # the wrong price
    "番茄炒蛋是这里面最快的。",                               # the fried rice is quicker
    "香菇豆腐最便宜。",                                       # its price is not known
    "番茄炒蛋酸甜开胃，很下饭。",                             # a taste nobody recorded
    "番茄炒蛋蛋白质丰富。",                                   # nutrition is off
    "番茄炒蛋里再配点牛肉更好。",                             # a food the dish does not have
    "这几道都可以，看你喜欢。",                               # names no dish
    "番茄炒蛋能省下两三天的菜。",                             # not a number it can check
    "红烧牛肉太贵，超出预算。",                               # ruled out for time, not money
    "1. 番茄炒蛋 15分钟\n2. 蛋炒饭 10分钟",                   # a list repeats the cards
    "番茄炒蛋" + "，番茄明天到期" * 20,                       # an essay
])
def test_a_sentence_with_anything_else_is_replaced_by_the_planners_own(text):
    sentence, source, cards = write(KITCHEN, text, foods=FOODS, rejected=REJECTED)
    assert source == "rules"
    assert 1 <= len(cards) <= MAX_CARDS
    assert sentence == fallback(KITCHEN, cards)


def test_the_users_own_words_and_numbers_may_be_repeated():
    text = "牛肉没有合适的菜，30分钟内先做番茄炒蛋。"
    assert write(KITCHEN, text, foods=FOODS)[1] == "rules"
    assert write(KITCHEN, text, foods=FOODS, message="想吃牛肉，30分钟内")[1] == "model"
    # A number the user said is theirs; any other one still has to be a fact.
    assert write(KITCHEN, "家里4个人的话先做番茄炒蛋。", foods=FOODS, message="我们四个人吃什么")[1] == "model"
    assert write(KITCHEN, "家里4个人的话先做番茄炒蛋。", foods=FOODS)[1] == "rules"


def test_a_wish_is_answered_in_the_users_words_but_no_quality_is_volunteered():
    text = "想清淡一点就做青菜鸡蛋面，只缺挂面。"
    assert write(KITCHEN, text, foods=FOODS)[1] == "rules"
    assert write(KITCHEN, text, foods=FOODS, message="晚饭想吃清淡的")[1] == "model"


def test_stock_read_in_the_same_run_counts_as_evidence():
    def row(name, quantity, days, status="expiring_soon"):
        return {"name": name, "quantity": quantity, "unit": "piece", "expiry_status": status,
                "expires_on": (TODAY + timedelta(days=days)).isoformat() if days is not None else None}
    batches = [row("鸡蛋", "4.000", None, "unknown"), row("鸡蛋", "2.000", 30, "fresh"),
               row("豆腐", "300.000", 2), row("牛肉", "100.000", -1, "expired"), row("挂面", "0.000", 1)]
    for text in ("鸡蛋还有6个，先做蛋炒饭。", "豆腐后天到期，不过番茄更急，先做番茄炒蛋。"):
        assert write(KITCHEN, text, foods=FOODS)[1] == "rules"
        assert write(KITCHEN, text, foods=FOODS, batches=batches)[1] == "model"
    for text in ("鸡蛋还有9个，先做蛋炒饭。", "豆腐明天到期，先做番茄炒蛋。", "牛肉也快到期，先做番茄炒蛋。"):
        assert write(KITCHEN, text, foods=FOODS, batches=batches)[1] == "rules"


def test_a_question_about_a_ruled_out_dish_is_answered_by_its_own_reason():
    text = "红烧牛肉要90分钟，超过30分钟的上限。"
    sentence, source, cards = write(KITCHEN, text, foods=FOODS, rejected=REJECTED)
    assert (sentence, source, cards) == (text, "model", [])
    assert write(KITCHEN, "烤红薯缺厨具，暂时做不了。", foods=FOODS, rejected=REJECTED)[1] == "model"
    assert write(KITCHEN, "烤红薯时间太久。", foods=FOODS, rejected=REJECTED)[1] == "rules"


def test_nutrition_may_be_mentioned_only_while_it_is_scored():
    text = "番茄炒蛋能补充蛋白质，番茄也快到期了。"
    assert write(KITCHEN, text, foods=FOODS)[1] == "rules"
    assert write({**KITCHEN, "nutrition": {"status": "insufficient_data"}}, text, foods=FOODS)[1] == "rules"
    assert write({**KITCHEN, "nutrition": {"status": "ok"}}, text, foods=FOODS)[1] == "model"


def test_no_dish_may_be_promised_when_there_is_none():
    empty = outcome(rejected=[("r1", ["TIME_LIMIT"]), ("r2", ["TIME_LIMIT", "MISSING_EQUIPMENT"])])
    sentence, source, cards = write(empty, "放宽到45分钟就有的做。", foods=FOODS, rejected=REJECTED)
    assert source == "rules" and cards == []
    assert sentence == "没有符合条件的菜：2道超过用时上限，1道缺厨具。可以放宽时间，或者在厨房偏好里补上厨具，再问一次。"
    assert write(empty, "30分钟内没有合适的菜，可以把时间放宽一些。", foods=FOODS)[1] == "model"
    # Nobody is asked to give up what they do not eat.
    excluded = outcome(rejected=[("r1", ["EXCLUDED_INGREDIENT"])])
    assert fallback(excluded, []) == "没有符合条件的菜：1道含忌口食材。"
    assert "还没有可以推荐的菜谱" in fallback(outcome(), [])


@pytest.mark.parametrize("candidate, text", [
    (TOMATO_EGG, "先做番茄炒蛋，番茄明天到期，食材也齐了。"),
    (NOODLES, "青菜鸡蛋面还缺挂面100克，买齐约9.9元。"),
    (FRIED_RICE, "蛋炒饭的食材都齐了，约10分钟。"),
    (TOFU, "香菇豆腐还缺香菇50克。"),
])
def test_the_replacement_says_the_most_useful_fact_and_passes_its_own_check(candidate, text):
    assert fallback(KITCHEN, [candidate]) == text
    assert write(KITCHEN, text, foods=FOODS)[1] == "model"


def test_a_longer_name_is_not_a_mention_of_the_shorter_one():
    both = outcome(FRIED_RICE, dish("番茄蛋炒饭", 18, [("大米", "150", "g"), ("番茄", "100", "g")]))
    assert names(write(both, "番茄蛋炒饭18分钟能做好。", foods=FOODS)[2]) == ["番茄蛋炒饭"]
    # 18 minutes belongs to the other dish.
    assert write(both, "蛋炒饭18分钟能做好。", foods=FOODS)[1] == "rules"


def test_summary_lines_carry_what_a_later_turn_needs():
    assert summary(TOMATO_EGG) == "番茄炒蛋 · 15分钟 · 食材齐了"
    assert summary(NOODLES) == "青菜鸡蛋面 · 20分钟 · 缺挂面100克"
    many = dish("大杂烩", 30, [], short=[(n, "1", "piece", None, None, None) for n in FOODS[:5]])
    assert summary(many) == "大杂烩 · 30分钟 · 缺番茄1个、鸡蛋1个、大米1个等5样"
