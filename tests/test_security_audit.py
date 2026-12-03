"""Argus Sentry, plan 1 task 1: what each plugin reaches (and tries to). ctx.http traces every answer's status and
size and every refused call (a few per host per job), and argusd sums them per plugin next to what the manifest
allows."""

from __future__ import annotations

import io
import json
import time

import pytest

from argus.security import audit
from argus.worker.plugins import Http, PermissionDenied


class _Answer(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http(hosts, traced):
    h = Http("weather", hosts, lambda kind, data: traced.append((kind, data)))
    h._opener = type("O", (), {"open": lambda self, req, timeout=None: _Answer(b'{"t": 31}')})()
    return h


def test_http_records_status_and_size():
    traced = []
    status, body = http(["api.open-meteo.com"], traced).request("GET", "https://api.open-meteo.com/v1/x")
    assert status == 200 and body == b'{"t": 31}'
    assert traced == [("http.request", {"method": "GET", "host": "api.open-meteo.com", "status": 200, "bytes": 9})]


def test_refused_calls_are_traced_a_few_times_per_host():
    traced = []
    h = http(["api.open-meteo.com"], traced)
    for _ in range(8):
        with pytest.raises(PermissionDenied):
            h.request("GET", "https://evil.example/steal")
    refused = [d for k, d in traced if k == "http.refused"]
    assert len(refused) == audit.REFUSED_TRACED and refused[0]["host"] == "evil.example"
    assert refused[-1]["count"] == audit.REFUSED_TRACED


def events(*rows):
    now = time.time()
    return [{"from_component": p, "kind": k, "data": json.dumps(d), "at": now} for p, k, d in rows]


def test_plugin_traffic_sums_per_plugin_and_host():
    rows = events(("weather", "http.request", {"host": "api.open-meteo.com", "status": 200, "bytes": 900}),
                  ("weather", "http.request", {"host": "api.open-meteo.com", "status": 200, "bytes": 100}),
                  ("weather", "http.refused", {"host": "evil.example", "count": 1}),
                  ("gmail", "http.request", {"host": "gmail.googleapis.com", "status": 401, "bytes": 0}),
                  ("weather", "http.request", {"host": "old.example"}))  # an event from before status was kept
    out = audit.summarise(rows, {"weather": ["api.open-meteo.com"], "gmail": ["gmail.googleapis.com"],
                                 "idle": ["x.example"]})
    by = {p["plugin"]: p for p in out}
    w = {h["host"]: h for h in by["weather"]["hosts"]}
    assert w["api.open-meteo.com"]["calls"] == 2 and w["api.open-meteo.com"]["bytes"] == 1000
    assert w["evil.example"] == {**w["evil.example"], "calls": 0, "refused": 1, "allowed": False}
    assert w["api.open-meteo.com"]["allowed"] and by["weather"]["may"] == ["api.open-meteo.com"]
    assert by["gmail"]["hosts"][0]["errors"] == 1
    assert by["idle"]["hosts"] == []  # a plugin that called nothing is listed too
    assert by["weather"]["refused"] == 1


def test_security_plugins_api(tmp_path, monkeypatch):
    from argus.config import load_config
    from argus.context import Argus
    from test_worker import Server, client

    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    argus = Argus(load_config(tmp_path / "argus.yaml"))
    with Server(argus.open()) as srv:
        cl = client(srv.url)
        argus.store.write_sync(lambda c: c.execute(
            "INSERT INTO events (id, job_id, step, kind, from_component, to_component, data, at, created_at, "
            "updated_at) VALUES ('e1', NULL, NULL, 'http.request', 'weather', NULL, ?, ?, ?, ?)",
            (json.dumps({"host": "api.open-meteo.com", "status": 200, "bytes": 5}), time.time(), time.time(),
             time.time())))
        got = cl.get("/security/plugins?days=7")
        hit = next(p for p in got["plugins"] if p["plugin"] == "weather")
        assert hit["hosts"][0]["host"] == "api.open-meteo.com" and got["days"] == 7


def test_hosts_from_a_plugins_settings_count_as_allowed(tmp_path, monkeypatch):
    """diary's manifest says config:lifehub_url: its calls to that address are allowed, not strays."""
    from argus.config import load_config
    from argus.context import Argus
    from test_worker import Server, client

    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    (tmp_path / "argus.yaml").write_text(
        f"logging:\n  file: null\nplugins:\n  dirs: ['{(root / 'plugins').as_posix()}']\n"
        "  config:\n    diary: {lifehub_url: 'http://127.0.0.1:8081'}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    argus = Argus(load_config(tmp_path / "argus.yaml"))
    with Server(argus.open()) as srv:
        cl = client(srv.url)
        argus.store.write_sync(lambda c: c.execute(
            "INSERT INTO events (id, job_id, step, kind, from_component, to_component, data, at, created_at, "
            "updated_at) VALUES ('e2', NULL, NULL, 'http.request', 'diary', NULL, ?, ?, ?, ?)",
            (json.dumps({"host": "127.0.0.1", "status": 200, "bytes": 5}), time.time(), time.time(), time.time())))
        diary = next(p for p in cl.get("/security/plugins")["plugins"] if p["plugin"] == "diary")
        assert "127.0.0.1" in diary["may"] and not any(h.startswith("config:") for h in diary["may"])
        assert diary["hosts"][0] == {**diary["hosts"][0], "host": "127.0.0.1", "allowed": True}
