"""Argus Sentry step 5: learned baselines (new destination, port, device), beaconing, and device port rules."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from argus.security import watch

MIGRATIONS = Path(__file__).resolve().parents[1] / "core" / "argus" / "db" / "migrations"
DAY = 86400.0


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    for name in ("0023_security.sql", "0025_security_watch.sql"):
        c.executescript((MIGRATIONS / name).read_text(encoding="utf-8"))
    return c


IFACES = [{"name": "eth0", "addrs": ["192.168.8.178"], "kind": "lan"}]


def report(conns=(), ports=(), devices=()):
    return {"v": "sentry.report.v1", "machine": "calypso", "interfaces": IFACES, "firewall": {}, "errors": [],
            "listening": [{"proto": "tcp", "addr": "0.0.0.0", "port": p, "program": "app"} for p in ports],
            "connections": [{"proto": "tcp", "local": "192.168.8.178:5000", "remote": f"{ip}:443", "program": prog,
                             "state": "established"} for prog, ip in conns],
            "devices": list(devices)}


def save_report(conn, rep, machine="laptop"):
    import json
    conn.execute("INSERT OR REPLACE INTO security_reports VALUES (?, ?, 0, 0, ?)",
                 (machine, "calypso", json.dumps(rep)))


def test_nothing_is_new_while_still_learning(conn):
    watch.observe(conn, "laptop", report(conns=[("curl", "93.184.216.34")], ports=[22]), 0)
    watch.observe(conn, "laptop", report(conns=[("curl", "1.2.3.4")], ports=[22, 9999]), 3 * DAY)
    assert watch.new_things(conn, 3 * DAY) == []


def test_new_destination_port_and_device_after_the_window(conn):
    dev = {"ip": "192.168.8.20", "mac": "aa:bb:cc:00:00:01", "name": "", "via": "arp", "open_ports": []}
    watch.observe(conn, "laptop", report(conns=[("curl", "93.184.216.34")], ports=[22], devices=[dev]), 0)
    watch.observe(conn, "laptop", report(conns=[("curl", "93.184.216.34")], ports=[22], devices=[dev]), 6 * DAY)
    new_dev = {"ip": "192.168.8.99", "mac": "aa:bb:cc:00:00:99", "name": "", "via": "arp", "open_ports": []}
    rep = report(conns=[("curl", "93.184.216.34"), ("curl", "1.2.3.4")], ports=[22, 9999], devices=[dev, new_dev])
    save_report(conn, rep)
    watch.observe(conn, "laptop", rep, 8 * DAY)
    found = {f["rule"]: f for f in watch.new_things(conn, 8 * DAY)}
    assert set(found) == {"new-destination", "new-listening-port", "new-device"}
    assert found["new-destination"]["evidence"] == {"program": "curl", "dest": "1.2.3.4"}
    assert found["new-destination"]["severity"] == "low" and "curl" in found["new-destination"]["title"]
    assert found["new-listening-port"]["evidence"]["port"] == 9999
    assert found["new-device"]["evidence"]["device"]["ip"] == "192.168.8.99"
    assert all(f["why"] and f["fix_hint"] for f in found.values())
    # it ages out
    assert watch.new_things(conn, 8 * DAY + 8 * DAY) == []


def test_local_only_ports_and_loopback_are_not_baselined(conn):
    rep = report(conns=[("x", "127.0.0.1")], ports=[])
    rep["listening"] = [{"proto": "tcp", "addr": "127.0.0.1", "port": 8600, "program": "python"}]
    watch.observe(conn, "laptop", rep, 0)
    assert conn.execute("SELECT COUNT(*) FROM security_seen").fetchone()[0] == 0


def test_chatty_program_is_not_judged_by_destinations(conn):
    many = [("firefox", f"203.0.113.{i}") for i in range(1, 100)]
    watch.observe(conn, "laptop", report(conns=many[:5]), 0)
    watch.observe(conn, "laptop", report(conns=many[:5]), 8 * DAY)
    watch.observe(conn, "laptop", report(conns=many), 9 * DAY)
    assert watch.new_things(conn, 9 * DAY) == []


def test_device_with_risky_port():
    dev = {"ip": "192.168.8.30", "mac": "", "name": "", "via": "arp", "open_ports": [80, 23, 5900]}
    found = watch.device_findings({"laptop": {"devices": [dev]}})
    assert {(f["rule"], f["severity"]) for f in found} == {("device-telnet-ftp", "medium"),
                                                           ("device-remote-access", "low")}


def times(gap, n, start=0.0, jitter=()):
    out, t = [], start
    for i in range(n):
        out.append(t)
        t += gap + (jitter[i % len(jitter)] if jitter else 0)
    return out


BEACON = watch.settings()["beacon"]


def test_steady_gaps_are_a_beacon_and_irregular_are_not():
    assert watch.is_beacon(times(300, 10), BEACON) == 300
    assert watch.is_beacon(times(300, 10, jitter=(20, -20, 30, -30)), BEACON) is not None
    assert watch.is_beacon(times(300, 10, jitter=(250, -200, 400, -150)), BEACON) is None
    assert watch.is_beacon(times(300, 5), BEACON) is None  # too few
    assert watch.is_beacon(times(60, 20), BEACON) is None  # faster than the reports can tell


def test_beaconing_finding_from_connection_starts(conn):
    # a report each minute; the connection to a public address is open for one report in every five
    for minute in range(0, 70):
        on = minute % 5 == 0
        watch.observe(conn, "laptop", report(conns=[("updater", "93.184.216.34")] if on else []), minute * 60.0)
    found = watch.beacons(conn)
    assert len(found) == 1 and found[0]["rule"] == "beaconing" and found[0]["severity"] == "medium"
    assert "every 5 minutes" in found[0]["title"] and found[0]["evidence"]["dest"] == "93.184.216.34"


def test_beaconing_ignores_private_destinations_and_listed_programs(conn):
    for minute in range(0, 70):
        on = minute % 5 == 0
        watch.observe(conn, "laptop", report(conns=[("updater", "192.168.8.1"), ("tailscaled", "93.184.216.34")]
                                             if on else []), minute * 60.0)
    assert watch.beacons(conn) == []


def test_first_report_is_not_a_start(conn):
    watch.observe(conn, "laptop", report(conns=[("a", "203.0.113.9")]), 0)
    assert conn.execute("SELECT COUNT(*) FROM security_flow_starts").fetchone()[0] == 0
    watch.observe(conn, "laptop", report(conns=[("a", "203.0.113.9")]), 60)  # still open: not a new start
    assert conn.execute("SELECT COUNT(*) FROM security_flow_starts").fetchone()[0] == 0


def test_every_kind_has_text():
    for name, k in watch.kinds().items():
        assert k["severity"] in ("critical", "high", "medium", "low", "info"), name
        assert k["title"] and k["why"] and k["fix"], name


def test_new_kinds_live_in_the_findings_table_and_go_when_they_stop(conn):
    from argus.security import findings

    conn.executescript((MIGRATIONS / "0024_security_findings.sql").read_text(encoding="utf-8"))
    dev = {"ip": "192.168.8.30", "mac": "", "name": "", "via": "arp", "open_ports": [23]}
    rep = report(devices=[dev])
    extra = watch.report_findings(conn, "laptop", rep, 0.0)
    new = findings.sync_report(conn, "laptop", rep, 0.0, extra=extra)
    assert [f["rule"] for f in new] == ["device-telnet-ftp"]  # medium: no phone message, no outbox needed
    listed = findings.listing(conn)
    assert listed[0]["key"] == "laptop:device-telnet-ftp:192.168.8.30:23" and listed[0]["id"] == listed[0]["key"]
    findings.sync_report(conn, "laptop", report(), 60.0, extra=[])
    assert findings.listing(conn) == [] and [f["state"] for f in findings.listing(conn, ("gone",))] == ["gone"]
