"""What changed, and what is too regular: learned baselines and beaconing, from the sentry's reports.

Baselines. For each machine, Argus first learns for `learning_days` (7) what is normal: which destinations each
program connects to, which ports listen beyond the machine, which devices are on the network. After that window, a
thing first seen later is a low finding ("new destination", "new listening port", "new device") that stays for
`new_for_days`. Learning starts the first time a machine reports that kind of thing. A program with more known
destinations than `max_destinations` (a browser) is not judged by its destinations: they are never "new" in a way
that means anything.

Beaconing. Malware that phones home often does it on a timer. Each report lists the open connections; a connection
that was not in the previous report is a "start". For one program and one public address we keep the start times,
and when there are at least `min_connections` of them, a typical gap of at least `min_interval_seconds`, and the
gaps are steady (their standard deviation is at most `max_jitter` of their average), that is a medium "look at
this" finding. It is a heuristic: update checks and sync apps are steady too, which is why the finding says to look
and not that something is wrong. Because reports come about once a minute, rhythms faster than two minutes are
not judged, and a gap can be off by up to a minute; that is what `max_jitter` has to absorb. Only connections to
public addresses are judged (not this machine, the home network or the tailnet).
"""

from __future__ import annotations

import ipaddress
import json
import sqlite3
import statistics
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .risk import ORDER, RULES, exposure

DAY = 86400.0
FLOW_KEEP_DAYS = 2
DEST_KEEP_DAYS = 30  # destination summaries are kept 30 days (the design's privacy call)


DEFAULTS: dict[str, Any] = {"learning_days": 7, "new_for_days": 7, "max_destinations": 60}
BEACON_DEFAULTS: dict[str, Any] = {"min_connections": 8, "max_jitter": 0.15, "min_interval_seconds": 120,
                                   "ignore_programs": []}


@lru_cache(maxsize=4)
def _doc(path: str = str(RULES)) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def settings() -> dict:
    """`settings:` from rules.yaml over the defaults (beacon: merged on its own)."""
    s = _doc().get("settings") or {}
    return {**DEFAULTS, **s, "beacon": {**BEACON_DEFAULTS, **(s.get("beacon") or {})}}


def kinds() -> dict[str, dict]:
    """The finding kinds in rules.yaml (`kinds:`)."""
    return _doc().get("kinds") or {}


def device_rules() -> list[dict]:
    return list(_doc().get("device_ports") or [])


def split_remote(remote: str) -> tuple[str, int]:
    """'1.2.3.4:443' or '[::1]:443' -> ('1.2.3.4', 443); port 0 when there is none."""
    host, _, port = remote.strip().rpartition(":")
    try:
        return host.strip("[]"), int(port)
    except ValueError:
        return remote.strip("[]"), 0


def is_public(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return False
    if ip.version == 4 and ip in ipaddress.ip_network("100.64.0.0/10"):
        return False
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified
                or ip.is_reserved)


def established(report: dict) -> set[tuple[str, str]]:
    """(program, remote address) of every open outbound TCP connection that isn't to this machine."""
    out = set()
    for c in report.get("connections") or []:
        if str(c.get("state") or "").lower() != "established" or str(c.get("proto") or "tcp") != "tcp":
            continue
        host, _ = split_remote(str(c.get("remote") or ""))
        try:
            if ipaddress.ip_address(host.split("%")[0]).is_loopback:
                continue
        except ValueError:
            continue
        out.add((str(c.get("program") or "unknown"), host))
    return out


def exposed_ports(report: dict) -> dict[str, dict]:
    """proto:port -> the listener, for ports reachable from beyond this machine."""
    out = {}
    for lst in report.get("listening") or []:
        if exposure(lst, report.get("interfaces") or []) != "local":
            out.setdefault(f"{lst.get('proto') or 'tcp'}:{int(lst.get('port') or 0)}", lst)
    return out


def device_key(d: dict) -> str:
    return str(d.get("mac") or d.get("ip") or "")


# ------------------------------------------------------------------ recording

def _touch(conn: sqlite3.Connection, machine: str, kind: str, keys: set[str], now: float) -> None:
    conn.execute("INSERT OR IGNORE INTO security_learning (machine, kind, started) VALUES (?, ?, ?)",
                 (machine, kind, now))
    conn.executemany(
        "INSERT INTO security_seen (machine, kind, key, first_seen, last_seen) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(machine, kind, key) DO UPDATE SET last_seen = excluded.last_seen",
        [(machine, kind, k, now, now) for k in sorted(keys)])


def observe(conn: sqlite3.Connection, machine: str, report: dict, now: float) -> None:
    """Take one report into the baselines and the connection starts. Call it when a report arrives."""
    conns = established(report)
    first = conn.execute("SELECT 1 FROM security_learning WHERE machine = ? AND kind = 'dest'",
                         (machine,)).fetchone() is None
    _touch(conn, machine, "dest", {f"{p}|{d}" for p, d in conns}, now)
    _touch(conn, machine, "port", set(exposed_ports(report)), now)
    devices = {device_key(d) for d in report.get("devices") or [] if device_key(d)}
    if devices:
        _touch(conn, machine, "device", devices, now)
    previous = {(r["program"], r["dest"]) for r in conn.execute(
        "SELECT program, dest FROM security_flow_open WHERE machine = ?", (machine,))}
    # the first report only says what is open; it doesn't say when anything started
    conn.executemany("INSERT INTO security_flow_starts (machine, program, dest, at) VALUES (?, ?, ?, ?)",
                     [(machine, p, d, now) for p, d in sorted(conns - previous)] if not first else [])
    conn.execute("DELETE FROM security_flow_open WHERE machine = ?", (machine,))
    conn.executemany("INSERT INTO security_flow_open (machine, program, dest) VALUES (?, ?, ?)",
                     [(machine, p, d) for p, d in sorted(conns)])
    conn.execute("DELETE FROM security_flow_starts WHERE at < ?", (now - FLOW_KEEP_DAYS * DAY,))
    conn.execute("DELETE FROM security_seen WHERE kind = 'dest' AND last_seen < ?", (now - DEST_KEEP_DAYS * DAY,))


# ------------------------------------------------------------------ findings

def _fill(kind: dict, **v: Any) -> tuple[str, str, str]:
    return (str(kind["title"]).format(**v), str(kind.get("why") or "").strip(), str(kind.get("fix") or "").strip())


def _finding(rule: str, machine: str, key: str, severity: str, text: tuple[str, str, str], evidence: dict) -> dict:
    title, why, fix = text
    fid = f"{machine}:{rule}:{key}"
    return {"id": fid, "key": fid, "rule": rule, "machine": machine, "severity": severity, "title": title,
            "why": why, "fix_hint": fix, "evidence": evidence}


def new_things(conn: sqlite3.Connection, now: float, cfg: dict | None = None,
               machine: str | None = None) -> list[dict]:
    """Findings for things first seen after a machine's learning window, newest window of `new_for_days` only."""
    cfg = cfg or settings()
    window, fresh = cfg["learning_days"] * DAY, cfg["new_for_days"] * DAY
    kind_rules = kinds()
    out: list[dict] = []
    for ln in conn.execute("SELECT machine, kind, started FROM security_learning").fetchall():
        if machine is not None and ln["machine"] != machine:
            continue
        machine_, kind, started = ln["machine"], ln["kind"], ln["started"]
        if now < started + window:
            continue  # still learning
        rows = conn.execute("SELECT key, first_seen FROM security_seen WHERE machine = ? AND kind = ? "
                            "AND first_seen >= ? AND first_seen >= ?", (machine_, kind, started + window,
                                                                         now - fresh)).fetchall()
        for r in rows:
            f = _new_finding(conn, machine_, kind, r["key"], kind_rules, cfg)
            if f:
                out.append(f)
    return out


def _new_finding(conn: sqlite3.Connection, machine: str, kind: str, key: str, rules: dict, cfg: dict) -> dict | None:
    if kind == "dest":
        program, _, dest = key.partition("|")
        known = conn.execute("SELECT COUNT(*) FROM security_seen WHERE machine = ? AND kind = 'dest' "
                             "AND key LIKE ? ESCAPE '\\'", (machine, _like(program) + "|%")).fetchone()[0]
        if known > cfg["max_destinations"] or "new-destination" not in rules:
            return None
        k = rules["new-destination"]
        return _finding("new-destination", machine, key, k["severity"], _fill(k, program=program, dest=dest),
                        {"program": program, "dest": dest})
    if kind == "port" and "new-listening-port" in rules:
        proto, _, port = key.partition(":")
        k = rules["new-listening-port"]
        text = _fill(k, program="A program", where="your network", port=port)
        return _finding("new-listening-port", machine, key, k["severity"], text,
                        {"port": int(port), "proto": proto})
    if kind == "device" and "new-device" in rules:
        d = _device_in_latest(conn, machine, key)
        k = rules["new-device"]
        return _finding("new-device", machine, key, k["severity"], _fill(k, ip=d.get("ip") or key),
                        {"device": d or {"key": key}})
    return None


def _like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _device_in_latest(conn: sqlite3.Connection, machine: str, key: str) -> dict:
    row = conn.execute("SELECT report FROM security_reports WHERE machine = ?", (machine,)).fetchone()
    for d in (json.loads(row["report"]).get("devices") or []) if row else []:
        if device_key(d) == key:
            return d
    return {}


def device_findings(reports: dict[str, dict]) -> list[dict]:
    """A device on the home network answering on a risky port (device_ports in rules.yaml)."""
    rules = device_rules()
    out = []
    for machine, r in reports.items():
        for d in r.get("devices") or []:
            for port in d.get("open_ports") or []:
                rule = next((x for x in rules if port in x["ports"]), None)
                if rule is None:
                    continue
                fill = {"ip": d.get("ip"), "name": d.get("name") or "", "port": port}
                out.append(_finding(rule["id"], machine, f"{d.get('ip')}:{port}", rule["severity"],
                                    _fill(rule, **fill), {"device": d, "port": port}))
    return out


def gaps(times: list[float]) -> list[float]:
    ts = sorted(times)
    return [b - a for a, b in zip(ts, ts[1:], strict=False)]


def is_beacon(times: list[float], beacon: dict) -> float | None:
    """The typical gap in seconds if these connection starts look like a steady timer, else None."""
    g = gaps(times)
    if len(times) < beacon["min_connections"] or not g:
        return None
    mean = statistics.fmean(g)
    if mean < beacon["min_interval_seconds"]:
        return None
    jitter = statistics.pstdev(g) / mean
    return statistics.median(g) if jitter <= beacon["max_jitter"] else None


def human_interval(seconds: float) -> str:
    s = round(seconds)
    if s < 120:
        return f"{s} seconds"
    if s < 7200:
        return f"{round(s / 60)} minutes"
    return f"{round(s / 3600, 1):g} hours"


def beacons(conn: sqlite3.Connection, cfg: dict | None = None, machine: str | None = None) -> list[dict]:
    cfg = cfg or settings()
    b = cfg["beacon"]
    ignore = {p.lower() for p in b.get("ignore_programs") or []}
    rule = kinds().get("beaconing")
    if not rule:
        return []
    starts: dict[tuple[str, str, str], list[float]] = {}
    for r in conn.execute("SELECT machine, program, dest, at FROM security_flow_starts"):
        other = machine is not None and r["machine"] != machine
        if other or r["program"].lower() in ignore or not is_public(r["dest"]):
            continue
        starts.setdefault((r["machine"], r["program"], r["dest"]), []).append(r["at"])
    out = []
    for (machine, program, dest), times in sorted(starts.items()):
        gap = is_beacon(times, b)
        if gap is None:
            continue
        out.append(_finding("beaconing", machine, f"{program}|{dest}", rule["severity"],
                            _fill(rule, program=program, dest=dest, interval=human_interval(gap)),
                            {"program": program, "dest": dest, "connections": len(times), "interval": round(gap)}))
    return out


def report_findings(conn: sqlite3.Connection, machine: str, report: dict, now: float) -> list[dict]:
    """Everything this module finds for one machine, to be kept with its other findings (findings.sync_report)."""
    return new_things(conn, now, machine=machine) + beacons(conn, machine=machine) + device_findings(
        {machine: report})


def all_findings(conn: sqlite3.Connection, reports: dict[str, dict], now: float) -> list[dict]:
    out = new_things(conn, now) + beacons(conn) + device_findings(reports)
    out.sort(key=lambda f: (ORDER.get(f["severity"], 9), f["machine"], f["title"]))
    return out

