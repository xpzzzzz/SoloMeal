"""Choosing the dishes for several meals at once.

The single-meal planner says which dishes are possible for each meal and how good each one is by
itself. Here one stock and one budget are shared by all the meals: what the first meal takes is gone
for the second, half a pack that one meal leaves is used by the next, food counts only until the day
it expires, and the same dish does not come back while there is another. Nothing is written."""

import re
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import select

from ..models.food import InventoryBatch
from ..models.shopping import SavedQuote
from .food_names import covers
from .planning import purchase_fields
from .quantities import required_quantities, selected_lines, staple_ids

ZERO = Decimal(0)
# How many half-made plans stay in the race, how many dishes are tried for one place in them, and
# how often a finished plan is looked over again.
BEAM, TRIED, ROUNDS = 24, 40, 3
DUE_DAYS = 3
# Points, on the scale of the single-meal score, where a dish that is all in stock gets 60.
WISHED, FITTING, KEPT, REPEATED = 300, 200, 80, 120
ALIKE, SAME_KIND, UNPRICED, SATISFIED = 60, 25, 15, 20
LIGHT, MORNING = 15, 30
# What people have in the morning, as far as a name tells.
BREAKFAST = re.compile(r"粥|面(?!筋)|蛋|饼|馒头|包子|馄饨|三明治|吐司|燕麦|豆浆|早餐")


@dataclass(frozen=True)
class Option:
    """One dish that is possible for one place."""

    recipe: dict
    servings: int
    minutes: int
    score: float  # What the single-meal planner thinks of it, apart from the stock.
    needs: tuple  # (ingredient id, quantity), without what is always at home
    foods: frozenset
    meat: bool
    filling: bool  # Has meat, fish, egg or tofu in it, so it makes a meal with a bowl of rice.
    wishes: frozenset = frozenset()
    fits: bool = False  # Someone looked at it and found it right for a wish that no food can tell.

    @property
    def id(self):
        return self.recipe["id"]


@dataclass
class Place:
    """One dish of one meal that has to be found."""

    day: date
    slot: str
    options: list
    minutes: int | None = None  # For the whole meal, when the user set a limit.
    keep: str | None = None  # The dish that is there now; it stays unless something is better by far.


@dataclass
class Kitchen:
    """The stock and the prices, read once."""

    today: date
    stock: dict = field(default_factory=dict)  # ingredient id: ((expires on or None, quantity), ...)
    quotes: dict = field(default_factory=dict)
    weights: tuple = (60, 40)  # inventory, expiry

    @classmethod
    def read(cls, db, user_id, today):
        rows = db.scalars(select(InventoryBatch).where(
            InventoryBatch.user_id == user_id, InventoryBatch.archived.is_(False), InventoryBatch.quantity > 0,
        )).all()
        stock = {}
        for row in sorted(rows, key=lambda row: (row.expires_on or date.max, row.id)):
            if row.expires_on is None or row.expires_on >= today:
                stock.setdefault(row.ingredient_id, []).append((row.expires_on, row.quantity))
        quotes = {row.ingredient_id: row for row in db.scalars(select(SavedQuote).where(SavedQuote.user_id == user_id))}
        return cls(today, {key: tuple(value) for key, value in stock.items()}, quotes)

    def price(self, iid, short):
        """(cost of the whole packages, what is left of them); None for a food without a usable price."""
        quote = self.quotes.get(iid)
        if quote is None or (self.today - quote.observed_on).days > 30:
            return None, ZERO
        packs = (short / quote.package_quantity).to_integral_value(rounding=ROUND_CEILING)
        return packs * quote.package_price, packs * quote.package_quantity - short


@dataclass(frozen=True)
class State:
    """A plan up to some place in it."""

    stock: dict
    short: dict
    cost: Decimal = ZERO
    unpriced: int = 0
    score: float = 0.0
    chosen: tuple = ()
    met: frozenset = frozenset()
    minutes: int = 0


def option(recipe, servings, minutes, score, wishes=()):
    staples = staple_ids(recipe)
    quantities = required_quantities(recipe, servings)
    # What makes the dish comes first, as in the recipe library: 缺鸡胸肉、花生, not 缺葱.
    lines = sorted((line for line in selected_lines(recipe) if line["ingredient_id"] not in staples),
                   key=lambda line: (line["unit"] != "piece", -quantities[line["ingredient_id"]]))
    names = [line["name"] for line in lines]
    meat = any(covers("荤", name) for name in names)
    return Option(recipe, servings, minutes, score,
                  tuple((line["ingredient_id"], quantities[line["ingredient_id"]]) for line in lines),
                  frozenset(line["ingredient_id"] for line in lines),
                  meat, meat or any(covers(word, name) for word in ("蛋", "豆制品") for name in names),
                  frozenset(wishes))


def take(rows, needed, day):
    """(what is left, how much was there, how much of that was about to expire on `day`)."""
    left, had, due = [], ZERO, ZERO
    for expires, quantity in rows:
        if had < needed and (expires is None or expires >= day):
            used = min(quantity, needed - had)
            had += used
            if expires is not None and expires <= day + timedelta(days=DUE_DAYS):
                due += used
            quantity -= used
        if quantity > 0:
            left.append((expires, quantity))
    return tuple(left), had, due


def step(kitchen, state, place, dish, earlier, budget=None):
    """The plan with this dish in the next place, or None when that cannot be. `earlier` are the
    places the plan already fills."""
    together = [n for n, other in enumerate(earlier) if (other.day, other.slot) == (place.day, place.slot)]
    minutes = dish.minutes + (state.minutes if together else 0)
    if any(state.chosen[n].id == dish.id for n in together):
        return None
    if place.minutes and minutes > place.minutes:
        return None
    stock, short, cost, unpriced = state.stock, state.short, state.cost, state.unpriced
    stocked, expiring = 0.0, 0.0
    changed, missing = {}, {}
    for iid, needed in dish.needs:
        left, had, due = take(stock.get(iid, ()), needed, place.day)
        if had:
            changed[iid] = left
        expiring += float(due / needed)
        if had < needed:
            before = short.get(iid, ZERO)
            paid, spare = kitchen.price(iid, before) if before else (ZERO, ZERO)
            total = before + needed - had
            price = kitchen.price(iid, total)[0]
            if price is None:
                unpriced += not before
            else:
                cost += price - paid
                had += min(spare, needed - had)  # The rest of a pack that is bought anyway.
            missing[iid] = total
        stocked += float(had / needed)
    if budget is not None and cost > budget:
        return None
    count = len(dish.needs) or 1
    score = dish.score + kitchen.weights[0] * stocked / count + kitchen.weights[1] * expiring / count
    if budget is not None:
        score -= UNPRICED * (unpriced - state.unpriced)
    score -= REPEATED * sum(other.id == dish.id for other in state.chosen)
    if place.keep == dish.id:
        score += KEPT
    if dish.fits:
        score += FITTING
    if place.slot == "breakfast":
        score += MORNING if BREAKFAST.search(dish.recipe["name"]) else 0
    elif not dish.filling and not together:
        score -= LIGHT
    for n, other in enumerate(state.chosen):
        # Not the same foods again right away; two or three meals later nobody minds.
        distance = 0 if n in together else (place.day - earlier[n].day).days
        if distance <= 1 and dish.foods and other.foods:
            shared = len(dish.foods & other.foods) / min(len(dish.foods), len(other.foods))
            score -= ALIKE * shared * (2 if n in together else 1)
    if together and all(state.chosen[n].meat == dish.meat for n in together):
        score -= SAME_KIND  # One dish with meat and one without make a better table.
    fresh = dish.wishes - state.met
    score -= SATISFIED * len(dish.wishes & state.met)  # 想吃鱼 is one meal of fish, not all of them.
    return State({**stock, **changed} if changed else stock, {**short, **missing} if missing else short,
                 cost, unpriced, state.score + score + WISHED * len(fresh), (*state.chosen, dish),
                 state.met | fresh, minutes)


def solve(kitchen, places, budget=None):
    """The best plan found that costs at most `budget`, or None when no choice of dishes does.

    A beam search over the places in order, then every dish is tried in every place once more and
    every two are swapped: a wish or food that is about to expire may come early or late."""
    start = State(kitchen.stock, {})
    race = [start]
    for index, place in enumerate(places):
        tried = shortlist(kitchen, place)
        following = {}
        for state in race:
            for dish in tried:
                state_after = step(kitchen, state, place, dish, places[:index], budget)
                if state_after is None:
                    continue
                # The same dishes in another order are the same plan here; the order is settled below.
                key = frozenset(chosen.id for chosen in state_after.chosen)
                if key not in following or following[key].score < state_after.score:
                    following[key] = state_after
        ranked = sorted(following.values(), key=lambda state: -state.score)
        race = ranked[:BEAM]
        if budget is not None:  # A cheap start keeps a tight budget within reach.
            race += sorted(ranked[BEAM:], key=lambda state: state.cost)[:BEAM // 2]
        if not race:
            return None
    return improve(kitchen, places, max(race, key=lambda state: state.score), budget)


def shortlist(kitchen, place):
    """The dishes worth trying here: the best few, those the user wished for, the one that is there now."""
    start = State(kitchen.stock, {})
    scored = [(step(kitchen, start, replace(place, minutes=None), dish, []).score, n)
              for n, dish in enumerate(place.options)]
    order = [n for _, n in sorted(scored, key=lambda pair: (-pair[0], pair[1]))]
    first = [n for n in order if place.options[n].wishes or place.options[n].fits or place.options[n].id == place.keep]
    return [place.options[n] for n in dict.fromkeys([*first, *order[:TRIED]])]


def total(kitchen, places, dishes, budget=None):
    state = State(kitchen.stock, {})
    for index, (place, dish) in enumerate(zip(places, dishes)):
        state = step(kitchen, state, place, dish, places[:index], budget)
        if state is None:
            return None
    return state


def improve(kitchen, places, state, budget):
    lists = [shortlist(kitchen, place)[:TRIED] for place in places]
    possible = [{dish.id: dish for dish in place.options} for place in places]
    for _ in range(ROUNDS):
        best = state
        for index, choices in enumerate(lists):
            for dish in choices:
                if dish.id == best.chosen[index].id:
                    continue
                other = total(kitchen, places, (*best.chosen[:index], dish, *best.chosen[index + 1:]), budget)
                if other is not None and other.score > best.score + 1e-6:
                    best = other
        for a in range(len(places)):
            for b in range(a + 1, len(places)):
                one, two = possible[a].get(best.chosen[b].id), possible[b].get(best.chosen[a].id)
                if one is None or two is None or one.id == two.id:
                    continue
                dishes = list(best.chosen)
                dishes[a], dishes[b] = one, two
                other = total(kitchen, places, dishes, budget)
                if other is not None and other.score > best.score + 1e-6:
                    best = other
        if best is state:
            break
        state = best
    return state


def cheapest(kitchen, places):
    """What the meals cost at the very least: the same search with only the price in mind."""
    thrifty = replace(kitchen, weights=(0, 0))
    plain = [replace(place, keep=None, options=[
        replace(dish, score=-float(_alone(kitchen, dish, place.day)) * 10, wishes=frozenset(), fits=False)
        for dish in place.options]) for place in places]
    # Tighten the budget until nothing fits any more.
    found = solve(thrifty, plain)
    while found is not None:
        tighter = solve(thrifty, plain, found.cost - Decimal("0.01")) if found.cost > 0 else None
        if tighter is None:
            return found.cost
        found = tighter
    return None


def _alone(kitchen, dish, day):
    cost = ZERO
    for iid, needed in dish.needs:
        had = take(kitchen.stock.get(iid, ()), needed, day)[1]
        cost += (kitchen.price(iid, needed - had)[0] or ZERO) if had < needed else ZERO
    return cost


def account(kitchen, meals, budget=None):
    """What a finished plan takes from the stock and what has to be bought for it.

    `meals` are (day, dishes) in the order they are cooked. For every dish: what is short, and which
    food it uses up in time; for all of them together: one line per food, in whole packages."""
    stock, dishes, lines = kitchen.stock, [], {}
    for day, chosen in meals:
        for dish in chosen:
            row = {"short": [], "due": []}
            names = {line["ingredient_id"]: line for line in dish.recipe["ingredients"]}
            for iid, needed in dish.needs:
                left, had, due = take(stock.get(iid, ()), needed, day)
                if due:
                    row["due"].append({"ingredient_id": iid, "name": names[iid]["name"], "expires_on": min(
                        expires for expires, _ in stock[iid] if expires and expires >= day).isoformat()})
                if had:
                    stock = {**stock, iid: left}
                line = lines.setdefault(iid, {
                    "ingredient_id": iid, "name": names[iid]["name"], "unit": names[iid]["unit"],
                    "required": ZERO, "missing": ZERO, "contributions": []})
                line["required"] += needed
                line["missing"] += needed - had
                line["contributions"].append(
                    {"recipe_id": dish.id, "name": dish.recipe["name"], "quantity": str(needed)})
                if had < needed:
                    row["short"].append({"ingredient_id": iid, "name": names[iid]["name"],
                                         "unit": names[iid]["unit"], "quantity": str(needed - had)})
            dishes.append(row)
    cost, unknown, shopping = ZERO, 0, []
    for line in sorted(lines.values(), key=lambda line: line["ingredient_id"]):
        fields, subtotal = purchase_fields(line["missing"], kitchen.quotes.get(line["ingredient_id"]), kitchen.today)
        cost += subtotal
        unknown += line["missing"] > 0 and fields["price_status"] != "estimate"
        shopping.append({
            **{key: line[key] for key in ("ingredient_id", "name", "unit", "contributions")},
            "required_quantity": str(line["required"]), "available_quantity": str(line["required"] - line["missing"]),
            "missing_quantity": str(line["missing"]), **fields})
    return dishes, {
        "lines": shopping, "known_purchase_cost": str(cost), "unpriced": unknown, "price_complete": not unknown,
        "budget_status": "not_requested" if budget is None else "exceeded" if cost > budget
        else "unknown" if unknown else "within_estimate"}
