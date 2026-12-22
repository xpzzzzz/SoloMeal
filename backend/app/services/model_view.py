"""What the model reads of a tool result, kept apart from what is stored.

ToolExecution keeps every result in full: the page draws its cards from it and the evaluation
checks it. Sending that same JSON to the model stopped the assistant at about 14 cookable recipes,
because one candidate with its steps, ids and scores is about 4,300 characters. Here the model gets
the facts an answer can use, and every list has an end."""

import json
from decimal import Decimal, InvalidOperation

# Characters of conversation and tool results one model call may carry.
MESSAGE_LIMIT = 60000
# Characters of a single tool result; the newest one always fits next to a full history.
RESULT_LIMIT = 20000
# Candidates described in full; the rest are listed by name.
DETAILED = 5
MENTIONED = 3
# At most this many recipes come with their lines and steps; a longer list is a directory.
RECIPES_IN_FULL = 5
OMITTED = json.dumps({"omitted": True, "message": "这次查询较早，结果已省略；需要时重新查询。"},
                     ensure_ascii=False)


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


def cut(view, key, keep=0):
    """Shorten one list from its end until the view fits, and say how many rows are missing."""
    rows = view[key]
    total = len(rows)
    while len(rows) > keep and size(view) > RESULT_LIMIT:
        rows = rows[:max(keep, len(rows) - max(1, len(rows) // 10))]
        view[key] = rows
        view[key + "_not_listed"] = total - len(rows)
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


def for_model(tool, result, *, rejected=None, message=""):
    """`rejected` says what a ruled-out recipe is called; `message` is what the user just asked."""
    if "error" in result:
        return result
    if tool == "recommend_meal":
        return _recommendation(result, rejected or {}, message)
    if tool == "get_inventory":
        return _inventory(result)
    if tool == "list_recipes":
        return _recipes(result)
    return result


def _amount(line, key="quantity"):
    return {"name": line["name"], "quantity": plain(line[key]), "unit": line["unit"]}


def _shopping(line):
    row = {"name": line["name"], "unit": line["unit"], "missing_quantity": plain(line["missing_quantity"])}
    for key in ("price_status", "packages", "purchase_quantity", "estimated_cost", "source", "observed_on"):
        if line.get(key) is not None:
            row[key] = plain(line[key]) if key == "purchase_quantity" else line[key]
    return row


def _candidate(candidate):
    recipe, estimate = candidate["recipe"], candidate["time_estimate"]
    row = {
        "recipe_id": recipe["id"], "name": recipe["name"], "servings": candidate["servings"],
        # The number the time limit was checked against; the recipe's own is added when it differs.
        "minutes": estimate["estimated_minutes"],
        "can_cook_now": candidate["can_cook_now"],
        "required_ingredients": [_amount(line) for line in candidate["required_ingredients"]],
        "shopping": [_shopping(line) for line in candidate["shopping"]],
    }
    if estimate["estimated_minutes"] != recipe["minutes"]:
        row["recipe_minutes"] = recipe["minutes"]
    if candidate["shopping"]:
        row["known_purchase_cost"] = candidate["known_purchase_cost"]
        row["price_complete"] = candidate["price_complete"]
    if candidate["budget_status"] != "not_requested":
        row["budget_status"] = candidate["budget_status"]
    if candidate.get("expiring_ingredients"):
        row["expiring_ingredients"] = [
            {"name": line["name"], "expires_on": line["expires_on"]}
            for line in candidate["expiring_ingredients"]]
    skipped = set(candidate.get("omitted_optional", []))
    if skipped:
        row["optional_not_used"] = [line["name"] for line in recipe["ingredients"]
                                    if line["ingredient_id"] in skipped]
    for key in ("memory_preference", "nutrition"):
        if candidate.get(key):
            row[key] = candidate[key]
    return row


def _recommendation(result, rejected, message):
    candidates = result["candidates"]
    detailed = candidates[:DETAILED]
    # A dish the user names is answered from its own numbers, wherever it ranks.
    asked = [c for c in candidates[DETAILED:]
             if c["recipe"]["name"].lower() in message.lower()][:MENTIONED]
    chosen = {c["recipe"]["id"] for c in [*detailed, *asked]}
    view = {
        "as_of": result["as_of"], "constraints": result["constraints"],
        "candidates_total": len(candidates),
        "candidates": [_candidate(c) for c in [*detailed, *asked]],
        "other_candidates": [
            {"recipe_id": c["recipe"]["id"], "name": c["recipe"]["name"],
             "minutes": c["time_estimate"]["estimated_minutes"],
             "missing": [line["name"] for line in c["shopping"]]}
            for c in candidates if c["recipe"]["id"] not in chosen],
        "rejected_total": len(result["rejected"]),
        "rejected": [{**row, **rejected.get(row["recipe_id"], {})} for row in result["rejected"]],
        "budget_feasible": result["budget_feasible"],
        "advisory_only": True,
    }
    if result.get("nutrition"):
        view["nutrition"] = result["nutrition"]
    cut(view, "rejected", keep=20)
    cut(view, "other_candidates", keep=20)
    cut(view, "rejected")
    cut(view, "other_candidates")
    return cut(view, "candidates", keep=1)


def _inventory(result):
    stocked = [row for row in result["batches"] if Decimal(row["quantity"]) > 0]
    usable = {}
    for row in stocked:
        if row["expiry_status"] != "expired":
            usable[row["ingredient_id"]] = usable.get(row["ingredient_id"], Decimal(0)) + Decimal(row["quantity"])
    held = {row["ingredient_id"] for row in stocked}
    # The soonest to expire first, and an unknown date last, so a cut never hides what is urgent.
    stocked.sort(key=lambda row: (row["expires_on"] is None, row["expires_on"] or "", row["name"]))
    # What is at home first: only the directory of empty entries is cut short.
    directory = sorted(result["ingredients"], key=lambda item: item["id"] not in held)
    view = {
        "batches": [{"name": row["name"], "quantity": plain(row["quantity"]), "unit": row["unit"],
                     "expires_on": row["expires_on"], "expiry_status": row["expiry_status"],
                     "location": row["location"]} for row in stocked],
        "ingredients": [{"id": item["id"], "name": item["name"], "unit": item["unit"],
                         "in_stock": plain(usable.get(item["id"], Decimal(0)))} for item in directory],
    }
    _query(view, result, "没有名称或别名包含这个词的食材；以下是全部库存和食材目录。")
    cut(view, "ingredients", keep=len(held))
    return cut(cut(view, "batches"), "ingredients")


def _recipes(result):
    recipes = result["recipes"]
    full = len(recipes) <= RECIPES_IN_FULL
    rows = []
    for recipe in recipes:
        row = {"id": recipe["id"], "name": recipe["name"], "servings": recipe["servings"],
               "minutes": recipe["minutes"], "equipment": recipe["equipment"]}
        if full:
            row["ingredients"] = [{**_amount(line), **({"optional": True} if line["optional"] else {})}
                                  for line in recipe["ingredients"]]
            row["steps"] = recipe["steps"]
        else:
            row["ingredients"] = "、".join(line["name"] for line in recipe["ingredients"])
        rows.append(row)
    view = {"recipes_total": len(rows), "recipes": rows}
    _query(view, result, "没有菜名包含这个词；以下是全部菜谱目录。")
    if size(view) > RESULT_LIMIT:
        for row in rows:
            row.pop("steps" if full else "equipment", None)
    return cut(view, "recipes")


def _query(view, result, missed):
    if "query" in result:
        view["query"] = result["query"]
        if not result["matched"]:
            view["message"] = missed
