"""Waking the laptop from the PC: the packet, where it goes, and the supervisor's boot-time rule."""

from __future__ import annotations

import argparse

import pytest

from argus import supervisor
from argus.config import PowerConfig
from argus.devices import power
from argus.devices import wake_laptop as wl
from argus.devices.wake_laptop import LaptopWaker

MAC = "34:73:5A:C1:29:3B"
WIFI = "70:9C:D1:F4:0A:42"


class FakeSocket:
    sent: list[tuple[bytes, tuple[str, int]]] = []
    bound: list[tuple[str, int]] = []

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def setsockopt(self, *a):
        pass

    def bind(self, addr):
        FakeSocket.bound.append(addr)

    def sendto(self, data, addr):
        FakeSocket.sent.append((data, addr))


@pytest.fixture
def sock(monkeypatch):
    FakeSocket.sent, FakeSocket.bound = [], []
    monkeypatch.setattr(power.socket, "socket", FakeSocket)
    return FakeSocket


def test_the_magic_packet_is_six_ff_and_the_mac_sixteen_times():
    p = power.magic_packet(MAC)
    assert len(p) == 102 and p[:6] == b"\xff" * 6 and p[6:12] == bytes.fromhex("34735ac1293b")
    assert p[6:] == bytes.fromhex("34735ac1293b") * 16
    assert power.magic_packet("34-73-5a-c1-29-3b") == p


@pytest.mark.parametrize("bad", ["", "34:73:5A", "zz:73:5A:C1:29:3B"])
def test_a_bad_mac_is_refused(bad):
    with pytest.raises(ValueError):
        power.magic_packet(bad)


def test_it_goes_to_both_cards_every_broadcast_and_the_direct_address(sock):
    r = wl.wake_laptop([MAC, WIFI], "192.168.8.50", 9, lans=lambda: [("192.168.8.10", "192.168.8.255")])
    dests = {addr for _, addr in sock.sent}
    assert dests == {("255.255.255.255", 9), ("192.168.8.255", 9), ("192.168.8.50", 9)}
    assert sock.bound == [("192.168.8.10", 0)] * 2  # only the per-card send is bound to its card, once per MAC
    assert {d for d, _ in sock.sent} == {power.magic_packet(MAC), power.magic_packet(WIFI)}
    assert len(sock.sent) == 2 * 3 * power.WAKE_COPIES
    assert len(r["sent"]) == 6 and r["errors"] == []


def test_a_custom_broadcast_is_used_alone(sock):
    wl.wake_laptop([MAC], None, 7, broadcast="192.168.8.255", lans=lambda: [("1.1.1.1", "x")])
    assert {addr for _, addr in sock.sent} == {("192.168.8.255", 7)}


def test_no_mac_or_no_network_is_an_error(sock, monkeypatch):
    with pytest.raises(ValueError):
        wl.wake_laptop([], None)
    monkeypatch.setattr(power.socket, "socket", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    with pytest.raises(OSError):
        wl.wake_laptop([MAC], None, lans=lambda: [])


def test_windows_cards_become_broadcasts():
    rows = [{"IPAddress": "192.168.8.192", "PrefixLength": 24, "InterfaceAlias": "Ethernet"},
            {"IPAddress": "172.20.0.1", "PrefixLength": 20, "InterfaceAlias": "vEthernet (WSL)"},
            {"IPAddress": "127.0.0.1", "PrefixLength": 8, "InterfaceAlias": "Loopback Pseudo-Interface 1"}]
    assert power.broadcasts_from(wl.windows_rows(rows)) == [("192.168.8.192", "192.168.8.255")]
    assert wl.windows_rows(rows[0])[0]["ifname"] == "Ethernet"  # a single card comes as one object


def test_cli_with_a_mac_needs_no_config(sock, capsys):
    assert wl.main(["--mac", MAC.lower(), "--config", "no-such.yaml"]) == 0
    assert sock.sent and "Wake sent" in capsys.readouterr().out
    assert wl.main(["--mac", "nope", "--config", "no-such.yaml"]) == 1
    assert wl.main(["--config", "no-such.yaml"]) == 2


def test_config_macs_are_validated_like_pc_mac():
    assert PowerConfig(laptop_macs=["34-73-5a-c1-29-3b", MAC]).laptop_macs == [MAC]
    assert PowerConfig().laptop_macs == [] and PowerConfig().wake_laptop_at_boot is True
    assert PowerConfig(laptop_ip="192.168.8.50").laptop_ip == "192.168.8.50"
    with pytest.raises(ValueError, match="laptop_macs"):
        PowerConfig(laptop_macs=["12:34"])
    with pytest.raises(ValueError, match="laptop_ip"):
        PowerConfig(laptop_ip="nope")
    with pytest.raises(ValueError, match="pc_ip"):
        PowerConfig(pc_ip="nope")


class Rig:
    """A waker with a fake clock, a fake "Argus answers?" and a counted wake."""

    def __init__(self, up=False):
        self.now, self.up, self.woke, self.fail = 1000.0, up, 0, False
        self.w = LaptopWaker(lambda: self.up, self._wake, lambda: self.now)

    def _wake(self):
        if self.fail:
            raise OSError("no network")
        self.woke += 1
        return ["x"]

    def run(self, seconds, step=2.0):
        end = self.now + seconds
        while self.now < end:
            self.now += step
            self.w.tick()


def test_argus_answering_means_no_wake():
    r = Rig(up=True)
    r.run(600)
    assert r.woke == 0 and r.w.done


def test_argus_answering_late_but_in_time_means_no_wake():
    r = Rig()
    r.run(100)
    r.up = True
    r.run(100)
    assert r.woke == 0 and r.w.done


def test_silence_wakes_the_laptop_once_after_two_minutes_then_rechecks(caplog):
    r = Rig()
    r.run(110)
    assert r.woke == 0
    r.run(30)
    assert r.woke == 1 and not r.w.done
    r.run(100)
    assert not r.w.done
    with caplog.at_level("INFO", logger="argus.wake_laptop"):
        r.run(100)
    assert r.woke == 1 and r.w.done
    assert "still doesn't answer" in caplog.text


def test_the_laptop_coming_back_is_logged(caplog):
    r = Rig()
    r.run(130)
    r.up = True
    with caplog.at_level("INFO", logger="argus.wake_laptop"):
        r.run(30)
    assert r.woke == 1 and r.w.done and "woke" in caplog.text


def test_a_failed_send_is_logged_and_not_retried():
    r = Rig()
    r.fail = True
    r.run(1000)
    assert r.woke == 0 and r.w.done


def test_the_supervisor_only_arms_it_with_the_setting_and_macs():
    def cfg(**kw):
        return argparse.Namespace(power=PowerConfig(**kw))

    assert supervisor.laptop_waker("http://x:8600", None) is None  # no argus.yaml on this PC
    assert supervisor.laptop_waker("http://x:8600", cfg()) is None  # no MACs
    assert supervisor.laptop_waker("http://x:8600", cfg(laptop_macs=[MAC], wake_laptop_at_boot=False)) is None
    assert isinstance(supervisor.laptop_waker("http://x:8600", cfg(laptop_macs=[MAC])), LaptopWaker)


def test_the_pc_wake_still_sends_what_it_sent(sock):
    from argus.config import Config
    from argus.devices.power import PowerManager

    cfg = Config.model_validate({"power": {"pc_mac": "04:7C:16:AB:CD:EF", "pc_ip": "192.168.8.192", "mode": "real"}})
    pm = PowerManager(None, cfg)  # type: ignore[arg-type]
    pm.find_lans = lambda: [("192.168.8.10", "192.168.8.255")]
    pm.neighbour = lambda ip: None
    r = pm.wake()
    assert r["sent"] and r["to"] == ["255.255.255.255", "192.168.8.255 (from 192.168.8.10)", "192.168.8.192"]
    assert {a for _, a in sock.sent} == {("255.255.255.255", 9), ("192.168.8.255", 9), ("192.168.8.192", 9)}
    assert all(d == power.magic_packet("04:7C:16:AB:CD:EF") for d, _ in sock.sent)
