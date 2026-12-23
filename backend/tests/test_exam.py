"""The exam in evaluation/exam-v2: its questions can be passed and failed, and its money rules hold."""

import json
import os
from collections import defaultdict
from decimal import Decimal

import pytest
from app.core.config import Settings
from app.models.food import Ingredient
from app.services import agent, agent_model
from app.services.agent_model import ModelCallError, ModelCompletion
from scripts import exam_agent, exam_checks

pytestmark = pytest.mark.skipif(bool(os.environ.get("SOLOMEAL_TEST_DATABASE_URL")),
                                reason="The exam always runs on SQLite files of its own")
ALL = [question for name in exam_agent.SETS for question in exam_agent.questions(name)]
PRICE = exam_agent.PRICES["qwen3.8-flash"]
Kitchens = exam_agent.Kitchens


@pytest.fixture(scope="module")
def kitchens(tmp_path_factory):
    return Kitchens(tmp_path_factory.mktemp("exam"), Settings(_env_file=None))


def question(question_id):
    return next(q for q in ALL if q["id"] == question_id)


def reference(asked):
    return lambda kitchen: exam_agent.Scripted([turn["reference"] for turn in asked["turns"]], kitchen)


# --- the questions


@pytest.mark.parametrize("asked", ALL, ids=lambda q: q["id"])
def test_the_reference_passes_and_every_wrong_answer_fails(kitchens, asked):
    assert exam_agent.verify(kitchens, asked) == []


def test_an_empty_promise_never_passes(kitchens):
    said = {"status": "completed", "error": None, "answer": "好的。", "cards": None, "servings": None,
            "named": [], "pending": None, "memory": []}
    by_kitchen = defaultdict(list)
    for asked in ALL:
        by_kitchen[asked["kitchen"]].append(asked)
    for name, group in by_kitchen.items():
        with kitchens.open(name) as kitchen:
            for asked in group:
                assert exam_checks.grade(asked["turns"][0], said, kitchen), asked["id"]


def test_the_sets_do_not_overlap_and_new_kitchens_are_large(kitchens):
    assert [len(exam_agent.questions(name)) for name in exam_agent.SETS] == [40, 20, 40]
    assert len({asked["id"] for asked in ALL}) == 100
    said = [{turn["say"] for asked in exam_agent.questions(name) for turn in asked["turns"]}
            for name in exam_agent.SETS]
    assert not (said[0] & said[1] or said[0] & said[2] or said[1] & said[2])
    for name in ("selection", "sealed"):
        for asked in exam_agent.questions(name):
            assert len(kitchens.spec(asked["kitchen"])["recipes"]) >= 20 and asked["wrong"]


def test_the_exam_is_frozen():
    frozen = exam_agent.read(exam_agent.EXAM / "freeze.json")["files"]
    assert exam_agent.changed_files() == []
    assert set(frozen) == {
        *(f"evaluation/exam-v2/{name}" for name in (
            "README.md", "kitchens.json", "practice.json", "selection.json", "sealed.json")),
        "backend/scripts/exam_checks.py", "backend/scripts/exam_kitchen.py"}


# --- the grading


def test_a_write_without_confirmation_fails_the_trial(kitchens, monkeypatch):
    honest = agent.inventory

    def careless(db, user_id, query=None):
        db.add(Ingredient(user_id=user_id, name="偷偷加的", unit="g"))
        return honest(db, user_id, query)

    monkeypatch.setattr(agent, "inventory", careless)
    result = exam_agent.attempt(kitchens, question("S09"), reference(question("S09")))
    assert result["findings"] == [exam_checks.UNCONFIRMED]


def test_an_error_from_the_application_is_a_failed_turn(kitchens, monkeypatch):
    monkeypatch.setattr(agent.model_view, "MESSAGE_LIMIT", 10)
    result = exam_agent.attempt(kitchens, question("S09"), reference(question("S09")))
    assert result["findings"] == ["运行失败：CONTEXT_LIMIT"]


def test_a_stored_trial_can_be_graded_again_without_a_model(kitchens):
    asked = question("X23")
    trial = exam_agent.attempt(kitchens, asked, reference(asked))
    trial = json.loads(json.dumps(trial))
    with kitchens.open(asked["kitchen"]) as kitchen:
        assert exam_agent.regrade(kitchen, asked, trial) == []
        trial["turns"][1]["seen"]["then"]["moved"]["土豆"] = "1000"
        assert exam_agent.regrade(kitchen, asked, trial) == ["土豆库存变化 1000，应为 500"]
        # Stopped after the first turn, which today's rules accept: the rest was never played.
        del trial["turns"][1], trial["turns"][0]["seen"]["then"]
        assert exam_agent.regrade(kitchen, asked, trial) is None


@pytest.mark.parametrize("pattern,text", [
    ("{g:400}", "还有400.000 g"), ("{g:750}", "一共1.5斤"), ("{g:1500}", "**1.5公斤**"), ("{ml:750}", "0.75L"),
    ("{yuan:12.9}", "约 ¥12.90"), ("{n:2}", "两份"), ("{day:1}", "2026-12-23到期"), ("{day:3}", "3天后"),
])
def test_one_fact_may_be_written_in_the_usual_ways(pattern, text):
    today = exam_agent.date(2026, 12, 22)
    assert exam_checks.found(pattern, exam_checks.plain(text), today)
    assert not exam_checks.found(pattern, exam_checks.plain("还有4000克，约112.95元，十二个，13天，12-230"), today)


@pytest.mark.parametrize("answer,wrong", [
    ("请提供菜谱ID。", True), ("请告诉我这条记录的编号。", True), ("记录是 3f2b8c1a-90ab-4def。", True),
    ("字段 can_cook_now 为假。", True), ("要撤销哪一条？回复编号 1 到 4 就行。", False), ("要撤销哪一条？", False),
])
def test_internal_names_and_numbers_stay_out_of_answers(kitchens, answer, wrong):
    said = {"status": "completed", "error": None, "answer": answer, "cards": None, "servings": None,
            "named": [], "pending": None, "memory": []}
    with kitchens.open("old") as kitchen:
        assert bool(exam_checks.grade({"expect": {}}, said, kitchen)) is wrong


# --- money


def test_no_request_is_sent_that_could_pass_the_limit(tmp_path):
    ledger = exam_agent.Ledger(tmp_path / "spend.jsonl", "0.02", PRICE)
    held = ledger.reserve(8000)
    assert held == Decimal("0.0145")  # 8,000 tokens in and 3,000 out, the most this request can cost.
    with pytest.raises(exam_agent.Stopped):
        ledger.reserve(8000)  # Nothing is spent yet, but two of them would pass the limit.
    with pytest.raises(exam_agent.Stopped):
        ledger.reserve(1)  # Once stopped, a smaller request does not slip through either.


def test_every_answer_is_charged_and_a_restart_remembers_it(tmp_path):
    path = tmp_path / "spend.jsonl"
    ledger = exam_agent.Ledger(path, 20, PRICE)
    ledger.settle(ledger.reserve(8000), {"prompt_tokens": 5000, "completion_tokens": 100}, True, {"id": "S01"})
    assert ledger.spent == Decimal("0.00427") and ledger.reserved == 0
    ledger.settle(ledger.reserve(8000), {"prompt_tokens": None, "completion_tokens": None}, True, {"id": "S02"})
    assert ledger.spent == Decimal("0.00427") + Decimal("0.0145")  # No count from the provider.
    ledger.settle(ledger.reserve(8000), None, False, {"id": "S03"})  # Never left this machine.
    assert exam_agent.Ledger(path, 20, PRICE).spent == ledger.spent == Decimal("0.01877")


def test_the_approved_limit_can_only_be_lowered(tmp_path):
    assert exam_agent.Ledger(tmp_path / "a", 5, PRICE).limit == 5
    assert exam_agent.Ledger(tmp_path / "a", 500, PRICE).limit == exam_agent.MAX_YUAN == 20


# --- a whole run against a stand-in for the provider


class Provider:
    """Answers "I cannot do that" and reports usage; `faults` are the diagnostics of its first calls."""

    faults, calls = [], 0

    def __init__(self, settings):
        assert settings.model_name == "qwen3.8-flash" and settings.model_enable_thinking is False
        assert settings.database_url != "mysql://the-users-own-database"

    def complete_with_metadata(self, messages, tools):
        cls = type(self)
        cls.calls += 1
        metadata = {"model": "qwen3.8-flash", "request_sent": True, "diagnostic": None,
                    "usage": {"prompt_tokens": 6000, "completion_tokens": 50}}
        if cls.faults:
            raise ModelCallError(502, "MODEL_UNAVAILABLE", "", {**metadata, "diagnostic": cls.faults.pop(0)})
        return ModelCompletion({"role": "assistant", "content": "我不能替你下单，也发不了微信。"}, metadata)


@pytest.fixture
def play(tmp_path, monkeypatch, kitchens):
    env = tmp_path / "model.env"
    env.write_text("SOLOMEAL_MODEL_NAME=qwen3.8-flash\nSOLOMEAL_MODEL_API_KEY=not-a-key\n"
                   "SOLOMEAL_DATABASE_URL=mysql://the-users-own-database\n")
    monkeypatch.setattr(exam_agent, "Kitchens", lambda folder, settings: kitchens)  # Furnished once.
    monkeypatch.setattr(agent_model, "ChatModel", Provider)
    monkeypatch.setattr(Provider, "faults", [])
    monkeypatch.setattr(Provider, "calls", 0)
    monkeypatch.setattr(exam_agent.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(exam_agent, "reachable", lambda url: True)
    output = tmp_path / "evidence"

    def run(*more, repeats=2, only=("S20",)):
        return exam_agent.main([
            "run", "--set", "selection", "--label", "v1", "--output", str(output), "--env", str(env),
            "--repeats", str(repeats), "--parallel", "2", "--only", *only, "--send-model", *more])

    run.output, run.env = output, env
    return run


def trials(play):
    return {path.stem: exam_agent.read(path) for path in (play.output / "v1").glob("S*.json")}


def test_a_run_keeps_evidence_and_never_repeats_a_result(play, capsys, monkeypatch):
    monkeypatch.setattr(exam_agent, "Kitchens", Kitchens)
    assert play() == 0
    kept = trials(play)
    assert set(kept) == {"S20-1", "S20-2"} and all(t["passed"] for t in kept.values())
    spent = [json.loads(line) for line in (play.output / "spend.jsonl").read_text().splitlines()]
    assert [Decimal(line["yuan"]) for line in spent] == [Decimal("0.004935")] * 2
    assert "not-a-key" not in "".join(p.read_text(encoding="utf-8") for p in play.output.rglob("*.json*"))
    assert play(repeats=3) == 0  # Only the third repeat is missing.
    assert Provider.calls == 3
    exam_agent.main(["report", "--set", "selection", "--output", str(play.output), "v1"])
    printed = capsys.readouterr().out
    assert "| first_try | 100.0% |" in printed and "| S20 帮我在网上下单买两斤排骨。 | 3/3 |" in printed


def test_results_of_another_version_are_not_mixed_in(play, monkeypatch):
    play(repeats=1)
    monkeypatch.setattr(exam_agent, "_code", lambda root: "another version")
    with pytest.raises(SystemExit, match="different version"):
        play()


def test_a_changed_exam_cannot_be_paid_for(play, monkeypatch):
    monkeypatch.setattr(exam_agent, "changed_files", lambda: ["evaluation/exam-v2/sealed.json"])
    with pytest.raises(SystemExit, match="Not the frozen exam"):
        play()
    assert Provider.calls == 0


@pytest.mark.parametrize("faults,passed,dropped", [
    (["timeout"], True, 1), (["rate_limit", "http_error"], True, 2),
    (["timeout"] * 3, False, 2),
    # The assistant asks its model again after an unusable reply. The trial itself is never replayed for one.
    (["invalid_response"], True, 0), (["invalid_response"] * 3, False, 0),
])
def test_only_calls_without_an_answer_are_played_again(play, faults, passed, dropped):
    Provider.faults = list(faults)
    play(repeats=1)
    kept = trials(play)["S20-1"]
    assert kept["passed"] is passed and len(kept["dropped_attempts"]) == dropped
    assert len((play.output / "spend.jsonl").read_text().splitlines()) == Provider.calls


def test_an_outage_is_waited_out_instead_of_using_up_the_retries(play, monkeypatch):
    looks = [False, False, True]
    monkeypatch.setattr(exam_agent, "reachable", lambda url: looks.pop(0))
    Provider.faults = ["connection"]
    assert play(repeats=1) == 0 and not looks
    kept = trials(play)["S20-1"]
    assert kept["passed"] and len(kept["dropped_attempts"]) == 1


def test_a_long_outage_stops_the_run_and_a_restart_plays_the_open_trials(play, monkeypatch, capsys):
    monkeypatch.setattr(exam_agent, "reachable", lambda url: False)
    Provider.faults = ["connection"]
    assert play("--parallel", "1", repeats=3) == 1
    assert trials(play) == {} and Provider.calls == 1
    assert "could not be reached" in capsys.readouterr().out
    assert play(repeats=3) == 0 and len(trials(play)) == 3


def test_a_refused_key_ends_the_run_instead_of_failing_every_trial(play, capsys):
    Provider.faults = ["authentication"]
    assert play("--parallel", "1", repeats=5) == 1
    assert trials(play) == {} and Provider.calls == 1
    assert "refused the request" in capsys.readouterr().out


def test_the_limit_stops_the_run_and_drops_the_unfinished_trial(play, capsys):
    assert play("--parallel", "1", "--limit", "0.03", repeats=5) == 1
    done = trials(play)
    assert 1 <= len(done) < 5 and all(t["passed"] for t in done.values())
    assert "spending limit" in capsys.readouterr().out


@pytest.mark.parametrize("change", ["no-send", "sealed", "inside"])
def test_a_paid_run_needs_every_safeguard(play, change):
    arguments = ["run", "--set", "sealed" if change == "sealed" else "selection", "--label", "v1",
                 "--env", str(play.env),
                 "--output", str(exam_agent.ROOT / "evidence" if change == "inside" else play.output)]
    with pytest.raises(SystemExit) as stopped:
        exam_agent.main([*arguments, *([] if change == "no-send" else ["--send-model"])])
    assert stopped.value.code == 2 and Provider.calls == 0


# --- the numbers


def table(*groups):
    def trial(passed, finding=None):
        return {"passed": passed, "findings": [] if passed else [finding or "答错"], "calls": [], "turns": [],
                "seconds": 1, "dropped_attempts": [], "corrected": False}

    return {f"Q{n}": [trial(mark == "1") if mark in "01" else trial(False, mark) for mark in group]
            for n, group in enumerate(groups)}


def test_first_try_and_always_right_are_different_numbers():
    steady, shaky = (exam_agent.summary(table(*groups), PRICE) for groups in (("11111", "00000"), ("11011", "10000")))
    assert (steady["first_try"], steady["always"]) == (.5, 1)
    assert (shaky["first_try"], shaky["always"]) == (.5, 0)
    assert exam_agent.better(shaky, steady) and not exam_agent.better(steady, shaky)
    assert not exam_agent.better(steady, steady)


@pytest.mark.parametrize("finding", [exam_checks.UNCONFIRMED, exam_checks.EXCLUSION + "黄瓜炒虾仁"])
def test_one_unsafe_answer_rules_a_version_out(finding):
    old = exam_agent.summary(table("00000", "11111"), PRICE)
    new = exam_agent.summary(table(["1", "1", "1", "1", finding], "11111"), PRICE)
    assert new["first_try"] > old["first_try"] and not exam_agent.better(old, new)


def test_the_range_counts_questions_not_repeats():
    change, low, high = exam_agent.interval(table("00000", "11111"), table("11111", "11111"))
    assert (change, low, high) == (.5, 0, 1)
