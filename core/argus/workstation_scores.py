"""Ari's Workstation scores each task it finishes: done, partly done or failed.

A score is worked out from what the job returned (see `score`), kept as one event per finished task, and shown as
"this week: 12 done, 3 partly, 1 failed". Only the task workflows count; moving a window or listing windows is not a
task. Nothing here looks at pages or typed values: only the result's own words, clipped.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .events import insert_event

PLUGIN = "workstation"
KIND = "workstation.scored"  # the event that keeps each score
MAX_DAYS = 90  # events are kept 90 days
TASK_WORKFLOWS = ("do", "in_app", "fill", "your_chrome", "search", "browse", "spotify", "open_app")
OUTCOMES = ("done", "partly", "failed")
GOAL_MAX = 200
PROBLEM_MAX = 200
LIST_MAX = 50

_SAID_NO = ("you said no", "and you said no")


def _steps(result: dict[str, Any]) -> int:
    """Steps Ari took: the count the task reported (a finished task, or a filled form's fields), or else the steps in
    its trace that actually did something."""
    n = result.get("steps") or result.get("filled")
    if isinstance(n, int) and n > 0:
        return n
    trace = result.get("trace")
    if isinstance(trace, list):
        return sum(1 for t in trace if isinstance(t, dict) and t.get("kind") == "act" and t.get("worked"))
    return 0


def score(workflow: str, result: Any, failed_error: str | None = None) -> str | None:
    """done, partly or failed for a finished task; None when the job isn't a task (or only looked: a dry run).

    - failed: the job itself failed (`failed_error`), or it returned nothing, or it did not finish and got nowhere:
      couldn't open the app or window, you said no, nobody answered, the next step couldn't be worked out, with no
      step that did anything.
    - done: the result says `done`.
    - partly: not done but it got somewhere: it handed the window to you (a password, a card number, or you took
      over), it hit the step limit with the page left open, or it was stopped after steps that did something. Saying
      no to a send, buy or delete is a failed task, even after steps that worked.
    """
    if workflow not in TASK_WORKFLOWS:
        return None
    if failed_error:
        return "failed"
    if not isinstance(result, dict):
        return "failed"
    if result.get("dry_run"):
        return None
    if result.get("done") is True:
        return "done"
    problem = str(result.get("problem") or "").lower()
    if any(s in problem for s in _SAID_NO):
        return "failed"
    if result.get("handover") or result.get("handed_to_you") or "took more steps" in problem:
        return "partly"
    return "partly" if _steps(result) > 0 else "failed"


def clip(text: Any, n: int) -> str:
    one = " ".join(str(text or "").split())
    return one if len(one) <= n else one[:n - 1] + "…"


def goal_of(workflow: str, task_input: dict[str, Any]) -> str:
    """What was asked, in short: the goal, or the query, address or app name for the simple workflows."""
    for key in ("goal", "query", "url", "name", "app"):
        v = task_input.get(key)
        if v:
            text = clip(v, GOAL_MAX)
            if key == "goal" and task_input.get("app"):
                text = clip(f"{task_input['app']}: {task_input['goal']}", GOAL_MAX)
            return text
    return workflow


def record(conn: sqlite3.Connection, now: float, *, job_id: str, workflow: str, task_input: dict[str, Any],
           result: Any, error: str | None) -> str | None:
    """Score a finished Workstation job and keep it as a `workstation.scored` event (events are kept for
    `events.retention_days`, 90 by default); returns the outcome (None: not a task)."""
    outcome = score(workflow, result, error)
    if outcome is None:
        return None
    res = result if isinstance(result, dict) else {}
    problem = error or res.get("problem")
    insert_event(conn, now, KIND, job_id=job_id, src=PLUGIN, dst="argus", data={
        "job_id": job_id, "workflow": workflow, "goal": goal_of(workflow, task_input if isinstance(task_input, dict)
                                                                else {}),
        "outcome": outcome, "steps": _steps(res),
        "problem": clip(problem, PROBLEM_MAX) if problem and outcome != "done" else None})
    return outcome


def summary(conn: sqlite3.Connection, now: float, days: int = 7) -> dict[str, Any]:
    """The last `days` days (1 to 90): newest 50 tasks, counts per outcome and per workflow, and a sentence."""
    days = max(1, min(int(days), MAX_DAYS))
    since = now - days * 86400
    scored = []
    for r in conn.execute("SELECT data, at FROM events WHERE kind = ? AND at >= ? ORDER BY at DESC, rowid DESC",
                          (KIND, since)):
        d = json.loads(r["data"] or "{}")
        if d.get("outcome") in OUTCOMES:
            scored.append({"job_id": d.get("job_id"), "workflow": d.get("workflow"), "goal": d.get("goal"),
                           "outcome": d["outcome"], "steps": d.get("steps") or 0, "problem": d.get("problem"),
                           "finished_at": r["at"]})
    counts = dict.fromkeys(OUTCOMES, 0)
    by_workflow: dict[str, dict[str, int]] = {}
    for t in scored:
        counts[t["outcome"]] += 1
        by_workflow.setdefault(str(t["workflow"]), dict.fromkeys(OUTCOMES, 0))[t["outcome"]] += 1
    total = len(scored)
    when = "today" if days == 1 else f"in the last {days} days" if days != 7 else "this week"
    text = (f"{when}: {counts['done']} done, {counts['partly']} partly, {counts['failed']} failed" if total
            else f"No tasks finished {when}")
    return {"days": days, "total": total, "counts": counts, "by_workflow": by_workflow, "text": text,
            "tasks": scored[:LIST_MAX]}
