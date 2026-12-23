"""Every run keeps which model and prompt answered it and what that cost, failures included."""

import httpx
import pytest
from alembic import command
from alembic.config import Config
from app.models.agent import AgentRun
from app.services.agent import PROMPT_VERSION
from app.services.agent_model import ChatModel
from sqlalchemy import text
from test_agent import Scripted, action, call, create, step
from test_model_transport import settings
from test_planning import setup


def answering(*bodies):
    """The real transport against a local mock that replies with each body in turn."""
    queue = list(bodies)
    return ChatModel(settings(), transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=queue.pop(0))))


def reply(message, prompt, completion):
    return {"choices": [{"message": message}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion}}


def test_tokens_of_every_step_add_up_and_name_the_model(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = answering(
        reply(call("get_inventory", {}), 1200, 30), reply({"content": "库存是空的。"}, 1500, 20))
    rid = create(client, h)
    before = client.get(f"/api/v1/agent/runs/{rid}", headers=h).json()["usage"]
    assert before == {"model": "", "prompt_version": "", "prompt_tokens": 0, "completion_tokens": 0}
    assert step(client, h, rid)["usage"]["prompt_tokens"] == 1200
    assert step(client, h, rid)["usage"] == {
        "model": settings().model_name, "prompt_version": PROMPT_VERSION,
        "prompt_tokens": 2700, "completion_tokens": 50}


@pytest.mark.parametrize("message", [
    {"content": "", "tool_calls": None},                                       # nothing usable
    {"content": None, "tool_calls": [{"id": "1"}, {"id": "2"}]},               # two calls at once
])
def test_a_reply_that_cannot_be_used_still_counts(client, message):
    h, _, _ = setup(client)
    client.app.state.agent_model = answering(reply(message, 900, 5), reply({"content": "好的"}, 1000, 4))
    rid = create(client, h)
    # The run asks again by itself; the user is not made to press retry for a formatting mistake.
    held = step(client, h, rid)
    assert held["status"] == "ready" and held["usage"]["prompt_tokens"] == 900
    assert held["events"][0]["result"]["error"]["code"] == "INVALID_RESPONSE"
    done = step(client, h, rid)
    assert done["status"] == "completed" and done["result"] == {"message": "好的"}
    assert (done["usage"]["prompt_tokens"], done["usage"]["completion_tokens"]) == (1900, 9)


def test_a_model_that_never_answers_in_the_right_form_fails_the_run_at_last(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = answering(
        *[reply({"content": "", "tool_calls": None}, 900, 5)] * 3, reply({"content": "好的"}, 1000, 4))
    rid = create(client, h)
    assert [step(client, h, rid)["status"] for _ in range(3)] == ["ready", "ready", "failed"]
    assert action(client, h, rid, "retry").status_code == 200
    done = step(client, h, rid)
    assert done["status"] == "completed" and done["usage"]["prompt_tokens"] == 3700


def test_a_reply_that_arrives_after_cancelling_is_still_paid_for(client):
    h, _, _ = setup(client)
    rid = create(client, h)

    class Late(ChatModel):
        def complete_with_metadata(self, messages, tools):
            assert action(client, h, rid, "cancel").status_code == 200
            return super().complete_with_metadata(messages, tools)

    client.app.state.agent_model = Late(settings(), transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=reply({"content": "晚到的回答"}, 700, 8))))
    late = step(client, h, rid)
    assert late["status"] == "cancelled" and late["result"] == {}
    assert late["usage"]["prompt_tokens"] == 700


def test_scripted_models_leave_the_cost_empty(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = Scripted({"content": "好的"})
    done = step(client, h, create(client, h))
    assert done["usage"] == {"model": "", "prompt_version": PROMPT_VERSION,
                             "prompt_tokens": 0, "completion_tokens": 0}


def test_migration_keeps_older_runs_readable(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = Scripted({"content": "旧回答"})
    rid = create(client, h)
    step(client, h, rid)
    from pathlib import Path
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    client.app.state.engine.dispose()
    command.downgrade(config, "a3d6f0c8b214")
    with client.app.state.engine.connect() as connection:
        assert connection.execute(text("SELECT status FROM agent_runs")).scalar() == "completed"
    client.app.state.engine.dispose()
    command.upgrade(config, "head")
    restored = client.get(f"/api/v1/agent/runs/{rid}", headers=h).json()
    assert restored["result"] == {"message": "旧回答"}
    assert restored["usage"] == {"model": "", "prompt_version": "", "prompt_tokens": 0, "completion_tokens": 0}
    with client.app.state.sessions() as db:
        assert db.get(AgentRun, rid).prompt_tokens == 0
