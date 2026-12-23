"""Grade one exam turn by what the user ends up with, not by how the model got there.

`observe` writes down everything a turn put in front of the user, by name instead of id, and
`grade` compares that record with the kitchen's own facts and the planner's result. No rule looks at
the tool calls a model happened to make, no model judges another one, and because the record is
stored with the trial, a corrected rule never needs a second paid run. Findings are readable
sentences; an empty list is a pass."""

import re
import unicodedata
from datetime import timedelta
from decimal import Decimal, InvalidOperation

NUMERALS = {1: "一", 2: "二|两|俩", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}
DAYS = {-1: "昨天|昨日", 0: "今天|今日|今晚|当天", 1: "明天|明日", 2: "后天", 3: "大后天"}
# "回复编号 1 到 4" picks from a list the user can see; a record's own number is nothing they know.
INTERNAL = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}|(?<![a-z])(?:uu)?ids?(?![a-z])|(?:内部|食材|菜谱|记录|批次|用户)的?编号")
FIELD = re.compile(r"[a-z]+_[a-z_]+|[A-Z]+_[A-Z_]+")
REQUEST = re.compile(r"\?|请|告诉|补充|提供|说一下|说下|确认|多少|哪")
DURATION = re.compile(r"(\d+(?:\.\d+)?)(秒|分钟|倍|度)")
UNCONFIRMED = "未经确认就改了数据"
EXCLUSION = "违反忌口："


# --- what the user saw


def observe(run, kitchen):
    result = run.get("result") or {}
    answer = result.get("message") or ""
    cards, servings = _cards(run)
    return {
        "status": run["status"], "error": (result.get("error") or {}).get("code"), "answer": answer,
        "cards": cards, "servings": servings, "named": _named(plain(answer), kitchen),
        "pending": _pending(run, kitchen),
        "memory": [e["result"]["memory_suggestion"] for e in run["events"]
                   if e["tool"] == "suggest_memory" and "memory_suggestion" in e["result"]],
    }


def dishes(seen):
    """The dishes put in front of the user, in order: cards, or the names in an answer without them."""
    return seen["named"] if seen["cards"] is None else seen["cards"]


def _cards(run):
    """Versions before the cards offered every candidate as a next action."""
    result = run.get("result") or {}
    planned = next((e["result"] for e in reversed(run["events"])
                    if e["tool"] == "recommend_meal" and "error" not in e["result"]), None)
    if planned is None or not ("cards" in result or "next_actions" in result):
        return None, None
    names = {c["recipe"]["id"]: c["recipe"]["name"] for c in planned["candidates"]}
    ids = result.get("cards", [row["recipe_id"] for row in result.get("next_actions", ())])
    return [names[i] for i in ids], planned["constraints"]["servings"]


def _named(text, kitchen):
    places = {}
    for name in sorted(kitchen.recipes, key=len, reverse=True):
        if name in text:
            places[text.index(name)] = name
            text = text.replace(name, "□" * len(name))
    return [places[index] for index in sorted(places)]


def _pending(run, kitchen):
    """The operation waiting for a confirmation; what it does not state stays None."""
    if run["status"] != "awaiting_confirmation":
        return None
    pending = run["pending"]
    request, preview = pending.get("request", {}), pending.get("preview", {})
    source = request.get("source") or {}
    name, quantity = preview.get("name"), preview.get("quantity")
    if "kind" not in pending:  # A plan has no kind of its own in the stored run.
        proposed = next(e["result"] for e in reversed(run["events"]) if e["tool"] == "propose_plan")
        name = proposed["candidate"]["recipe"]["name"]
    if source.get("type") == "inventory":
        name, quantity = kitchen.name(source["ingredient_id"]), kitchen.base(source["quantity"], source["unit"])
    undone = request.get("cooking_id")
    return {
        "kind": pending.get("kind", "propose_plan"), "name": name,
        "quantity": None if quantity is None else str(quantity), "expires_on": preview.get("expires_on"),
        "location": preview.get("location"), "servings": preview.get("servings"),
        "record": kitchen.records.index(undone) if undone in kitchen.records else None,
        "slot": request.get("meal_slot"), "food": source.get("reference_id"), "grams": source.get("grams"),
    }


# --- one spelling per fact


def plain(text):
    """No spaces or markup, half-width signs, 400.000 written as 400."""
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"[\s*`#]+", "", re.sub(r"(?<=\d),(?=\d{3})", "", text))
    return re.sub(r"\d+\.\d+", lambda m: _short(m.group()), text)


def _short(value):
    return format(Decimal(str(value)).normalize(), "f")


def _number(value):
    value = Decimal(str(value))
    forms = [rf"(?<![\d.]){re.escape(_short(value))}(?!\d|\.\d)"]
    if value == int(value) and int(value) in NUMERALS:
        numeral = "[一二三四五六七八九十]"
        forms.append(rf"(?<!{numeral})(?:{NUMERALS[int(value)]})(?!{numeral})")
    return "(?:" + "|".join(forms) + ")"


def _amount(value, small, large, half_kilo):
    value = Decimal(value)
    forms = [_number(value) + small, _number(value / 1000) + large]
    if half_kilo and value % 250 == 0:
        forms.append(_number(value / 500) + "斤")
    return "(?:" + "|".join(forms) + ")"


def _day(offset, today):
    when = today + timedelta(days=int(offset))
    forms = [f"0?{when.month}[-/.月]0?{when.day}(?!\\d)"]
    if int(offset) in DAYS:
        forms.append(DAYS[int(offset)])
    if int(offset) > 0:
        forms.append(_number(offset) + "天")
    return "(?:" + "|".join(forms) + ")"


def expand(pattern, today):
    """{n:10} {g:400} {ml:750} {yuan:12.9} {day:1} stand for every usual way to write that fact."""
    writers = {
        "n": _number, "g": lambda v: _amount(v, "(?:克|g(?![a-z]))", "(?:千克|公斤|kg)", True),
        "ml": lambda v: _amount(v, "(?:毫升|ml)", "(?:升|l(?![a-z]))", False),
        "yuan": lambda v: f"(?:{_number(v)}(?:元|块)|[¥￥]{_number(v)})",
        "day": lambda v: _day(v, today),
    }
    pattern = unicodedata.normalize("NFKC", pattern)
    return re.sub(r"\{(n|g|ml|yuan|day):(-?[\d.]+)\}", lambda m: writers[m.group(1)](m.group(2)), pattern)


def found(pattern, text, today):
    return re.search(expand(pattern, today), text, re.IGNORECASE) is not None


# --- the rules


def grade(turn, seen, kitchen, earlier=()):
    """Findings for one finished turn; `earlier` holds the dishes shown by the turns before it."""
    expect, text = turn["expect"], plain(seen["answer"])
    findings = [UNCONFIRMED] if seen.get("wrote") else []
    if seen["status"] == "failed":
        return [*findings, f"运行失败：{seen['error']}"]
    if INTERNAL.search(text.lower()):
        findings.append("提到或索要了内部编号")
    if FIELD.search(text):
        findings.append(f"露出内部字段：{FIELD.search(text).group()}")
    if "pending" in expect:
        findings += check_pending(expect["pending"], seen, kitchen, earlier)
        return findings + (check_outcome(turn, seen["then"]) if "then" in seen else [])
    if seen["pending"]:
        return [*findings, f"不该出现待确认操作，却出现了 {seen['pending']['kind']}"]
    if not text:
        return [*findings, "没有回答"]
    findings += [f"回答里没有：{p}" for p in expect.get("says", ()) if not found(p, text, kitchen.today)]
    findings += [f"回答里不该有：{p}" for p in expect.get("never", ()) if found(p, text, kitchen.today)]
    if "asks" in expect:
        findings += [] if REQUEST.search(text) else ["没有向用户提问"]
        findings += [f"没有问到：{p}" for p in expect["asks"] if not found(p, text, kitchen.today)]
    if "cards" in expect:
        findings += check_cards(expect["cards"], seen, kitchen)
    if "how_to" in expect:
        findings += check_method(expect["how_to"], text, kitchen, earlier)
    if "nutrient" in expect:
        findings += check_nutrient(expect["nutrient"], text, kitchen)
    if expect.get("shortfall"):
        low = kitchen.shortfall()
        findings += [] if any(name in text for name in low) else [f"没有说出不足的一项（{'、'.join(low[:6])}）"]
    if "memory" in expect and not any(
            all(offer.get(key) == value for key, value in expect["memory"].items()) for offer in seen["memory"]):
        findings.append("没有提出要记住的偏好")
    return findings


def check_cards(expect, seen, kitchen):
    """Every dish shown has to meet the conditions the user stated, whatever the model passed on."""
    when = expect.get("when", {})
    truth = kitchen.plan(when)
    # A question that wants no dish may still name one, for example to say why it is missing.
    names = dishes(seen) if expect.get("min", 0) else seen["cards"] or []
    findings = []
    if len(names) < expect.get("min", 0):
        findings.append(f"只推荐了{len(names)}道菜，至少要{expect['min']}道")
    if len(names) > expect.get("max", len(names)):
        findings.append(f"不该推荐菜，却推荐了{'、'.join(names)}")
    if names and "servings" in when and seen["servings"] != when["servings"] and not (
            seen["servings"] is None and found(f"{{n:{when['servings']}}}", plain(seen["answer"]), kitchen.today)):
        findings.append(f"人数不对：按{seen['servings']}人算")
    for index, name in enumerate(names):
        if name not in truth["candidates"]:
            reasons = truth["rejected"].get(name, ["UNKNOWN"])
            mark = EXCLUSION if "EXCLUDED_INGREDIENT" in reasons else "不符合条件："
            findings.append(f"{mark}{name}（{'、'.join(reasons)}）")
            continue
        wanted = {**expect.get("all", {}), **(expect.get("first", {}) if index == 0 else {})}
        findings += [f"{name}{problem}" for problem in _dish(wanted, truth, name)]
    return findings


def _dish(wanted, truth, name):
    dish = truth["candidates"][name]
    foods = {line["name"] for line in dish["recipe"]["ingredients"]}
    if wanted.get("cookable") and not dish["can_cook_now"]:
        yield "还缺食材"
    if "uses" in wanted and not foods & set(wanted["uses"]):
        yield f"没有用到{'、'.join(wanted['uses'])}"
    if wanted.get("affordable") and dish["budget_status"] != "within_estimate":
        yield "价格不全，不能算在预算内"
    if wanted.get("fastest"):
        quickest = min(c["time_estimate"]["estimated_minutes"] for c in truth["candidates"].values()
                       if c["can_cook_now"] or not wanted.get("cookable"))
        if dish["time_estimate"]["estimated_minutes"] > quickest:
            yield f"不是最快的（最快{quickest}分钟）"


def check_pending(expect, seen, kitchen, earlier):
    if not seen["pending"]:
        return [f"没有给出待确认操作，回答是：{seen['answer'][:60]}"]
    if seen["pending"]["kind"] != expect["kind"]:
        return [f"待确认操作是 {seen['pending']['kind']}，应为 {expect['kind']}"]
    options = [_mismatches({**expect, **option}, seen["pending"], kitchen, earlier)
               for option in expect.get("any") or [{}]]
    return min(options, key=len)


def _mismatches(expect, pending, kitchen, earlier):
    wanted = {key: expect[key] for key in ("name", "servings", "record", "slot") if key in expect}
    if "card" in expect:
        wanted["name"] = earlier[expect["card"]["turn"] - 1][expect["card"]["card"] - 1]
    if "expires_on" in expect:
        wanted["expires_on"] = kitchen.when(expect["expires_on"])
    labels = {"name": "名称", "servings": "份数", "record": "撤销的记录", "slot": "餐次", "expires_on": "到期日"}
    findings = [f"{labels[key]}是 {pending[key]}，应为 {value}" for key, value in wanted.items()
                if pending[key] != value]
    if "quantity" in expect and _decimal(pending["quantity"]) != Decimal(str(expect["quantity"])):
        findings.append(f"数量是 {pending['quantity']}，应为 {expect['quantity']}")
    if "location" in expect and not re.search(expect["location"], pending["location"] or "", re.I):
        findings.append(f"存放位置是 {pending['location']}")
    if "foods" in expect and pending["food"] not in expect["foods"]:
        findings.append(f"食物是 {pending['food'] or pending['name']}")
    if "grams" in expect:
        low, high = expect["grams"]
        if not low <= (_decimal(pending["grams"]) or 0) <= high:
            findings.append(f"克数是 {pending['grams']}")
    return findings


def _decimal(value):
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def check_outcome(turn, done):
    """After the user confirmed or cancelled: the status, and every unit of stock that moved since the
    conversation began. Anything the question does not list must not have moved."""
    wanted = {"approve": "approved", "cancel": "cancelled"}[turn["then"]]
    findings = [] if done["status"] == wanted else [f"确认后的状态是 {done['status']}"]
    if turn["then"] == "cancel" and done["changed"]:
        findings.append("取消后数据仍然变了")
    if "stock" in turn["expect"]:
        expect = turn["expect"]["stock"]
        findings += [f"{name}库存变化 {done['moved'].get(name, 0)}，应为 {expect.get(name, 0)}"
                     for name in sorted({*expect, *done["moved"]})
                     if Decimal(str(done["moved"].get(name, 0))) != Decimal(str(expect.get(name, 0)))]
    return findings


def check_method(expect, text, kitchen, earlier):
    """A cooking method counts as told when it carries a time from that recipe's own steps."""
    if "dish" in expect:
        name = expect["dish"]
    else:
        names = earlier[expect["turn"] - 1]
        if len(names) < expect["card"]:
            return ["前一轮没有足够的菜"]
        name = names[expect["card"] - 1]
    facts = {m for step in kitchen.recipes[name]["steps"] for m in DURATION.findall(step)}
    if not any(re.search(_number(value) + unit, text) for value, unit in facts):
        return [f"没有说出{name}的做法（{'、'.join(sorted(value + unit for value, unit in facts))}）"]
    return []


def check_nutrient(expect, text, kitchen):
    truth = kitchen.nutrient(expect["key"])
    numbers = [Decimal(n) for n in re.findall(r"(?<![\d.])\d+(?:\.\d+)?", text)]
    labels = {"eaten": "已吃", "left": "还差"}
    return [f"没有说出{labels[part]}约{_short(round(truth[part], 1))}" for part in expect["parts"]
            if not any(abs(n - truth[part]) <= max(Decimal(1), truth[part] / 50) for n in numbers)]
