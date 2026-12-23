"""The words above the recommendation cards.

The cards carry the facts and come from the planner. The model adds which dish to pick and why, in
the user's own terms, and the sentences of its answer that claims.py can back are shown as written.
Whatever the user asked that those sentences leave open is answered here, from the same result, so a
wrong claim costs wording and never accuracy."""

import re
from datetime import date
from decimal import Decimal

from .claims import IN_DOUBT, NO_DISH, PRICE, Book
from .spoken import NAMES, plain

MAX_REASON = 120
MAX_CARDS = 3
REJECTED = {"TIME_LIMIT": "超过用时上限", "MISSING_EQUIPMENT": "缺厨具",
            "EXCLUDED_INGREDIENT": "含忌口食材", "BUDGET_EXCEEDED": "超出预算"}
MONEY = re.compile(r"预算|元|块|钱|价|贵|便宜")
ADVICE = {"TIME_LIMIT": "放宽时间", "MISSING_EQUIPMENT": "在厨房偏好里补上厨具", "BUDGET_EXCEEDED": "调高预算"}


def write(result, text, *, foods=(), rejected=None, message="", batches=()):
    """(what to say, "model" or "rules", the candidates to show as cards).

    `foods` is every ingredient name in this kitchen, `rejected` maps the id of a ruled-out recipe
    to its name and, when it is over the limit, its minutes; `message` is what the user asked and
    `batches` the stock rows this same run has read, if it read any."""
    text = _tidy(text)
    book = Book(result, foods, rejected, message, batches)
    sentence = _fit(book.true_sentences(text)[0])
    if not book.says_something(sentence):
        sentence = ""
    named = book.named(sentence)
    lead = _left_open(book, sentence, named)
    cards = _cards(named) or _cards(book.asked)
    if sentence:
        # An answer that only explains a ruled-out dish needs no cards beside it.
        cards = cards if named else cards or result["candidates"][:MAX_CARDS]
        return lead + sentence + _doubt(result, sentence, cards, message), "model", cards
    cards = _cards(book.asked) or _cards(book.named(text)) or result["candidates"][:MAX_CARDS]
    answer = about(result, cards[0]) if cards and cards[0] in book.asked else fallback(result, cards)
    return lead + answer, "rules", cards


def _cards(dishes):
    return [dish for dish in dishes if isinstance(dish, dict)][:MAX_CARDS]


def _fit(sentences):
    kept = ""
    for sentence in sentences:
        if len(kept) + len(sentence) <= MAX_REASON:
            kept += sentence
    return kept


def _left_open(book, sentence, named):
    """What the user asked for by name and the kept sentences do not mention."""
    explained = NO_DISH.search(sentence) or any(not isinstance(dish, dict) for dish in named)
    lead = "" if explained else unmet(book.result)
    for dish in book.asked:
        if dish in named:
            continue
        if not isinstance(dish, dict):
            why = (f"{book.rejected[dish]['name']}"
                   f"{because(book.rows[dish], book.rejected[dish], book.result['constraints'])}")
            lead += "" if why in lead else why + "。"
        elif named:
            lead += about(book.result, dish)
    return lead


def _doubt(result, sentence, cards, message):
    """The user asked about money and nothing on show has a price that settles it."""
    if (not cards or not MONEY.search(message) or IN_DOUBT.search(sentence) or PRICE.search(sentence)
            or any(card["budget_status"] != "unknown" for card in cards)):
        return ""
    return _cost(result, cards[0]).lstrip("，") + "。"


def unmet(result):
    """What the answer has to admit when the foods or the readiness the user wanted could not be had."""
    asked = result.get("asked")
    if not asked:
        return ""
    foods = "、".join(asked["uses"])
    if not asked["uses_met"]:
        why = "；".join(asked.get("refused", ())) or f"没有用到{foods}的菜"
        return why + ("，下面是别的选择。" if result["candidates"] else "。")
    if not asked["ready_met"]:
        return f"{f'用到{foods}的菜' if foods else '符合条件的菜'}都还缺食材。"
    return ""


def because(row, recipe, conditions):
    """Why the planner ruled a dish out, with the fact behind each reason."""
    minutes = recipe.get("minutes")
    texts = {
        "TIME_LIMIT": (f"要{minutes}分钟，超过{conditions['max_minutes']}分钟的上限" if minutes else "超过用时上限"),
        "MISSING_EQUIPMENT": "缺厨具" + "、".join(row.get("missing_equipment", [])),
        "EXCLUDED_INGREDIENT": f"含有不吃的{'、'.join(row.get('excluded_ingredients', [])) or '食材'}"
                               + ("，忌口在厨房偏好里改" if row.get("saved_exclusion") else ""),
        "BUDGET_EXCEEDED": f"买齐要{plain(row['known_purchase_cost'])}元，超出预算"
                           if row.get("known_purchase_cost") else "超出预算",
    }
    return "；".join(texts[code] for code in row["reasons"])


def about(result, candidate):
    """A dish the user asked about: whether there is enough for it, or what is short."""
    name, servings = candidate["recipe"]["name"], candidate["servings"]
    dish = name if servings == 1 else f"{servings}人份的{name}"
    missing = shortage(candidate)
    if missing:
        return f"{dish}还缺{missing}{_cost(result, candidate)}。"
    due = candidate.get("expiring_ingredients")
    return (f"{dish}的食材都齐了，约{candidate['time_estimate']['estimated_minutes']}分钟"
            + (f"；{due[0]['name']}{day_word(result, due[0])}到期，正好用掉" if due else "") + "。")


def fallback(result, cards):
    """What the planner itself can say about the first card, or about why there is none."""
    if not cards:
        counts = [(code, n) for code, n in result["rejection_counts"].items() if n]
        if not counts:
            return "还没有可以推荐的菜谱。录入或发现一道后，再来问我。"
        advice = [ADVICE[code] for code, _ in counts if code in ADVICE]
        return ("没有符合条件的菜：" + "，".join(f"{n}道{REJECTED[code]}" for code, n in counts) + "。"
                + (f"可以{'，或者'.join(advice)}，再问一次。" if advice else ""))
    first = cards[0]
    due = first.get("expiring_ingredients")
    if not due:
        return about(result, first)
    missing = shortage(first)
    return (f"先做{first['recipe']['name']}，{due[0]['name']}{day_word(result, due[0])}到期"
            + (f"；还缺{missing}{_cost(result, first)}。" if missing else "，食材也齐了。"))


def _cost(result, candidate):
    if candidate["price_complete"] and Decimal(candidate["known_purchase_cost"]) > 0:
        return f"，买齐约{plain(candidate['known_purchase_cost'])}元"
    if candidate["budget_status"] == "unknown":
        stale = all(line["price_status"] != "unknown" for line in candidate["shopping"])
        return (f"，{'报价已经过期' if stale else '还没有报价'}，"
                f"不能保证在{plain(result['constraints']['budget'])}元内")
    return ""


def summary(candidate):
    """One line per card for the conversation text, which later turns read as history."""
    missing = shortage(candidate)
    return (f"{candidate['recipe']['name']} · {candidate['time_estimate']['estimated_minutes']}分钟 · "
            + (f"缺{missing}" if missing else "食材齐了"))


def shortage(candidate):
    lines = candidate["shopping"]
    text = "、".join(f"{x['name']}{plain(x['missing_quantity'])}{NAMES.get(x['unit'], x['unit'])}" for x in lines[:3])
    return text + (f"等{len(lines)}样" if len(lines) > 3 else "")


def day_word(result, line):
    days = (date.fromisoformat(line["expires_on"]) - date.fromisoformat(result["as_of"])).days
    return {0: "今天", 1: "明天", 2: "后天"}.get(days, f"{days}天后")


def _tidy(text):
    lines = [re.sub(r"[*#`]+", "", line).strip() for line in (text or "").splitlines()]
    lines = [line for line in lines if line]
    listed = [bool(re.match(r"(?:[-•·]|\d+[.、)）])", line)) for line in lines]
    # A list repeats what the cards show, so only what stands around it is read.
    if len(lines) > 1 and any(listed):
        lines = [line for line, item in zip(lines, listed) if not item]
    return re.sub(r"(?<=\d)\s*(kg|ml|g)(?![a-z])", lambda m: {"kg": "千克", "ml": "毫升", "g": "克"}[m[1].lower()],
                  "".join(line if line[-1] in "。！？!?，,；;：:" else line + "。" for line in lines), flags=re.I)
