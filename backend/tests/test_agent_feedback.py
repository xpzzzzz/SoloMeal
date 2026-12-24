"""An answer can be marked as wrong and exported; conversations are listed by when they were used."""

from app.commands.export_wrong_answers import wrong_answers
from test_agent import Scripted, call, step
from test_agent_sessions import create
from test_identity import account, auth
from test_planning import setup


def mark(client, h, run_id, **body):
    return client.post(f"/api/v1/agent/runs/{run_id}/feedback", headers=h, json=body)


def test_a_wrong_answer_is_marked_exported_and_can_be_taken_back(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = Scripted(call("get_inventory", {}), {"content": "鸡蛋一共8个。"})
    run = create(client, h, message="鸡蛋还剩几个？").json()
    assert run["wrong_note"] is None
    assert mark(client, h, run["id"], wrong=True).json()["error"]["code"] == "RUN_BUSY"
    step(client, h, run["id"])
    done = step(client, h, run["id"])

    marked = mark(client, h, run["id"], wrong=True, note=" 其实有10个 ")
    assert marked.status_code == 200 and marked.json()["wrong_note"] == "其实有10个"
    # Only the mark changed: the page keeps showing the answer, and the run keeps its place.
    assert {**marked.json(), "wrong_note": None} == done
    with client.app.state.sessions() as db:
        [row] = wrong_answers(db)
    assert (row["said"], row["answer"], row["what_is_wrong"]) == ("鸡蛋还剩几个？", "鸡蛋一共8个。", "其实有10个")
    assert [s["tool"] for s in row["steps"]] == ["get_inventory"] and "batches" in row["steps"][0]["result"]

    assert mark(client, h, run["id"], wrong=True).json()["wrong_note"] == ""  # Marked, without a reason.
    assert mark(client, h, run["id"], wrong=False).json()["wrong_note"] is None
    with client.app.state.sessions() as db:
        assert list(wrong_answers(db)) == []


def test_only_the_owner_marks_an_answer(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = Scripted({"content": "好的。"})
    run = create(client, h).json()
    step(client, h, run["id"])
    other = auth(account(client, "someone_else")[1])
    assert mark(client, other, run["id"], wrong=True).status_code == 404
    assert mark(client, h, run["id"], wrong=True, note="长" * 501).status_code == 422
    assert client.get(f"/api/v1/agent/runs/{run['id']}", headers=h).json()["wrong_note"] is None


def test_the_conversation_used_last_is_listed_first(client):
    h, _, _ = setup(client)
    client.app.state.agent_model = Scripted(*[{"content": "好的。"} for _ in range(5)])
    runs = []
    for n in range(4):
        runs.append(create(client, h, key=f"conversation-{n:02}", message=f"第{n}个对话").json())
        step(client, h, runs[-1]["id"])

    def titles():
        return [s["title"] for s in client.get("/api/v1/agent/sessions", headers=h).json()]

    assert titles() == ["第3个对话", "第2个对话", "第1个对话", "第0个对话"]
    first = client.get("/api/v1/agent/sessions/" + runs[0]["session_id"], headers=h).json()
    more = create(client, h, key="conversation-again", message="接着说", session_id=first["id"],
                  expected_session_version=first["version"])
    assert more.status_code == 201, more.text
    assert titles() == ["第0个对话", "第3个对话", "第2个对话", "第1个对话"]


def test_the_page_is_told_whether_there_is_a_memory_service(client):
    h, _, _ = setup(client)
    assert client.get("/api/v1/agent/capabilities", headers=h).json() == {
        "model_enabled": False, "memory_enabled": False}
