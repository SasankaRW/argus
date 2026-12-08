"""What Argus tells you without being asked: the morning brief, and a summary after a power cut or crash.

Morning brief (`brief.at`, 07:00): one phone message with the weather (and when it rains), what your diary says
is today (the diary's `reminders`), and only what needs you: approvals waiting, a failed backup, jobs that failed
overnight. Sent once a day (if argusd was off at 7, when it starts, until noon).

Back after a power cut: argusd keeps a marker file while it runs and removes it when it stops cleanly. Finding it
at start means the last run ended abruptly; the phone then hears when it stopped, which jobs pick up where they
left off (from their last finished step) and which schedules run now to catch up.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .ari.ari import clock


def _name(r) -> str:
    return f"{r['plugin']}.{r['workflow']}"


def _hhmm(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    return clock(d.hour, d.minute)


def _dur(s: float) -> str:
    m = int(s // 60)
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60} min" if m < 24 * 60 else f"{m // 1440} days"


# ------------------------------------------------------------------ morning brief

def brief_due(at: str, now: float, sent_day: str | None, until_hour: int = 12) -> str | None:
    """Today's date if the message should go now (past `at`, before `until_hour`, not sent today), else None."""
    d = datetime.fromtimestamp(now)
    h, m = map(int, at.split(":"))
    slot = d.replace(hour=h, minute=m, second=0, microsecond=0)
    day = d.strftime("%Y-%m-%d")
    last = slot.replace(hour=min(23, max(until_hour, h + 1)), minute=59 if until_hour >= 23 else 0)
    if d < slot or sent_day == day or d > last:
        return None
    return day


# ------------------------------------------------------------------ time saved and the evening summary

def fmt_minutes(seconds: float) -> str:
    m = round(seconds / 60)
    return "under a minute" if m < 1 else f"{m} min" if m < 60 else f"{m // 60} h {m % 60} min"


def time_saved(conn: sqlite3.Connection, now: float, days: int = 7) -> dict[str, Any]:
    """Time the plugins saved you over the last `days` days (today included): total, per plugin, per day."""
    first = (datetime.fromtimestamp(now) - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    rows = conn.execute("SELECT plugin, day, SUM(seconds) AS s, COUNT(DISTINCT job_id) AS jobs FROM time_saved"
                        " WHERE day >= ? GROUP BY plugin, day", (first,)).fetchall()
    by_plugin: dict[str, dict[str, int]] = {}
    by_day: dict[str, int] = {}
    for r in rows:
        p = by_plugin.setdefault(r["plugin"], {"seconds": 0, "jobs": 0})
        p["seconds"] += r["s"]
        p["jobs"] += r["jobs"]
        by_day[r["day"]] = by_day.get(r["day"], 0) + r["s"]
    total = sum(p["seconds"] for p in by_plugin.values())
    return {"days": days, "since": first, "seconds": total, "text": fmt_minutes(total),
            "plugins": sorted(({"plugin": k, **v} for k, v in by_plugin.items()), key=lambda x: -x["seconds"]),
            "by_day": dict(sorted(by_day.items()))}


DAYS = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"]
SYSTEM = ("ari", "ask", "guidance", "demo", "health", "backup")


def repeats(conn: sqlite3.Connection, now: float, labels: dict[str, str] | None = None,
            days: int = 28) -> list[dict[str, Any]]:
    """Things you started by hand again and again (a plugin button, 3+ times in 4 weeks) that have no schedule:
    Ari's suggestions to schedule them, with the usual day and hour."""
    rows = conn.execute(
        "SELECT e.at, j.plugin, j.workflow FROM events e JOIN jobs j ON j.id = e.job_id"
        " WHERE e.kind = 'job.queued' AND e.from_component IN ('helios', 'phone', 'ask')"
        f" AND e.at >= ? AND j.plugin NOT IN ({','.join('?' * len(SYSTEM))})",
        (now - days * 86400, *SYSTEM)).fetchall()
    scheduled = {(r[0], r[1]) for r in conn.execute("SELECT plugin, workflow FROM schedules WHERE enabled = 1")}
    by: dict[tuple[str, str], list[float]] = {}
    for at, plugin, wf in rows:
        by.setdefault((plugin, wf), []).append(at)
    out = []
    for (plugin, wf), ats in by.items():
        if len(ats) < 3 or (plugin, wf) in scheduled:
            continue
        ds = [datetime.fromtimestamp(a) for a in ats]
        wd = max(range(7), key=lambda d: sum(x.weekday() == d for x in ds))
        same_day = sum(x.weekday() == wd for x in ds)
        hours = sorted(x.hour for x in ds)
        hour = hours[len(hours) // 2]
        label = (labels or {}).get(f"run:{plugin}:{wf}") or f"{plugin} {wf}"
        when = f"every {DAYS[wd][:-1]} at {clock(hour, 0)}" if same_day >= 2 else f"every day at {clock(hour, 0)}"
        out.append({"plugin": plugin, "workflow": wf, "label": label, "times": len(ats), "when": when,
                    "say": f"{label.lower().removesuffix(' now')} {when}",
                    "text": f"You ran {label} by hand {len(ats)} times in 4 weeks"
                            + (f", mostly on {DAYS[wd]}" if same_day >= 2 else "") + f" around {clock(hour, 0)}."})
    return sorted(out, key=lambda x: -x["times"])[:3]


def week_review(conn: sqlite3.Connection, now: float, labels: dict[str, str] | None = None) -> dict[str, Any]:
    """The last 7 days: what ran, what failed, the time saved, and what Ari suggests scheduling."""
    since = now - 7 * 86400
    done = conn.execute("SELECT plugin, COUNT(*) FROM jobs WHERE state = 'succeeded' AND finished_at >= ?"
                        f" AND plugin NOT IN ({','.join('?' * len(SYSTEM))}) GROUP BY plugin ORDER BY 2 DESC",
                        (since, *SYSTEM)).fetchall()
    dead = conn.execute("SELECT plugin, workflow FROM jobs WHERE state = 'dead' AND finished_at >= ?",
                        (since,)).fetchall()
    saved = time_saved(conn, now, 7)
    n = sum(r[1] for r in done)
    lines = [f"This week: {n} job{'s' if n != 1 else ''} done"
             + (" (" + ", ".join(f"{r[0]} {r[1]}" for r in done[:4]) + ")" if done else "")
             + (f", about {saved['text']} saved." if saved["seconds"] else ".")]
    if dead:
        lines.append(f"{len(dead)} failed: " + ", ".join(sorted({_name(r) for r in dead}))[:200] + ".")
    sugg = repeats(conn, now, labels)
    for s in sugg:
        lines.append(f"{s['text']} Say \"{s['say']}\" to Ari to schedule it.")
    return {"text": "\n".join(lines), "jobs": n, "failed": len(dead), "saved": saved["text"], "suggestions": sugg}


def compose_summary(conn: sqlite3.Connection, now: float, labels: dict[str, str] | None = None) -> tuple[str, str]:
    """(title, text) of the evening summary: today's work, the time it saved, what failed or waits."""
    start = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    done = conn.execute("SELECT plugin, COUNT(*) FROM jobs WHERE state = 'succeeded' AND finished_at >= ?"
                        " AND plugin NOT IN ('ask', 'health', 'ari') GROUP BY plugin ORDER BY 2 DESC",
                        (start,)).fetchall()
    dead = conn.execute("SELECT plugin, workflow FROM jobs WHERE state = 'dead' AND finished_at >= ?",
                        (start,)).fetchall()
    today = time_saved(conn, now, 1)
    lines = []
    n = sum(r[1] for r in done)
    lines.append(f"Today: {n} job{'s' if n != 1 else ''} done" + (
        " (" + ", ".join(f"{r[0]} {r[1]}" for r in done[:4]) + ")." if done else "."))
    if today["seconds"]:
        lines.append(f"Saved you about {today['text']} today"
                     + (" (" + ", ".join(f"{p['plugin']} {fmt_minutes(p['seconds'])}" for p in today["plugins"][:3])
                        + ")." if len(today["plugins"]) > 1 else "."))
    if dead:
        lines.append(f"{len(dead)} failed: " + ", ".join(sorted({_name(r) for r in dead}))[:200] + ".")
    waiting = conn.execute("SELECT COUNT(*) FROM approvals WHERE state = 'pending'").fetchone()[0]
    if waiting:
        lines.append(f"{waiting} waiting for you.")
    held = conn.execute("SELECT id, plugin, title FROM held_notes WHERE told_at IS NULL ORDER BY created_at"
                        ).fetchall()
    if held:
        lines.append("Also: " + "; ".join(f"{r['title']}" for r in held[:8]) + ("…" if len(held) > 8 else "") + ".")
        conn.execute(f"UPDATE held_notes SET told_at = ? WHERE id IN ({','.join('?' * len(held))})",
                     (now, *[r["id"] for r in held]))
    if datetime.fromtimestamp(now).weekday() == 6:  # Sunday: the week too, and what Ari suggests scheduling
        lines.append(week_review(conn, now, labels)["text"])
    return "Today with Argus", "\n".join(lines)


def todays_reminders(conn: sqlite3.Connection, now: float) -> list[dict[str, Any]]:
    """What the diary's `reminders` workflow found for today (it runs at 04:00 and caches its answer as its job
    result, so this is one indexed read): [{text, time|None, mentioned_on}], those with a time first. Empty when it
    hasn't run today, or found nothing."""
    r = conn.execute("SELECT result FROM jobs WHERE plugin = 'diary' AND workflow = 'reminders'"
                     " AND state = 'succeeded' ORDER BY finished_at DESC LIMIT 1").fetchone()
    try:
        res = json.loads(r[0]) if r and r[0] else {}
    except ValueError:
        return []
    if not isinstance(res, dict) or res.get("for") != datetime.fromtimestamp(now).strftime("%Y-%m-%d"):
        return []
    items = [x for x in res.get("reminders") or [] if isinstance(x, dict) and str(x.get("text") or "").strip()]
    items = [{"text": str(x["text"]).strip(), "time": x.get("time") or None,
              "mentioned_on": x.get("mentioned_on") or None} for x in items]
    return sorted(items, key=lambda x: (x["time"] is None, x["time"] or ""))


def _result_since(conn: sqlite3.Connection, plugin: str, workflows: tuple[str, ...], since: float) -> dict | None:
    """The newest succeeded result of one of a plugin's workflows that finished after `since`, else None. The
    morning brief reads what plugins already found (their scheduled runs), never asks them live."""
    r = conn.execute(f"SELECT result FROM jobs WHERE plugin = ? AND workflow IN ({','.join('?' * len(workflows))})"
                     " AND state = 'succeeded' AND finished_at >= ? ORDER BY finished_at DESC LIMIT 1",
                     (plugin, *workflows, since)).fetchone()
    try:
        res = json.loads(r[0]) if r and r[0] else None
    except ValueError:
        return None
    return res if isinstance(res, dict) else None


def _midnight(now: float) -> float:
    return datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def last_greeted(conn: sqlite3.Connection) -> float | None:
    """When the island last greeted you (the first sit-down of a day), from its `brief.greeted` event."""
    r = conn.execute("SELECT MAX(at) FROM events WHERE kind = 'brief.greeted'").fetchone()
    return float(r[0]) if r and r[0] is not None else None


def greeted_today(conn: sqlite3.Connection, now: float) -> bool:
    at = last_greeted(conn)
    return at is not None and at >= _midnight(now)


def lab_warnings(conn: sqlite3.Connection, now: float) -> list[str]:
    """What the home lab check (hourly, on the PC) last found wrong: disks, GPU heat, backup age, Tailscale. Only
    a check from the last 24 hours counts."""
    res = _result_since(conn, "homelab", ("check", "status"), now - 86400) or {}
    return [str(t) for t in res.get("attention") or [] if str(t).strip()][:5]


def bills_soon(conn: sqlite3.Connection, now: float, days: int = 3) -> list[dict[str, Any]]:
    """Bills not paid yet and due in the next `days` days, from Life Hub's `bills` run today (04:30). Days are
    worked out again from the due date, so a run from early this morning is still right tonight."""
    res = _result_since(conn, "lifehub", ("bills",), _midnight(now)) or {}
    today = datetime.fromtimestamp(now).date()
    out = []
    for b in res.get("bills") or []:
        if not isinstance(b, dict) or b.get("paid_on") or not b.get("due"):
            continue
        try:
            left = (datetime.strptime(str(b["due"])[:10], "%Y-%m-%d").date() - today).days
        except ValueError:
            continue
        if 0 <= left <= days:
            out.append({"name": str(b.get("name") or "a bill"), "amount": b.get("amount"),
                        "currency": b.get("currency") or res.get("currency") or "", "days": left})
    return sorted(out, key=lambda b: b["days"])


def watcher_alerts(conn: sqlite3.Connection, now: float) -> list[str]:
    """What the watchers (price drops, back in stock) told the phone since you were last greeted (at most a day
    back). There is no "seen" mark on a phone message, so the last greeting stands in for it."""
    since = max(last_greeted(conn) or 0, now - 86400)
    rows = conn.execute("SELECT o.payload FROM outbox o JOIN jobs j ON j.id = o.job_id WHERE j.plugin = 'watchers'"
                        " AND o.created_at >= ? ORDER BY o.created_at", (since,)).fetchall()
    out: list[str] = []
    for (payload,) in rows:
        try:
            title = str((json.loads(payload) or {}).get("title") or "")
        except ValueError:
            continue
        title = title.removeprefix("Watcher: ").strip()
        if title and title not in out:
            out.append(title)
    return out


def ari_needs(conn: sqlite3.Connection, now: float) -> list[str]:
    """What Ari itself has that needs you: the important messages (high or urgent) that reached the phone since you
    were last greeted (at most a day back), and what is broken in Ari's daily health check. Approvals, watcher
    alerts, Tracker's overdue issues and the brief's own notes are said elsewhere, so they are left out here."""
    out: list[str] = []
    r = conn.execute("SELECT data FROM events WHERE kind = 'ari.health' AND at >= ? ORDER BY at DESC LIMIT 1",
                     (now - 26 * 3600,)).fetchone()
    try:
        health = json.loads(r[0]) if r and r[0] else {}
    except ValueError:
        health = {}
    if isinstance(health, dict) and health.get("ok") is False:
        out += [f"{c.get('name')}: {c.get('detail')}" for c in health.get("checks") or []
                if isinstance(c, dict) and c.get("level") == "bad"][:2]
    since = max(last_greeted(conn) or 0, now - 86400)
    rows = conn.execute("SELECT o.payload FROM outbox o LEFT JOIN jobs j ON j.id = o.job_id"
                        " WHERE o.kind IN ('phone', 'ntfy') AND o.created_at >= ?"
                        " AND COALESCE(o.dedupe_key, '') NOT LIKE 'approval:%'"
                        " AND COALESCE(o.dedupe_key, '') NOT LIKE 'greet:%'"
                        " AND COALESCE(o.dedupe_key, '') NOT LIKE 'brief:%'"
                        " AND COALESCE(j.plugin, '') NOT IN ('watchers', 'tracker') ORDER BY o.created_at",
                        (since,)).fetchall()
    for (payload,) in rows:
        try:
            msg = json.loads(payload) or {}
        except ValueError:
            continue
        title = str(msg.get("title") or "").strip()
        if int(msg.get("priority") or 3) >= 4 and title and title not in out:
            out.append(title)
    return out


def work_today(conn: sqlite3.Connection, now: float) -> dict[str, list[dict[str, Any]]]:
    """Tracker, from its `check` run today: {overdue, due_today, focus} as [{key, title}]. Overdue ones need you;
    due today and the rest of the focus list (in progress, urgent) are today's plan. Each issue is in one list."""
    res = _result_since(conn, "tracker", ("check",), _midnight(now)) or {}
    today = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
    out: dict[str, list[dict[str, Any]]] = {"overdue": [], "due_today": [], "focus": []}
    for f in res.get("focus") or []:
        if not isinstance(f, dict) or not f.get("title") or f.get("status") == "done":
            continue
        due = str(f.get("due") or "")[:10]
        kind = "overdue" if due and due < today else "due_today" if due == today else "focus"
        out[kind].append({"key": str(f.get("key") or ""), "title": str(f["title"])})
    return out


def brief_parts(conn: sqlite3.Connection, now: float, *, last_backup: dict | None,
                weather: str = "") -> dict[str, Any]:
    """What the morning brief says, before it is worded for the phone (compose_brief) or for Ari (say_brief):
    the weather headline, only what needs you (approvals waiting, a failed backup, jobs that failed overnight, lab
    warnings, bills due in 3 days, watcher alerts, overdue issues), and today's plan (what your diary says is
    today, Tracker's issues due today and its focus list). No statistics."""
    since = now - 12 * 3600
    dead = conn.execute("SELECT plugin, workflow FROM jobs WHERE state = 'dead' AND finished_at >= ?"
                        " AND plugin NOT IN ('ask', 'ari') ORDER BY finished_at", (since,)).fetchall()
    waiting = [r[0] for r in conn.execute("SELECT title FROM approvals WHERE state = 'pending' ORDER BY created_at")]
    b = last_backup if last_backup and not last_backup.get("ok") else None  # only a failed one needs you
    if b:  # the backup row already says it: its jobs aren't counted again as "failed overnight"
        dead = [r for r in dead if r["plugin"] != "backup"]
    lab = lab_warnings(conn, now)
    if b:  # the failed backup is said once
        lab = [t for t in lab if "backup" not in t.lower()]
    return {"weather": weather, "reminders": todays_reminders(conn, now), "waiting": waiting,
            "dead": sorted({_name(r) for r in dead}), "dead_n": len(dead),
            "backup": {k: b.get(k) for k in ("ok", "at", "problem")} if b else None,
            "lab": lab, "bills": bills_soon(conn, now), "alerts": watcher_alerts(conn, now),
            "ari": ari_needs(conn, now), "work": work_today(conn, now)}


def needs_you(p: dict[str, Any]) -> bool:
    w = p.get("work") or {}
    return bool(p.get("waiting") or p.get("backup") or p.get("dead_n") or p.get("lab") or p.get("bills")
                or p.get("alerts") or p.get("ari") or w.get("overdue"))


def money(amount: Any, currency: str) -> str:
    """45000, "LKR" -> "LKR 45,000"; no amount -> ""."""
    try:
        n = float(amount)
    except (TypeError, ValueError):
        return ""
    return f"{currency} {n:,.0f}".strip() if n == int(n) else f"{currency} {n:,.2f}".strip()


def when_due(days: int) -> str:
    return "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"


def bill_words(b: dict[str, Any], amounts: bool = True) -> str:
    amt = money(b.get("amount"), b.get("currency") or "") if amounts else ""
    return f"{b['name']}{(' ' + amt) if amt else ''} {when_due(int(b['days']))}"


def _hm(t: str | None) -> str:
    """ "14:30" as "2:30 pm"; whatever isn't a time stays as it is."""
    try:
        h, m = map(int, str(t).split(":"))
    except ValueError:
        return str(t or "")
    return clock(h, m)


def reminder_words(r: dict[str, Any]) -> str:
    return f"{_hm(r['time'])} {r['text']}" if r.get("time") else str(r["text"])


def _more(items: list[str], shown: int, sep: str = "; ") -> str:
    """ "a; b" and "a; b, and two more" when there are more than `shown`."""
    head = sep.join(items[:shown])
    return head + (f", and {_num(len(items) - shown)} more" if len(items) > shown else "")


def plan_items(p: dict[str, Any]) -> list[str]:
    """Today's plan in words: the diary's reminders (those with a time first), then Tracker's issues due today,
    then the rest of its focus list."""
    w = p.get("work") or {}
    return ([reminder_words(r) for r in p.get("reminders") or []]
            + [f"{x['title']} (due today)" for x in w.get("due_today") or []]
            + [x["title"] for x in w.get("focus") or []])


def compose_brief(conn: sqlite3.Connection, now: float, *, last_backup: dict | None,
                  weather: str = "") -> tuple[str, str]:
    """(title, text) of the morning brief for the phone. Plain lines: the weather, only what needs you, then
    today's plan (your diary's reminders, Tracker)."""
    p = brief_parts(conn, now, last_backup=last_backup, weather=weather)
    lines: list[str] = []
    if p["weather"]:
        lines.append(p["weather"])
    if p["waiting"]:
        lines.append(f"Waiting for you: {len(p['waiting'])} (" + "; ".join(p["waiting"][:3]) + ").")
    if p["backup"]:
        lines.append(f"Backup failed: {str(p['backup'].get('problem') or 'no reason given')[:100]}.")
    if p["dead_n"]:
        names = p["dead"]
        lines.append(f"{p['dead_n']} thing{'s' if p['dead_n'] != 1 else ''} failed overnight"
                     f" ({', '.join(names[:3])}{'…' if len(names) > 3 else ''}).")
    lines.extend(attention_lines(p))
    if p["reminders"]:
        lines.append("From your diary: " + "; ".join(reminder_words(r) for r in p["reminders"][:5])
                     + ("…" if len(p["reminders"]) > 5 else "") + ".")
    w = p.get("work") or {}
    work = [f"{x['title']} (due today)" for x in w.get("due_today") or []] + [x["title"] for x in w.get("focus") or []]
    if work:
        lines.append("Work today: " + "; ".join(work[:4]) + ("…" if len(work) > 4 else "") + ".")
    title = "Good morning" + (" - something needs you" if needs_you(p) else "")
    return title, "\n".join(lines) if lines else "Nothing needs you."


def attention_lines(p: dict[str, Any]) -> list[str]:
    """The phone's lines for the newer "needs you" items: lab warnings, bills due soon, watcher alerts, overdue
    issues."""
    out = []
    if p.get("lab"):
        out.append("Lab: " + "; ".join(p["lab"][:3]) + ("…" if len(p["lab"]) > 3 else "") + ".")
    if p.get("bills"):
        out.append("Bills due: " + "; ".join(bill_words(b) for b in p["bills"][:3])
                   + ("…" if len(p["bills"]) > 3 else "") + ".")
    if p.get("alerts"):
        out.append("Watchers: " + "; ".join(p["alerts"][:3]) + ("…" if len(p["alerts"]) > 3 else "") + ".")
    if p.get("ari"):
        out.append("Ari: " + "; ".join(p["ari"][:3]) + ("…" if len(p["ari"]) > 3 else "") + ".")
    over = (p.get("work") or {}).get("overdue") or []
    if over:
        out.append("Overdue: " + "; ".join(f"{x['key']} {x['title']}".strip() for x in over[:3])
                   + ("…" if len(over) > 3 else "") + ".")
    return out


def _num(n: int) -> str:
    small = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
    return small[n] if 0 <= n < len(small) else str(n)


def _count(n: int, one: str, many: str) -> str:
    return f"{_num(n)} {one if n == 1 else many}"


def say_brief(p: dict[str, Any], now: float, call_me: str = "", amounts: bool = True, welcome: bool = False) -> str:
    """The brief as Ari says it (on "good morning", and when the island greets you at the first sit-down of the
    day): short sentences, about 20 seconds. The weather, then only what needs you (one or two named, a count for
    the rest), then today's plan. Facts and wording are from code; money is said, never acted on. `amounts` off
    (the "good morning" chat turn, which a later turn may send to Claude): bills by name and day only. `welcome`:
    the first sit-down of the day, "Welcome back, Sas"."""
    d = datetime.fromtimestamp(now)
    hour = "Good morning" if d.hour < 12 else "Good afternoon" if d.hour < 18 else "Good evening"
    hello = "Welcome back" if welcome else hour
    out = [f"{hello}{', ' + call_me if call_me else ''}. It's {clock(d.hour, d.minute)}."]
    if p["weather"]:
        out.append(p["weather"])
    if p["waiting"]:
        first = p["waiting"][0]
        out.append(f"{_count(len(p['waiting']), 'thing waits', 'things wait').capitalize()} for you"
                   + (f", starting with {first}." if len(p["waiting"]) > 1 else f": {first}."))
    if p["backup"]:
        out.append("Last night's backup failed.")
    if p["dead_n"]:
        out.append(f"{_count(p['dead_n'], 'thing', 'things').capitalize()} failed overnight: "
                   f"{', '.join(p['dead'][:2])}.")
    lab = p.get("lab") or []
    if lab:
        out.append(f"The lab: {lab[0]}" + (f", and {_num(len(lab) - 1)} more." if len(lab) > 1 else "."))
    bills = p.get("bills") or []
    if bills:
        out.append(("Bill due: " if len(bills) == 1 else "Bills due: ")
                   + _more([bill_words(b, amounts) for b in bills], 2) + ".")
    alerts = p.get("alerts") or []
    if alerts:
        out.append(("A watcher went off: " if len(alerts) == 1 else "Watchers went off: ") + _more(alerts, 2) + ".")
    ari = p.get("ari") or []
    if ari:
        out.append(("Ari has something for you: " if len(ari) == 1 else "Ari has a few things for you: ")
                   + _more(ari, 2) + ".")
    over = (p.get("work") or {}).get("overdue") or []
    if over:
        out.append("Overdue: " + _more([x["title"] for x in over], 2) + ".")
    if not needs_you(p):
        out.append("Nothing needs you.")
    rem = p.get("reminders") or []
    if rem:
        out.append("From your diary: " + "; ".join(reminder_words(r) for r in rem[:3])
                   + (f", and {_num(len(rem) - 3)} more." if len(rem) > 3 else "."))
    w = p.get("work") or {}
    work = [f"{x['title']}, due today" for x in w.get("due_today") or []] + [x["title"] for x in w.get("focus") or []]
    if work:
        out.append(("Your tasks: " if welcome else "For work: ") + _more(work, 2) + ".")
    return " ".join(out)


def fallback_note(p: dict[str, Any]) -> tuple[str, str]:
    """(title, text) of the short phone note when you haven't sat at the PC by `brief.fallback_time`: only what
    needs you and today's plan, no weather (the 07:00 brief had it)."""
    lines = []
    if p["waiting"]:
        lines.append(f"Waiting for you: {len(p['waiting'])}.")
    if p["backup"]:
        lines.append("Backup failed.")
    if p["dead_n"]:
        lines.append(f"{p['dead_n']} thing{'s' if p['dead_n'] != 1 else ''} failed overnight.")
    lines.extend(attention_lines(p))
    plan = plan_items(p)
    if plan:
        lines.append("Today: " + "; ".join(plan[:4]) + ("…" if len(plan) > 4 else "") + ".")
    if not needs_you(p) and not plan:
        lines.append("Nothing needs you, nothing planned.")
    return ("Not at the PC yet" + (" - something needs you" if needs_you(p) else "")), "\n".join(lines)


def last_health(conn: sqlite3.Connection) -> dict | None:
    r = conn.execute("SELECT result FROM jobs WHERE plugin = 'health' AND state = 'succeeded'"
                     " ORDER BY finished_at DESC LIMIT 1").fetchone()
    return json.loads(r[0]) if r and r[0] else None


# ------------------------------------------------------------------ back after a power cut

class Marker:
    """A file that exists while argusd runs. Found at start: the last run did not stop cleanly."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()  # Windows: writing and removing it at the same moment fails (file in use)

    def start(self) -> float | None:
        """Write the marker; returns when the last run was last alive if it ended abruptly, else None."""
        self._stopped = False
        was = None
        if self.path.exists():
            try:
                was = float(json.loads(self.path.read_text())["alive"])
            except (OSError, ValueError, KeyError, TypeError):
                was = self.path.stat().st_mtime
        self.touch()
        return was

    def touch(self) -> None:
        """Refreshed now and then, so the time of a power cut is known to within a minute."""
        with self._lock:
            if self._stopped:
                return
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps({"alive": time.time()}))
            except OSError:
                pass

    _stopped = False

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            for _ in range(20):  # an antivirus or indexer may hold it for a moment on Windows
                try:
                    self.path.unlink(missing_ok=True)
                    return
                except PermissionError:
                    time.sleep(0.05)
                except OSError:
                    return


def resume_summary(conn: sqlite3.Connection, now: float, stopped_at: float) -> tuple[str, str, dict[str, Any]]:
    """(title, text, data) about the abrupt stop: what was cut off, and what happens now."""
    cut = conn.execute("SELECT plugin, workflow FROM jobs WHERE state IN ('leased', 'running')").fetchall()
    missed = conn.execute("SELECT id, label, plugin, workflow FROM schedules WHERE enabled = 1 AND next_run_at < ?",
                          (now,)).fetchall()
    lines = [f"Argus stopped unexpectedly around {_hhmm(stopped_at)} and was off for {_dur(now - stopped_at)} "
             "(power cut or crash)."]
    if cut:
        lines.append(f"{len(cut)} job{'s' if len(cut) != 1 else ''} pick up from their last finished step: "
                     + ", ".join(_name(r) for r in cut[:4]) + ("…" if len(cut) > 4 else "") + ".")
    if missed:
        lines.append(f"{len(missed)} missed schedule{'s' if len(missed) != 1 else ''} run now: "
                     + ", ".join((r["label"] or _name(r)) for r in missed[:4]) + ("…" if len(missed) > 4 else "")
                     + ".")
    if not cut and not missed:
        lines.append("Nothing was running and nothing was missed.")
    data = {"stopped_at": stopped_at, "jobs": [_name(r) for r in cut], "schedules": [r["id"] for r in missed]}
    return "Argus is back", "\n".join(lines), data
