"""What the page shows after a recommendation: cards and next steps from the planner's own result."""

from .recommendation_reason import summary, write

SOURCE = "recommendation-response-v2"
NUTRIENTS = {
    "energy_kcal": ("能量", "千卡"), "carbohydrate_g": ("碳水化合物", "克"), "vitamin_a_ug": ("维生素A", "微克"),
    "protein_g": ("蛋白质", "克"), "fat_g": ("脂肪", "克"), "saturated_fat_g": ("饱和脂肪", "克"),
    "fiber_g": ("膳食纤维", "克"), "sugars_g": ("糖", "克"), "sodium_mg": ("钠", "毫克"),
    "calcium_mg": ("钙", "毫克"), "iron_mg": ("铁", "毫克"), "potassium_mg": ("钾", "毫克"),
    "vitamin_c_mg": ("维生素C", "毫克"), "vegetable_g": ("蔬菜", "克"), "fruit_g": ("水果", "克"),
    "dairy_g": ("奶类", "克"),
}


def cooking_availability(candidate):
    # Both fields must agree; unknown or inconsistent state never enables a preview.
    if candidate.get("can_cook_now") is not True or candidate.get("shopping") != []:
        return {"enabled": False, "reason": "INSUFFICIENT_STOCK",
                "message": "先购买缺料并确认入库，再重新查询；当前不能生成做饭预览。"}
    if candidate.get("budget_status") not in ("not_requested", "within_estimate"):
        return {"enabled": False, "reason": "BUDGET_UNVERIFIED",
                "message": "预算尚未通过校验，当前不能生成做饭预览。"}
    return {"enabled": True, "reason": None,
            "message": "可选择这道菜请求做饭预览；预览和确认时仍会重新校验库存与条件。"}


def render(result, text="", **known):
    """The cards to show, one checked sentence above them, and the next step for every candidate.

    `text` is what the model wrote after the query. It decides which dishes come first and may
    become the sentence, but never a fact; `known` is what it is checked against, see
    recommendation_reason.write."""
    reason, source, cards = write(result, text, **known)
    return {
        # The conversation text: later turns read it to know which dish was the second one.
        "message": "\n".join([reason, *(f"{n}. {summary(card)}" for n, card in enumerate(cards, 1))]),
        "reason": reason, "reason_source": source,
        "cards": [card["recipe"]["id"] for card in cards],
        "response_source": SOURCE,
        "next_actions": [{"recipe_id": candidate["recipe"]["id"], "servings": candidate["servings"],
                          "include_optional": candidate["include_optional"],
                          "prepare_cooking": cooking_availability(candidate)}
                         for candidate in result["candidates"]],
    }
