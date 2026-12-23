"""The one sentence of model prose that may stand above the recommendation cards.

The cards carry the facts and come from the planner. The model adds which dish to pick and why,
in the user's own terms. Its sentence is shown only when every dish, food, number, shortage and
date in it can be found in the planner's result, and it reports no action. Otherwise a sentence
built from the same result takes its place, so a wrong claim costs wording and never accuracy."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

MAX_REASON = 120
MAX_CARDS = 3
UNITS = {"g": "克", "ml": "毫升", "piece": "个"}
REJECTED = {"TIME_LIMIT": "超过用时上限", "MISSING_EQUIPMENT": "缺厨具",
            "EXCLUDED_INGREDIENT": "含忌口食材", "BUDGET_EXCEEDED": "超出预算"}
ADVICE = {"TIME_LIMIT": "放宽时间", "MISSING_EQUIPMENT": "在厨房偏好里补上厨具", "BUDGET_EXCEEDED": "调高预算"}

# Things no recommendation has done, and page steps the cards already offer.
ACTIONS = re.compile(
    r"已(?:经)?(?:为你|帮你|给你)?(?:入库|下单|购买|买好|买了|保存|记录|扣|预留|预订|付款|支付|安排好|加入|生成|提交|做好|完成)"
    r"|(?:下单|付款|支付|扣减|入库|保存)(?:成功|完成)|预览|(?:点击?|直接)确认")
# Qualities the planner knows nothing about. Names are masked first, so 香菇 is not 香.
QUALITIES = re.compile(r"好吃|美味|可口|鲜美|鲜香|香浓|香喷喷|清淡|爽口|开胃|下饭|解腻|养胃|养生|滋补|减脂|减肥|低脂|低卡|健康")
NUTRITION = re.compile(r"营养|蛋白|维生素|膳食纤维|热量|千卡|卡路里|补充|补钙|补铁")
EXPIRY = re.compile(r"到期|临期|过期|快坏|放不(?:住|久)|(?:尽快|赶紧|优先|先)用")
ENOUGH = re.compile(
    r"不缺|(?:不用|无需|不需要|不必)(?:再|另外|额外)?(?:去)?(?:买|购|采购|补)|都有|全有|现成|足够|充足"
    r"|现在就能|马上就?能|直接就?能|(?<![不没])齐|(?<![不没能])够")
SHORT = re.compile(r"缺|差(?!不多)|不够|不足|[不没]齐|买|采购|补购|没有(?!合适|符合|别的|其他|更)")
WHY_REJECTED = {
    "TIME_LIMIT": re.compile(r"分钟|小时|时间|超时|太久|来不及"),
    "MISSING_EQUIPMENT": re.compile(r"厨具|锅|烤箱|设备|工具"),
    "EXCLUDED_INGREDIENT": re.compile(r"忌口|排除|不吃|过敏"),
    "BUDGET_EXCEEDED": re.compile(r"预算|超支|太贵"),
}
DAYS = {"大后天": 3, "后天": 2, "明天": 1, "明日": 1, "今天": 0, "今日": 0, "今晚": 0}
VAGUE = re.compile(r"[这近最]+(?:一?两|几)天")
CLAUSES = re.compile(r"[，。；：！？,;:!?]")
DATES = re.compile(r"(?:(\d{4})[-年/])?(\d{1,2})[-月/](\d{1,2})日?")
NUMBERS = re.compile(
    r"(\d+(?:\.\d+)?|[零一二两三四五六七八九十百半]+)\s*"
    r"(分钟|个?小时|元|块|千克|公斤|kg|克|g|毫升|ml|升|个人|人份|人|份|天|道|种|样|包|袋|盒|瓶|个|只|颗|枚|根|%)?", re.I)
KINDS = {"分钟": "minutes", "小时": "minutes", "个小时": "minutes", "元": "money", "块": "money",
         "天": "days", "个人": "people", "人份": "people", "人": "people", "份": "people", "道": "count", "种": "count",
         "样": "count", "个": "amount", "%": "never"}
SCALE = {"小时": 60, "个小时": 60, "千克": 1000, "公斤": 1000, "kg": 1000, "升": 1000}


def write(result, text, *, foods=(), rejected=None, message="", batches=()):
    """(sentence, "model" or "rules", the candidates to show as cards).

    `foods` is every ingredient name in this kitchen, `rejected` maps the id of a ruled-out recipe
    to its name and, when it is over the limit, its minutes; `message` is what the user asked and
    `batches` the stock rows this same run has read, if it read any."""
    text = _tidy(text)
    book = _Book(result, foods, rejected or {}, message, batches)
    named = book.named(text)
    if book.supports(text):
        return text, "model", named
    cards = named or result["candidates"][:MAX_CARDS]
    return fallback(result, cards), "rules", cards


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
    name = first["recipe"]["name"]
    missing = shortage(first)
    due = first.get("expiring_ingredients")
    cost = ""
    if missing and first["price_complete"] and Decimal(first["known_purchase_cost"]) > 0:
        cost = f"，买齐约{money(first['known_purchase_cost'])}元"
    elif first["budget_status"] == "unknown":
        cost = f"，还没有报价，不能保证在{money(result['constraints']['budget'])}元内"
    if due:
        lead = f"先做{name}，{due[0]['name']}{day_word(result, due[0])}到期"
        return f"{lead}；还缺{missing}{cost}。" if missing else f"{lead}，食材也齐了。"
    if missing:
        return f"{name}还缺{missing}{cost}。"
    return f"{name}的食材都齐了，约{first['time_estimate']['estimated_minutes']}分钟。"


def summary(candidate):
    """One line per card for the conversation text, which later turns read as history."""
    missing = shortage(candidate)
    return (f"{candidate['recipe']['name']} · {candidate['time_estimate']['estimated_minutes']}分钟 · "
            + (f"缺{missing}" if missing else "食材齐了"))


def shortage(candidate):
    lines = candidate["shopping"]
    text = "、".join(f"{x['name']}{number(x['missing_quantity'])}{UNITS.get(x['unit'], x['unit'])}"
                    for x in lines[:3])
    return text + (f"等{len(lines)}样" if len(lines) > 3 else "")


def day_word(result, line):
    days = (date.fromisoformat(line["expires_on"]) - date.fromisoformat(result["as_of"])).days
    return {0: "今天", 1: "明天", 2: "后天"}.get(days, f"{days}天后")


def number(value):
    return format(Decimal(str(value)).normalize(), "f")


money = number


def _tidy(text):
    lines = [re.sub(r"[*#`]+", "", line).strip() for line in (text or "").splitlines()]
    lines = [line for line in lines if line]
    # A list repeats what the cards show, so it is not the sentence that was asked for.
    if len(lines) > 1 and any(re.match(r"(?:[-•·]|\d+[.、)）])", line) for line in lines):
        return ""
    return "".join(lines)


def _value(raw):
    """Arabic or simple Chinese numerals up to 99; None for anything else, such as 两三."""
    try:
        return Decimal(raw)
    except InvalidOperation:
        pass
    if raw == "半":
        return Decimal("0.5")
    digits = "零一二三四五六七八九"
    raw = raw.replace("两", "二")
    if len(raw) == 1 and raw in digits:
        return Decimal(digits.index(raw))
    match = re.fullmatch(r"([一二三四五六七八九]?)十([一二三四五六七八九]?)", raw)
    if match:
        tens, ones = match.groups()
        return Decimal((digits.index(tens) if tens else 1) * 10 + (digits.index(ones) if ones else 0))
    return None


class _Book:
    """Everything one sentence may lean on, looked up once."""

    def __init__(self, result, foods, rejected, message, batches):
        self.result, self.message = result, message
        self.stock = {}
        for row in batches:
            if Decimal(row["quantity"]) > 0:
                self.stock.setdefault(row["name"], []).append(row)
        self.candidates = result["candidates"]
        self.reasons = {row["recipe_id"]: set(row["reasons"]) for row in result["rejected"]}
        self.rejected = {key: value for key, value in rejected.items() if key in self.reasons}
        # Longest first: 番茄蛋炒饭 is not a mention of 蛋炒饭.
        names = {}
        for candidate in self.candidates:
            names.setdefault(candidate["recipe"]["name"], candidate)
        for key, info in self.rejected.items():
            names.setdefault(info["name"], key)
        self.dishes = sorted(names.items(), key=lambda pair: -len(pair[0]))
        known = {*foods, *self.stock,
                 *(line["name"] for c in self.candidates for line in c["required_ingredients"])}
        self.foods = sorted((name for name in known if name), key=len, reverse=True)

    def mask(self, text):
        """Dish names become one private character each, so their own words prove nothing."""
        for index, (name, _) in enumerate(self.dishes[:6000]):
            text = text.replace(name, chr(0xE000 + index))
        return text

    def dishes_in(self, masked):
        found = []
        for char in masked:
            index = ord(char) - 0xE000
            if 0 <= index < min(len(self.dishes), 6000) and self.dishes[index][1] not in found:
                found.append(self.dishes[index][1])
        return found

    def named(self, text):
        return [dish for dish in self.dishes_in(self.mask(text)) if isinstance(dish, dict)][:MAX_CARDS]

    def supports(self, text):
        if not text or len(text) > MAX_REASON or ACTIONS.search(text):
            return False
        masked = self.mask(text)
        dishes = self.dishes_in(masked)
        cards = [dish for dish in dishes if isinstance(dish, dict)]
        if self.candidates and not dishes:
            return False  # It has to say which dish it is about.
        if len(cards) > MAX_CARDS:
            return False
        bare = masked
        for food in self.foods:
            bare = bare.replace(food, "")
        scored = (self.result.get("nutrition") or {}).get("status") == "ok"
        # The user's own wish may be answered in their words; the planner cannot vouch for others.
        if any(word not in self.message for word in QUALITIES.findall(bare)):
            return False
        if NUTRITION.search(bare) and not scored:
            return False
        if not self._numbers(masked, cards) or not self._superlatives(masked, cards):
            return False
        current = dishes or list(self.candidates)
        for clause in CLAUSES.split(masked):
            current = self.dishes_in(clause) or current
            if not self._clause(clause, current):
                return False
        return True

    def _foods_in(self, clause):
        found = []
        for food in self.foods:
            if food in clause:
                found.append(food)
                clause = clause.replace(food, "")
        return found

    def _clause(self, clause, dishes):
        out = [dish for dish in dishes if not isinstance(dish, dict)]
        cards = [dish for dish in dishes if isinstance(dish, dict)]
        if out:
            # A dish that was ruled out may only be explained by the reasons the planner gave.
            return not cards and all(
                code in self.reasons[key] for key in out
                for code, words in WHY_REJECTED.items() if words.search(clause))
        foods = self._foods_in(clause)
        lines = {line["name"] for card in cards for line in card["recipe"]["ingredients"]}
        if any(food not in lines and food not in self.message and food not in self.stock for food in foods):
            return False
        if EXPIRY.search(clause):
            due = {line["name"]: {self._days(line)} for card in cards
                   for line in card.get("expiring_ingredients", [])}
            for food in foods:
                if food not in due and food in self.stock:
                    due[food] = {self._days(row) for row in self.stock[food]
                                 if row["expiry_status"] == "expiring_soon"}
            wanted = [due.get(food) for food in foods] or list(due.values())
            if not wanted or not all(wanted) or "已过期" in clause or "已经过期" in clause:
                return False
            said = self._said_days(clause)
            if said and not said & set().union(*wanted):
                return False
        rest = VAGUE.sub("", clause)
        if re.search(r"预算|元|块|钱", rest):
            if re.search(r"预算", rest) and any(
                    card["budget_status"] not in ("within_estimate", "not_requested") for card in cards):
                return False
        elif ENOUGH.search(rest):
            for card in cards:
                missing = {line["name"] for line in card["shopping"]}
                if (missing & set(foods)) if foods else not card["can_cook_now"]:
                    return False
        if SHORT.search(ENOUGH.sub("", rest)):
            missing = {line["name"] for card in cards for line in card["shopping"]}
            if not missing or any(food not in missing for food in foods if food in lines):
                return False
        return True

    def _days(self, line):
        return (date.fromisoformat(line["expires_on"]) - date.fromisoformat(self.result["as_of"])).days

    def _said_days(self, clause):
        said, rest = set(), VAGUE.sub("", clause)
        for word, days in DAYS.items():
            if word in rest:
                said.add(days)
                rest = rest.replace(word, "")
        for raw, unit in NUMBERS.findall(rest):
            if unit == "天" and _value(raw) is not None:
                said.add(int(_value(raw)))
        for _, month, day in DATES.findall(rest):
            said.update(self._days(line) for line in self._due(self.candidates)
                        if line["expires_on"][5:] == f"{int(month):02}-{int(day):02}")
        return said

    def _due(self, cards):
        """Every dated food a sentence about these cards may mention."""
        return [line for card in cards for line in card.get("expiring_ingredients", [])] + [
            row for rows in self.stock.values() for row in rows if row["expiry_status"] == "expiring_soon"]

    def _superlatives(self, text, cards):
        """最快, 最便宜 and 最少 compare with every candidate, so they are checked against all."""
        if not re.search(r"最(?:快|短|便宜|省|划算|少)", text):
            return True
        if not cards:
            return False
        first = cards[0]
        if re.search(r"最(?:快|短)", text) and first["time_estimate"]["estimated_minutes"] > min(
                c["time_estimate"]["estimated_minutes"] for c in self.candidates):
            return False
        if re.search(r"最(?:便宜|省|划算)", text) and (
                not all(c["price_complete"] for c in self.candidates)
                or Decimal(first["known_purchase_cost"]) > min(
                    Decimal(c["known_purchase_cost"]) for c in self.candidates)):
            return False
        return not re.search(r"最少", text) or len(first["shopping"]) <= min(
            len(c["shopping"]) for c in self.candidates)

    def _facts(self, cards):
        conditions = self.result["constraints"]
        about = cards or self.candidates
        shopping = [line for card in about for line in card["shopping"]]
        minutes = {conditions["max_minutes"]} | {
            value for card in about
            for value in (card["time_estimate"]["estimated_minutes"], card["recipe"]["minutes"])
        } | {info["minutes"] for info in self.rejected.values() if info.get("minutes")}
        prices = {line.get("estimated_cost") for line in shopping} | {
            card["known_purchase_cost"] for card in about} | {conditions["budget"]}
        prices = {Decimal(str(value)) for value in prices if value is not None}
        amounts = {line["quantity"] for card in about for line in card["required_ingredients"]} | {
            line.get(key) for line in shopping for key in ("missing_quantity", "purchase_quantity", "packages")}
        for rows in self.stock.values():
            usable = [Decimal(row["quantity"]) for row in rows if row["expiry_status"] != "expired"]
            amounts |= {*usable, sum(usable)}
        counts = {len(cards), len(self.candidates), len(self.result["rejected"]),
                  sum(card["can_cook_now"] for card in self.candidates),
                  *self.result["rejection_counts"].values(),
                  *(len(card["shopping"]) for card in about),
                  *(len(card["required_ingredients"]) for card in about)}
        facts = {
            "minutes": minutes, "money": prices | {value.quantize(Decimal(1)) for value in prices},
            "amount": amounts | counts, "count": counts, "people": {conditions["servings"]},
            "days": {self._days(line) for line in self._due(about)},
        }
        return {kind: {Decimal(str(value)) for value in values if value is not None}
                for kind, values in facts.items()}

    def _numbers(self, text, cards):
        facts = self._facts(cards)
        said = {_value(raw) for raw, _ in NUMBERS.findall(self.message)}
        due = {line["expires_on"] for line in self._due(cards or self.candidates)}
        for year, month, day in DATES.findall(text):
            if not any(when.endswith(f"{int(month):02}-{int(day):02}") and when.startswith(year)
                       for when in due):
                return False
        for raw, unit in NUMBERS.findall(VAGUE.sub("", DATES.sub("", text))):
            written = not raw[0].isdigit()
            if written and not unit:
                continue  # 一起, 十分 and the like are words, not amounts.
            value = _value(raw)
            if written and value == 1:
                continue  # 一道, 一份: an article rather than a count.
            if value is None:
                return False
            if value in said:
                continue
            unit = unit.lower()
            kind = KINDS.get(unit, "amount" if unit else None)
            allowed = facts.get(kind, set()) if kind else set().union(*facts.values())
            if value * SCALE.get(unit, 1) not in allowed:
                return False
        return True
