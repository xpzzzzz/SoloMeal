"""Read-only single-meal planner. Estimates never reserve or mutate inventory."""

from datetime import timedelta
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import select

from ..core.clock import day_start, shanghai_today
from ..models.food import CookingRecord, Ingredient, InventoryBatch, Recipe
from ..models.identity import UserPreference
from ..models.shopping import SavedQuote
from ..schemas.memory import MemoryInput
from ..schemas.planning import PriceQuote, ScoreWeights
from .food import convert, feedback_map, normalize, owned, recipe_views
from .food_names import excluded_foods
from .memory import MemoryPreference
from . import memory_diagnostics as diagnostics
from .memory_operations import filter_suppressed
from .personal_time import duration_samples, estimate
from .personalization import _weights, score_candidate, score_memories
from .personalization import history as preference_history
from .quantities import required_quantities, selected_lines, staple_ids


def read_memories(db, user_id):
    """Fetch outside mutation/locking paths; the planner itself never does network I/O."""
    diagnostics.increment("memory_reads")
    with diagnostics.duration("memory_read_ms"):
        return _read_memories(db, user_id)


def _read_memories(db, user_id):
    provider = db.info.get("memory_provider")
    preferences = db.get(UserPreference, user_id)
    if not provider or not preferences or not preferences.personalization_enabled:
        diagnostics.mark(read_status="disabled")
        return ()
    try:
        diagnostics.mark(read_status="ok")
        result = provider.get_preferences(user_id)
    except Exception:
        # A provider outage must not break recommendations.
        diagnostics.mark(read_status="unavailable")
        return ()
    # A provider is an external boundary: reject the whole batch if it violates
    # the contract, rather than allowing partial or malformed signals into ranking.
    if not isinstance(result, (list, tuple)) or len(result) > 100:
        diagnostics.mark(read_status="invalid_provider")
        return ()
    if not result:
        diagnostics.mark_empty_if_ok()
    for item in result:
        if (not isinstance(item, MemoryPreference) or type(item.polarity) is not int
                or not isinstance(item.id, str)):
            diagnostics.mark(read_status="invalid_provider")
            return ()
        try:
            MemoryInput.model_validate({"category": item.category, "target": item.target,
                                        "polarity": item.polarity})
        except ValueError:
            diagnostics.mark(read_status="invalid_provider")
            return ()
    with diagnostics.duration("suppression_ms"):
        return tuple(filter_suppressed(db, user_id, result))


def freeze_quotes(db, user_id, body):
    quotes = {}
    if body.use_saved_quotes:
        for row in db.scalars(select(SavedQuote).where(SavedQuote.user_id == user_id)):
            quotes[row.ingredient_id] = PriceQuote(
                ingredient_id=row.ingredient_id, package_quantity=row.package_quantity,
                package_price=row.package_price, source=row.source, observed_on=row.observed_on)
    for quote in body.quotes:
        quotes[str(quote.ingredient_id)] = quote
    return body.model_copy(update={"quotes": [quotes[k] for k in sorted(quotes)], "use_saved_quotes": False})


def quote_snapshot(body, recipe):
    ids = {line["ingredient_id"] for line in recipe["ingredients"]}
    return body.model_copy(update={"quotes": [q for q in body.quotes if str(q.ingredient_id) in ids]})


def purchase_fields(needed, quote, today):
    """Whole packages a shortage costs, priced only from a quote the server already holds."""
    fields = {"packages": None, "purchase_quantity": None, "estimated_cost": None,
              "source": None, "observed_on": None, "price_status": "unknown"}
    if quote is None:
        return fields, Decimal(0)
    fields.update(source=quote.source, observed_on=quote.observed_on.isoformat())
    if (today - quote.observed_on).days > 30:
        fields["price_status"] = "stale"
        return fields, Decimal(0)
    packages = int((needed / quote.package_quantity).to_integral_value(rounding=ROUND_CEILING))
    subtotal = quote.package_price * packages
    fields.update(packages=packages, purchase_quantity=str(quote.package_quantity * packages),
                  estimated_cost=str(subtotal), price_status="estimate")
    return fields, subtotal


def recommend(db, user_id, body, *, memories=(), _feasibility_probe=False):
    # Imported here: the meal-log side of nutrition reaches the home module, which imports this one.
    from . import nutrition_fit

    body = freeze_quotes(db, user_id, body)
    today = shanghai_today()
    preferences = db.get(UserPreference, user_id)
    servings = body.servings or preferences.default_servings
    minutes = body.max_minutes or preferences.max_minutes
    if body.scenario != "custom":
        presets = {
            "default": (60, 40, 10, 0), "clear_fridge": (40, 80, 10, 0),
            "quick": (60, 40, 10, 0), "less_shopping": (100, 20, 10, 0),
            "variety": (60, 40, 30, 0), "nutrition": (40, 30, 10, 60),
        }
        inventory, expiry, repetition, nutrition = presets[body.scenario]
        body = body.model_copy(update={"score_weights": ScoreWeights(
            inventory=inventory, expiry=expiry, repetition=repetition, nutrition=nutrition)})
        if body.scenario == "quick":
            minutes = min(minutes, 20)
    # One read for every candidate's history; the estimate never costs a query per recipe.
    samples = duration_samples(db, user_id, servings)
    personal_time_enabled = bool(preferences.personal_time_enabled)
    personalization_enabled = bool(preferences.personalization_enabled)
    if not _feasibility_probe:
        preference_rows, preference_staples, preference_now = preference_history(db, user_id)
        preference_weights = _weights(preference_rows, preference_staples, now=preference_now)
    equipment = {
        normalize(x)
        for x in (body.equipment if body.equipment is not None else preferences.equipment)
    }
    excluded = {normalize(x) for x in preferences.excluded_ingredients + body.excluded_ingredients}
    # Stored exclusions cannot be silently relaxed by a request, and a word people use for a food,
    # such as 蛋 or 海鲜, has to reach everything it means.
    always = excluded_foods(db, user_id, preferences.excluded_ingredients)
    forbidden = always | excluded_foods(db, user_id, body.excluded_ingredients)
    quotes = {}
    for quote in body.quotes:
        ingredient = owned(db, Ingredient, quote.ingredient_id, user_id)
        convert(quote.package_quantity, ingredient.unit, ingredient.unit)
        quotes[ingredient.id] = quote
    batches = db.scalars(
        select(InventoryBatch).where(InventoryBatch.user_id == user_id).order_by(InventoryBatch.id)
    ).all()
    available, expiring, soonest = {}, {}, {}
    for batch in batches:
        if batch.archived or (batch.expires_on is not None and batch.expires_on < today):
            continue
        available[batch.ingredient_id] = (
            available.get(batch.ingredient_id, Decimal(0)) + batch.quantity
        )
        if batch.expires_on is not None and batch.expires_on <= today + timedelta(days=3):
            expiring[batch.ingredient_id] = (
                expiring.get(batch.ingredient_id, Decimal(0)) + batch.quantity
            )
            if batch.quantity > 0:
                soonest[batch.ingredient_id] = min(
                    soonest.get(batch.ingredient_id, batch.expires_on), batch.expires_on)
    recent = db.scalars(
        select(CookingRecord).where(
            CookingRecord.user_id == user_id,
            CookingRecord.status == "completed",
            CookingRecord.created_at >= day_start(today - timedelta(days=7)),
        )
    ).all()
    repeats = {}
    for record in recent:
        rid = record.recipe_snapshot["id"]
        repeats[rid] = repeats.get(rid, 0) + 1
    candidates, rejected = [], []
    ids = db.scalars(select(Recipe.id).where(Recipe.user_id == user_id).order_by(Recipe.id)).all()
    feedbacks = feedback_map(db, user_id, [str(recipe_id) for recipe_id in ids])
    views = recipe_views(db, user_id, ids)
    # Nutrition is read once for every candidate, and not at all while it is turned off.
    gap = None if _feasibility_probe else nutrition_fit.meal_gap(db, user_id)
    if gap is not None:
        nutrition_settings = nutrition_fit.lines_settings(
            db, user_id, [line for view in views for line in view["ingredients"]])
    for recipe in views:
        recipe_id = recipe["id"]
        time_estimate = estimate(recipe, servings,
                                 samples.get((str(recipe_id), recipe["version"]), []),
                                 personal_time_enabled=personal_time_enabled)
        lines = selected_lines(recipe, body.include_optional)
        quantities = required_quantities(recipe, servings, body.include_optional)
        reasons = []
        if time_estimate["estimated_minutes"] > minutes:
            reasons.append("TIME_LIMIT")
        # Named as the recipe writes them, so the page can offer to add exactly these.
        missing_equipment = list(dict.fromkeys(
            x for x in recipe["equipment"] if normalize(x) not in equipment))
        if missing_equipment:
            reasons.append("MISSING_EQUIPMENT")
        refused = [x["name"] for x in lines if x["ingredient_id"] in forbidden]
        if refused:
            reasons.append("EXCLUDED_INGREDIENT")
        if reasons:
            row = {"recipe_id": recipe_id, "reasons": reasons}
            if missing_equipment:
                row["missing_equipment"] = missing_equipment
            if refused:
                row["excluded_ingredients"] = refused
                # Only a stored exclusion can be changed in the preferences.
                row["saved_exclusion"] = any(x["ingredient_id"] in always for x in lines)
            rejected.append(row)
            continue
        shopping, cost = [], Decimal(0)
        unknown = False
        coverage = Decimal(0)
        expiry_coverage = Decimal(0)
        staples = staple_ids(recipe)
        # Oil and salt say nothing about how well a dish fits the kitchen, unless they are due.
        counted = [x for x in lines if x["ingredient_id"] not in staples or x["ingredient_id"] in soonest]
        for line in sorted(counted, key=lambda x: x["ingredient_id"]):
            iid = line["ingredient_id"]
            needed = quantities[iid]
            have = needed if iid in staples else min(available.get(iid, Decimal(0)), needed)
            coverage += have / needed
            expiry_coverage += min(expiring.get(iid, Decimal(0)), needed) / needed
            missing = needed - have
            if missing <= 0:
                continue
            fields, subtotal = purchase_fields(missing, quotes.get(iid), today)
            cost += subtotal
            unknown = unknown or fields["price_status"] != "estimate"
            shopping.append({"ingredient_id": iid, "name": line["name"], "unit": line["unit"],
                             "missing_quantity": str(missing), **fields})
        budget_status = (
            "not_requested"
            if body.budget is None
            else ("exceeded" if cost > body.budget else "unknown" if unknown else "within_estimate")
        )
        if budget_status == "exceeded":
            rejected.append(
                {
                    "recipe_id": recipe_id,
                    "reasons": ["BUDGET_EXCEEDED"],
                    "known_purchase_cost": str(cost),
                }
            )
            continue
        if _feasibility_probe:
            # A feasible candidate exists. The caller re-runs the planner after
            # the optional external read, so never score this preliminary pass.
            return None
        # Normalize per ingredient, never add incompatible grams/ml/pieces.
        count = len(counted)
        components = {
            "inventory_coverage": float(coverage / count) if count else 1.0,
            "expiry_coverage": float(expiry_coverage / count) if count else 0.0,
            "recent_repetitions": repeats.get(recipe_id, 0),
            "purchase_cost": float(cost) if not unknown else None,
        }
        nutrition = None
        if gap is not None:
            values, portion_coverage = nutrition_fit.recipe_portion(recipe, lines, nutrition_settings)
            nutrition = nutrition_fit.fit_view(gap, values, portion_coverage)
            components["nutrition_fit"] = nutrition["fit"]
        personalization = score_candidate(
            recipe, feedbacks.get(str(recipe_id)), preference_rows, preference_staples,
            candidate_ingredients={str(x["ingredient_id"]) for x in lines
                                   if not x.get("is_staple", False)},
            candidate_methods=recipe.get("cooking_methods", []),
            enabled=personalization_enabled, now=preference_now, weights=preference_weights,
        )
        weights = body.score_weights
        base_score = (
            weights.inventory * components["inventory_coverage"]
            + weights.expiry * components["expiry_coverage"]
            - weights.repetition * components["recent_repetitions"]
            - weights.purchase_cost * (components["purchase_cost"] or 0)
            + weights.nutrition * (components.get("nutrition_fit") or 0)
        )
        with diagnostics.duration("candidate_scoring_ms"):
            memory_score = score_memories(
                memories if personalization_enabled else (), lines, recipe.get("cooking_methods", []),
                time_estimate["estimated_minutes"], feedbacks.get(str(recipe_id)),
            )
        diagnostics.increment("candidates_scored")
        if memory_score["reasons"]:
            diagnostics.increment("candidates_matched")
        score = base_score + personalization["preference_points"] + memory_score["points"]
        candidates.append(
            {
                "recipe": recipe,
                "include_optional": body.include_optional,
                "omitted_optional": [
                    x["ingredient_id"]
                    for x in recipe["ingredients"]
                    if x.get("optional") and not body.include_optional
                ],
                "servings": servings,
                "time_estimate": time_estimate,
                "required_ingredients": [
                    {"ingredient_id": line["ingredient_id"], "name": line["name"],
                     "unit": line["unit"], "quantity": str(quantities[line["ingredient_id"]])}
                    for line in sorted(lines, key=lambda x: x["ingredient_id"])
                ],
                "shopping": shopping,
                "missing_ingredient_count": len(shopping),
                "known_purchase_cost": str(cost),
                "price_complete": not unknown,
                "budget_status": budget_status,
                "can_cook_now": not shopping,
                "score": round(score, 6),
                "score_components": components,
                "personalization": personalization,
                "base_score": round(base_score, 6),
                "score_weights": weights.model_dump(),
            }
        )
        # Which food makes this dish worth cooking first, and when it expires.
        due = sorted(({"ingredient_id": line["ingredient_id"], "name": line["name"],
                       "expires_on": soonest[line["ingredient_id"]].isoformat()}
                      for line in lines if line["ingredient_id"] in soonest),
                     key=lambda row: (row["expires_on"], row["name"]))
        if due:
            candidates[-1]["expiring_ingredients"] = due
        # Keep the disabled/no-match response byte-for-byte compatible with older clients.
        if memory_score["points"]:
            candidates[-1]["memory_preference"] = memory_score
        if nutrition is not None:
            candidates[-1]["nutrition"] = nutrition
    if _feasibility_probe:
        # No candidate was scored, but the response still includes history count.
        preference_rows, _, _ = preference_history(db, user_id)
    candidates.sort(
        key=lambda c: (
            c["budget_status"] == "unknown",
            body.score_weights.purchase_cost > 0 and not c["price_complete"],
            # Like an unknown price: a dish without enough data follows the ones that have it.
            body.score_weights.nutrition > 0 and gap is not None
            and c["score_components"]["nutrition_fit"] is None,
            c["missing_ingredient_count"] if body.scenario == "less_shopping" else 0,
            -c["score"],
            not c["price_complete"],
            Decimal(c["known_purchase_cost"]) if c["price_complete"] else Decimal(0),
            # Nothing sets these apart, as in a kitchen without stock: the best known dish first.
            c["recipe"]["source_ref"] if c["recipe"]["source_type"] == "starter" else "",
            c["recipe"]["id"],
        )
    )
    result = {
        "as_of": today.isoformat(),
        "constraints": {
            "scenario": body.scenario,
            "include_optional": body.include_optional,
            "servings": servings,
            "max_minutes": minutes,
            "equipment": sorted(equipment),
            "excluded_ingredients": sorted(excluded),
            "budget": str(body.budget) if body.budget is not None else None,
        },
        "candidates": candidates,
        "rejected": rejected,
        "rejection_counts": {
            reason: sum(reason in row["reasons"] for row in rejected)
            for reason in ("TIME_LIMIT", "MISSING_EQUIPMENT", "EXCLUDED_INGREDIENT", "BUDGET_EXCEEDED")
        },
        "budget_feasible": any(
            c["budget_status"] in ("within_estimate", "not_requested") for c in candidates
        ),
        "advisory_only": True,
        "personalization": {
            "enabled": personalization_enabled,
            "history_count": len(preference_rows),
            "window_days": 90,
        },
    }
    if gap is not None:
        result["nutrition"] = nutrition_fit.gap_view(gap)
    return result


def recommend_with_memory(db, user_id, body):
    """Skip memory only when the existing planner finds no feasible candidates.

    Re-run after external I/O so the final answer is not built from a snapshot
    captured before the remote lookup. Both passes use the same planner rules.
    """
    provider = db.info.get("memory_provider")
    preferences = db.get(UserPreference, user_id)
    if (not provider or getattr(provider, "enabled", True) is False or not preferences
            or not preferences.personalization_enabled):
        # The original path cannot make a Mem0 request in these cases, so avoid
        # an extra planner pass and preserve its disabled diagnostics behavior.
        memories = read_memories(db, user_id)
        return recommend(db, user_id, body, memories=memories)
    initial = recommend(db, user_id, body, _feasibility_probe=True)
    if initial is not None:
        return initial
    memories = read_memories(db, user_id)
    db.expire_all()
    return recommend(db, user_id, body, memories=memories)


def estimate_purchase(db, user_id, body):
    """Price a shortage the user stated, without inferring a recipe or servings."""
    ingredient = owned(db, Ingredient, body.ingredient_id, user_id)
    needed = convert(body.quantity, body.unit, ingredient.unit)
    quote = db.scalar(
        select(SavedQuote).where(SavedQuote.user_id == user_id,
                                 SavedQuote.ingredient_id == ingredient.id)
    )
    today = shanghai_today()
    fields, subtotal = purchase_fields(needed, quote, today)
    return {
        "as_of": today.isoformat(),
        "ingredient": {"id": ingredient.id, "name": ingredient.name, "unit": ingredient.unit},
        "requested_quantity": str(body.quantity),
        "requested_unit": body.unit,
        "shortage_quantity": str(needed),
        "shortage_unit": ingredient.unit,
        **fields,
        "budget": str(body.budget) if body.budget is not None else None,
        "budget_status": (
            "not_requested" if body.budget is None
            else "exceeded" if fields["price_status"] == "estimate" and subtotal > body.budget
            else "unknown" if fields["price_status"] != "estimate"
            else "within_estimate"
        ),
        "advisory_only": True,
        "scope": "user_stated_shortage; no recipe, servings or inventory reservation",
    }
