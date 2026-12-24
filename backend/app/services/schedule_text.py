"""An arrangement in words: the sentence above the card, the lines a later turn reads, and what the
model sees of it. All of it is written from the draft itself, so nothing in it can be made up."""

from datetime import date
from decimal import Decimal

from .schedule import when
from .spoken import NAMES, plain

SOURCE = "schedule-response-v1"
CONFIRM = "合适就点「就这么安排」，想改哪顿直接说。"
STATES = {"done": "做过了", "missed": "那天没做", "ready": "食材齐了", "gone": "菜谱已经删掉", "refused": "里面有不吃的食材"}


def reply(schedule, again=False):
    """{"message": for the conversation, "reason": for the page, whose card shows the meals and the cost}."""
    today = date.fromisoformat(schedule["as_of"])
    what = _what(schedule, today, again)
    notes = "".join((*(f"{note}。" for note in schedule["notes"]),
                     *(f"{_when(row, today)}没排上：{row['why']}。" for row in schedule["unfilled"])))
    lines = [f"{_when(meal, today)}（{meal['servings']}人份）：{_dishes(meal)}" for meal in schedule["meals"]]
    return {"reason": what + notes + CONFIRM, "message": "\n".join([
        what + _shopping(schedule) + notes, *lines, "还没有保存，点「就这么安排」才生效。"])}


def _when(row, today):
    return when((date.fromisoformat(row["date"]), row["slot"]), today)


def _dishes(meal):
    return "、".join(dish["name"] for dish in meal["dishes"]) + ("，配米饭" if meal.get("rice") else "")


def _what(schedule, today, again):
    meals = schedule["meals"]
    changed = [meal for meal in meals if meal["change"] == "changed"]
    new = [meal for meal in meals if meal["change"] == "new"]
    if again:
        return f"现在排的是{len(meals)}顿。"
    if len(new) == len(meals) and not schedule["removed"]:
        return f"排好了{_when(meals[0], today)}：{_dishes(meals[0])}。" if len(meals) == 1 else f"排好了{len(meals)}顿。"
    parts = []
    if changed:
        parts.append(f"{len(changed)}顿有变化" if len(changed) > 3 else "，".join(
            f"{_when(meal, today)}换成{_dishes(meal)}" if meal.get("was") else
            f"{_when(meal, today)}改为{meal['servings']}人份的{_dishes(meal)}" for meal in changed))
    if new:
        parts.append(f"加了{len(new)}顿" if len(new) > 2 else "，".join(
            f"加了{_when(meal, today)}的{_dishes(meal)}" for meal in new))
    if schedule["removed"]:
        parts.append("取消了" + (f"{len(schedule['removed'])}顿" if len(schedule["removed"]) > 3 else "、".join(
            _when(row, today) for row in schedule["removed"])))
    if not parts:
        return "看过了，现在的安排不用变。"
    kept = len(meals) - len(changed) - len(new)
    return f"改好了：{'，'.join(parts)}{f'，其他{kept}顿没动' if kept else ''}。"


def _shopping(schedule):
    if not schedule["meals"]:
        return ""
    bill = schedule["shopping"]
    needed = [line for line in bill["lines"] if Decimal(line["missing_quantity"]) > 0]
    if not needed:
        return "家里的食材就够，不用买菜。"
    cost, budget = Decimal(bill["known_purchase_cost"]), schedule["budget"]
    text = f"要买{len(needed)}样菜，"
    if bill["price_complete"]:
        return text + f"约{plain(cost)}元" + (f"，在{plain(budget)}元预算内。" if budget is not None else "。")
    if cost > 0:
        text += f"有报价的约{plain(cost)}元，另外{bill['unpriced']}样没有报价"
    else:
        text += "都没有报价，算不出花多少"
    return text + (f"，不能保证在{plain(budget)}元以内。" if budget is not None else "。")


# --- what the model reads


def for_model(result):
    """The dishes to pick from, a new draft, or the arrangement that get_meal_plan has looked up."""
    if "choices" in result:
        return {"说明": "先从候选里挑出符合 wish 的菜名填进 fitting，尽量多挑几道，其他参数不变，再调用一次 plan_meals。",
                "候选": [{"wish": row["wish"], "要排几顿": row["meals"], "菜": [
                    f"{dish['name']}（{dish['minutes']}分钟）：{'、'.join(dish['foods'])}" for dish in row["dishes"]],
                    **({"没列出的": f"{row['total'] - len(row['dishes'])}道"} if row["total"] > len(row["dishes"]) else {})}
                    for row in result["choices"]]}
    view, saved = {}, result["schedule"]
    draft = saved if "as_of" in saved else result.get("unconfirmed")
    if draft:
        view = {"还没确认的安排": _rows(draft), "说明": "用户点「就这么安排」以后才保存。", **_to_buy(draft)}
    if saved is not draft and saved["meals"]:
        view["已保存的安排"] = _rows(saved)
        view |= {} if draft else _to_buy(saved)
    return view or {"已保存的安排": "还没有。用户想安排就用 plan_meals。"}


def _to_buy(schedule):
    needed = [line["name"] + plain(line["missing_quantity"]) + NAMES.get(line["unit"], line["unit"])
              for line in schedule["shopping"]["lines"] if Decimal(line["missing_quantity"]) > 0]
    return {"还要买": needed or "不用买", **({"买齐": _shopping(schedule)} if needed else {})}


def _rows(schedule):
    today, rows = date.fromisoformat(schedule.get("as_of") or schedule["today"]), []
    for meal in schedule["meals"]:
        for dish in meal["dishes"]:
            state = STATES.get(dish.get("state"), "食材齐了")
            if dish["short"]:
                state = f"缺{'、'.join(line['name'] for line in dish['short'])}"
            minutes = f"{dish['minutes']}分钟，" if dish["minutes"] else ""
            rows.append(f"{_when(meal, today)}（{meal['servings']}人份）：{dish['name']}，{minutes}{state}")
        if meal.get("rice"):
            rows[-1] += "；配米饭" + ("，大米不够" if meal["rice"]["short"] else "")
    return rows
