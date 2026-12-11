"""Ari's note on its own day with you: what it did for you, what came up, what it remembered.

Worked out when asked, from what Argus already keeps (chats, the tools Ari used, its memory), by code alone: no
model, so nothing in it can be made up, and the numbers are counts. Nothing is stored apart from those tables, so a
chat or a memory you delete is gone from the note too.

A "day" runs from 4 am to 4 am (`ari.DAY_STARTS_H`), like the diary's: talk at 1 am belongs to the evening before.

Privacy: a chat where something private was used (the screen, the clipboard, mail, money, or any tool marked
private) shows up only as "helped with something private" (never a topic, never a word of it); the topics are the
short labels Ari keeps for what a chat is about, never your messages; memories that look secret or about money or
health (the same check as for what a model may offer to keep) and notes from the diary are left out of the lists.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from typing import Any

from . import ari

MAX_DAYS = 62  # the longest range one request may ask for
UPDATES_CONV = "updates"  # Argus's own notices to you, not a chat


def day_bounds(day: str) -> tuple[float, float]:
    """(start, end) of a day as epoch seconds: 4 am that date to 4 am the next."""
    d = date.fromisoformat(day)
    start = datetime(d.year, d.month, d.day, ari.DAY_STARTS_H)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def day_of(t: float) -> str:
    """The day (YYYY-MM-DD) an instant belongs to."""
    return (datetime.fromtimestamp(t) - timedelta(hours=ari.DAY_STARTS_H)).date().isoformat()


def _json(raw: Any) -> Any:
    try:
        return json.loads(raw) if raw else None
    except (ValueError, TypeError):
        return None


def _label(tool: str) -> str:
    return tool.replace("_", " ").strip()


def _times(n: int) -> str:
    return "" if n == 1 else f" ({n} times)"


def _pending_line(p: dict[str, Any]) -> str:
    kind = p.get("kind")
    if kind == "tool":
        return f"Asked before using {_label(str(p.get('name') or 'a tool'))}; no answer yet"
    if kind == "schedule":
        return "Offered to set up a schedule; no answer yet"
    if kind == "remember":
        return "Asked whether to remember something; no answer yet"
    return "Asked before doing something; no answer yet"


def _used_of(turn: sqlite3.Row) -> list[dict[str, Any]]:
    """The tools behind an answer: what its job did, else what the turn kept ({tool, ok})."""
    res = _json(turn["result"])
    used = res.get("used") if isinstance(res, dict) else None
    if not isinstance(used, list):
        used = _json(turn["used"])
    out = []
    for u in used if isinstance(used, list) else []:
        if isinstance(u, dict) and u.get("tool"):
            out.append({"tool": str(u["tool"]), "ok": "error" not in u and u.get("ok", True) is not False,
                        "private": bool(u.get("private"))})
    return out


def _topic(turn: sqlite3.Row) -> str:
    res = _json(turn["result"])
    th = res.get("thread") if isinstance(res, dict) else None
    return str(th.get("topic") or "").strip() if isinstance(th, dict) else ""


def build(conn: sqlite3.Connection, day: str, private_tools: frozenset[str] | set[str] = frozenset()) -> dict[str, Any]:
    """The day's note: {day, note: {did, talked_about, remembered, counts}, memories, updated_at}. `private_tools`:
    the names of tools whose results are private (their use is counted, never described)."""
    start, end = day_bounds(day)
    secret = set(ari._PRIVATE_TOOLS) | set(private_tools)
    turns = conn.execute(
        "SELECT t.id, t.conv, t.role, t.text, t.pending, t.used, t.meta, t.created_at, j.result FROM ari_turns t"
        " LEFT JOIN jobs j ON j.id = t.job_id WHERE t.created_at >= ? AND t.created_at < ? AND t.conv != ?"
        " ORDER BY t.id", (start, end, UPDATES_CONV)).fetchall()
    chats: dict[str, dict[str, Any]] = {}
    ok: dict[str, int] = {}
    failed: dict[str, int] = {}
    asked: list[str] = []
    last = 0.0
    for t in turns:
        if ari.is_ignored(t["meta"]):
            continue  # heard, but not said to Ari
        c = chats.setdefault(t["conv"], {"messages": 0, "topics": [], "private": False})
        last = max(last, float(t["created_at"]))
        if t["role"] == "you":
            c["messages"] += 1
            continue
        for u in _used_of(t):
            if u["private"] or u["tool"] in secret:
                c["private"] = True
            elif u["ok"]:
                ok[u["tool"]] = ok.get(u["tool"], 0) + 1
            else:
                failed[u["tool"]] = failed.get(u["tool"], 0) + 1
        topic = _topic(t)
        if topic and topic not in c["topics"]:
            c["topics"].append(topic)
        p = _json(t["pending"])
        if isinstance(p, dict):
            asked.append(_pending_line(p))
    for conv, c in chats.items():  # a chat that used something private before today is private today too
        if not c["private"] and ari.private_chat(conn, conv):
            c["private"] = True
    # a chat's tool uses are described only when nothing private was used in it
    shown = {k: v for k, v in chats.items() if not v["private"]}
    private_chats = len(chats) - len(shown)
    if private_chats:  # ... so its tools are not listed: recount from the chats that stay
        ok, failed = _tools_of(turns, set(shown), secret)

    did: list[str] = []
    for tool, n in sorted(ok.items(), key=lambda kv: (-kv[1], kv[0])):
        did.append(f"Used {_label(tool)}{_times(n)}")
    for tool, n in sorted(failed.items(), key=lambda kv: (-kv[1], kv[0])):
        did.append(f"Couldn't finish {_label(tool)}{_times(n)}")
    did.extend(dict.fromkeys(asked))
    if private_chats:
        did.append("Helped with something private (nothing is kept)" + _times(private_chats).replace("times", "chats"))

    talked: list[str] = []
    for conv, c in shown.items():
        for topic in c["topics"]:
            if topic not in talked:
                talked.append(topic)
        if not c["topics"] and c["messages"]:
            ep = conn.execute("SELECT text FROM ari_episodes WHERE conv = ?", (conv,)).fetchone()
            line = re.split(r"(?<=[.!?])\s", str(ep[0]).strip(), maxsplit=1)[0][:120] if ep and ep[0] else ""
            if line and line not in talked:
                talked.append(line)

    memories, remembered, hidden = _memories(conn, start, end)
    last = max([last] + [m["updated_at"] for m in memories])
    messages = sum(c["messages"] for c in chats.values())
    note = {"did": did, "talked_about": talked, "remembered": remembered,
            "counts": {"chats": len(chats), "messages": messages, "tools_done": sum(ok.values()),
                       "tools_failed": sum(failed.values()), "remembered": len(memories),
                       **({"kept_back": hidden} if hidden else {})}}
    empty = not (chats or memories or hidden)
    return {"day": day, "note": note, "memories": [{k: m[k] for k in ("id", "fact", "kind", "created_at")}
                                                    for m in memories],
            "updated_at": None if empty else last}


def _tools_of(turns: list[sqlite3.Row], convs: set[str], secret: set[str]) -> tuple[dict[str, int], dict[str, int]]:
    ok: dict[str, int] = {}
    failed: dict[str, int] = {}
    for t in turns:
        if t["conv"] in convs and t["role"] == "ari" and not ari.is_ignored(t["meta"]):
            for u in _used_of(t):
                if not (u["private"] or u["tool"] in secret):
                    (ok if u["ok"] else failed)[u["tool"]] = (ok if u["ok"] else failed).get(u["tool"], 0) + 1
    return ok, failed


def _memories(conn: sqlite3.Connection, start: float, end: float) -> tuple[list[dict[str, Any]], list[str], int]:
    """The memories added (or changed) in the day, oldest first, as rows and as lines for the note; and how many
    were kept back (secret-looking or about money or health)."""
    rows = conn.execute("SELECT id, fact, created_at, updated_at FROM ari_memory WHERE (created_at >= ? AND"
                        " created_at < ?) OR (updated_at >= ? AND updated_at < ?) ORDER BY created_at, id",
                        (start, end, start, end)).fetchall()
    out: list[dict[str, Any]] = []
    lines: list[str] = []
    hidden = 0
    diary = 0
    for r in rows:
        kind = ari.memory_kind(r["fact"])
        if kind == "diary":  # they came from Life Hub's own diary: not Ari's to send back
            diary += 1
            continue
        if ari.SENSITIVE.search(r["fact"]):
            hidden += 1
            continue
        out.append({"id": int(r["id"]), "fact": r["fact"], "kind": kind, "created_at": float(r["created_at"]),
                    "updated_at": float(r["updated_at"])})
        fact = r["fact"][len(ari.STYLE):] if kind == "style" else r["fact"]
        said = f"How you like me to talk: {fact}" if kind == "style" else fact
        lines.append(said if float(r["created_at"]) >= start else f"Updated: {said}")
    for e in conn.execute("SELECT data FROM events WHERE kind = ? AND at >= ? AND at < ? ORDER BY at",
                          (ari.REPLACED, start, end)).fetchall():
        d = _json(e[0]) or {}
        old, new = str(d.get("old") or ""), str(d.get("new") or "")
        if old and new and not ari.SENSITIVE.search(old + new) and ari.memory_kind(old) != "diary":
            lines.append(f"Replaced: {old} -> {new}")
    return out, lines, hidden


def days(conn: sqlite3.Connection, start: str, end: str,
         private_tools: frozenset[str] | set[str] = frozenset()) -> list[dict[str, Any]]:
    """The notes of every day from `start` to `end` (YYYY-MM-DD, both included) that has anything in it,
    oldest first."""
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    out = []
    d = a
    while d <= b:
        got = build(conn, d.isoformat(), private_tools)
        if got["updated_at"] is not None:
            out.append(got)
        d += timedelta(days=1)
    return out


def today(now: float | None = None) -> str:
    return day_of(now if now is not None else time.time())
