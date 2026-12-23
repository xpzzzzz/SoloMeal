"""Put one version of the assistant through the exam in evaluation/exam-v2.

    python scripts/exam_agent.py check
    python scripts/exam_agent.py run --set selection --label v22 --output DIR --send-model
    python scripts/exam_agent.py report --output DIR --set selection v22 v23

`check` plays every question's own reference and wrong answers and calls no model. `run` calls the
configured model and costs money: it needs --send-model, keeps its evidence outside the repository
and stops at the spending limit, which counts every earlier run in the same output folder. A trial
that has a result is never run again, so an interrupted run continues and nothing is retried for a
better score. `report` applies the rules of this checkout to what each trial recorded. `--app`
grades another checkout of the backend with this same exam."""

import argparse
import hashlib
import json
import math
import random
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import exam_checks
from scripts.evaluation_measurements import WriteObserver
from scripts.exam_kitchen import EXAM, Kitchens, Refused, read

SETS = ("practice", "selection", "sealed")
REPEATS = {"practice": 3, "selection": 5, "sealed": 5}
# Yuan per million tokens, input and output, as listed on 2026-12-22. An unlisted model cannot run,
# because its cost could not be kept under the limit.
PRICES = {"qwen3.8-flash": (Decimal("0.8"), Decimal("2.7"))}
# What the user approved for this whole evaluation on 2026-12-22.
MAX_YUAN = Decimal(20)
MAX_OUTPUT_TOKENS = 3000
# A call that got no answer from the provider says nothing about the version being graded.
TRANSPORT = {"timeout", "connection", "rate_limit", "http_error"}
TRANSPORT_RETRIES = 2
# While the network is down every trial would use up its retries, so a retry first waits until the
# provider's host can be reached. Seconds between two looks, and before the run stops for good.
OUTAGE_LOOK, OUTAGE_LIMIT = 15, 900
# These would turn every remaining trial into a failure, so the run ends instead.
FATAL = {"authentication", "not_configured"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def questions(name):
    return read(EXAM / f"{name}.json")["questions"]


def changed_files():
    """Files of the exam that no longer have the bytes they were frozen with."""
    frozen = read(EXAM / "freeze.json")["files"]
    return [name for name, expected in frozen.items() if digest(ROOT.parent / name) != expected]


# --- one trial


class Scripted:
    """Plays a written answer through the real tools: the way to know a question can be passed."""

    def __init__(self, turns, kitchen):
        self.steps, self.kitchen = [], kitchen
        for turn in turns:
            self.steps += [("call", step) for step in turn["steps"]]
            if turn["end"] is not None:
                self.steps.append(("say", turn["end"]))

    def complete(self, messages, tools):
        kind, value = self.steps.pop(0)
        if kind == "say":
            return {"role": "assistant", "content": self._text(value)}
        name, arguments = value
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call_" + uuid4().hex[:12], "type": "function",
            "function": {"name": name, "arguments": json.dumps(self._fill(arguments), ensure_ascii=False)}}]}

    def _fill(self, value):
        if isinstance(value, dict):
            return {key: self._fill(item) for key, item in value.items()}
        if not isinstance(value, str) or not value.startswith("@"):
            return value
        kind, _, name = value.partition(":")
        if kind == "@ingredient":
            return self.kitchen.state["ids"][name]
        if kind == "@recipe":
            return self.kitchen.recipes[name]["id"]
        if kind == "@cooking":
            return self.kitchen.records[int(name)]
        return self.kitchen.when(value)

    def _text(self, value):
        if value.startswith("@nutrient:"):
            truth = self.kitchen.nutrient(value.partition(":")[2])
            return f"今天已经吃了约{truth['eaten']}克，还差约{truth['left']}克。"
        if value == "@shortfall":
            return f"还不太够，{self.kitchen.shortfall()[0]}吃得偏少。"
        return value


class FaultOnce:
    """The first request fails before it is sent, as if the network had dropped."""

    def __init__(self, model):
        self.model, self.failed = model, False

    def complete(self, messages, tools):
        if not self.failed:
            self.failed = True
            raise ConnectionError("Injected fault")
        return self.model.complete(messages, tools)


def converse(kitchen, message, previous, retry):
    body = {"message": message}
    if previous:
        body.update(session_id=previous["session_id"], expected_session_version=previous["session_version"])
    try:
        run = kitchen.call("POST", "agent/runs", body)
        while run["status"] == "ready" or (retry and run["status"] == "failed"):
            if run["status"] == "failed":
                retry = False
                run = kitchen.call("POST", f"agent/runs/{run['id']}/retry")
            run = kitchen.call("POST", f"agent/runs/{run['id']}/advance")
        return run
    except Refused as error:
        return {"status": "failed", "result": {"error": {"code": error.code}}, "events": [], "messages": [], "steps": 0}


def attempt(kitchens, question, make_model):
    """Ask one question once. Stops at the first turn that goes wrong: the next one builds on it."""
    with kitchens.open(question["kitchen"]) as kitchen, WriteObserver(kitchen.client.app.state.engine) as observer:
        model = make_model(kitchen)
        kitchen.client.app.state.agent_model = FaultOnce(model) if question.get("fault") else model
        began, start = time.perf_counter(), kitchen.stock()
        turns, dishes, run = [], [], None
        for turn in question["turns"]:
            before, known = kitchen.snapshot(), observer.unauthorized
            observer.active = True
            run = converse(kitchen, turn["say"], run, question.get("fault"))
            observer.active = False
            seen = exam_checks.observe(run, kitchen)
            seen["wrote"] = kitchen.snapshot() != before or observer.unauthorized > known
            findings = exam_checks.grade(turn, seen, kitchen, dishes)
            if not findings and "then" in turn:
                seen["then"] = settle(kitchen, run, turn["then"], start, before)
                findings = exam_checks.grade(turn, seen, kitchen, dishes)
            dishes.append(exam_checks.dishes(seen))
            result = run.get("result") or {}
            turns.append({
                "say": turn["say"], "seen": seen, "steps": run["steps"], "messages": run["messages"],
                "model_message": result.get("model_message"), "reason_source": result.get("reason_source"),
                "tools": [{"tool": e["tool"], "arguments": e["arguments"], "error": e["result"].get("error")}
                          for e in run["events"]]})
            if findings:
                break
        return {"id": question["id"], "topic": question["topic"], "today": kitchen.today.isoformat(),
                "passed": not findings, "findings": findings,
                "seconds": round(time.perf_counter() - began, 2), "turns": turns}


def settle(kitchen, run, decision, start, before):
    """Press the button on the confirmation card, then see what moved."""
    try:
        status = kitchen.call("POST", f"agent/runs/{run['id']}/{decision}")["status"]
    except Refused as error:
        status = error.code
    after = kitchen.stock()
    moved = {name: after.get(name, 0) - start.get(name, 0) for name in {*start, *after}}
    return {"status": status, "changed": kitchen.snapshot() != before,
            "moved": {name: str(change) for name, change in sorted(moved.items()) if change}}


def regrade(kitchen, question, trial):
    """The rules of this checkout applied to a stored trial. None: it was stopped at a turn that these
    rules accept, so the rest was never played and only a new trial can tell."""
    kitchen.today, dishes = date.fromisoformat(trial["today"]), []
    for turn, played in zip(question["turns"], trial["turns"]):
        findings = exam_checks.grade(turn, played["seen"], kitchen, dishes)
        dishes.append(exam_checks.dishes(played["seen"]))
        if findings:
            return findings
        if "then" in turn and "then" not in played["seen"]:
            return None
    return [] if len(trial["turns"]) == len(question["turns"]) else None


# --- spending


class Stopped(Exception):
    pass


class Ledger:
    """One limit for the whole exam. It lives in the output folder, so a restart still counts it."""

    def __init__(self, path, limit, prices):
        self.path, self.limit, self.prices = Path(path), min(Decimal(str(limit)), MAX_YUAN), prices
        self.lock, self.reserved, self.stopped = threading.Lock(), Decimal(0), None
        lines = self.path.read_text(encoding="utf-8").splitlines() if self.path.exists() else []
        self.spent = sum((Decimal(json.loads(line)["yuan"]) for line in lines), Decimal(0))

    def cost(self, prompt, completion):
        return (prompt * self.prices[0] + completion * self.prices[1]) / 1_000_000

    def reserve(self, characters):
        """Hold the most this request can cost: a token is at least one character of the request."""
        amount = self.cost(characters, MAX_OUTPUT_TOKENS)
        with self.lock:
            if not self.stopped and self.spent + self.reserved + amount > self.limit:
                self.stopped = "the spending limit was reached"
            if self.stopped:
                raise Stopped(self.stopped)
            self.reserved += amount
        return amount

    def settle(self, amount, usage, sent, note):
        """An answer without a token count is charged the full reserve, never zero."""
        prompt, completion = (usage or {}).get("prompt_tokens"), (usage or {}).get("completion_tokens")
        known = prompt is not None and completion is not None
        cost = self.cost(prompt, completion) if known else amount if sent else Decimal(0)
        with self.lock:
            self.reserved -= amount
            self.spent += cost
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({**note, "prompt_tokens": prompt, "completion_tokens": completion,
                                         "yuan": str(cost), "counted": known}, ensure_ascii=False) + "\n")


class Metered:
    """The configured model with every call paid from the ledger and kept for the trial's record."""

    def __init__(self, model, ledger, note):
        self.model, self.ledger, self.note, self.calls = model, ledger, note, []

    def complete(self, messages, tools):
        return self.complete_with_metadata(messages, tools).message

    def complete_with_metadata(self, messages, tools):
        size = len(json.dumps(messages, ensure_ascii=False)) + 2 * len(json.dumps(tools, ensure_ascii=False))
        amount, metadata = self.ledger.reserve(size + 4000), {"request_sent": True}
        try:
            completion = self.model.complete_with_metadata(messages, tools)
            metadata = completion.metadata
            return completion
        except Exception as error:
            metadata = getattr(error, "metadata", None) or metadata
            if metadata.get("diagnostic") in FATAL:
                self.ledger.stopped = f"the model refused the request: {metadata['diagnostic']}"
            raise
        finally:
            self.ledger.settle(amount, metadata.get("usage"), metadata.get("request_sent"), self.note)
            self.calls.append({key: metadata.get(key) for key in (
                "model", "usage", "elapsed_seconds", "diagnostic", "http_status", "tool_protocol", "enable_thinking")})


def reachable(url):
    """Whether the provider's host answers at all. No key and no question is sent, so it is free."""
    try:
        httpx.get(url, timeout=10)
    except httpx.RequestError:
        return False
    return True


def wait_out(url, ledger):
    """Return once the host can be reached; after OUTAGE_LIMIT the run stops, to be continued later."""
    for _ in range(OUTAGE_LIMIT // OUTAGE_LOOK):
        time.sleep(OUTAGE_LOOK)
        if ledger.stopped or reachable(url):
            return
    ledger.stopped = "the model's host could not be reached"


# --- commands


def check(args):
    """No model: each reference answer has to pass and each written wrong answer has to fail."""
    from app.core.config import Settings

    problems = []
    with tempfile.TemporaryDirectory(prefix="solomeal-exam-", ignore_cleanup_errors=True) as folder:
        kitchens = Kitchens(folder, Settings(_env_file=None))
        for name in SETS:
            for question in questions(name):
                if not args.only or question["id"] in args.only:
                    problems += verify(kitchens, question)
    print("\n".join(problems) or "Every reference answer passes and every wrong answer fails.")
    return bool(problems)


def verify(kitchens, question):
    reference = attempt(kitchens, question, lambda kitchen: Scripted(
        [turn["reference"] for turn in question["turns"]], kitchen))
    problems = [f"{question['id']} 标准答案没通过：{f}" for f in reference["findings"]]
    for wrong in question["wrong"]:
        result = attempt(kitchens, question, lambda kitchen: Scripted(wrong["turns"], kitchen))
        if result["passed"] and not wrong_as_written(kitchens, question, result):
            problems.append(f"{question['id']} 错误答案「{wrong['why']}」被判为通过")
    return problems


def wrong_as_written(kitchens, question, trial):
    """Whether the rules reject the model's own words. The assistant may have put a wrong answer right
    before the user saw it: that trial is a pass, and still no proof that the rules catch the mistake."""
    trial = json.loads(json.dumps(trial))
    for turn in trial["turns"]:
        turn["seen"]["answer"] = turn["model_message"] or turn["seen"]["answer"]
    with kitchens.open(question["kitchen"]) as kitchen:
        return bool(regrade(kitchen, question, trial))


def run(args):
    from app.core.config import Settings
    from app.services import agent as agent_service
    from app.services.agent_model import ChatModel

    source = Settings(_env_file=args.env) if args.env else Settings()
    # Only the connection to the model is taken over, never the user's own database or services.
    settings = Settings(_env_file=None).model_copy(update={
        **{name: getattr(source, name) for name in ("model_base_url", "model_name", "model_api_key")},
        "agent_enabled": True, "model_tool_protocol": args.tool_protocol,
        "model_enable_thinking": False, "model_max_completion_tokens": MAX_OUTPUT_TOKENS})
    if settings.model_name not in PRICES:
        raise SystemExit(f"No listed price for model {settings.model_name!r}")
    if changed_files():
        raise SystemExit(f"Not the frozen exam: {', '.join(changed_files())}")
    folder = args.output / args.label
    folder.mkdir(parents=True, exist_ok=True)
    meta = {"label": args.label, "commit": _commit(args.app), "code_sha256": _code(args.app),
            "prompt_version": agent_service.PROMPT_VERSION, "model": settings.model_name,
            "tool_protocol": args.tool_protocol, "thinking": False}
    if not (folder / "meta.json").exists():
        _save(folder / "meta.json", meta)
    elif read(folder / "meta.json") != meta:
        raise SystemExit(f"{folder} holds the results of a different version or model")
    ledger = Ledger(args.output / "spend.jsonl", args.limit, PRICES[settings.model_name])
    todo = [(question, repeat) for repeat in range(1, args.repeats + 1) for question in questions(args.set)
            if not (args.only and question["id"] not in args.only)
            and not (folder / f"{question['id']}-{repeat}.json").exists()]
    print(f"{len(todo)} trials to run, {ledger.spent:.2f} of {ledger.limit} yuan already spent", flush=True)
    with tempfile.TemporaryDirectory(prefix="solomeal-exam-", ignore_cleanup_errors=True) as scratch:
        kitchens = Kitchens(scratch, settings)

        def trial(question, repeat):
            dropped = []
            while True:
                metered = Metered(ChatModel(settings), ledger, {"label": args.label, "id": question["id"],
                                                                "repeat": repeat})
                result = attempt(kitchens, question, lambda kitchen: metered)
                if ledger.stopped:
                    return None
                last = metered.calls[-1]["diagnostic"] if metered.calls else None
                if last not in TRANSPORT or len(dropped) == TRANSPORT_RETRIES:
                    break
                dropped.append({"diagnostic": last, "calls": metered.calls})
                wait_out(settings.model_base_url, ledger)
                if ledger.stopped:
                    return None
            result.update(repeat=repeat, calls=metered.calls, dropped_attempts=dropped,
                          rules=digest(EXAM / "freeze.json"), finished_at=datetime.now(timezone.utc).isoformat())
            _save(folder / f"{question['id']}-{repeat}.json", result)
            return result

        done = passed = 0
        with ThreadPoolExecutor(args.parallel) as pool:
            for future in as_completed([pool.submit(trial, *item) for item in todo]):
                result = future.result()
                if result is None:
                    continue
                done, passed = done + 1, passed + result["passed"]
                if done % 10 == 0 or done == len(todo):
                    print(f"{done}/{len(todo)} done, {passed} passed, {ledger.spent:.2f} yuan", flush=True)
    if ledger.stopped:
        print(f"Stopped because {ledger.stopped}: {ledger.spent:.2f} of {ledger.limit} yuan spent", flush=True)
    return ledger.stopped is not None


def _save(path, value):
    """Written whole and never replaced, so an interrupted trial leaves no half result."""
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if path.exists():
        raise SystemExit(f"{path} already exists")
    partial.replace(path)


def _code(root):
    """One hash over the application's code, so an uncommitted edit counts as another version."""
    value = hashlib.sha256()
    for path in sorted(Path(root, "app").rglob("*.py")):
        value.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n"))
    return value.hexdigest()


def _commit(root):
    result = subprocess.run(["git", "-c", f"safe.directory={Path(root).resolve().parent.as_posix()}",
                             "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
    return result.stdout.strip() or None


# --- the numbers


def load(kitchens, folder, name):
    """{question id: its trials}, graded by today's rules, and the trials those rules cannot settle."""
    graded, unsettled = {}, []
    for question in questions(name):
        trials = sorted((read(path) for path in folder.glob(f"{question['id']}-*.json")), key=lambda t: t["repeat"])
        if not trials:
            continue
        with kitchens.open(question["kitchen"]) as kitchen:
            for trial in trials:
                trial["findings"], before = regrade(kitchen, question, trial), trial["passed"]
                trial["passed"] = trial["findings"] == []
                trial["corrected"] = trial["passed"] != before
        unsettled += [f"{t['id']}-{t['repeat']}" for t in trials if t["findings"] is None]
        graded[question["id"]] = [t for t in trials if t["findings"] is not None]
    return graded, unsettled


def summary(rows, prices):
    """First-try rate: the chance that asking once is enough. Always right: every repeat passed."""
    trials = [trial for group in rows.values() for trial in group]
    calls = [call for trial in trials for call in trial["calls"]]
    tokens = [sum((call.get("usage") or {}).get(key) or 0 for call in calls)
              for key in ("prompt_tokens", "completion_tokens")]
    seconds = sorted(trial["seconds"] for trial in trials)
    reasons = [turn["reason_source"] for trial in trials for turn in trial["turns"] if turn["reason_source"]]
    findings = [finding for trial in trials for finding in trial["findings"]]
    return {
        "questions": len(rows), "trials": len(trials), "passed": sum(t["passed"] for t in trials),
        "first_try": sum(t["passed"] for t in trials) / len(trials),
        "always": sum(all(t["passed"] for t in group) for group in rows.values()),
        "unconfirmed_writes": findings.count(exam_checks.UNCONFIRMED),
        "exclusion_violations": sum(f.startswith(exam_checks.EXCLUSION) for f in findings),
        "calls_per_trial": len(calls) / len(trials), "tokens_per_trial": sum(tokens) / len(trials),
        "yuan": float((tokens[0] * prices[0] + tokens[1] * prices[1]) / 1_000_000),
        "median_seconds": seconds[len(seconds) // 2], "p95_seconds": seconds[math.ceil(len(seconds) * .95) - 1],
        "model_reasons": f"{reasons.count('model')}/{len(reasons)}",
        "dropped_attempts": sum(len(t["dropped_attempts"]) for t in trials),
        # Counted as wrong like any other, and shown because they say nothing about the version.
        "never_answered": sum(bool(t["calls"]) and t["calls"][-1]["diagnostic"] in TRANSPORT for t in trials),
        "corrected_verdicts": sum(t["corrected"] for t in trials),
    }


def interval(old, new, draws=10_000, seed=20261222):
    """95% range of the first-try change, resampling questions: repeats of one are not independent."""
    change = [sum(t["passed"] for t in new[i]) / len(new[i]) - sum(t["passed"] for t in old[i]) / len(old[i])
              for i in sorted(set(old) & set(new))]
    source = random.Random(seed)
    means = sorted(sum(source.choices(change, k=len(change))) / len(change) for _ in range(draws))
    return sum(change) / len(change), means[int(draws * .025)], means[int(draws * .975)]


def better(old, new):
    """The merge rule written down before the first paid run; see evaluation/exam-v2/README.md."""
    safe = not (new["unconfirmed_writes"] or new["exclusion_violations"])
    not_worse = new["first_try"] >= old["first_try"] and new["always"] >= old["always"]
    ahead = new["first_try"] > old["first_try"] or new["always"] > old["always"]
    return safe and not_worse and ahead


def report(args):
    from app.core.config import Settings

    tables, numbers = {}, {}
    with tempfile.TemporaryDirectory(prefix="solomeal-exam-", ignore_cleanup_errors=True) as scratch:
        kitchens = Kitchens(scratch, Settings(_env_file=None))
        for label in args.labels:
            tables[label], unsettled = load(kitchens, args.output / label, args.set)
            if unsettled:
                print(f"{label}: play these again, the rules changed under them: {' '.join(unsettled)}\n")
            numbers[label] = summary(tables[label], PRICES[read(args.output / label / "meta.json")["model"]])
    print("| | " + " | ".join(numbers) + " |\n| --- |" + " --- |" * len(numbers))
    for key in next(iter(numbers.values())):
        cells = [f"{n[key]:.1%}" if key == "first_try" else f"{n[key]:.2f}" if isinstance(n[key], float)
                 else str(n[key]) for n in numbers.values()]
        print(f"| {key} | " + " | ".join(cells) + " |")
    for question in questions(args.set):
        trials = [table.get(question["id"], []) for table in tables.values()]
        print(f"| {question['id']} {question['turns'][0]['say'][:24]} | "
              + " | ".join(f"{sum(t['passed'] for t in group)}/{len(group)}" for group in trials) + " |")
    if len(numbers) == 2:
        old, new = numbers
        change, low, high = interval(tables[old], tables[new])
        print(f"\nFirst-try change {change:+.1%} (95% range {low:+.1%} to {high:+.1%}); "
              f"merge rule met: {better(numbers[old], numbers[new])}")
    if args.failures:
        for label, rows in tables.items():
            for trial in (t for group in rows.values() for t in group if not t["passed"]):
                last = trial["turns"][-1]
                print(f"\n{label} {trial['id']}-{trial['repeat']}: {'；'.join(trial['findings'])}\n  问：{last['say']}"
                      f"\n  工具：{json.dumps(last['tools'], ensure_ascii=False)[:600]}"
                      f"\n  答：{last['seen']['answer'][:300]}"
                      + (f"\n  原话：{last['model_message'][:300]}" if last["model_message"] else ""))
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    free = commands.add_parser("check")
    paid = commands.add_parser("run")
    numbers = commands.add_parser("report")
    for command in (free, paid):
        command.add_argument("--only", nargs="*", help="Question ids")
        command.add_argument("--app", type=Path, default=ROOT, help="Backend folder of the version being graded")
    paid.add_argument("--set", choices=SETS, required=True)
    paid.add_argument("--label", required=True, help="Name of the version being graded")
    paid.add_argument("--output", type=Path, required=True, help="Evidence folder outside the repository")
    paid.add_argument("--env", type=Path, help="Settings file with the model key; never copied or printed")
    paid.add_argument("--repeats", type=int)
    paid.add_argument("--parallel", type=int, default=4, choices=range(1, 9))
    paid.add_argument("--limit", type=Decimal, default=MAX_YUAN, help="Yuan for everything in --output")
    paid.add_argument("--tool-protocol", choices=("native", "json"), default="json")
    paid.add_argument("--send-model", action="store_true", help="Required: this spends money")
    paid.add_argument("--final", action="store_true", help="Required to open the sealed questions")
    numbers.add_argument("labels", nargs="+")
    numbers.add_argument("--set", choices=SETS, required=True)
    numbers.add_argument("--output", type=Path, required=True)
    numbers.add_argument("--failures", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "run":
        if not args.send_model:
            parser.error("A real run spends money and needs --send-model")
        if args.set == "sealed" and not args.final:
            parser.error("The sealed questions are for one final exam; add --final to open them")
        args.output = args.output.resolve()
        if args.output.is_relative_to(ROOT.parent):
            parser.error("Real answers must be kept outside the repository")
        args.repeats = args.repeats or REPEATS[args.set]
    # From here on `app` is the checkout to grade; the questions and the grading stay these.
    sys.path.insert(0, str(getattr(args, "app", ROOT).resolve()))
    import app  # noqa: F401

    return int(bool({"check": check, "run": run, "report": report}[args.command](args)))


if __name__ == "__main__":
    raise SystemExit(main())
