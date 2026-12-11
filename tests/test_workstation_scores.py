"""Ari's Workstation scores each finished task: done, partly done or failed."""

from __future__ import annotations

import json

import pytest

from argus import workstation_scores as ws
from argus.config import load_config
from argus.context import Argus
from argus.events import insert_event
from argus.tools import Tools
from conftest import run
from test_worker import Server, client

W = "pc"
DAY = 86400


# ------------------------------------------------------------------ the rules

ACT = {"kind": "act", "worked": True}


@pytest.mark.parametrize("workflow,result,error,expected", [
    ("do", {"done": True, "answer": "9 to 5", "steps": 4}, None, "done"),
    ("open_app", {"done": True, "window": "Calculator", "on": "Ari's Workstation"}, None, "done"),
    ("do", {"done": False, "handover": True, "problem": "this needs your password: it's your turn"}, None, "partly"),
    ("your_chrome", {"done": False, "handover": True, "taken": True, "problem": "you took over, so I stopped"},
     None, "partly"),
    ("in_app", {"done": False, "handed_to_you": True, "problem": "x"}, None, "partly"),
    ("do", {"done": False, "problem": "that took more steps than I allow myself; it's open for you to finish"},
     None, "partly"),
    ("fill", {"done": False, "problem": "you didn't answer, so I stopped", "trace": [ACT, ACT]}, None, "partly"),
    ("fill", {"done": False, "problem": "stopped", "steps": 3}, None, "partly"),
    ("do", {"done": False, "problem": "you didn't answer, so I stopped"}, None, "failed"),
    ("do", {"done": False, "problem": 'you said no to "Send"', "trace": [ACT]}, None, "failed"),
    ("in_app", {"done": False, "problem": "this app needs the mouse and you said no"}, None, "failed"),
    ("in_app", {"done": False, "problem": "I couldn't open Foo"}, None, "failed"),
    ("do", {"done": False, "problem": "x", "trace": [{"kind": "act", "worked": False}]}, None, "failed"),
    ("browse", {"done": False, "problem": "the browser didn't open a window"}, None, "failed"),
    ("spotify", {"done": True}, "boom", "failed"),
    ("do", None, None, "failed"),
])
def test_score_rules(workflow, result, error, expected):
    assert ws.score(workflow, result, error) == expected


@pytest.mark.parametrize("workflow", ["give", "take", "status", "nonsense"])
def test_window_moves_and_status_are_not_tasks(workflow):
    assert ws.score(workflow, {"done": True}) is None
    assert ws.score(workflow, None, "boom") is None


def test_a_dry_run_is_not_scored():
    assert ws.score("do", {"would_do": "x", "dry_run": True}) is None


# ------------------------------------------------------------------ finished jobs

def finish(jobs, workflow, input_, result=None, error=None, plugin="workstation"):
    async def go():
        jid, _ = await jobs.enqueue(plugin, workflow, input_, needs=["cpu"], max_attempts=1)
        await jobs.claim(W, {"cpu"})
        await jobs.start(jid, W)
        if error:
            return await jobs.fail(jid, W, error, retryable=False)
        return await jobs.succeed(jid, W, result)

    return run(go())


def rows(store):
    out = run(store.read(lambda c: [(r["data"], r["job_id"], r["at"]) for r in c.execute(
        "SELECT data, job_id, at FROM events WHERE kind = 'workstation.scored' ORDER BY rowid")]))
    return [{**json.loads(d), "event_job": j, "finished_at": at} for d, j, at in out]


def test_a_finished_task_writes_its_row_and_the_outcome(jobs, store):
    long_goal = "find the opening hours " * 30
    job = finish(jobs, "do", {"goal": long_goal, "url": "https://x.example"},
                 {"done": True, "answer": "9 to 5", "steps": 4})
    [row] = rows(store)
    assert row["job_id"] == job.id == row["event_job"] and row["workflow"] == "do"
    assert row["outcome"] == "done" and row["steps"] == 4
    assert len(row["goal"]) == 200 and row["problem"] is None and row["finished_at"] == job.finished_at
    assert job.result["outcome"] == "done" and job.result["answer"] == "9 to 5"
    events = run(jobs.events(job.id))
    assert [e["data"]["outcome"] for e in events if e["kind"] == "job.succeeded"] == ["done"]


def test_a_task_that_stopped_halfway_is_partly_with_its_problem(jobs, store):
    finish(jobs, "in_app", {"app": "Notepad", "goal": "type the list"},
           {"done": False, "handover": True, "problem": "this needs your password " + "x" * 400})
    [row] = rows(store)
    assert row["outcome"] == "partly" and row["goal"] == "Notepad: type the list" and len(row["problem"]) == 200


def test_a_failed_job_is_scored_failed(jobs, store):
    job = finish(jobs, "spotify", {"query": "some song"}, error="Chrome didn't start")
    [row] = rows(store)
    assert row["outcome"] == "failed" and row["problem"] == "Chrome didn't start" and row["goal"] == "some song"
    assert [e["data"]["outcome"] for e in run(jobs.events(job.id)) if e["kind"] == "job.dead"] == ["failed"]


def test_a_retried_job_is_scored_once_when_it_finally_ends(jobs, store):
    async def go():
        jid, _ = await jobs.enqueue("workstation", "do", {"goal": "x"}, needs=["cpu"], max_attempts=2)
        await jobs.claim(W, {"cpu"})
        await jobs.start(jid, W)
        assert (await jobs.fail(jid, W, "first")).state.value == "retry"
    run(go())
    assert rows(store) == []


def test_non_task_workflows_and_other_plugins_are_ignored(jobs, store):
    finish(jobs, "give", {"name": "Chrome"}, {"done": True})
    finish(jobs, "status", {}, {"on": "Ari's Workstation", "windows": []})
    finish(jobs, "take", {}, error="nope")
    finish(jobs, "do", {"goal": "x"}, {"done": True}, plugin="other")
    finish(jobs, "do", {"goal": "dry"}, {"would_do": "dry", "dry_run": True})
    assert rows(store) == []


# ------------------------------------------------------------------ the route and the numbers

def seed(store, now):
    data = [("a", "do", "done", 0), ("b", "do", "done", 1), ("c", "do", "partly", 2), ("d", "in_app", "failed", 3),
            ("e", "search", "done", 10)]
    run(store.write(lambda c: [insert_event(c, now - d * DAY - 60, ws.KIND, job_id=j, data={
        "job_id": j, "workflow": wf, "goal": f"goal {j}", "outcome": out, "steps": 1, "problem": None})
        for j, wf, out, d in data]))


def test_summary_counts_the_window_newest_first(store):
    now = 1_000_000_000.0
    seed(store, now)
    week = run(store.read(lambda c: ws.summary(c, now, 7)))
    assert week["counts"] == {"done": 2, "partly": 1, "failed": 1} and week["total"] == 4
    assert week["text"] == "this week: 2 done, 1 partly, 1 failed"
    assert week["by_workflow"]["do"] == {"done": 2, "partly": 1, "failed": 0}
    assert [t["job_id"] for t in week["tasks"]] == ["a", "b", "c", "d"]
    month = run(store.read(lambda c: ws.summary(c, now, 30)))
    assert month["counts"]["done"] == 3 and month["by_workflow"]["search"]["done"] == 1
    assert run(store.read(lambda c: ws.summary(c, now, 1)))["total"] == 1
    assert run(store.read(lambda c: ws.summary(c, now + 100 * DAY, 7)))["text"] == "No tasks finished this week"
    assert run(store.read(lambda c: ws.summary(c, now, 500)))["days"] == 90  # events are kept 90 days


def test_the_list_is_limited_to_fifty(store):
    now = 1_000_000_000.0
    run(store.write(lambda c: [insert_event(c, now - i, ws.KIND, data={
        "job_id": f"j{i}", "workflow": "do", "goal": "g", "outcome": "done", "steps": 1}) for i in range(60)]))
    out = run(store.read(lambda c: ws.summary(c, now, 7)))
    assert len(out["tasks"]) == 50 and out["counts"]["done"] == 60 and out["tasks"][0]["job_id"] == "j0"


def test_the_route_and_ari_tool(tmp_path):
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\n", encoding="utf-8")
    argus = Argus(load_config(tmp_path / "argus.yaml"))
    import time

    with Server(argus.open()) as srv:
        cl = client(srv.url)
        seed(argus.store, time.time())
        out = cl.get("/workstation/scores?days=7")
        assert out["counts"] == {"done": 2, "partly": 1, "failed": 1}
        assert cl.get("/workstation/scores?days=30")["counts"]["done"] == 3
        said = run(Tools(argus, lambda *a, **k: {}).run_now("workstation_scores", {}))
        assert said["text"] == "this week: 2 done, 1 partly, 1 failed" and len(said["latest"]) == 4
    assert json.dumps(said)
