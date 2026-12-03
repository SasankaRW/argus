"""Argus Sentry, plan 1 task 3: the worker relays the local sentry's report; argusd keeps the latest per machine."""

from __future__ import annotations

from pathlib import Path

from argus.config import load_config
from argus.context import Argus
from argus.worker.sentry_relay import SentryRelay
from test_worker import Server, client

REPORT = {"v": "sentry.report.v1", "machine": "SasPC", "os": "windows", "at": 1.0, "sentry": "0.1.0",
          "interfaces": [{"name": "Ethernet", "addrs": ["192.168.8.192"], "kind": "lan"}],
          "listening": [{"proto": "tcp", "addr": "0.0.0.0", "port": 3389, "pid": 1, "program": "svchost",
                         "path": "", "user": "SYSTEM"}],
          "connections": [], "firewall": {"enabled": True, "profiles": {"public": True}, "source": "netsh"},
          "errors": []}


def test_relay_posts_the_report():
    posted = []
    relay = SentryRelay(lambda path, body: posted.append((path, body)), "pc", ask=lambda req: dict(REPORT))
    assert relay.once()
    assert posted == [("/security/reports", {"worker": "pc", "report": REPORT})]


def test_relay_quiet_when_no_sentry(caplog):
    def missing(req):
        raise FileNotFoundError("no pipe")

    posted = []
    relay = SentryRelay(lambda path, body: posted.append(body), "pc", ask=missing)
    with caplog.at_level("INFO", logger="argus.sentry"):
        assert not relay.once() and not relay.once()
    assert posted == [] and len([r for r in caplog.records if "no argus-sentry" in r.getMessage()]) == 1


def argus_app(tmp_path: Path, monkeypatch) -> Argus:
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return Argus(load_config(tmp_path / "argus.yaml"))


def test_reports_api_keeps_latest_per_machine(tmp_path, monkeypatch):
    with Server(argus_app(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        assert cl.post("/security/reports", {"worker": "pc", "report": REPORT}) == {"ok": True}
        newer = {**REPORT, "at": 2.0, "listening": []}
        cl.post("/security/reports", {"worker": "pc", "report": newer})
        cl.post("/security/reports", {"worker": "laptop", "report": {**REPORT, "machine": "calypso", "os": "linux"}})
        ms = {m["machine"]: m for m in cl.get("/security/machines")["machines"]}
        assert set(ms) == {"pc", "laptop"} and ms["pc"]["listening"] == 0 and ms["laptop"]["host"] == "calypso"
        assert ms["pc"]["silent"] is False and ms["pc"]["firewall"]["source"] == "netsh"


def test_report_wrong_version_refused(tmp_path, monkeypatch):
    import pytest

    from argus.worker.client import ApiError

    with Server(argus_app(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        with pytest.raises(ApiError) as e:
            cl.post("/security/reports", {"worker": "pc", "report": {**REPORT, "v": "sentry.report.v9"}})
        assert "unknown report version" in str(e.value)
        assert cl.get("/security/machines")["machines"] == []
