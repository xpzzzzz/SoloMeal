"""Guards for the GitHub Actions workflow itself.

These failures never announce themselves: a job left out of ``ci-complete``'s
``needs:`` stops gating merges, and an action pinned to a tag can be repointed
by its owner. Both would only surface as a broken ``main``.
"""

import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "tests.yml"


def workflow_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def top_level_jobs() -> list[str]:
    body = workflow_text().split("\njobs:\n", 1)[1]
    return re.findall(r"^  ([A-Za-z0-9_-]+):$", body, re.M)


def test_every_job_feeds_the_merge_gate():
    jobs = top_level_jobs()
    assert "ci-complete" in jobs
    needs = re.search(r"needs: \[([^\]]*)\]", workflow_text())
    assert needs, "ci-complete must declare needs"
    listed = {name.strip() for name in needs.group(1).split(",")}
    missing = [job for job in jobs if job != "ci-complete" and job not in listed]
    assert not missing, f"{missing} are not in ci-complete's needs, so they cannot block a merge"


def test_actions_are_pinned_to_full_commit_shas():
    refs = re.findall(r"^\s*- uses: \S+@(\S+)", workflow_text(), re.M)
    assert refs
    unpinned = [ref for ref in refs if not re.fullmatch(r"[0-9a-f]{40}", ref)]
    assert not unpinned, f"pin these to a full commit SHA: {unpinned}"
