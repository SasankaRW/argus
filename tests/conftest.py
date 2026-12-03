from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest

from argus.config import JobsConfig
from argus.db import Store
from argus.jobs import JobStore


class FakeClock:
    def __init__(self, start: float = 1_000_000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "argus.db"


@pytest.fixture
def store(db_path: Path):
    s = Store(db_path).open()
    yield s
    s.close()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def jobs(store: Store, clock: FakeClock) -> JobStore:
    cfg = JobsConfig(lease_seconds=60, max_attempts=3, backoff_seconds=[10, 60, 600], plugin_queue_limit=100,
                     plugin_concurrency=50)
    return JobStore(store, cfg, clock=clock)


@pytest.fixture(autouse=True)
def _reset_logging():
    """argusd's setup_logging swaps root handlers; put pytest's back after each test."""
    root = logging.getLogger()
    before = list(root.handlers)
    level = root.level
    yield
    for h in list(root.handlers):
        if h not in before:
            root.removeHandler(h)
            h.close()
    for h in before:
        if h not in root.handlers:
            root.addHandler(h)
    root.setLevel(level)


@pytest.fixture(autouse=True)
def _no_overlay(monkeypatch):
    """Tests never open Ari's frame and cursor on the screen (argus/worker/overlay.py)."""
    monkeypatch.setenv("ARGUS_NO_OVERLAY", "1")


@pytest.fixture(autouse=True)
def _no_real_claude(monkeypatch):
    """Tests never call the real claude CLI (it may be installed here); fake_claude scripts use a full path."""
    import shutil

    import argus.models.providers as prov

    real = shutil.which
    monkeypatch.setattr(prov.shutil, "which", lambda cmd, *a, **k: None if cmd == "claude" else real(cmd, *a, **k))


@pytest.fixture(autouse=True)
def _no_morning_brief(monkeypatch, request):
    """The morning brief depends on the clock; tests that want it use the `brief` marker."""
    if request.node.get_closest_marker("brief") is None:
        import argus.context

        monkeypatch.setattr(argus.context, "brief_due", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _no_nightly_backup(monkeypatch, request):
    """The nightly backup starts on the clock (after 02:30); outside test_backup it only adds surprise jobs."""
    if request.node.get_closest_marker("nightly_backup") is None:
        import argus.context

        async def nothing(self):
            return None

        monkeypatch.setattr(argus.context.Argus, "backup_tick", nothing)


def _not_send(t) -> bool:
    """A thread another part of Argus started (the app's voice-warm, ...): not Send's to stop."""
    mod = getattr(getattr(t, "_target", None), "__module__", "") or ""
    return mod.startswith("argus.") and not mod.startswith("argus.send") or t.name.startswith("voice-")


@pytest.fixture(autouse=True)
def _send_tests_leave_no_threads(request):
    """Argus Send tests start agents (servers, loops, mDNS): none of it may outlive the test."""
    if not request.node.fspath.basename.startswith("test_send_"):
        yield
        return
    import threading
    import time

    before = set(threading.enumerate())
    yield
    end = time.time() + 3
    while time.time() < end:
        extra = [t for t in threading.enumerate() if t not in before and t.is_alive() and not _not_send(t)]
        if not extra:
            return
        time.sleep(0.05)
    raise AssertionError(f"threads left running after the test: {[t.name for t in extra]}")
