"""The latest argus-sentry report from each machine (keyed by the worker that relayed it)."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

VERSION = "sentry.report.v1"
STALE_AFTER = 5 * 60  # seconds without a report before a machine's sentry counts as silent


class BadReport(ValueError):
    pass


def check(report: Any) -> dict:
    if not isinstance(report, dict):
        raise BadReport("the report must be a JSON object")
    if report.get("v") != VERSION:
        raise BadReport(f"unknown report version {report.get('v')!r} (this Argus reads {VERSION})")
    for key in ("listening", "connections", "interfaces"):
        if not isinstance(report.get(key), list):
            raise BadReport(f"the report has no {key} list")
    return report


def save(conn: sqlite3.Connection, worker: str, report: dict, now: float | None = None) -> None:
    now = time.time() if now is None else now
    conn.execute("INSERT INTO security_reports (machine, host, at, received, report) VALUES (?, ?, ?, ?, ?) "
                 "ON CONFLICT(machine) DO UPDATE SET host = excluded.host, at = excluded.at, "
                 "received = excluded.received, report = excluded.report",
                 (worker, str(report.get("machine") or ""), float(report.get("at") or now), now, json.dumps(report)))


def latest(conn: sqlite3.Connection) -> dict[str, dict]:
    return {r["machine"]: {**json.loads(r["report"]), "received": r["received"]}
            for r in conn.execute("SELECT machine, received, report FROM security_reports")}


def machines(conn: sqlite3.Connection, now: float | None = None) -> list[dict]:
    now = time.time() if now is None else now
    out = []
    for machine, r in sorted(latest(conn).items()):
        out.append({"machine": machine, "host": r.get("machine"), "os": r.get("os"), "sentry": r.get("sentry"),
                    "received": r["received"], "silent": now - r["received"] > STALE_AFTER,
                    "listening": len(r.get("listening") or []), "connections": len(r.get("connections") or []),
                    "firewall": r.get("firewall") or {}, "errors": r.get("errors") or []})
    return out
