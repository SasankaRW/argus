"""The phone gets home: Argus asks "Wake the PC?" and never wakes by itself."""

from __future__ import annotations

from pathlib import Path

import pytest

from argus.config import load_config
from argus.context import Argus
from argus.devices import power
from argus.devices.power import is_home, networks_from
from argus.worker import Worker
from test_worker import Server, client

MAC = "power:\n  pc_mac: 04:7C:16:AB:CD:EF\n"
HOME = {"wifi_ip": "192.168.8.57", "prefix": 24}


def make(tmp_path: Path, extra: str = MAC, nets=("192.168.8.0/24",)) -> Argus:
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\njobs:\n  watchdog_interval_seconds: 0.1\n" + extra,
                                         encoding="utf-8")
    a = Argus(load_config(tmp_path / "argus.yaml"))
    a.power.find_networks = lambda: list(nets)
    return a


def no_wake(monkeypatch):
    """Anything that sends a wake packet fails the test."""
    def boom(*a, **k):
        raise AssertionError("arriving home must never wake the PC")

    monkeypatch.setattr(power.PowerManager, "wake", boom)


def test_networks_come_from_the_cards_and_skip_tailscale():
    def card(name, local, n):
        return {"ifname": name, "flags": ["UP"], "addr_info": [{"family": "inet", "local": local, "prefixlen": n}]}

    ip = [card("eth0", "192.168.8.2", 24), card("tailscale0", "100.64.1.2", 32), card("lo", "127.0.0.1", 8)]
    assert networks_from(ip) == ["192.168.8.0/24"]
    assert is_home("192.168.8.57", ["192.168.8.0/24"]) and not is_home("10.0.0.5", ["192.168.8.0/24"])
    assert not is_home("nonsense", ["192.168.8.0/24"]) and not is_home("192.168.8.5", ["bad"])


def test_home_with_the_pc_off_asks_with_one_wake_button(tmp_path, monkeypatch):
    no_wake(monkeypatch)
    with Server(make(tmp_path).open()) as srv:
        cl = client(srv.url)
        assert cl.post("/phone/arrived", HOME) == {"prompted": True}
        msgs = cl.get("/phone/inbox?device=t")["messages"]
        assert len(msgs) == 1
        m = msgs[0]
        assert m["title"] == "You're home" and m["message"] == "Wake the PC?"
        assert m["card"] == "arrive"  # app 1.11 and later show the animated card for it
        assert m["priority"] == 4  # the phone's "Approvals and warnings" channel: it pops up
        assert m["actions"] == [{"action": "http", "label": "Wake", "url": "/power/wake", "method": "POST",
                                 "clear": True}]
        events = cl.get("/events?limit=50")
        rows = events["events"] if isinstance(events, dict) else events
        assert any(e["kind"] == "power.arrive_prompt" for e in rows)
        assert cl.get("/power")["wake_check"] is None  # nothing was sent


def test_not_home_says_nothing(tmp_path, monkeypatch):
    no_wake(monkeypatch)
    with Server(make(tmp_path).open()) as srv:
        cl = client(srv.url)
        out = cl.post("/phone/arrived", {"wifi_ip": "10.1.2.3", "prefix": 24})
        assert out == {"prompted": False, "why": "not home"}
        assert cl.get("/phone/inbox?device=t")["messages"] == []


def test_home_networks_in_the_config_count_as_home(tmp_path):
    a = make(tmp_path, MAC + "  home_networks: [10.1.2.0/24]\n")
    with Server(a.open()) as srv:
        assert client(srv.url).post("/phone/arrived", {"wifi_ip": "10.1.2.3", "prefix": 24}) == {"prompted": True}


def test_pc_already_on_is_left_alone(tmp_path, monkeypatch):
    no_wake(monkeypatch)
    with Server(make(tmp_path).open()) as srv:
        cl = client(srv.url)
        Worker(cl, "pc", capabilities=["desktop", "gpu"], watch_folders=False).register()
        assert cl.post("/phone/arrived", HOME) == {"prompted": False, "why": "pc on"}


def test_asked_once_then_cooldown(tmp_path, monkeypatch):
    no_wake(monkeypatch)
    with Server(make(tmp_path).open()) as srv:
        cl = client(srv.url)
        assert cl.post("/phone/arrived", HOME)["prompted"] is True
        assert cl.post("/phone/arrived", HOME) == {"prompted": False, "why": "recently"}
        assert len(cl.get("/phone/inbox?device=t")["messages"]) == 1


def test_a_short_cooldown_lets_the_next_arrival_ask_again(tmp_path):
    import time as _t

    a = make(tmp_path, MAC + "  arrive_prompt_cooldown_minutes: 1\n")
    with Server(a.open()) as srv:
        cl = client(srv.url)
        assert cl.post("/phone/arrived", HOME)["prompted"] is True
        real = _t.time
        _t.time = lambda: real() + 120  # two minutes later (the route reads the clock when it runs)
        try:
            assert cl.post("/phone/arrived", HOME)["prompted"] is True
        finally:
            _t.time = real


def test_switched_off(tmp_path, monkeypatch):
    no_wake(monkeypatch)
    with Server(make(tmp_path, MAC + "  arrive_prompt: false\n").open()) as srv:
        assert client(srv.url).post("/phone/arrived", HOME) == {"prompted": False, "why": "off"}


def test_no_mac_means_no_wake(tmp_path, monkeypatch):
    no_wake(monkeypatch)
    with Server(make(tmp_path, "").open()) as srv:
        assert client(srv.url).post("/phone/arrived", HOME) == {"prompted": False, "why": "no wake"}


def test_bad_address_is_refused(tmp_path):
    from argus.worker.client import ApiError

    with Server(make(tmp_path).open()) as srv:
        with pytest.raises(ApiError):
            client(srv.url).post("/phone/arrived", {"wifi_ip": "x", "prefix": 24})
