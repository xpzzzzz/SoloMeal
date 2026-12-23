"""The kitchens of evaluation/exam-v2, built through the application's own API.

`app` is imported only inside the functions: exam_agent.py decides which checkout it is, so that an
older or newer version of the backend can be graded by the same exam."""

import json
import os
import shutil
import sys
import threading
from contextlib import contextmanager, suppress
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

EXAM = Path(__file__).resolve().parents[2] / "evaluation" / "exam-v2"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class Kitchens:
    """Furnishes each kitchen once through the public API and hands every trial its own copy."""

    def __init__(self, folder, settings):
        from alembic import command
        from alembic.config import Config

        self.folder, self.settings = Path(folder), settings
        data = read(EXAM / "kitchens.json")
        self.recipes, self.units, self.aliases = data["recipes"], data["units"], data["aliases"]
        self.specs, self.ready, self.lock = data["kitchens"], {}, threading.Lock()
        self.empty = self.folder / "empty.db"
        root = Path(sys.modules["app"].__file__).resolve().parents[1]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "migrations"))
        with _database_url(_url(self.empty)):
            command.upgrade(config, "head")

    def spec(self, name):
        spec = self.specs[name]
        return {**self.spec(spec["extends"]), **spec} if "extends" in spec else spec

    @contextmanager
    def client(self, path, spec):
        from app.main import create_app
        from fastapi.testclient import TestClient

        app = create_app(self.settings.model_copy(update={
            "database_url": _url(path), "receipt_vision_enabled": False, "mem0_enabled": False,
            "receipt_storage_dir": self.folder / "uploads"}))
        if spec.get("memory"):
            app.state.memory_provider = EmptyMemory()
        with TestClient(app) as client:
            yield client

    @contextmanager
    def open(self, name):
        spec, key = self.spec(name), (name, date.today())  # Its dates are counted from today.
        with self.lock:
            if key not in self.ready:
                template = self.folder / f"kitchen-{name}-{key[1]}.db"
                shutil.copyfile(self.empty, template)
                with self.client(template, spec) as client:
                    self.ready[key] = (template, furnish(client, spec, self))
            template, state = self.ready[key]
        path = self.folder / f"trial-{uuid4().hex}.db"
        shutil.copyfile(template, path)
        try:
            with self.client(path, spec) as client:
                yield Kitchen(client, state)
        finally:
            with suppress(OSError):  # Windows may still hold it; the whole folder goes at the end.
                path.unlink()


class EmptyMemory:
    """Long-term preferences switched on with nothing saved yet; the hosted service stays out."""

    enabled = True

    def get_preferences(self, user_id):
        return []

    list_for_management = get_preferences


def _url(path):
    return "sqlite:///" + Path(path).as_posix()


@contextmanager
def _database_url(url):
    previous = os.environ.get("SOLOMEAL_DATABASE_URL")
    os.environ["SOLOMEAL_DATABASE_URL"] = url
    try:
        yield
    finally:
        os.environ.pop("SOLOMEAL_DATABASE_URL")
        if previous is not None:
            os.environ["SOLOMEAL_DATABASE_URL"] = previous


class Refused(Exception):
    """The application answered a request with an error; `code` is its public error code."""

    def __init__(self, method, path, response):
        super().__init__(f"{method} {path}: HTTP {response.status_code} {response.text[:200]}")
        try:
            self.code = response.json()["error"]["code"]
        except (ValueError, KeyError, TypeError):
            self.code = f"HTTP_{response.status_code}"


def send(client, headers, method, path, body=None):
    response = client.request(method, "/api/v1/" + path,
                              headers={**headers, "Idempotency-Key": uuid4().hex}, json=body)
    if response.status_code >= 400:
        raise Refused(method, path, response)
    return response.json() if response.content else None


def furnish(client, spec, shared):
    from app.models.food import CookingRecord
    from app.services.meals import shanghai_now

    account = {"username": "exam_" + uuid4().hex[:12], "password": uuid4().hex}
    send(client, {}, "POST", "auth/register", account)
    token = send(client, {}, "POST", "auth/login", account)["access_token"]
    headers = {"Authorization": "Bearer " + token}

    def post(path, body):
        return send(client, headers, "POST", path, body)

    send(client, headers, "PUT", "me/preferences", spec["preferences"])
    # The planner's own day decides what is expiring, whatever clock this machine shows.
    today = date.fromisoformat(post("recommendations", {})["as_of"])
    chosen = [shared.recipes[name] | {"name": shared.recipes[name].get("name", name)}
              for name in spec["recipes"]]
    foods = dict.fromkeys([*(n for r in chosen for n in r["ingredients"]), *spec.get("also", ()),
                           *(row[0] for row in spec.get("stock", ())), *spec.get("used_up", ()),
                           *(row[0] for row in spec.get("quotes", ()))])
    ids = {}
    for name in foods:
        ids[name] = post("ingredients", {"name": name, "unit": shared.units[name]})["id"]
        for alias in shared.aliases.get(name, ()):
            post(f"ingredients/{ids[name]}/aliases", {"alias": alias})
    for recipe in chosen:
        extra = [spec["inject"][recipe["name"]]] if recipe["name"] in spec.get("inject", {}) else []
        post("recipes", {
            "name": recipe["name"], "servings": 1, "minutes": recipe["minutes"],
            "equipment": recipe["equipment"], "steps": [*recipe["steps"], *extra], "source": "考题菜谱",
            "cooking_methods": recipe.get("methods", []),
            "ingredients": [{"ingredient_id": ids[n], "quantity": str(q), "unit": shared.units[n]}
                            for n, q in recipe["ingredients"].items()]})
    views = {r["name"]: r for r in send(client, headers, "GET", "recipes")}

    def shelve(name, quantity, days=None, location="冷藏"):
        dated = {} if days is None else {"expires_on": (today + timedelta(days=days)).isoformat(),
                                         "expiry_source": "user"}
        return post("inventory", {"ingredient_id": ids[name], "quantity": str(quantity),
                                  "unit": shared.units[name], "location": location, **dated})

    records = []
    for name, servings, days_ago, *undone in spec.get("cooked", ()):
        for food, quantity in next(r for r in chosen if r["name"] == name)["ingredients"].items():
            shelve(food, quantity * servings)
        records.append(post("cooking", {"recipe_id": views[name]["id"], "servings": servings})["id"])
        if undone:
            post(f"cooking/{records[-1]}/undo", None)
        with client.app.state.sessions() as db:
            db.get(CookingRecord, records[-1]).created_at -= timedelta(days=days_ago)
            db.commit()
    for name in spec.get("used_up", ()):
        batch = shelve(name, 1)
        send(client, headers, "PATCH", f"inventory/{batch['id']}",
             {"quantity": "0", "expected_version": batch["version"]})
    for row in spec.get("stock", ()):
        shelve(*row)
    for name, package, price, days_ago in spec.get("quotes", ()):
        post("quotes", {"ingredient_id": ids[name], "package_quantity": str(package), "package_price": price,
                        "source": "菜市场", "observed_on": (today - timedelta(days=days_ago)).isoformat(),
                        "expected_version": 0})
    if spec.get("nutrition"):
        profile = send(client, headers, "GET", "nutrition/profile")
        send(client, headers, "PUT", "nutrition/profile", {
            "enabled": True, "template": "nrv", "focus": profile["focus"], "hide_energy": False,
            "remind_gap": False, "expected_version": profile["version"]})
        for slot, food, grams in spec.get("eaten", ()):
            post("meals", {"eaten_on": shanghai_now().date().isoformat(), "meal_slot": slot,
                           "source": {"type": "food", "reference_id": food, "grams": str(grams)}})
    return {"headers": headers, "today": today, "ids": ids, "recipes": views, "records": records}


class Kitchen:
    """What is true in one trial's kitchen, read through the same API the page uses."""

    def __init__(self, client, state):
        self.client, self.state = client, state
        self.today, self.recipes, self.records = state["today"], state["recipes"], state["records"]
        self.names = {value: key for key, value in state["ids"].items()}
        self.plans = {}

    def call(self, method, path, body=None):
        return send(self.client, self.state["headers"], method, path, body)

    def name(self, ingredient_id):
        return self.names[ingredient_id]

    def base(self, quantity, unit):
        return Decimal(str(quantity)) * (1000 if unit in ("kg", "l") else 1)

    def when(self, text):
        """@day:2 is the day after tomorrow, @next-year:03-01 that date next year."""
        kind, _, value = text.partition(":")
        if kind == "@day":
            return (self.today + timedelta(days=int(value))).isoformat()
        if kind == "@next-year":
            return f"{self.today.year + 1}-{value}"
        return text

    def plan(self, when):
        key = json.dumps(when, sort_keys=True)
        if key not in self.plans:
            result = self.call("POST", "recommendations", when)
            names = {r["id"]: name for name, r in self.recipes.items()}
            self.plans[key] = {
                "candidates": {c["recipe"]["name"]: c for c in result["candidates"]},
                "rejected": {names[r["recipe_id"]]: r["reasons"] for r in result["rejected"]}}
        return self.plans[key]

    def stock(self):
        totals = {}
        for row in self.call("GET", "inventory"):
            totals[row["name"]] = totals.get(row["name"], Decimal(0)) + Decimal(row["quantity"])
        return totals

    def targets(self):
        from app.services.meals import shanghai_now

        return self.call("GET", f"nutrition/days/{shanghai_now().date().isoformat()}")["targets"]

    def nutrient(self, key):
        row = next(t for t in self.targets() if t["key"] == key)
        return {"eaten": Decimal(row["amount"]), "left": Decimal(row["remaining"])}

    def shortfall(self):
        from app.services.recommendation_response import NUTRIENTS

        return [NUTRIENTS[t["key"]][0] for t in self.targets() if t["kind"] == "min" and t["status"] != "met"]

    def snapshot(self):
        return {path: self.call("GET", path) for path in (
            "inventory", "inventory/events", "cooking", "plans", "recipes", "quotes", "me/preferences")}
