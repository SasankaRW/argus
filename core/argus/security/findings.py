"""Findings that live on between reports: open, gone (not in the machine's latest report) or dismissed (you said so).

A finding's key is stable (machine, rule, protocol, port), so the same risk is the same row every time. The severity,
title and the rule's own explanation always come from rules.yaml; the local model only adds a plainer explanation and
fix (kept here by the security.explain job). A new high or critical finding sends one phone message, once.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from typing import Any

from ..outbox import add_message, phone_message
from .risk import ORDER

LOUD = ("critical", "high")  # these reach the phone at once; medium and low wait in the tab
STATES = ("open", "gone", "dismissed")


def _insert(conn: sqlite3.Connection, f: dict, now: float) -> None:
    conn.execute(
        "INSERT INTO security_findings (key, machine, rule, severity, title, why, fix_hint, evidence, state,"
        " first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?, 'open', ?, ?)",
        (f["key"], f["machine"], f["rule"], f["severity"], f["title"], f.get("why") or "", f.get("fix_hint") or "",
         json.dumps(f.get("evidence") or {}), now, now))


def _refresh(conn: sqlite3.Connection, f: dict, state: str, now: float) -> None:
    """A finding seen again: the rule's words and severity may have changed, and a gone one is open again."""
    conn.execute(
        "UPDATE security_findings SET severity = ?, title = ?, why = ?, fix_hint = ?, evidence = ?, state = ?,"
        " last_seen = ?, gone_at = NULL WHERE key = ?",
        (f["severity"], f["title"], f.get("why") or "", f.get("fix_hint") or "", json.dumps(f.get("evidence") or {}),
         state, now, f["key"]))


def sync(conn: sqlite3.Connection, machine: str, current: list[dict], now: float) -> list[dict]:
    """Bring one machine's findings in line with its latest report. Returns the findings never seen before."""
    keys = {f["key"] for f in current}
    old = {r["key"]: r["state"] for r in conn.execute(
        "SELECT key, state FROM security_findings WHERE machine = ?", (machine,))}
    new = []
    for f in current:
        have = old.get(f["key"])
        if have is None:
            _insert(conn, f, now)
            new.append(f)
        else:  # gone comes back open; dismissed stays dismissed
            _refresh(conn, f, "dismissed" if have == "dismissed" else "open", now)
    for key, state in old.items():
        if state == "open" and key not in keys:
            conn.execute("UPDATE security_findings SET state = 'gone', gone_at = ? WHERE key = ?", (now, key))
    return new


def alert(conn: sqlite3.Connection, f: dict, now: float, link: str = "") -> str | None:
    """One phone message for a new high or critical finding: what and how serious, no addresses or machine names.
    Queued once per finding (the dedupe key), even if the finding goes and comes back."""
    if f["severity"] not in LOUD:
        return None
    link = link.rstrip("/")
    return add_message(
        conn, now, "phone",
        phone_message(f"New {f['severity']} risk: {f['title']}",
                      "Argus Sentry found this. Open Helios > Security to see what it means and what to do.",
                      priority="urgent" if f["severity"] == "critical" else "high", tags=["warning"],
                      click=f"{link}/helios/#security" if link else None),
        dedupe_key=f"security-finding:{f['key']}")


def keep_explanation(conn: sqlite3.Connection, key: str, explanation: str, fix: str, now: float) -> bool:
    return conn.execute("UPDATE security_findings SET explanation = ?, suggested_fix = ?, explained_at = ?"
                        " WHERE key = ?", (explanation, fix, now, key)).rowcount > 0


def dismiss(conn: sqlite3.Connection, key: str, now: float) -> bool:
    return conn.execute("UPDATE security_findings SET state = 'dismissed', dismissed_at = ? WHERE key = ?"
                        " AND state != 'dismissed'", (now, key)).rowcount > 0


def exists(conn: sqlite3.Connection, key: str) -> bool:
    return conn.execute("SELECT 1 FROM security_findings WHERE key = ?", (key,)).fetchone() is not None


def _shape(r: sqlite3.Row) -> dict[str, Any]:
    """A finding as the API gives it: the fields Helios already reads, plus state, times and the explanation (the
    model's when it wrote one, otherwise the rule's own text)."""
    ev = json.loads(r["evidence"])
    old_id = (f"{r['machine']}:firewall" if r["rule"] == "firewall-off"
              else f"{r['machine']}:{ev.get('proto') or 'tcp'}:{ev.get('port')}" if "exposure" in ev
              else r["key"])  # port findings keep the id Helios knows; the newer kinds use their key
    return {"id": old_id,
            "key": r["key"], "rule": r["rule"], "machine": r["machine"], "severity": r["severity"],
            "title": r["title"], "why": r["why"], "fix_hint": r["fix_hint"], "evidence": ev,
            "state": r["state"], "first_seen": r["first_seen"], "last_seen": r["last_seen"],
            "gone_at": r["gone_at"], "dismissed_at": r["dismissed_at"],
            "explanation": r["explanation"] or r["why"], "suggested_fix": r["suggested_fix"] or r["fix_hint"],
            "explained_by": "model" if r["explanation"] else "rule"}


def listing(conn: sqlite3.Connection, states: tuple[str, ...] = ("open",)) -> list[dict]:
    """Findings in these states, most serious first."""
    marks = ",".join("?" * len(states))
    rows = conn.execute(f"SELECT * FROM security_findings WHERE state IN ({marks})", states).fetchall()
    out = [_shape(r) for r in rows]
    out.sort(key=lambda f: (ORDER.get(f["severity"], 9), f["machine"], f["evidence"].get("port") or 0))
    return out


def sync_report(conn: sqlite3.Connection, machine: str, report: dict, now: float, *, link: str = "",
                enqueue: Callable[[dict], Any] | None = None, extra: list[dict] | None = None,
                kev: dict | None = None) -> list[dict]:
    """After a machine's report is saved: update its findings, alert on new high ones and start an explanation job
    for each new finding (port, change, device, beaconing and known-flaw findings all take this one path).
    Runs inside the same write as the save."""
    from . import flaws, risk

    # port findings (raised a step when the program's name is on the CISA exploited list), then the findings from
    # baselines, beaconing, LAN devices and known flaws that the caller worked out for this machine
    current = flaws.boost(risk.findings(report, machine), kev) + (extra or [])
    new = sync(conn, machine, current, now)
    for f in new:
        alert(conn, f, now, link)
        if enqueue is not None:
            enqueue(f)
    return new


def verdict(reports: dict[str, dict], checks: list[dict], open_findings: list[dict]) -> dict[str, Any]:
    """"Is my network safe?" in numbers and one plain sentence, from the self-check and the open findings. Counts
    only: no addresses, so it is safe to say aloud."""
    counts = {s: sum(1 for f in open_findings if f["severity"] == s) for s in ORDER}
    serious = counts["critical"] + counts["high"]
    failed = [c["check"] for c in checks if c.get("ok") is False]
    if not reports:
        safe, line = None, "I can't tell yet: no machine has a Sentry reporting."
    elif serious or failed:
        safe = False
        bits = []
        if serious:
            bits.append(f"{serious} serious {'risk' if serious == 1 else 'risks'} open")
        if failed:
            bits.append(f"{len(failed)} of Argus's own checks failing")
        line = "Not yet: " + " and ".join(bits) + ". The details are in Helios > Security."
    else:
        safe = True
        rest = counts["medium"] + counts["low"]
        verb = "thing is" if rest == 1 else "things are"
        more = f" {rest} smaller {verb} waiting in Helios > Security." if rest else ""
        line = "Yes, nothing serious is open and Argus's own checks pass." + more
    return {"safe": safe, "summary": line, "open": counts, "selfcheck_failed": failed,
            "machines": sorted(reports)}
