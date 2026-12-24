"""What the model reads of a tool result, kept apart from what is stored.

ToolExecution keeps every result in full: the page draws its cards from it and the evaluation
checks it. The model gets the same facts the way an answer would say them: names instead of ids,
400克 instead of 400.000 g, 明天（12-24） instead of a date to count from, and a reason in words
instead of a code. Every list has an end, so a large kitchen never fills the conversation."""

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from ..core.clock import shanghai_today
from .food_names import recipe_labels
from .recommendation_reason import because, unmet
from .recommendation_response import NUTRIENTS
from .schedule_text import for_model as _schedule
from .spoken import NAMES

# Characters of conversation and tool results one model call may carry.
MESSAGE_LIMIT = 60000
# Characters of a single tool result; the newest one always fits next to a full history.
RESULT_LIMIT = 20000
# Candidates described in full; the rest are listed by name.
DETAILED = 5
MENTIONED = 3
# At most this many recipes come with their lines and steps; a longer list is a directory.
RECIPES_IN_FULL = 5
OMITTED = json.dumps({"说明": "这次查询较早，结果已省略；需要时重新查询。"}, ensure_ascii=False)
CHINA = timezone(timedelta(hours=8))
DAYS = {-2: "前天", -1: "昨天", 0: "今天", 1: "明天", 2: "后天"}
WEEKDAYS = "一二三四五六日"
PLACES = {"fridge": "冷藏", "freezer": "冷冻", "pantry": "常温"}
SLOTS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "snack": "加餐"}


def size(value):
    return len(json.dumps(value, ensure_ascii=False))


def plain(value):
    """"240.000" reads as 240, so an answer does not repeat storage precision."""
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return value
    return format(number.normalize(), "f") if number.is_finite() else value


def amount(value, unit):
    return f"{plain(value)}{NAMES.get(unit, unit)}"


def day(value, today):
    """明天（12-24）; a year is written only when it is not this one."""
    when = date.fromisoformat(str(value)[:10])
    days = (when - today).days
    written = when.isoformat()[5:] if when.year == today.year else when.isoformat()
    if days in DAYS:
        return f"{DAYS[days]}（{written}）"
    return f"{written}（{days}天后）" if days > 0 else f"{written}（{-days}天前）"


def settled(constraints):
    """The conditions this conversation has settled, in words; empty when there are none yet."""
    return "；".join(text for text in (
        f"{constraints['servings']}人份" if constraints.get("servings") else "",
        f"最多{constraints['max_minutes']}分钟" if constraints.get("max_minutes") else "",
        f"只用这些厨具：{'、'.join(constraints['equipment'])}" if constraints.get("equipment") is not None else "",
        f"这次不吃{'、'.join(constraints['excluded_ingredients'])}" if constraints.get("excluded_ingredients") else "",
        f"预算{plain(constraints['budget'])}元" if constraints.get("budget") is not None else "",
        "要用可选配料" if constraints.get("include_optional") else "") if text)


def situation(constraints, today, arranged=""):
    """The day, what this conversation has already settled, and whether coming meals are arranged."""
    known = settled(constraints)
    return (f"今天是{today.isoformat()}，星期{WEEKDAYS[today.weekday()]}。"
            + (f"这次对话已经定下的条件：{known}。没有变化的不用再填，会自动沿用。" if known
               else "这次对话还没有定下别的条件，人数、用时、厨具和忌口按用户保存的偏好来。")
            + arranged)


def transcript(excerpts):
    """The earlier turns, as something to understand the user by and not as facts."""
    names = {"user": "用户", "assistant": "助手"}
    return "【之前的对话，只用来听懂用户指什么；里面的库存、价格和份数可能已经变了】\n" + "\n".join(
        f"{names.get(m['role'], m['role'])}：{m['content']}" for m in excerpts)


def cut(view, key, keep=0):
    """Shorten one list from its end until the view fits, and say how many rows are missing."""
    rows = view.get(key, [])
    total = len(rows)
    while len(rows) > keep and size(view) > RESULT_LIMIT:
        rows = rows[:max(keep, len(rows) - max(1, len(rows) // 10))]
        view[key] = rows
        view[f"{key}：没列出的"] = f"{total - len(rows)}条"
    return view


def fit(messages):
    """Leave out the oldest tool results first: an answer is written from the newest one.

    Only the content goes; every call keeps its paired result. Text is never dropped here, so
    a caller still has to check the size of what comes back."""
    messages = list(messages)
    for index, message in enumerate(messages):
        if size(messages) <= MESSAGE_LIMIT:
            break
        if message.get("role") == "tool" and len(message.get("content") or "") > len(OMITTED):
            messages[index] = {**message, "content": OMITTED}
    return messages


def for_model(tool, result, *, rejected=None, message="", today=None):
    """`rejected` says what a ruled-out recipe is called; `message` is what the user just asked."""
    if "error" in result:
        error = result["error"]
        return {"error": error.get("why") or error.get("message") or error["code"]}
    if "question" in result:  # Any tool may end in one, and no view has a place for it.
        return {"已经问用户": result["question"]}
    today = today or shanghai_today()
    if tool == "recommend_meal":
        return _recommendation(result, rejected or {}, message)
    if tool in ("plan_meals", "get_meal_plan"):
        return _schedule(result)
    view = VIEWS.get(tool)
    return view(result, today) if view else result


# --- recommendations


def _recommendation(result, rejected, message):
    today, conditions = date.fromisoformat(result["as_of"]), result["constraints"]
    candidates = result["candidates"]
    detailed = candidates[:DETAILED]
    # A dish the user names is answered from its own numbers, wherever it ranks.
    asked = [c for c in candidates[DETAILED:]
             if c["recipe"]["name"].lower() in message.lower()][:MENTIONED]
    chosen = {c["recipe"]["id"] for c in [*detailed, *asked]}
    view = {
        "按这些条件算": _conditions(conditions),
        **({"说明": note} if (note := unmet(result) or _partly(result)) else {}),
        "符合条件的菜": [_candidate(c, today) for c in [*detailed, *asked]],
        "其他符合条件的菜": [_line(c) for c in candidates if c["recipe"]["id"] not in chosen],
        "不符合条件的菜": [f"{rejected.get(row['recipe_id'], {}).get('name', '一道菜')}："
                    f"{because(row, rejected.get(row['recipe_id'], {}), conditions)}" for row in result["rejected"]],
    }
    if not candidates:
        view["说明"] = "没有符合条件的菜。"
    for key in ("其他符合条件的菜", "不符合条件的菜"):
        if not view[key]:
            del view[key]
    if (result.get("nutrition") or {}).get("status"):
        view["营养"] = _gap(result["nutrition"])
    cut(view, "不符合条件的菜", keep=20)
    cut(view, "其他符合条件的菜", keep=20)
    cut(view, "不符合条件的菜")
    cut(view, "其他符合条件的菜")
    return cut(view, "符合条件的菜", keep=1)


def _partly(result):
    asked = result.get("asked")
    if not asked or asked["uses_all"]:
        return ""
    return f"没有一道菜能同时用到{'、'.join(asked['uses'])}，下面按用到的多少排。"


def _conditions(conditions):
    return {
        "人数": conditions["servings"], "最多": f"{conditions['max_minutes']}分钟",
        "厨具": "、".join(conditions["equipment"]) or "没有",
        "不吃": "、".join(conditions["excluded_ingredients"]) or "没有忌口",
        **({"预算": f"{plain(conditions['budget'])}元"} if conditions["budget"] is not None else {}),
    }


def _candidate(candidate, today):
    recipe, estimate = candidate["recipe"], candidate["time_estimate"]
    shopping = candidate["shopping"]
    row = {
        "菜名": recipe["name"], "用时": f"{estimate['estimated_minutes']}分钟",
        "食材": "齐了，现在就能做" if candidate["can_cook_now"] else "不齐，要先买",
        f"{candidate['servings']}人份用量": [
            line["name"] + amount(line["quantity"], line["unit"]) for line in candidate["required_ingredients"]],
    }
    if estimate["estimated_minutes"] != recipe["minutes"]:
        row["菜谱写的用时"] = f"{recipe['minutes']}分钟"
    if shopping:
        row["要买"] = [_purchase(line, today) for line in shopping]
        known = Decimal(str(candidate["known_purchase_cost"]))
        if candidate["price_complete"]:
            row["买齐共"] = f"{plain(known)}元"
        elif known > 0:
            row["买齐共"] = f"至少{plain(known)}元，有的食材没有可用报价"
    if candidate["budget_status"] != "not_requested":
        row["预算"] = "够" if candidate["budget_status"] == "within_estimate" else "缺报价，不能保证够"
    if candidate.get("expiring_ingredients"):
        row["快到期"] = [f"{line['name']}{day(line['expires_on'], today)}到期"
                      for line in candidate["expiring_ingredients"]]
    skipped = set(candidate.get("omitted_optional", []))
    if skipped:
        row["没算进去的可选配料"] = [line["name"] for line in recipe["ingredients"]
                              if line["ingredient_id"] in skipped]
    if candidate.get("memory_preference"):
        row["长期偏好"] = "符合用户记住的偏好"
    if (candidate.get("nutrition") or {}).get("status") == "ok":
        row["营养"] = [f"{NUTRIENTS[line['key']][0]}约{plain(line['amount'])}{NUTRIENTS[line['key']][1]}"
                     for line in candidate["nutrition"].get("contributions", []) if line.get("amount")]
    return row


def _purchase(line, today):
    text = f"{line['name']}缺{amount(line['missing_quantity'], line['unit'])}"
    return f"{text}，{_price(line, today)}"


def _price(line, today):
    if line["price_status"] == "estimate":
        return (f"买{line['packages']}包共{amount(line['purchase_quantity'], line['unit'])}，"
                f"{plain(line['estimated_cost'])}元")
    if line["price_status"] == "stale":
        return f"报价是{day(line['observed_on'], today)}记的，已经过期，不能用来算钱"
    return "没有报价"


def _line(candidate):
    """One dish in one line; what it costs is part of it once the user has set a budget."""
    text = "食材齐了"
    if candidate["shopping"]:
        text = f"缺{'、'.join(line['name'] for line in candidate['shopping'])}"
        if candidate["budget_status"] != "not_requested":
            text += (f"，买齐共{plain(candidate['known_purchase_cost'])}元" if candidate["price_complete"]
                     else "，有的食材没有可用报价")
    return f"{candidate['recipe']['name']}（{candidate['time_estimate']['estimated_minutes']}分钟，{text}）"


# --- the kitchen


def _inventory(result, today):
    foods = {item["id"]: {"name": item["name"], "unit": item["unit"], "rows": [],
                          "staple": item.get("is_staple", False)} for item in result["ingredients"]}
    for row in result["batches"]:
        if Decimal(row["quantity"]) > 0 and row["ingredient_id"] in foods:
            foods[row["ingredient_id"]]["rows"].append(row)
    held = [food for food in foods.values() if food["rows"]]
    for food in held:
        food["rows"].sort(key=lambda row: (row["expires_on"] is None, row["expires_on"] or ""))
    # The soonest to expire first, and an unknown date last, so a cut never hides what is urgent.
    held.sort(key=lambda food: (food["rows"][0]["expires_on"] is None, food["rows"][0]["expires_on"] or "",
                                food["name"]))
    if "within_days" in result:
        # Ready to be read out: what is due, and apart from it what is past its day already.
        fresh, late = ([(food["name"], row) for food in held for row in food["rows"]
                        if (row["expiry_status"] == "expired") == gone] for gone in (False, True))
        days = result["within_days"]
        view = {f"今天到{days}天后到期的" if days else "今天到期的": [_due(*pair, today) for pair in fresh] or "没有"}
        return cut({**view, **({"已经过期的": [_due(*pair, today) for pair in late]} if late else {})}, next(iter(view)))
    view = {"库存": [_stock(food, today) for food in held],
            "没有库存的食材": [food["name"] for food in foods.values() if not food["rows"] and not food["staple"]]}
    # A dish does not wait for these, so they must not read as something to buy.
    if staples := [food["name"] for food in foods.values() if not food["rows"] and food["staple"]]:
        view["家里常备、没记数量的"] = staples
    if not held:
        view["库存"] = "全都没有库存" if "query" not in result or not result["matched"] else "没有库存"
    if "query" in result and not result["matched"]:
        view = {"说明": f"没有叫「{result['query']}」的食材；下面是全部库存和食材。", **view}
    if not view["没有库存的食材"]:
        del view["没有库存的食材"]
    cut(view, "没有库存的食材")
    return cut(view, "库存") if held else view


def _stock(food, today):
    # Kept apart: beside one total, a model takes the expired ones off a second time.
    late = [row for row in food["rows"] if row["expiry_status"] == "expired"]
    fresh = [row for row in food["rows"] if row["expiry_status"] != "expired"]
    view = {"食材": food["name"]}
    if fresh:
        rows = [_batch(row, today) for row in fresh]
        total = amount(sum(Decimal(row["quantity"]) for row in fresh), food["unit"])
        view |= {"能用的": total, **{key: rows[0][key] for key in ("到期", "位置")}} if len(rows) == 1 else {
            "能用的一共": total, "能用的分批": rows}
    else:
        view["能用的"] = "没有"
    if late:
        view["另有已过期" if fresh else "已过期"] = [_batch(row, today) for row in late]
    return view


def _due(name, row, today):
    batch = _batch(row, today)
    return f"{name}{batch['数量']}，{batch['到期'].removesuffix('，已过期')}"


def _batch(row, today):
    place = PLACES.get(row["location"], row["location"])
    if row["expires_on"] is None:
        due = "没有记"
    else:
        due = day(row["expires_on"], today) + ("，已过期" if row["expiry_status"] == "expired" else "")
    return {"数量": amount(row["quantity"], row["unit"]), "到期": due, "位置": place}


def _recipes(result, today):
    recipes = result["recipes"]
    full = len(recipes) <= RECIPES_IN_FULL
    labels = recipe_labels([_Named(recipe) for recipe in recipes])
    rows = []
    for recipe in recipes:
        lines = recipe["ingredients"]
        if full:
            rows.append({
                "菜名": labels[recipe["id"]], "几人份": recipe["servings"], "用时": f"{recipe['minutes']}分钟",
                "厨具": "、".join(recipe["equipment"]),
                "用料": [line["name"] + amount(line["quantity"], line["unit"]) + ("（可选）" if line["optional"] else "")
                       for line in lines],
                "步骤": recipe["steps"]})
        else:
            rows.append(f"{labels[recipe['id']]}（{recipe['minutes']}分钟）：{'、'.join(line['name'] for line in lines)}")
    blocked = result.get("not_possible")
    view = {"共": f"{len(rows)}道", **({"现在做不了": blocked} if blocked else {}), "菜谱": rows}
    if "query" in result and not result["matched"]:
        view = {"说明": f"没有叫「{result['query']}」的菜；下面是全部菜谱。", **view}
    if size(view) > RESULT_LIMIT and full:
        for row in rows:
            row.pop("步骤")
    return cut(view, "菜谱")


class _Named:
    def __init__(self, recipe):
        self.id, self.name = recipe["id"], recipe["name"]


def _history(result, today):
    states = {"completed": "已记录", "retracted": "已撤销"}
    rows = [{"序号": number, "菜名": row["name"], "几份": row["servings"],
             "时间": moment(row["created_at"], today), "状态": states.get(row["status"], row["status"])}
            for number, row in enumerate(result["records"], 1)]
    return {"做饭记录": rows or "还没有做饭记录"}


def moment(value, today):
    """今天（12-23）18:32, in the kitchen's own time."""
    when = datetime.fromisoformat(value)
    when = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone(CHINA)
    return f"{day(when.date().isoformat(), today)}{when:%H:%M}"


def _estimate(result, today):
    item = result["ingredient"]
    view = {"食材": item["name"], "缺": amount(result["shortage_quantity"], result["shortage_unit"])}
    if result["price_status"] == "estimate":
        view["要买"] = _price({**result, "unit": item["unit"]}, today)
        view["报价"] = f"{day(result['observed_on'], today)}记的，{result['source']}"
    else:
        view["报价"] = _price({**result, "unit": item["unit"]}, today)
    if result["budget"] is not None:
        view["预算"] = f"{plain(result['budget'])}元，" + {
            "within_estimate": "够", "exceeded": "不够"}.get(result["budget_status"], "没有可用报价，不能保证够")
    return view


# --- nutrition


def _target(row):
    label, unit = NUTRIENTS[row["key"]]
    eaten = row.get("amount", row.get("eaten"))
    text = f"{label}：已吃约{plain(eaten)}{unit}，"
    if row["kind"] == "max":
        text += f"上限{plain(row['target'])}{unit}"
        over = Decimal(str(eaten)) - Decimal(str(row["target"]))
        return text + (f"，超了约{plain(over)}{unit}" if over > 0 else f"，还可以吃约{plain(-over)}{unit}")
    left = Decimal(str(row["target"])) - Decimal(str(eaten))
    return text + f"目标{plain(row['target'])}{unit}，" + (f"还差约{plain(left)}{unit}" if left > 0 else "已经够了")


def _nutrition(result, today):
    now = result["today"]
    view = {
        "日期": day(result["date"], today),
        "今天吃过": [f"{SLOTS[meal['meal_slot']]}：{meal['title']}" for meal in now["meals"]] or "还没有记录",
        "今天": [_target(row) + ("（数据不足，只作参考）" if row.get("status") == "insufficient_data" else "")
               for row in now["targets"]],
    }
    if now["missing"]:
        view["没有营养数据的食物"] = [row["name"] for row in now["missing"]]
    if result["last_7_days"]["counted_days"]:
        view[f"近7天里记全的{result['last_7_days']['counted_days']}天，平均每天"] = [
            _target(row) for row in result["last_7_days"]["targets"]]
    if result.get("hide_energy"):
        view["说明"] = "用户不想看到能量，回答里不要提。"
    return view


def _gap(nutrition):
    if nutrition["status"] != "ok":
        return "今天的饮食数据不足，没有按营养比较"
    return [_target(row) for row in nutrition.get("targets", [])]


def _foods(result, today):
    return {"每100克的营养": [
        {"食物": food["name"], **{NUTRIENTS[key][0]: f"{plain(value)}{NUTRIENTS[key][1]}"
                                for key, value in food["per_100g"].items() if key in NUTRIENTS and value is not None}}
        for food in result["foods"]] or "没有找到这种食物"}


VIEWS = {"get_inventory": _inventory, "list_recipes": _recipes, "get_cooking_history": _history,
         "estimate_purchase": _estimate, "get_nutrition_status": _nutrition, "search_foods": _foods}
