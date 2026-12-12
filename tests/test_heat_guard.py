"""The heat guard: after a wake, temperatures climbing at idle tell the phone and shut the PC down."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from argus.config import load_config
from argus.context import Argus
from argus.devices import heat_guard as hg
from argus.devices.heat_guard import GuardSettings, HeatGuard, Reading
from argus.worker.client import ApiError
from conftest import run
from test_worker import Server, client


class Rig:
    """A guard with a fake clock, fake sensors and a recorded phone and shutdown."""

    def __init__(self, **settings):
        self.now = 1_000_000.0
        self.reading = Reading(cpu_c=40, gpu_c=40, cpu_load=2, gpu_load=0, user_idle_s=3600)
        self.told: list[dict] = []
        self.shut: list[str] = []
        self.g = HeatGuard(GuardSettings(**settings), lambda: self.reading, self.told.append, self.shut.append,
                           clock=lambda: self.now, boot_time=self.now)

    def run(self, seconds: float, step: float = 30, **reading) -> str:
        for k, v in reading.items():
            setattr(self.reading, k, v)
        state = self.g.state
        end = self.now + seconds
        while self.now < end:
            self.now += step
            state = self.g.tick()
        return state


def test_cool_idle_pc_is_left_alone_and_the_watch_ends():
    r = Rig()
    assert r.run(46 * 60) == "done"
    assert r.told == [] and r.shut == []


def test_over_the_limit_twice_at_idle_warns_then_shuts_down():
    r = Rig(grace_seconds=120)
    assert r.run(30, gpu_c=82) == "watching"  # once is not enough (a spike)
    assert r.run(30) == "warned"
    assert r.told[0]["action"] == "shutdown" and "GPU at 82" in r.told[0]["reason"]
    assert r.told[0]["temps"] == {"cpu": 40, "gpu": 82} and r.told[0]["in_seconds"] == 120
    assert r.shut == []
    assert r.run(150) == "shut_down"
    assert len(r.shut) == 1 and "GPU" in r.shut[0]
    assert r.run(600) == "shut_down" and len(r.shut) == 1  # once


def test_a_steady_climb_at_idle_counts_even_under_the_limit():
    r = Rig(climb_c=15, climb_minutes=10, climb_floor_c=60)
    temps = iter(range(48, 100, 2))  # +2 °C every 30 s at idle
    state = "watching"
    for _ in range(20):
        state = r.run(30, cpu_c=next(temps))
        if state == "warned":
            break
    assert state == "warned"
    assert "CPU climbed" in r.told[0]["reason"] and r.told[0]["temps"]["cpu"] < 85


def test_load_is_allowed_to_be_warm():
    r = Rig()
    assert r.run(10 * 60, gpu_c=83, gpu_load=95) == "watching"  # a job on the GPU: warm is fine
    assert r.told == []
    assert r.run(30, gpu_load=0) == "watching"  # the idle record starts again: one hot reading only
    assert r.run(30) == "warned"


def test_someone_at_the_pc_stands_the_guard_down():
    r = Rig()
    assert r.run(30, user_idle_s=5) == "done"
    assert r.run(10 * 60, gpu_c=95, user_idle_s=3600) == "done" and r.shut == []


def test_coming_back_during_the_grace_period_cancels():
    r = Rig(grace_seconds=120)
    r.run(60, gpu_c=90)
    assert r.g.state == "warned"
    assert r.run(30, user_idle_s=2) == "cancelled"
    assert r.run(600) == "cancelled" and r.shut == []
    assert r.told[-1]["action"] == "cancelled"


def test_watch_mode_only_alerts():
    r = Rig(mode="watch")
    assert r.run(60, cpu_c=90) == "alerted"
    assert r.run(600) == "alerted"
    assert [t["action"] for t in r.told] == ["alert"] and r.shut == []


def test_off_does_nothing():
    r = Rig(mode="off")
    assert r.run(60, cpu_c=99) == "off" and r.told == [] and r.shut == []


def test_a_wake_from_sleep_starts_a_new_watch():
    r = Rig()
    assert r.run(46 * 60) == "done"
    r.now += 3 * 3600  # asleep: the clock jumps
    r.g.tick()
    assert r.g.state == "watching"
    assert r.run(60, gpu_c=90) == "warned"


def test_no_sensors_at_all_is_quiet():
    r = Rig()
    assert r.run(46 * 60, cpu_c=None, gpu_c=None, cpu_load=None, gpu_load=None, user_idle_s=None) == "done"
    assert r.told == []


def test_argusd_down_still_shuts_down():
    r = Rig(grace_seconds=0)

    def boom(body):
        raise ConnectionError("Calypso is off")

    r.g.notify = boom
    assert r.run(90, gpu_c=95) == "shut_down" and len(r.shut) == 1


def test_parsers():
    assert hg.parse_smi("43.54, 0 %") == (43.54, 0.0)
    assert hg.parse_smi("[N/A], 12 %") == (None, 12.0)
    assert hg.parse_cpu("61.5\r\n") == 61.5
    assert hg.parse_cpu("") is None and hg.parse_cpu("-273.15") is None and hg.parse_cpu("nope") is None


def test_settings_come_from_argus_yaml(tmp_path: Path):
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\npower:\n  heat_guard:\n    mode: watch\n"
                                         "    gpu_limit_c: 75\n", encoding="utf-8")
    s = GuardSettings.from_config(load_config(tmp_path / "argus.yaml").power.heat_guard)
    assert s.mode == "watch" and s.gpu_limit_c == 75 and s.cpu_limit_c == 85
    assert GuardSettings.from_config(None).mode == "on"
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\npower:\n  heat_guard:\n    mode: maybe\n",
                                         encoding="utf-8")
    with pytest.raises(Exception, match="mode"):
        load_config(tmp_path / "argus.yaml")


def make(tmp_path: Path) -> Argus:
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\njobs:\n  watchdog_interval_seconds: 0.1\n",
                                         encoding="utf-8")
    return Argus(load_config(tmp_path / "argus.yaml"))


def test_argusd_tells_the_phone(tmp_path: Path):
    a = make(tmp_path)
    with Server(a.open()) as srv:
        cl = client(srv.url)
        assert cl.post("/power/heat", {"action": "shutdown", "reason": "GPU at 88 °C while idle (limit 80 °C)",
                                       "temps": {"gpu": 88, "evil": "x"}, "in_seconds": 120}) == {"ok": True}
        with pytest.raises(ApiError) as e:
            cl.post("/power/heat", {"action": "explode"})
        assert e.value.status == 422
        rows = run(a.store.read(lambda c: c.execute("SELECT payload FROM outbox WHERE kind = 'phone'").fetchall()))
        ev = run(a.store.read(lambda c: c.execute("SELECT data FROM events WHERE kind = 'power.heat'").fetchall()))
    assert len(rows) == 1
    msg = json.loads(rows[0]["payload"])
    assert msg["title"] == "PC too hot: shutting down in 3 min" and msg["priority"] == 5
    assert "dust cover" in msg["message"] and "88 °C" in msg["message"]
    data = json.loads(ev[0]["data"])
    assert len(ev) == 1 and data["temps"] == {"gpu": 88} and data["action"] == "shutdown"


def test_the_supervisor_builds_it_from_the_config(tmp_path: Path):
    from argus import supervisor

    g = supervisor.heat_guard("http://127.0.0.1:1", None, None)  # no argus.yaml on the PC: on, with defaults
    assert isinstance(g, HeatGuard) and g.s.mode == "on"
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\npower:\n  heat_guard:\n    mode: 'off'\n",
                                         encoding="utf-8")
    assert supervisor.heat_guard("http://127.0.0.1:1", None, load_config(tmp_path / "argus.yaml")) is None


def test_keep_it_on_from_the_phone_cancels_the_shutdown():
    r = Rig(grace_seconds=120)
    keep = {"on": False}
    r.g.kept = lambda: keep["on"]
    assert r.run(60, gpu_c=90) == "warned"
    keep["on"] = True
    assert r.run(30) == "cancelled"
    assert r.run(600) == "cancelled" and r.shut == []


def test_argusd_away_during_the_grace_period_still_shuts_down():
    r = Rig(grace_seconds=60)

    def away():
        raise ConnectionError("no answer")

    r.g.kept = away
    r.run(60, gpu_c=90)
    assert r.run(120) == "shut_down" and len(r.shut) == 1


def test_the_desk_file_says_who_is_at_the_pc(tmp_path: Path):
    f = tmp_path / "desk-input.json"
    assert hg.read_desk_input(f, 1000.0) is None  # no file: unknown
    hg.write_desk_input(f, 4.0, 1000.0)
    assert hg.read_desk_input(f, 1010.0) == 14.0  # idle grows while the file ages
    assert hg.read_desk_input(f, 1000.0 + hg.DESK_FRESH_S + 1) is None  # the desk supervisor stopped: unknown
    hg.write_desk_input(f, None, 2000.0)  # nothing to say: the old file stays
    assert hg.read_desk_input(f, 1010.0) == 14.0
    f.write_text("not json", encoding="utf-8")
    assert hg.read_desk_input(f, 1000.0) is None


def test_keep_it_on_reaches_the_guard_through_argusd(tmp_path: Path):
    a = make(tmp_path)
    with Server(a.open()) as srv:
        cl = client(srv.url)
        assert cl.get("/power/heat") == {"keep": False}
        cl.post("/power/heat", {"action": "shutdown", "reason": "GPU at 88 °C while idle", "in_seconds": 120})
        rows = run(a.store.read(lambda c: c.execute("SELECT payload FROM outbox WHERE kind = 'phone'").fetchall()))
        assert cl.post("/power/heat/keep") == {"ok": True}
        assert cl.get("/power/heat") == {"keep": True}
    msg = json.loads(rows[0]["payload"])
    assert msg["actions"] == [{"action": "http", "label": "Keep it on", "url": "/power/heat/keep", "method": "POST",
                               "clear": True}]
    assert "Keep it on" in msg["message"] and "shutdown /a" in msg["message"]
