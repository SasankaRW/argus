"""Helios > Models: add models and pick which models each kind of work uses, with the privacy rules kept."""

from __future__ import annotations

from pathlib import Path

import pytest

from argus import model_setup
from argus.config import load_config
from argus.context import Argus
from argus.worker.client import ApiError
from argus.worker.workflows import Context
from test_escalation import Ans, Rep
from test_escalation import Router as _Router
from test_worker import Server, client

YAML = ("logging:\n  file: null\nmodels:\n  tiers:\n"
        "    T1: {provider: ollama, model: 'qwen3:latest', group: pc}\n"
        "    T2: {provider: ollama, model: 'qwen2.5-coder:7b', group: pc}\n"
        "    T3: {provider: claude, group: cloud}\n"
        "    V1: {provider: ollama, model: 'qwen2.5vl:7b', group: pc}\n")


def make(tmp_path: Path) -> Argus:
    (tmp_path / "argus.yaml").write_text(YAML, encoding="utf-8")
    return Argus(load_config(tmp_path / "argus.yaml"))


def cfg(tmp_path: Path):
    (tmp_path / "argus.yaml").write_text(YAML, encoding="utf-8")
    return load_config(tmp_path / "argus.yaml")


# ------------------------------------------------------------------ rules (no server)

def test_rows_start_as_today(tmp_path):
    c = cfg(tmp_path)
    plugins = [{"id": "gmail", "name": "Gmail", "permissions": {"models": ["T1", "T2"]}},
               {"id": "sorter", "name": "Sorter", "permissions": {"models": ["T2"]}},
               {"id": "calendar", "name": "Calendar", "permissions": {"models": []}}]
    rows = {r["work"]: r for r in model_setup.work_rows(c, plugins, {})}
    assert rows["default"]["default"] == ["T1", "T2", "T3"]
    assert rows["ari.chat"]["default"] == ["T1", "T2"] and rows["ari.tools"]["default"] == ["T1", "T2"]
    assert rows["ari.vision"]["default"] == ["V1"] and rows["ari.vision"]["local_only"]
    assert rows["gmail"]["default"] == ["T1", "T2", "T3"]  # as the worker works it out today
    assert rows["sorter"]["default"] == ["T2", "T3"]
    assert "calendar" not in rows  # no model work
    assert all(r["order"] is None for r in rows.values())


def test_orders_keep_a_local_model_and_vision_stays_local(tmp_path):
    c = cfg(tmp_path)
    known = {"default", "ari.chat", "ari.vision", "gmail"}
    assert model_setup.check_order(c, "gmail", ["T2", "T1"], known) == ["T2", "T1"]
    assert model_setup.check_order(c, "gmail", None, known) is None
    for work, order, why in [("gmail", ["T3"], "local model"), ("ari.vision", ["V1", "T3"], "pictures"),
                             ("gmail", [], "at least one"), ("gmail", ["T1", "T1"], "twice"),
                             ("gmail", ["T9"], "no such model"), ("nope", ["T1"], "isn't a kind")]:
        with pytest.raises(model_setup.SetupError, match=why):
            model_setup.check_order(c, work, order, known)


def test_adding_names_the_model_and_refuses_bad_ones(tmp_path):
    c = cfg(tmp_path)
    assert model_setup.add_tier(c, "ollama", "gemma4:12b")[0] == "T4"
    assert model_setup.add_tier(c, "ollama", "qwen3-vl:8b", vision=True)[0] == "V2"
    assert model_setup.add_tier(c, "claude", "opus")[0] == "T4"
    for args, why in [(("ollama", "qwen3:latest"), "already there, as T1"), (("ollama", ""), "Ollama name"),
                      (("ollama", "bad name!"), "Ollama name"), (("claude", None), "already there, as T3"),
                      (("claude", "opus", None, True), "pictures")]:
        with pytest.raises(model_setup.SetupError, match=why):
            model_setup.add_tier(c, *args)


# ------------------------------------------------------------------ the worker keeps private work local

class Router(_Router):
    def ask(self, playbook, input, *, chain=None, **kw):
        self.calls.append((list(chain or self.chain), None, None))
        return Ans((chain or self.chain)[0], "says")


def assigned(order, plugin="p"):
    r = Router(fail_local=False)
    r.chain = list(order)
    c = Context({"id": "j", "plugin": plugin}, Rep())
    c._router, c._assigned = r, True
    return c, r


def test_a_local_only_call_never_reaches_claude_when_claude_is_picked_first():
    c, r = assigned(["T3", "T1"])
    c.llm("pb", "x", claude_last=False)
    assert r.calls[0][0] == ["T1"]
    assert c.local_tiers() == ["T1"]
    c.llm("pb", "x")  # an ordinary call takes the order as picked
    assert r.calls[1][0] == ["T3", "T1"]


def test_tiers_for_a_kind_of_work():
    c, _ = assigned(["T1", "T2", "T3"], plugin="ari")
    c._assign = {"ari.tools": ["T2", "T3"], "ari.vision": ["V1"], "ari.chat": ["T4", "T1"]}
    assert c.tiers_for("ari.tools") == ["T2", "T3"]
    assert c.tiers_for("ari.tools", local=True) == ["T2"]  # a private chat
    assert c.tiers_for("ari.chat") == ["T1"]  # T4 isn't on this worker
    assert c.tiers_for("ari.vision", local=True) == ["V1"]
    assert c.tiers_for("default") is None  # nothing picked: today's order


def test_no_assignment_changes_nothing():
    r = Router(fail_local=False)
    c = Context({"id": "j", "plugin": "p"}, Rep())
    c._router = r
    c.llm("pb", "x", claude_last=False)
    assert r.calls[0][0] == ["T1", "T2", "T3"] and c.tiers_for("ari.chat") is None


# ------------------------------------------------------------------ the API

def test_add_assign_and_remove_through_the_api(tmp_path):
    a = make(tmp_path)
    with Server(a.open()) as srv:
        cl = client(srv.url)
        s = cl.get("/models/setup")
        assert [m["name"] for m in s["models"]] == ["T1", "T2", "T3", "V1"]
        assert not any(m["added"] for m in s["models"])
        added = cl.post("/models/added", {"provider": "ollama", "model": "gemma4:12b"})
        assert added["added"] == "T4" and "T4" in a.cfg.models.tiers
        assert any(m["name"] == "T4" and m["added"] for m in added["models"])
        assert "t4" in {c["id"] for c in cl.get("/registry")["components"]}  # on the map

        rows = {r["work"]: r for r in cl.call("PUT", "/models/assign/ari.tools", {"order": ["T4", "T1"]})[1]["work"]}
        assert rows["ari.tools"]["order"] == ["T4", "T1"]
        assert a.model_assign == {"ari.tools": ["T4", "T1"]}

        with pytest.raises(ApiError) as e:
            cl.call("PUT", "/models/assign/ari.vision", {"order": ["T3"]})
        assert e.value.status == 422
        with pytest.raises(ApiError) as e:
            cl.call("DELETE", "/models/added/T4")
        assert "still does work" in str(e.value)
        with pytest.raises(ApiError) as e:
            cl.call("DELETE", "/models/added/T1")
        assert "argus.yaml" in str(e.value)

        cl.call("PUT", "/models/assign/ari.tools", {"order": None})
        assert a.model_assign == {}
        s = cl.call("DELETE", "/models/added/T4")[1]
        assert "T4" not in a.cfg.models.tiers and "T4" not in [m["name"] for m in s["models"]]


def test_added_models_come_back_after_a_restart(tmp_path):
    a = make(tmp_path)
    with Server(a.open()) as srv:
        cl = client(srv.url)
        cl.post("/models/added", {"provider": "ollama", "model": "gemma4:12b"})
        cl.call("PUT", "/models/assign/default", {"order": ["T4", "T3"]})
    b = make(tmp_path)
    with Server(b.open()):
        assert b.cfg.models.tiers["T4"].model == "gemma4:12b"
        assert b.model_assign == {"default": ["T4", "T3"]}


# ------------------------------------------------------------------ downloading a model

def test_reading_ollamas_pull_stream():
    from argus.worker.pull import read_pull
    from argus.worker.workflows import PermanentError

    seen = []
    lines = ['{"status":"pulling manifest"}', '{"status":"pulling a1","total":100,"completed":0}',
             '{"status":"pulling b2","total":5000,"completed":2500}', 'junk',
             '{"status":"pulling a1","total":100,"completed":100}',
             '{"status":"success"}']
    assert read_pull(lines, lambda s, d, t: seen.append((s, d, t))) == {"total": 5000}
    assert ("pulling b2", 2500, 5000) in seen and seen[-1][0] == "success"
    with pytest.raises(PermanentError, match="file does not exist"):
        read_pull(['{"error":"pull model manifest: file does not exist"}'], lambda *a: None)
    with pytest.raises(RuntimeError, match="stopped"):
        read_pull(['{"status":"pulling b2","total":5,"completed":1}'], lambda *a: None)


def test_download_adds_the_model_and_queues_the_pull(tmp_path):
    a = make(tmp_path)
    with Server(a.open()) as srv:
        cl = client(srv.url)
        r = cl.post("/models/pull", {"name": "gemma4:12b"})
        assert r["added"] == "T4" and a.cfg.models.tiers["T4"].model == "gemma4:12b"
        job = cl.get(f"/jobs/{r['job_id']}")
        assert (job["plugin"], job["workflow"], job["input"]["name"]) == ("models", "pull", "gemma4:12b")
        pulls = cl.get("/models/pulls")["pulls"]
        assert pulls[0]["name"] == "gemma4:12b" and pulls[0]["tier"] == "T4" and pulls[0]["progress"] is None
        with pytest.raises(ApiError) as e:
            cl.post("/models/pull", {"name": "gemma4:12b"})
        assert "already there" in str(e.value)
