import json
from uuid import uuid4

import pytest
from app.services.agent import dispatch
from test_agent import action, call, step
from test_identity import account, auth
from test_planning import setup

FAKE_QUOTE = {"ingredient_id": "11111111-1111-1111-1111-111111111111", "package_quantity": "100",
              "package_price": "3", "source": "shop", "observed_on": "2026-01-01"}


@pytest.mark.parametrize("name,args", [
    ("prepare_inventory", {"ingredient_id": "rice", "quantity": "125", "unit": "g"}),
    ("prepare_cooking", {"recipe_id": "rice", "servings": 2}),
    ("prepare_undo", {"cooking_id": "yesterday"}),
    ("propose_plan", {"recipe_id": "rice"}),
    ("estimate_purchase", {"ingredient_id": "rice", "quantity": "190", "unit": "g"}),
])
def test_an_id_the_model_makes_up_is_refused_and_it_is_told_to_use_names(name, args):
    result, pending = dispatch(None, "unused", name, args)
    assert pending is None
    error = result["error"]
    assert error["code"] == "INVALID_TOOL_ARGUMENTS"
    assert "不填编号" in error["why"] and "名字" in error["why"]
    assert "rice" not in json.dumps(error) and "yesterday" not in json.dumps(error)


@pytest.mark.parametrize("name,args", [
    ("recommend_meal", {"quotes": [FAKE_QUOTE]}),
    ("propose_plan", {"recipe_id": FAKE_QUOTE["ingredient_id"], "constraints": {"quotes": [FAKE_QUOTE]}}),
])
def test_price_facts_are_not_model_input(name, args):
    result, pending = dispatch(None, "unused", name, args)
    assert pending is None
    error = result["error"]
    assert error["code"] == "INVALID_TOOL_ARGUMENTS"
    assert [e["type"] for e in error["fields"]] == ["extra_forbidden"]
    assert error["fields"][0]["location"][-1] == "unknown_field"
    assert "2026-01-01" not in json.dumps(error) and "shop" not in json.dumps(error)


def test_a_refused_quantity_is_not_repeated():
    result, pending = dispatch(None, "unused", "prepare_inventory", {
        "ingredient_id": str(uuid4()), "quantity": "a little", "unit": "g"})
    assert pending is None and result["error"]["code"] == "INVALID_TOOL_ARGUMENTS"
    assert "a little" not in json.dumps(result)


@pytest.mark.parametrize("target", ["invalid", "missing", "foreign"])
def test_lookup_after_a_made_up_id_never_writes_or_leaks_another_owner(client, target):
    h, item, _ = setup(client)
    _, token = account(client, "foreign_recovery")
    other = auth(token)
    foreign = client.post("/api/v1/ingredients", headers=other,
                          json={"name": "private ingredient", "unit": "g"}).json()["id"]
    identifier = {"invalid": "rice", "missing": str(uuid4()), "foreign": foreign}[target]

    class Recovering:
        def complete(self, messages, tools):
            results = [m["content"] for m in messages if m["role"] == "tool"]
            if not results:
                return call("prepare_inventory", {"ingredient_id": identifier,
                                                  "quantity": "125", "unit": "g"})
            if len(results) == 1:
                assert "填名字" in json.loads(results[0])["error"]
                return call("get_inventory", {})
            # The lookup names this kitchen's own foods, and no id of anybody's.
            assert json.loads(results[1]) == {"库存": "全都没有库存", "没有库存的食材": ["rice"]}
            return call("prepare_inventory", {"foods": [{"food": "rice", "amount": "125", "unit": "克"}]})

    client.app.state.agent_model = Recovering()
    created = client.post("/api/v1/agent/runs", headers={**h, "Idempotency-Key": "recovery-create-01"},
                          json={"message": "买了rice 125克，帮我入库"})
    rid = created.json()["id"]
    failed = step(client, h, rid)
    assert failed["status"] == "ready" and failed["pending"] == {}
    assert failed["events"][0]["arguments"] == {}
    assert "private ingredient" not in json.dumps(failed)
    assert step(client, h, rid)["status"] == "ready"
    preview = step(client, h, rid)
    assert preview["status"] == "awaiting_confirmation"
    assert preview["pending"]["request"]["ingredient_id"] == item
    assert preview["pending"]["preview"]["quantity"] == "125"
    assert action(client, h, rid, "cancel").json()["status"] == "cancelled"
    assert action(client, h, rid, "approve").status_code == 409
    assert client.get("/api/v1/inventory", headers=h).json() == []
    assert client.get("/api/v1/inventory", headers=other).json() == []
