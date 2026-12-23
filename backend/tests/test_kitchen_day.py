"""The kitchen's day is China's, while servers and containers run in UTC.

Between 00:00 and 08:00 in Beijing the UTC date is still yesterday's. The tests stand in that gap.
"""

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from app.core import clock
from app.models.food import CookingRecord
from app.services.recipe_discovery import inventory_context
from test_food import cook, stock
from test_planning import setup


@pytest.fixture
def at(monkeypatch):
    """Stand at a time of the current UTC day; returns the kitchen's date at that moment."""

    def move(hour, minute=0, days=0):
        moment = datetime.now(timezone.utc).replace(hour=hour, minute=minute, second=0, microsecond=0)
        moment += timedelta(days=days)
        monkeypatch.setattr(clock, "utc_now", lambda: moment)
        # Counted here on its own, so the helper under test cannot agree with its own mistake.
        return (moment + timedelta(hours=8)).date()

    return move


def test_the_day_turns_at_midnight_in_china(at):
    before = at(15, 59)
    assert clock.shanghai_today() == before
    assert at(16, 0) == before + timedelta(days=1) == clock.shanghai_today()
    # Stored moments are UTC without a zone; a zoned one means the same.
    assert clock.shanghai_day(datetime(2026, 9, 22, 16, 30)) == date(2026, 9, 23)
    assert clock.shanghai_day(datetime(2026, 9, 22, 15, 30, tzinfo=timezone.utc)) == date(2026, 9, 22)
    assert clock.day_start(date(2026, 9, 23)) == datetime(2026, 9, 22, 16, 0)


def test_food_that_ran_out_yesterday_is_expired_in_the_morning(client, at):
    today = at(23, 30)
    h, item, rid = setup(client)
    stock(client, h, item, "100", expires=(today - timedelta(days=1)).isoformat())

    assert client.get("/api/v1/inventory", headers=h).json()[0]["expiry_status"] == "expired"
    home = client.get("/api/v1/home", headers=h).json()
    assert home["as_of"] == home["display_date"] == today.isoformat()
    attention = home["sections"]["attention"]["data"]
    assert attention["expired_count"] == 1
    assert (attention["items"][0]["state"], attention["items"][0]["days_left"]) == ("expired", -1)
    dish = home["sections"]["recommendations"]["data"]["candidates"][0]
    assert dish["can_cook_now"] is False
    assert Decimal(dish["shopping"][0]["missing_quantity"]) == 80
    # Nothing may cook with it, buy around it or offer it to the recipe generator either.
    refused = cook(client, h, rid)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    combined = client.post("/api/v1/shopping/combined-preview", headers=h, json={
        "recipes": [{"recipe_id": rid, "version": 1, "servings": 1}]}).json()
    assert combined["as_of"] == today.isoformat()
    assert Decimal(combined["lines"][0]["available_quantity"]) == 0
    with client.app.state.sessions() as db:
        assert inventory_context(db, client.get("/api/v1/me", headers=h).json()["id"]) == []


def test_food_is_good_through_its_last_evening(client, at):
    today = at(15, 30)
    h, item, rid = setup(client)
    stock(client, h, item, "100", expires=today.isoformat())
    assert client.get("/api/v1/inventory", headers=h).json()[0]["expiry_status"] == "expiring_soon"
    at(16, 30)
    assert client.get("/api/v1/inventory", headers=h).json()[0]["expiry_status"] == "expired"
    assert cook(client, h, rid, "after-midnight").status_code == 409
    at(15, 45)
    assert cook(client, h, rid, "before-midnight").status_code == 201


def test_a_price_seen_this_morning_can_be_recorded(client, at):
    today = at(23, 30)
    h, item, rid = setup(client)
    quote = {"ingredient_id": item, "package_quantity": "500", "package_price": "12", "source": "菜市场"}

    def save(day, key):
        return client.post("/api/v1/quotes", headers={**h, "Idempotency-Key": key},
                           json={**quote, "observed_on": day.isoformat(), "expected_version": 0})

    assert save(today + timedelta(days=1), "price-tomorrow").status_code == 422
    saved = save(today, "price-today")
    assert saved.status_code == 200, saved.text
    assert client.post("/api/v1/recommendations", headers=h, json={
        "quotes": [{**quote, "observed_on": today.isoformat()}]}).status_code == 200
    # Thirty days old is still an estimate; the day after it is not.
    for age, status in ((30, "estimate"), (31, "stale")):
        version = client.get("/api/v1/quotes", headers=h).json()[0]["version"]
        old = client.post("/api/v1/quotes", headers={**h, "Idempotency-Key": f"price-{age}-days"}, json={
            **quote, "observed_on": (today - timedelta(days=age)).isoformat(), "expected_version": version})
        assert old.json()["price_status"] == status
        dish = client.post("/api/v1/recommendations", headers=h, json={}).json()["candidates"][0]
        assert dish["shopping"][0]["price_status"] == status


def test_what_was_cooked_this_week_counts_from_the_kitchens_midnight(client, at):
    today = at(23, 30)
    h, item, rid = setup(client)
    stock(client, h, item, "400")
    cooking = cook(client, h, rid).json()["id"]

    def repeated(moment):
        with client.app.state.sessions() as db:
            db.get(CookingRecord, cooking).created_at = moment
            db.commit()
        dish = client.post("/api/v1/recommendations", headers=h, json={}).json()["candidates"][0]
        return dish["score_components"]["recent_repetitions"]

    start = clock.day_start(today - timedelta(days=7))
    assert repeated(start) == 1
    assert repeated(start - timedelta(seconds=1)) == 0


def test_no_rule_reads_the_servers_own_calendar():
    """A day taken from the host is right on a laptop in China and wrong in every container."""
    app = Path(clock.__file__).resolve().parents[1]
    calendar = re.compile(r"\b(date|datetime)\.today\(|\bdatetime\.now\(\)|\(timezone\.utc\)\.date\(")
    found = [f"{path.relative_to(app).as_posix()}:{number}: {line.strip()}"
             for path in sorted(app.rglob("*.py")) if path != Path(clock.__file__).resolve()
             for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
             if calendar.search(line)]
    assert found == []
