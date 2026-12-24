from decimal import ROUND_CEILING, Decimal


def format_quantity(quantity: Decimal, unit: str) -> str:
    """Format a stored base-unit quantity without changing its numeric value."""
    return f"{format(quantity.normalize(), 'f')}{unit}"


def selected_lines(recipe, include_optional=False):
    return [
        line
        for line in recipe["ingredients"]
        if include_optional or not line.get("optional", False)
    ]


def staple_ids(recipe):
    """What the person marked as always at home. It is used up like any other food where the stock
    has it, but a dish never waits for it, whatever amount is written down."""
    return {line["ingredient_id"] for line in recipe["ingredients"] if line.get("is_staple", False)}


def required_quantities(recipe, servings, include_optional=False):
    return {
        line["ingredient_id"]: (Decimal(line["quantity"]) * servings / recipe["servings"]).quantize(
            Decimal(1) if line["unit"] == "piece" else Decimal(".001"), rounding=ROUND_CEILING
        )
        for line in selected_lines(recipe, include_optional)
    }


def cooked_quantities(snapshot, servings):
    """What a recorded meal took: the recipe's amounts, and the person's own where they gave one."""
    return {**required_quantities(snapshot, servings, snapshot.get("include_optional", False)),
            **{iid: Decimal(quantity) for iid, quantity in snapshot.get("used", {}).items()}}
