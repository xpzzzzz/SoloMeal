"""Which of the model's sentences about a recommendation are true.

Every dish, food, number, shortage, price and date in a sentence has to be found in the planner's
result, and a sentence that reports an action, or a quality nobody recorded, never holds. Sentences
are judged one by one: a wrong detail in one is no reason to lose the answer in the one beside it."""

import re
from datetime import date
from decimal import Decimal

from .food_names import canonical, covers
from .spoken import number

MAX_NAMED = 5

# Things no recommendation has done, and page steps the cards already offer.
ACTIONS = re.compile(
    r"已(?:经)?(?:为你|帮你|给你)?(?:入库|下单|购买|买好|买了|保存(?!的)|记录(?!的)|扣|预留|预订|付款|支付|安排好|加入|生成|提交"
    r"|做好|完成)"
    r"|(?:下单|付款|支付|扣减|入库|保存)(?:成功|完成)|预览|(?:点击?|直接)确认")
# Qualities the planner knows nothing about. Names are masked first, so 香菇 is not 香.
QUALITIES = re.compile(
    r"好吃|美味|可口|鲜美|鲜香|鲜嫩|香浓|香喷喷|浓郁|口感|嫩滑|软糯|酥脆|多汁|清淡|爽口|开胃|下饭|解腻|养胃|暖胃|暖身|消化"
    r"|养生|滋补|减脂|减肥|低脂|低卡|健康|均衡|[顶管]饱|顶饿|饱腹")
NUTRITION = re.compile(r"营养|蛋白|维生素|膳食纤维|热量|千卡|卡路里|补钙|补铁|补充(?:能量|体力)")
EXPIRY = re.compile(r"到期|临期|过期|快坏|放不(?:住|久)")
USE_FIRST = re.compile(r"(?:尽快|赶紧|优先|先)(?:用|消耗|食用|吃)")
ENOUGH = re.compile(
    r"不缺|无缺|没有?缺|(?:不用|无需|不需要?|不必|免)(?:再|另外|额外|去)*(?:购买|采购|购置|补购|补充|补货|买|购|补)"
    r"|都有|全有|现成|足够|充足|充裕|现在就?能|马上就?能|直接就?能|可以?(?:直接|立即|立刻|马上)|立即(?:可|能)"
    r"|备齐|(?<![不没])齐|(?<![不没能])够")
SHORT = re.compile(r"缺|差(?!不多)|不够|不足|[不没]齐|买|采购|补购|没有(?!合适|符合|别的|其他|更)")
# "There is no such dish", as opposed to "there is none of this food".
NO_DISH = re.compile(r"(?:没有|暂无|没|无)[^，。]{0,16}(?:菜|菜谱|菜品|选择|做法)")
WITHOUT = re.compile(r"(?:不含|不用|不放|不带|避开|排除|去掉|剔除|去除|不吃|无)(?:了|掉)?(?:任何|所有|含)?[「“\"]?$")
PRICE = re.compile(
    r"(?:价格|报价|价钱)[^，。]{0,4}(?:未知|不知道|不明|不全|缺|没有|过期|失效)"
    r"|(?:没有|缺少?|无|未知|暂无)(?:可用|有效|保存)?的?(?:价格|报价)")
BUDGET = re.compile(r"预算|元(?:以|之)?内|不超过?[\d.]+元|超支")
LOOSEN = re.compile(r"(?:放宽|延长|调整|调高|提高|增加|补上|添置|更换|换)[^，。]{0,8}(?:时间|时限|用时|厨具|预算|人数|条件|限制)")
IN_DOUBT = re.compile(r"无法|不能|没法|不确定|不好说|不保证|是否|才能|未知")
WHY_REJECTED = {
    "TIME_LIMIT": re.compile(r"分钟|小时|时间|超时|太久|来不及"),
    "MISSING_EQUIPMENT": re.compile(r"厨具|锅|烤箱|设备|工具"),
    "EXCLUDED_INGREDIENT": re.compile(r"忌口|不吃|过敏|含"),
    "BUDGET_EXCEEDED": re.compile(r"预算|超支|太贵"),
}
FASTEST, CHEAPEST, FEWEST = (re.compile(r"[最更](?:快|短|省时)"), re.compile(r"[最更](?:便宜|省钱|划算|省(?!时))"),
                             re.compile(r"最少"))
DAYS = {"大后天": 3, "后天": 2, "明天": 1, "明日": 1, "今天": 0, "今日": 0, "今晚": 0}
VAGUE = re.compile(r"[这近最]+(?:一?两|几)天")
CLAUSES = re.compile(r"[，；：,;:]")
SENTENCES = re.compile(r"[^。！？!?]+[。！？!?]*")
# 12-24 is a day, 10-12分钟 is a range.
DATES = re.compile(r"(?<!\d)(?:(\d{4})[-年/])?(0?[1-9]|1[0-2])[-月/](0?[1-9]|[12]\d|3[01])日?"
                   r"(?!\d|\s*(?:分钟|个?小时|克|毫升|元|块|个|天|道|种|份|人))")
# 白米饭等3道菜 speaks for the dishes listed after it as well.
GROUP = re.compile(r"等\s*([\d两三四五六七八九十]+)\s*道")
NUMBERS = re.compile(
    r"(\d+(?:\.\d+)?|[零一二两三四五六七八九十百半]+)\s*"
    r"(分钟|个?小时|元|块|千克|公斤|kg|克|g|毫升|ml|升|个人|人份|人|份|天|道|种|样|包|袋|盒|瓶|个|只|颗|枚|根|%)?"
    r"((?:以|之)?内)?", re.I)
KINDS = {"分钟": "minutes", "小时": "minutes", "个小时": "minutes", "元": "money", "块": "money",
         "天": "days", "个人": "people", "人份": "people", "人": "people", "份": "people", "道": "count", "种": "count",
         "样": "count", "个": "amount", "%": "never"}
SCALE = {"小时": 60, "个小时": 60, "千克": 1000, "公斤": 1000, "kg": 1000, "升": 1000}
# Which of the dishes just listed a clause goes on about.
POINTERS = (
    (re.compile(r"前两|前二者"), slice(0, 2)), (re.compile(r"后两|后二者"), slice(-2, None)),
    (re.compile(r"前者|第一道"), slice(0, 1)), (re.compile(r"第二道"), slice(1, 2)),
    (re.compile(r"第三道"), slice(2, 3)), (re.compile(r"后者|最后一道"), slice(-1, None)),
    (re.compile(r"[两二三]者|[两二三]道(?:菜)?(?:都|均|的)|它们|这几道|均|都|各"), slice(None)),
)
# The user naming a dish to turn it down, not to ask about it.
REFUSED = re.compile(r"(?:不要|不想|不吃|不做|别|除了|换掉|吃腻|刚吃)[^，。？！]{0,6}$")


class Book:
    """Everything one answer may lean on, looked up once.

    A dish is a planner candidate (a dict) or, when it was ruled out, the id of its recipe."""

    def __init__(self, result, foods=(), rejected=None, message="", batches=()):
        self.result, self.message = result, message
        self.stock = {}
        for row in batches:
            if Decimal(row["quantity"]) > 0:
                self.stock.setdefault(row["name"], []).append(row)
        self.candidates = result["candidates"]
        self.rows = {row["recipe_id"]: row for row in result["rejected"]}
        self.rejected = {key: value for key, value in (rejected or {}).items() if key in self.rows}
        # Longest first: 番茄蛋炒饭 is not a mention of 蛋炒饭.
        names = {}
        for candidate in self.candidates:
            names.setdefault(candidate["recipe"]["name"], candidate)
        for key, info in self.rejected.items():
            names.setdefault(info["name"], key)
        self.dishes = sorted(names.items(), key=lambda pair: -len(pair[0]))[:6000]
        known = {*foods, *self.stock,
                 *(line["name"] for c in self.candidates for line in c["required_ingredients"])}
        self.foods = sorted((name for name in known if name), key=len, reverse=True)
        self.equipment = {name for c in self.candidates for name in c["recipe"].get("equipment", ())} | {
            name for row in self.rows.values() for name in row.get("missing_equipment", ())}
        self.asked = self._asked()

    # --- names

    def mask(self, text):
        """Dish names become one private character each, so their own words prove nothing."""
        for index, (name, _) in enumerate(self.dishes):
            text = text.replace(name, chr(0xE000 + index))
        return text

    def unmask(self, text):
        return "".join(self.dishes[ord(char) - 0xE000][0] if 0 <= ord(char) - 0xE000 < len(self.dishes) else char
                       for char in text)

    def dishes_in(self, masked):
        found = []
        for char in masked:
            index = ord(char) - 0xE000
            if 0 <= index < len(self.dishes) and self.dishes[index][1] not in found:
                found.append(self.dishes[index][1])
        return found

    def named(self, text):
        return self._grouped(self.mask(text))

    def _grouped(self, masked):
        """The dishes in a text, with the ones it leaves unnamed: 白米饭等3道菜."""
        found, group = self.dishes_in(masked), GROUP.search(masked)
        if found and group and (size := number(group[1])) and len(found) < size:
            found += [card for card in self.candidates if card not in found][:int(size) - len(found)]
        return found

    def _asked(self):
        """The dishes the user asks about, also when they call 番茄炒蛋 西红柿炒鸡蛋."""
        masked = self.mask(self.message)
        named = self.dishes_in(masked)
        if named or not self.message:
            return [dish for dish in named if not REFUSED.search(masked.split(self._char(dish))[0])]
        spelled = canonical(self.message)
        return [dish for name, dish in self.dishes if len(name) > 1 and canonical(name) in spelled][:2]

    def _char(self, dish):
        return chr(0xE000 + next(index for index, (_, known) in enumerate(self.dishes) if known is dish))

    # --- the answer

    def true_sentences(self, text):
        """The sentences that hold, and the dishes they name, both in their order."""
        kept, named, listed, listed_kept = [], [], [], True
        for sentence in SENTENCES.findall(self.mask(text)):
            names = self.dishes_in(sentence)
            relisted = len(names) > 1
            if relisted:
                listed = names
            leans = any(words.search(sentence) for words, _ in POINTERS[:-1])
            holds = self._holds(sentence, names, listed) and (listed_kept or relisted or not leans)
            if relisted:
                listed_kept = holds
            if holds:
                kept.append(self.unmask(sentence))
                named += [dish for dish in names if dish not in named]
        return kept, named

    def says_something(self, sentence):
        """这几道都可以，看你喜欢 is no answer: it holds because it claims nothing."""
        return bool(self.named(sentence) or self._foods_in(sentence) or NUMBERS.search(sentence)
                    or any(words.search(sentence) for words in (ENOUGH, SHORT, EXPIRY, PRICE, NO_DISH, BUDGET)))

    def _holds(self, sentence, names, listed):
        if ACTIONS.search(sentence) or len(names) > MAX_NAMED:
            return False
        bare = sentence
        for food in self.foods:
            bare = bare.replace(food, "")
        scored = (self.result.get("nutrition") or {}).get("status") == "ok"
        # The user's own wish may be answered in their words; the planner cannot vouch for others.
        if any(word not in self.message for word in QUALITIES.findall(bare)):
            return False
        if NUTRITION.search(bare) and not scored:
            return False
        top = self.candidates[:3]
        current, last = [], None
        for clause, bracketed in _parts(sentence):
            here = self._grouped(clause)
            pointed = None if here else next(
                (listed[part] for words, part in POINTERS if words.search(clause)), None)
            if bracketed:
                about = here or ([last] if last is not None else current)
            else:
                about = current = here or pointed or current
                last = here[-1] if here else last
            about = about or names or listed or self.asked or top
            if not self._clause(clause, about, listed, together=bool(pointed)):
                return False
        return True

    def _clause(self, clause, dishes, listed, together):
        out = [dish for dish in dishes if not isinstance(dish, dict)]
        cards = [dish for dish in dishes if isinstance(dish, dict)]
        if not self._numbers(clause, cards, out):
            return False
        if LOOSEN.search(clause):
            return True  # Advice about the conditions, which claims nothing about a dish.
        if out:
            # A dish that was ruled out may only be explained by the reasons the planner gave.
            return not (cards and self.dishes_in(clause)) and all(self._ruled_out(clause, key) for key in out)
        foods = self._foods_in(clause)
        lines = {line["name"] for card in cards for line in card["recipe"]["ingredients"]}
        absent = [food for food in foods if WITHOUT.search(clause[:clause.index(food)])]
        if any(covers(food, name) for food in absent for name in lines):
            return False
        foods = [food for food in foods if food not in absent]
        if NO_DISH.search(clause):
            return self._no_dish(foods)
        if any(food not in lines and food not in self.message and food not in self.stock for food in foods):
            return False
        # "前两者能消耗番茄" says that both of them use it.
        used = [food for food in foods if food in lines]
        if together and used and not all(
                any(line["name"] in used for line in card["recipe"]["ingredients"]) for card in cards):
            return False
        return (self._equipment(clause, cards) and self._superlatives(clause, cards, listed)
                and self._money(clause, cards, foods) and self._dates(PRICE.sub("", clause), cards, foods)
                and self._stocked(VAGUE.sub("", PRICE.sub("", clause)), cards, foods, lines, together))

    def _ruled_out(self, clause, key):
        row = self.rows[key]
        reasons = set(row["reasons"])
        if any(code not in reasons for code, words in WHY_REJECTED.items() if words.search(clause)):
            return False
        if any(words.search(clause) for words in (ENOUGH, EXPIRY, USE_FIRST)):
            return False
        named = [name for name in self.equipment if name in clause]
        if any(name not in row.get("missing_equipment", ()) for name in named):
            return False
        refused = row.get("excluded_ingredients")
        return refused is None or all(
            any(covers(food, name) or covers(name, food) for name in refused) for food in self._foods_in(clause))

    def _no_dish(self, foods):
        if foods:
            return all(food in self.message for food in foods) and not any(
                covers(food, line["name"]) for food in foods
                for card in self.candidates for line in card["required_ingredients"])
        asked = self.result.get("asked")
        return not self.candidates or bool(asked and not (asked["uses_met"] and asked["ready_met"]))

    def _foods_in(self, clause):
        found = []
        for food in self.foods:
            if food in clause:
                found.append(food)
                clause = clause.replace(food, "")
        return found

    def _equipment(self, clause, cards):
        for name in self.equipment:
            if name in clause:
                used = [name in card["recipe"].get("equipment", ()) for card in cards]
                if re.search(rf"(?:不用|不需要?|无需|没有|不必)[^，]{{0,3}}{re.escape(name)}", clause):
                    if any(used):
                        return False
                elif not all(used):
                    return False
        return True

    def _money(self, clause, cards, foods):
        priced = [line for card in cards for line in card["shopping"] if not foods or line["name"] in foods]
        said = PRICE.search(clause)
        if said:
            wanted = ("stale",) if re.search(r"过期|失效", said.group()) else ("stale", "unknown")
            if not any(line.get("price_status") in wanted for line in priced):
                return False
        if BUDGET.search(clause):
            unsure = any(card["budget_status"] == "unknown" for card in cards)
            if IN_DOUBT.search(clause) or said:
                return unsure
            return all(card["budget_status"] in ("within_estimate", "not_requested") for card in cards)
        return True

    def _dates(self, clause, cards, foods):
        dated = EXPIRY.search(clause)
        if not dated and not USE_FIRST.search(clause):
            return True
        if re.search(r"已经?过期", clause):
            return False
        due = {}
        for card in cards:
            for line in card.get("expiring_ingredients", []):
                due.setdefault(line["name"], set()).add(self._days(line))
        for food in foods:
            if food not in due and food in self.stock:
                due[food] = {self._days(row) for row in self.stock[food] if row["expiry_status"] == "expiring_soon"}
        if foods:
            wanted = [due.get(food) for food in foods]
        elif cards and dated:
            wanted = [{self._days(line) for line in card.get("expiring_ingredients", [])} for card in cards]
        else:
            wanted = list(due.values())
        if not wanted or not all(wanted):
            return False
        said = self._said_days(clause)
        return not said or (all(said & days for days in wanted) if len(said) == 1
                            else said <= set().union(*wanted))

    def _stocked(self, clause, cards, foods, lines, together):
        # A price says nothing about the shelf: 买齐约10元 is about something that is missing.
        if not re.search(r"预算|元|块|钱", clause) and ENOUGH.search(clause):
            for card in cards:
                missing = {line["name"] for line in card["shopping"]}
                if (missing & set(foods)) if foods else not card["can_cook_now"]:
                    return False
        if SHORT.search(ENOUGH.sub("", clause)):
            missing = [{line["name"] for line in card["shopping"]} for card in cards]
            named = [food for food in foods if food in lines]
            if not any(missing) or any(food not in set().union(*missing) for food in named):
                return False
            if together and not all(names and (not named or names & set(named)) for names in missing):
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
        for raw, unit, _ in NUMBERS.findall(rest):
            if unit == "天" and number(raw) is not None:
                said.add(int(number(raw)))
        for _, month, day in DATES.findall(rest):
            said.update(self._days(line) for line in self._due(self.candidates)
                        if line["expires_on"][5:] == f"{int(month):02}-{int(day):02}")
        return said

    def _due(self, cards):
        """Every dated food a sentence about these cards may mention."""
        return [line for card in cards for line in card.get("expiring_ingredients", [])] + [
            row for rows in self.stock.values() for row in rows if row["expiry_status"] == "expiring_soon"]

    def _superlatives(self, clause, cards, listed):
        """最快 and 最便宜 compare with the dishes just listed, or with every candidate."""
        if not any(words.search(clause) for words in (FASTEST, CHEAPEST, FEWEST)):
            return True
        if not cards:
            return False
        others = [dish for dish in listed if isinstance(dish, dict)]
        others = others if len(others) > 1 and cards[0] in others else self.candidates
        first = cards[0]
        if FASTEST.search(clause) and first["time_estimate"]["estimated_minutes"] > min(
                card["time_estimate"]["estimated_minutes"] for card in others):
            return False
        if CHEAPEST.search(clause) and (
                not all(card["price_complete"] for card in others)
                or Decimal(first["known_purchase_cost"]) > min(
                    Decimal(card["known_purchase_cost"]) for card in others)):
            return False
        return not FEWEST.search(clause) or len(first["shopping"]) <= min(
            len(card["shopping"]) for card in others)

    # --- numbers

    def _facts(self, cards, out):
        conditions = self.result["constraints"]
        about = cards or ([] if out else self.candidates)
        shopping = [line for card in about for line in card["shopping"]]
        minutes = {conditions["max_minutes"]} | {
            value for card in about
            for value in (card["time_estimate"]["estimated_minutes"], card["recipe"]["minutes"])
        } | {self.rejected[key].get("minutes") for key in out}
        prices = {line.get("estimated_cost") for line in shopping} | {
            card["known_purchase_cost"] for card in about} | {conditions["budget"]} | {
            self.rows[key].get("known_purchase_cost") for key in out}
        prices = {Decimal(str(value)) for value in prices if value is not None}
        amounts = set().union(*self._amounts(about).values())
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

    def _amounts(self, cards):
        """{food: every quantity of it that these dishes and the stock read in this run state}."""
        amounts = {}
        for card in cards:
            needed = {line["name"]: Decimal(str(line["quantity"])) for line in card["required_ingredients"]}
            for name, quantity in needed.items():
                amounts.setdefault(name, set()).add(quantity)
            for line in card["shopping"]:
                known = amounts.setdefault(line["name"], set())
                known |= {Decimal(str(line[key])) for key in ("missing_quantity", "purchase_quantity", "packages")
                          if line.get(key) is not None}
                if line["name"] in needed:  # What is on the shelf is what is needed less what is missing.
                    known.add(needed[line["name"]] - Decimal(str(line["missing_quantity"])))
        for name, rows in self.stock.items():
            usable = [Decimal(row["quantity"]) for row in rows if row["expiry_status"] != "expired"]
            amounts.setdefault(name, set()).update({*usable, sum(usable, Decimal(0))})
        return amounts

    def _beside(self, clause, start, end):
        """The food an amount belongs to when they stand together: 400克番茄, 鸡蛋还有2个."""
        before = re.sub(r"(?:约|大约|共|需要?|要|还|缺|差|只|仅|剩|有|用|各)+$", "", clause[:start].rstrip())
        after = clause[end:].lstrip(" 的")
        return next((food for food in self.foods if after.startswith(food) or before.endswith(food)), None)

    def _numbers(self, clause, cards, out):
        facts = self._facts(cards, out)
        said = {number(raw) for raw, _, _ in NUMBERS.findall(self.message)}
        due = {line["expires_on"] for line in self._due(cards or self.candidates)}
        for year, month, day in DATES.findall(clause):
            if not any(when.endswith(f"{int(month):02}-{int(day):02}") and when.startswith(year) for when in due):
                return False
        amounts = self._amounts(cards or self.candidates)
        rest = VAGUE.sub("", DATES.sub("", clause))
        for match in NUMBERS.finditer(rest):
            raw, unit, within = match.group(1), match.group(2) or "", match.group(3)
            written = not raw[0].isdigit()
            if written and not unit:
                continue  # 一起, 十分 and the like are words, not amounts.
            value = number(raw)
            if written and value == 1:
                continue  # 一道, 一份: an article rather than a count.
            if value is None:
                return False
            if value in said:
                continue
            unit = unit.lower()
            kind = KINDS.get(unit, "amount" if unit else None)
            if kind == "minutes" and within and cards and all(
                    card["time_estimate"]["estimated_minutes"] <= value * SCALE.get(unit, 1) for card in cards):
                continue
            allowed = facts.get(kind, set()) if kind else set().union(*facts.values())
            if kind == "amount" and (food := self._beside(rest, *match.span())):
                allowed = amounts.get(food, set())
            if value * SCALE.get(unit, 1) not in allowed:
                return False
        return True


def _parts(sentence):
    """(clause, whether it stands in brackets), in reading order."""
    for chunk in re.findall(r"[（(][^）)]*[）)]?|[^（(]+", sentence):
        for clause in CLAUSES.split(chunk.strip("（）()。！？!?")):
            if clause.strip("、 "):
                yield clause, chunk[0] in "（("
