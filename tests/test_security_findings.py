"""Argus Sentry, build step 3: findings that live on (open, gone, dismissed), plain explanations from the local model,
one phone message per new high risk, the dismiss route and "is my network safe?"."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from argus.api import create_app
from argus.config import load_config
from argus.context import Argus
from argus.security import findings
from argus.worker import Worker
from argus.worker.client import ApiError
from conftest import run
from fakes import FakeOllama
from test_worker import Server, client

IFACES = [{"name": "Ethernet", "addrs": ["192.168.8.192"], "kind": "lan"}]


def report(*ports: int, firewall: bool = True) -> dict:
    return {"v": "sentry.report.v1", "machine": "SasPC", "os": "windows", "at": 1.0, "sentry": "0.1.0",
            "interfaces": IFACES, "connections": [], "errors": [],
            "firewall": {"enabled": firewall, "profiles": {"public": firewall}, "source": "netsh"},
            "listening": [{"proto": "tcp", "addr": "0.0.0.0", "port": p, "pid": 1, "program": "svchost",
                           "path": "", "user": "SYSTEM"} for p in ports]}


def make(tmp_path: Path, monkeypatch) -> Argus:
    (tmp_path / "argus.yaml").write_text(
        "logging:\n  file: null\nollama:\n  url: http://127.0.0.1:9\n"
        "approvals:\n  public_url: https://calypso.example.ts.net\n"
        "models:\n  chain: [T1]\n  tiers:\n    T1: {provider: ollama, model: 'qwen2.5-coder:7b'}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return Argus(load_config(tmp_path / "argus.yaml"))


def phone(a: Argus) -> list[dict]:
    rows = run(a.store.read(lambda c: c.execute(
        "SELECT dedupe_key, payload FROM outbox WHERE kind = 'phone' ORDER BY created_at").fetchall()))
    return [{"key": r["dedupe_key"], **json.loads(r["payload"])} for r in rows]


def listed(cl, state: str = "open") -> dict[str, dict]:
    return {f["key"]: f for f in cl.get(f"/security/findings?state={state}")["findings"]}


RDP = "pc:remote-desktop:tcp:3389"
SSH = "pc:ssh:tcp:22"


def test_a_finding_opens_goes_and_comes_back(tmp_path, monkeypatch):
    with Server(make(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})
        f = listed(cl)[RDP]
        assert f["state"] == "open" and f["severity"] == "high" and f["first_seen"] <= f["last_seen"]
        first = f["first_seen"]
        cl.post("/security/reports", {"worker": "pc", "report": report()})
        assert RDP not in listed(cl) and listed(cl, "gone")[RDP]["state"] == "gone"
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})
        back = listed(cl)[RDP]
        assert back["state"] == "open" and back["first_seen"] == first and back["gone_at"] is None


def test_other_machines_reports_do_not_close_a_finding(tmp_path, monkeypatch):
    with Server(make(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})
        cl.post("/security/reports", {"worker": "laptop", "report": report()})
        assert RDP in listed(cl)


def test_dismissed_stays_dismissed_and_its_route_is_guarded_and_checks_the_key(tmp_path, monkeypatch):
    a = make(tmp_path, monkeypatch).open()
    with Server(a) as srv:
        cl = client(srv.url)
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})
        assert cl.post(f"/security/findings/{RDP}/dismiss", {}) == {"ok": True}
        assert RDP not in listed(cl) and listed(cl, "dismissed")[RDP]["dismissed_at"]
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})
        assert listed(cl, "dismissed")[RDP]["state"] == "dismissed" and RDP not in listed(cl)
        with pytest.raises(ApiError) as e:
            cl.post("/security/findings/pc:nope:tcp:1/dismiss", {})
        assert "no such finding" in str(e.value)


def test_the_dismiss_route_needs_the_token(tmp_path):
    cfg_file = _cfg(tmp_path)
    cfg = load_config(cfg_file)
    cfg.secrets.worker_token = "t0ken"
    with TestClient(create_app(Argus(cfg).open())) as c:
        assert c.post(f"/security/findings/{RDP}/dismiss").status_code == 401
        h = {"Authorization": "Bearer t0ken"}
        assert c.post(f"/security/findings/{RDP}/dismiss", headers=h).status_code == 404  # past the guard: no such key


def test_a_new_high_finding_sends_one_message_without_details(tmp_path, monkeypatch):
    a = make(tmp_path, monkeypatch).open()
    with Server(a) as srv:
        cl = client(srv.url)
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})  # again: still just one
        msgs = phone(a)
        assert len(msgs) == 1 and msgs[0]["key"] == f"security-finding:{RDP}"
        text = json.dumps(msgs[0])
        assert "high" in msgs[0]["title"].lower() and "Remote Desktop" in msgs[0]["title"]
        assert "192.168" not in text and "SasPC" not in text and "0.0.0.0" not in text
        assert msgs[0]["click"] == "https://calypso.example.ts.net/helios/#security"
        assert msgs[0]["priority"] == 4
        # it goes, comes back: not told again
        cl.post("/security/reports", {"worker": "pc", "report": report()})
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})
        assert len(phone(a)) == 1


def test_a_critical_finding_is_urgent(tmp_path):
    f = {"key": "pc:x:tcp:1", "severity": "critical", "title": "Something is badly wrong"}
    a = Argus(load_config(_cfg(tmp_path))).open()
    run(a.store.write(lambda c: findings.alert(c, f, 1.0)))
    msg = phone(a)[0]
    assert msg["priority"] == 5 and "critical" in msg["title"] and not msg.get("click")


def _cfg(tmp_path: Path) -> Path:
    p = tmp_path / "argus.yaml"
    p.write_text("logging:\n  file: null\n", encoding="utf-8")
    return p


def test_medium_findings_wait_in_the_tab(tmp_path, monkeypatch):
    a = make(tmp_path, monkeypatch).open()
    with Server(a) as srv:
        cl = client(srv.url)
        cl.post("/security/reports", {"worker": "pc", "report": report(22)})
        assert listed(cl)[SSH]["severity"] == "medium"
        assert phone(a) == []


EXPLAINED = {"explanation": "Anyone on your network can try to log in to this PC from far away.",
             "fix": "Allow Remote Desktop only at home, or turn it off."}


def test_the_local_model_explains_a_new_finding_but_not_its_severity(tmp_path, monkeypatch):
    a = make(tmp_path, monkeypatch).open()
    with FakeOllama({"qwen2.5-coder:7b": [{**EXPLAINED, "severity": "low"}]}) as ol, Server(a) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop", "session"], ollama_url=ol.url, watch_folders=False)
        w.register()
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})
        before = listed(cl)[RDP]
        assert before["explained_by"] == "rule" and before["explanation"] == before["why"]
        jobs = [j for j in cl.get("/jobs?plugin=security") if j["workflow"] == "explain"]
        assert len(jobs) == 1 and jobs[0]["input"]["key"] == RDP
        for _ in range(4):
            w.run_once(wait=1)
        f = listed(cl)[RDP]
        assert f["explained_by"] == "model" and f["explanation"] == EXPLAINED["explanation"]
        assert f["suggested_fix"] == EXPLAINED["fix"] and f["severity"] == "high"
        asked = json.loads(ol.requests[0]["messages"][1]["content"])
        assert asked["title"].startswith("Remote Desktop")


def test_without_a_model_the_rules_own_text_is_shown(tmp_path, monkeypatch):
    a = make(tmp_path, monkeypatch).open()
    with FakeOllama({"qwen2.5-coder:7b": ["ERROR"]}) as ol, Server(a) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop", "session"], ollama_url=ol.url, watch_folders=False)
        w.register()
        cl.post("/security/reports", {"worker": "pc", "report": report(3389)})
        for _ in range(4):
            w.run_once(wait=1)
        f = listed(cl)[RDP]
        assert f["explained_by"] == "rule" and f["explanation"] == f["why"] and f["suggested_fix"] == f["fix_hint"]
        assert f["why"] and f["fix_hint"]


def test_the_explain_job_only_uses_local_tiers():
    from argus.worker import explain

    class Ctx:
        input = {"key": "k", "title": "t"}

        def local_tiers(self):
            return []

    assert explain.explain(Ctx()) == {"kept": False, "problem": "no local model on this worker"}


def test_the_old_fields_are_all_still_there(tmp_path, monkeypatch):
    with Server(make(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        cl.post("/security/reports", {"worker": "pc", "report": report(3389, firewall=False)})
        body = cl.get("/security/findings")
        assert set(body) >= {"selfcheck", "findings", "machines"}
        for f in body["findings"]:
            assert set(f) >= {"id", "rule", "machine", "severity", "title", "why", "fix_hint", "evidence",
                              "state", "first_seen", "last_seen", "explanation", "suggested_fix"}
        assert {f["id"] for f in body["findings"]} == {"pc:tcp:3389", "pc:firewall"}


def test_is_my_network_safe_counts_the_open_serious_findings(tmp_path, monkeypatch):
    with Server(make(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        tool = {t["name"]: t for t in cl.get("/tools")}["is_my_network_safe"]
        assert tool["private"] is True
        assert "no machine" in findings.verdict({}, [], [])["summary"]
        r = {"pc": report(22)}
        ok = findings.verdict(r, [{"check": "c", "ok": True}], [{"severity": "medium"}])
        assert ok["safe"] is True and "1 smaller thing is waiting" in ok["summary"]
        bad = findings.verdict(r, [{"check": "c", "ok": False}], [{"severity": "high"}, {"severity": "critical"}])
        assert bad["safe"] is False and "2 serious risks" in bad["summary"] and bad["selfcheck_failed"] == ["c"]
        assert "192.168" not in json.dumps(bad)


def test_low_and_info_findings_start_no_model_job(tmp_path, monkeypatch):
    a = make(tmp_path, monkeypatch).open()
    with Server(a) as srv:
        cl = client(srv.url)
        rep = report(135, 8000, 22)  # info, low, medium
        rep["listening"].append({"proto": "udp", "addr": "0.0.0.0", "port": 60805, "pid": 1, "program": "Discord",
                                 "path": "", "user": "Sas"})
        cl.post("/security/reports", {"worker": "pc", "report": rep})
        assert len(listed(cl)) == 4
        jobs = [j for j in cl.get("/jobs?plugin=security") if j["workflow"] == "explain"]
        assert [j["input"]["key"] for j in jobs] == [SSH]


def test_old_gone_info_findings_are_forgotten_but_serious_ones_stay(tmp_path, monkeypatch):
    a = make(tmp_path, monkeypatch).open()
    day = 86400.0

    def at(now, *ports):
        run(a.store.write(lambda c: findings.sync_report(c, "pc", report(*ports), now)))
        return {f["key"] for f in run(a.store.read(lambda c: findings.listing(c, findings.STATES)))}

    at(0.0, 135, 3389)
    assert at(1 * day) == {"pc:windows-system:tcp:135", RDP}  # both just went
    assert at(20 * day) == {RDP}
