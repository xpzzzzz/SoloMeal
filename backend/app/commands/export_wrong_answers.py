"""Print the answers that users marked as wrong, one JSON object per line.

Run it on the application host: python -m app.commands.export_wrong_answers > wrong.jsonl
Each line holds what was said, what the assistant looked up and what it answered: enough to write an
exam question from. It is a real kitchen, so the file stays outside the repository."""

import argparse
import json
import sys
from uuid import UUID

from sqlalchemy import select

from ..core.config import Settings
from ..core.database import build_engine, build_session_factory
from ..models.agent import AgentRun, ToolExecution


def wrong_answers(db, user_id=None):
    query = select(AgentRun).where(AgentRun.wrong_note.is_not(None)).order_by(AgentRun.id)
    if user_id is not None:
        query = query.where(AgentRun.user_id == str(user_id))
    for run in db.scalars(query):
        steps = db.scalars(select(ToolExecution).where(
            ToolExecution.run_id == run.id, ToolExecution.user_id == run.user_id).order_by(ToolExecution.step))
        earlier = (run.context_summary or {}).get("excerpts", [])
        said = [m["content"] for m in run.messages if m.get("role") == "user"]
        yield {
            "run_id": run.id, "status": run.status, "model": run.model_name, "prompt_version": run.prompt_version,
            "what_is_wrong": run.wrong_note, "earlier": earlier, "said": said[-1] if said else "",
            "steps": [{"tool": s.tool, "arguments": s.arguments, "result": s.result} for s in steps],
            "answer": (run.result or {}).get("message"), "conditions": run.constraints,
        }


def main():
    parser = argparse.ArgumentParser(description="Print the answers marked as wrong, as JSON lines")
    parser.add_argument("--user-id", type=UUID)
    args = parser.parse_args()
    engine = None
    try:
        engine = build_engine(Settings().database_url)
        with build_session_factory(engine)() as db:
            for row in wrong_answers(db, args.user_id):
                print(json.dumps(row, ensure_ascii=False))
    except Exception:
        # Database diagnostics may include SQL parameters or credentials.
        print("Export failed; check database availability and migrations.", file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
