"""What each plugin reached, and what it tried to reach that its manifest doesn't allow.

ctx.http records an `http.request` event for every answer (host, method, status, bytes) and an `http.refused` event
for a call its manifest doesn't allow (the first REFUSED_TRACED per host in a job, so a plugin hammering a blocked
host can't flood the events table). Both carry the plugin as the event's source.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from typing import Any

REFUSED_TRACED = 5  # refused calls traced per host per job; more are counted in the last one's "count"
KINDS = ("http.request", "http.refused")


def summarise(rows: Iterable[dict], allowed: dict[str, list[str]]) -> list[dict]:
    """Per plugin: what its manifest allows (`may`) and each host it reached or tried, with calls, refused calls,
    errors (status 400+ or none), bytes and the last time. Every plugin in `allowed` is listed, even with no calls."""
    out: dict[str, dict[str, dict]] = {p: {} for p in allowed}
    for r in rows:
        plugin = str(r.get("from_component") or "")
        if not plugin:
            continue
        try:
            d = json.loads(r.get("data") or "{}")
        except ValueError:
            continue
        host = str(d.get("host") or "").lower()
        if not host:
            continue
        h = out.setdefault(plugin, {}).setdefault(host, {"host": host, "calls": 0, "refused": 0, "errors": 0,
                                                         "bytes": 0, "last": 0.0})
        if r.get("kind") == "http.refused":
            h["refused"] += 1
        else:
            h["calls"] += 1
            h["bytes"] += int(d.get("bytes") or 0)
            status = d.get("status")
            if status is not None and (not status or int(status) >= 400):
                h["errors"] += 1
        h["last"] = max(h["last"], float(r.get("at") or 0))
    result = []
    for plugin in sorted(out):
        may = sorted({x.lower() for x in allowed.get(plugin, [])})
        hosts = sorted(out[plugin].values(), key=lambda h: (-h["calls"] - h["refused"], h["host"]))
        for h in hosts:
            h["allowed"] = h["refused"] == 0 and (h["host"] in may or ("*" in may and h["calls"] > 0))
        result.append({"plugin": plugin, "may": may, "hosts": hosts,
                       "refused": sum(h["refused"] for h in hosts), "calls": sum(h["calls"] for h in hosts)})
    return result


def rows_since(conn: sqlite3.Connection, since: float) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        "SELECT from_component, kind, data, at FROM events WHERE kind IN (?, ?) AND at >= ? ORDER BY at",
        (*KINDS, since))]
