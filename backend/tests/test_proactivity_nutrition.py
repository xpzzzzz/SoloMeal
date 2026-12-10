"""The opt-in afternoon reminder of what today's nutrition targets still lack; rules only, no model."""
from datetime import datetime, time

from app.services.home import SHANGHAI
from app.services.proactivity_store import tick_user
from test_identity import account, auth
from test_meals import meal, stock, today, write
from test_nutrition import ingredient

TARGETS = {"energy_kcal": {"kind": "min", "value": "2000"}, "protein_g": {"kind": "min", "value": "60"},
           "dairy_g": {"kind": "min", "value": "300"}, "sodium_mg": {"kind": "max", "value": "2000"}}


def at(hour, minute=0):
    return datetime.combine(today(), time(hour, minute), SHANGHAI)


def profile(client, h, key, version, remind=True, **changes):
    body = {"enabled": True, "template": "custom", "targets": TARGETS, "hide_energy": True,
            "focus": ["energy_kcal", "protein_g", "dairy_g", "sodium_mg"], "remind_gap": remind,
            "expected_version": version, **changes}
    response = write(client, "PUT", "/api/v1/nutrition/profile", h, key, body)
    assert response.status_code == 200, response.text
    return response.json()


def tick(client, user, now):
    with client.app.state.sessions() as db:
        return tick_user(db, user["id"], now)["created"]


def inbox(client, h):
    return client.get("/api/v1/proactivity/inbox", headers=h).json()["items"]


def person(client, name):
    user, token = account(client, name)
    return user, auth(token)


def test_reminder_is_opt_in_waits_for_the_afternoon_and_names_what_is_short(client):
    user, h = person(client, "gap_remind")
    assert profile(client, h, "gap-profile-1", 0, remind=False)["remind_gap"] is False
    # 50 g of chicken breast: 11.25 g of protein, no dairy, and energy is hidden from this user.
    meal(client, h, "gap-meal-1", {"type": "food", "reference_id": "chicken-breast", "grams": "50"},
         meal_slot="lunch")
    assert tick(client, user, at(17)) == 0  # not asked for

    assert profile(client, h, "gap-profile-2", 1)["remind_gap"] is True
    assert tick(client, user, at(15, 59)) == 0  # too early to tell
    assert tick(client, user, at(17)) == 1
    assert tick(client, user, at(18)) == 0  # once a day
    [item] = inbox(client, h)
    assert item["kind"] == "nutrition_gap" and item["priority"] == 60
    # Lowest share first; a limit (sodium) and the hidden energy target are never named.
    assert item["title"] == "今天奶类还差约 300 克，蛋白质还差约 49 克"
    assert item["why"] == "按 17:00 的记录 · 奶类只到目标的 0%"
    assert item["body"] == "可以看看「补营养」推荐，会按还差的营养给菜加分。"
    assert [i["key"] for i in item["payload"]["items"]] == ["dairy_g", "protein_g"]
    assert item["action"] == {"type": "recommend_nutrition"}

    accepted = client.post(f"/api/v1/proactivity/items/{item['id']}/accept", json={"expected_version": 0},
                           headers={**h, "Idempotency-Key": "gap-accept-1"})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["action"] == {"type": "recommend_nutrition"}


def test_nothing_logged_thin_records_or_targets_met_stay_quiet(client):
    user, h = person(client, "gap_quiet")
    profile(client, h, "gap-quiet-profile", 0)
    # Nothing logged reads as "forgot to log", not "ate nothing".
    assert tick(client, user, at(17)) == 0
    # A meal with only a name leaves the day's coverage unknown: too thin to judge.
    meal(client, h, "gap-quiet-note", {"type": "note", "name": "外卖"}, meal_slot="lunch")
    assert tick(client, user, at(17)) == 0

    user, h = person(client, "gap_met")
    profile(client, h, "gap-met-profile", 0, focus=["protein_g"])
    # 200 g of chicken breast is 45 g of protein: 75% of the target, well past 40%.
    meal(client, h, "gap-met-meal", {"type": "food", "reference_id": "chicken-breast", "grams": "200"},
         meal_slot="lunch")
    assert tick(client, user, at(20)) == 0

    user, h = person(client, "gap_off")
    profile(client, h, "gap-off-profile", 0, enabled=False)
    meal(client, h, "gap-off-meal", {"type": "food", "reference_id": "chicken-breast", "grams": "50"},
         meal_slot="lunch")
    assert tick(client, user, at(17)) == 0


def test_food_at_home_is_named_and_changed_targets_make_it_stale(client):
    user, h = person(client, "gap_home")
    profile(client, h, "gap-home-profile", 0)
    milk = ingredient(client, h, "牛奶", "ml")
    stock(client, h, milk, "1000", "ml", "gap-home-milk")
    meal(client, h, "gap-home-meal", {"type": "food", "reference_id": "chicken-breast", "grams": "50"},
         meal_slot="lunch")
    assert tick(client, user, at(19, 30)) == 1
    [item] = inbox(client, h)
    assert item["body"] == "家里的牛奶可以直接吃，能补一些；也可以看看「补营养」推荐。"
    assert item["payload"]["addons"] == ["牛奶"]

    profile(client, h, "gap-home-profile-2", 1, focus=["protein_g"])
    stale = client.post(f"/api/v1/proactivity/items/{item['id']}/accept", json={"expected_version": 0},
                        headers={**h, "Idempotency-Key": "gap-home-accept"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "PROACTIVE_STALE"
