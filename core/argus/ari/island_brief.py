"""The island's daily greeting: when to show it, and what its card says (no Qt in here, so it is testable).

The island greets you once a day, the first time you sit at the PC: the island starts at logon (the first input
counts), or the PC has had no input for 3 hours and then input comes (back from the night, unlocked). Between 05:00
and 22:00, and only if it hasn't greeted you today (data/island-brief.json). The data is `GET /brief/today`; it tells
Argus with `POST /brief/greet` (so the phone's 09:00 fallback isn't sent), and Ari says it aloud unless you're in a
call or a game (then the card alone). "Ari, skip" stops it and closes the card.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

AWAY_S = 3 * 3600      # no input for this long, then input: you sat down
PRESENT_S = 60.0       # "input arrived" / "you're here": the last input was this recent
EVERY_S = 5.0          # how often the sit-down check runs (while the window is open)
FROM_H, UNTIL_H = 5, 22  # the first sit-down of the day, morning or not
HIDE_S = 25.0          # the card closes itself after this long if the pointer never entered it
QUIET = "#8c8c92"      # the island's quiet dot
ACCENT, AMBER, CORAL, GREEN = "#a6c8ff", "#ffc58f", "#ff9d94", "#8fe3ad"
STORE = Path("data") / "island-brief.json"


@dataclass(frozen=True)
class Sit:
    """What the sit-down check remembers between two looks."""
    prev_idle: float | None = None  # the idle time at the last look (None: the island just started)
    pending: bool = False           # someone sat down and the card is owed (a block held it back)


def in_window(now: datetime) -> bool:
    return FROM_H <= now.hour < UNTIL_H


def today_key(now: datetime) -> str:
    return now.strftime("%Y-%m-%d")


def decide(sit: Sit, idle: float, now: datetime, shown_day: str | None, blocked: bool) -> tuple[Sit, bool]:
    """(the memory for the next look, show the card now). `idle` is seconds since the last input; `blocked` is
    game mode, a fullscreen app in front, Ari busy, or the island already open. A block holds the card back (it
    stays owed) until the next look where nothing blocks and you are still at the PC, before 22:00."""
    if not in_window(now) or shown_day == today_key(now):
        return Sit(idle, False), False
    pending = sit.pending
    if sit.prev_idle is None:  # the island just started: the first input counts, as if you had just sat down
        pending = pending or idle <= PRESENT_S
    elif sit.prev_idle >= AWAY_S and idle < sit.prev_idle:  # input after a long quiet
        pending = True
    if pending and not blocked and idle <= 300:
        return Sit(idle, False), True
    return Sit(idle, pending), False


def seconds_to_watch(now: datetime, shown_day: str | None) -> float:
    """0 when the sit-down check should be running, else how long until the window next opens (05:00 today, or
    tomorrow once the card has been shown today or 22:00 has passed)."""
    if watching(now, shown_day):
        return 0.0
    start = now.replace(hour=FROM_H, minute=0, second=0, microsecond=0)
    if now >= start:
        start += timedelta(days=1)
    return (start - now).total_seconds()


def watching(now: datetime, shown_day: str | None) -> bool:
    """Whether the 5 s timer should run: inside the window and not shown today."""
    return in_window(now) and shown_day != today_key(now)


def row_open(now: datetime, shown_day: str | None) -> bool:
    """The "Today's brief" row on the island's Ari page: once the card has shown today, until 22:00."""
    return now.hour < UNTIL_H and shown_day == today_key(now)


def hello(now: datetime) -> str:
    return "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 18 else "Good evening"


def speak_greeting(greet_on: bool, busy: str | None) -> bool:
    """Ari says the greeting aloud only with brief.greet_on_login on and not in a call or a game (busy.now()); else
    the card alone."""
    return bool(greet_on) and busy is None


def load_shown(path: Path = STORE) -> str | None:
    try:
        day = json.loads(path.read_text(encoding="utf-8")).get("day")
    except (OSError, ValueError, AttributeError):
        return None
    return day if isinstance(day, str) else None


def save_shown(day: str, path: Path = STORE) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"day": day}), encoding="utf-8")
    except OSError:
        pass  # the card may show again after a restart; that is all


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _hm(t: Any) -> str:
    """ "14:30" as "2:30 pm"; whatever isn't a time stays as it is."""
    try:
        h, m = map(int, str(t).split(":"))
    except ValueError:
        return str(t or "")
    return f"{h % 12 or 12}:{m:02d} {'am' if h < 12 else 'pm'}"


def _money(amount: Any, currency: str) -> str:
    try:
        n = float(amount)
    except (TypeError, ValueError):
        return ""
    return f"{currency} {n:,.0f}".strip()


def _due(days: int) -> str:
    return "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"


ROOM = 6  # rows the card has room for under the rain strip (a heading counts as one); more without it
NEEDS_BG, TODAY_BG, CALM_BG = "#2a2030", "#1a1a1e", "#17271c"  # the sections' tones: tertiary, neutral, success
NEEDS_INK, CALM_INK = "#f8d8fe", "#b6f2c3"


def _row(icon: str, dot: str, text: str, right: str = "", action: str | None = None, group: str = "needs") -> dict:
    return {"icon": icon, "dot": dot, "text": text, "right": right, "action": action, "group": group}


def card_rows(data: dict, now: datetime, room: int = 99) -> list[dict]:
    """The card's rows from GET /brief/today, in two sections. "Needs you" ({"head", "count", "group": "needs"}
    then its rows): approvals waiting, a failed backup, things that failed overnight, lab warnings, bills due soon,
    watcher alerts, what Ari has for you, overdue issues. "Today": your tasks (the diary's reminders, Tracker's
    issues due today or in focus, up to 5). A row is {icon, dot, text, right, action, group}; `right` is "›" when it
    opens something. Nothing needing you: one calm row ("group": "calm") instead of the section. At most `room`
    rows, headings included: what needs you comes first (extras folded into "N more"), today gets what's left."""
    p = data.get("parts") or {}
    needs: list[dict] = []
    waiting = p.get("waiting") or []
    if waiting:
        needs.append(_row("inbox", AMBER, f"{len(waiting)} waiting for you", "›", "show:inbox"))
    if p.get("backup"):
        needs.append(_row("backup", CORAL, "Backup failed", "›", "show:runs"))
    if p.get("dead_n"):
        first = (p.get("dead") or [""])[0]
        needs.append(_row("error", CORAL, f"{_n(p['dead_n'], 'thing', 'things')} failed overnight"
                          + (f" · {first}" if first else ""), "›", "show:runs"))
    lab = [str(t) for t in p.get("lab") or [] if t]
    if lab:
        needs.append(_row("dns", AMBER, lab[0] if len(lab) == 1 else f"{len(lab)} lab warnings · {lab[0]}"))
    for b in (p.get("bills") or [])[:2]:
        if isinstance(b, dict) and b.get("name"):
            needs.append(_row("receipt_long", AMBER, f"{b['name']} due {_due(int(b.get('days') or 0))}",
                              _money(b.get("amount"), str(b.get("currency") or ""))))
    alerts = [str(t) for t in p.get("alerts") or [] if t]
    if alerts:
        needs.append(_row("sell", ACCENT, alerts[0] if len(alerts) == 1 else f"{len(alerts)} watcher alerts · "
                          + alerts[0]))
    for t in [str(t) for t in p.get("ari") or [] if t][:2]:
        needs.append(_row("auto_awesome", NEEDS_INK, t))
    work = p.get("work") or {}
    for x in (work.get("overdue") or [])[:2]:
        needs.append(_row("schedule", CORAL, f"Overdue · {x.get('title')}", str(x.get("key") or "")))
    today: list[dict] = []
    for r in p.get("reminders") or []:
        if isinstance(r, dict) and r.get("text"):
            today.append(_row("event", ACCENT, str(r["text"]), _hm(r["time"]) if r.get("time") else "", None, "today"))
    for x in work.get("due_today") or []:
        today.append(_row("task_alt", ACCENT, str(x.get("title")), "due today", None, "today"))
    for x in work.get("focus") or []:
        today.append(_row("radio_button_unchecked", QUIET, str(x.get("title")), str(x.get("key") or ""), None,
                          "today"))
    today = today[:5]
    n_needs, n_today = len(needs), len(today)
    if room < 99:
        head = 1 if needs else 0
        keep = max(1, room - head - (1 + min(3, len(today)) if today else 0))  # your tasks keep up to 3 rows
        if len(needs) > keep:
            needs = needs[:keep - 1] + [_row("more_horiz", QUIET, f"{len(needs) - keep + 1} more")]
        left = room - (head + len(needs) if needs else 1) - 1
        if len(today) > left:
            more = len(today) - max(0, left - 1)
            today = today[:max(0, left - 1)] + [_row("more_horiz", QUIET, f"{more} more" if left > 1 else
                                                     f"{more} things today", group="today")]
    rows: list[dict] = []
    if needs:
        rows.append({"head": "Needs you", "count": n_needs, "group": "needs"})
        rows.extend(needs)
    else:  # a quiet day: one calm line
        rows.append(_row("check_circle", CALM_INK, "Nothing needs you", group="calm"))
    if today:
        rows.append({"head": "Today", "count": n_today, "group": "today"})
        rows.extend(today)
    return rows


def show_strip(strip: list[tuple[int, int]]) -> bool:
    """The hourly rain bars only when rain is likely at some hour (40 %+); a dry day keeps the room for tasks."""
    return any(pct >= 40 for _h, pct in strip)


def title(now: datetime, name: str, welcome: bool) -> str:
    """The card's greeting: "Welcome back, Sas" at the first sit-down of the day, else by the hour."""
    hi = "Welcome back" if welcome else hello(now)
    return f"{hi}, {name}" if name else hi


def outlook(data: dict) -> tuple[str, list[tuple[int, int]]]:
    """(the rain headline, [(hour, chance %)] for the strip) from GET /brief/today; ("", []) without hourly data."""
    o = (data.get("weather") or {}).get("outlook") or {}
    strip = [(int(x["h"]), max(0, min(100, int(x["p"])))) for x in o.get("strip") or []
             if isinstance(x, dict) and x.get("h") is not None and x.get("p") is not None]
    return str(o.get("headline") or ""), strip


def weather_line(w: dict | None) -> tuple[str, str, str]:
    """(symbol name, the temperature, the line under it) for the card's top right; ("", "", "") without weather."""
    if not w or not w.get("place"):
        return "", "", ""
    sky = str(w.get("sky") or "")
    icon = ("thunderstorm" if "thunder" in sky else "weather_snowy" if "snow" in sky else
            "rainy" if any(k in sky for k in ("rain", "drizzle", "shower")) else "foggy" if "fog" in sky else
            "cloud" if sky == "cloudy" else "partly_cloudy_day" if sky in ("partly cloudy", "mostly clear")
            else "wb_sunny")
    temp = f"{round(w['now'])}°" if w.get("now") is not None else ""
    bits = []
    if w.get("low") is not None and w.get("high") is not None:
        bits.append(f"{round(w['low'])}–{round(w['high'])}°")
    if (w.get("rain") or 0) >= 30:
        bits.append(f"{round(w['rain'])}% rain")
    return icon, temp, " · ".join(bits)


def sample(kind: str, now: datetime) -> dict[str, Any]:
    """Fake GET /brief/today bodies for `--preview --brief normal|quiet|trouble`."""
    from ..weather import rain_outlook

    def hours(chances: dict[int, int], code: int = 80, mm: float = 1.0) -> list[dict[str, Any]]:
        return [{"h": h, "p": chances.get(h, 5), "mm": mm if h in chances else 0.0,
                 "code": code if h in chances else 3} for h in range(24)]

    wx = {"place": "Colombo", "now": 27.0, "low": 25.0, "high": 31.0, "rain": 80, "sky": "showers"}
    day = hours({13: 40, 14: 70, 15: 80, 16: 80, 17: 60, 18: 30})
    parts: dict[str, Any] = {
        "weather": "", "waiting": [], "dead": [], "dead_n": 0, "backup": None, "lab": [], "bills": [],
        "alerts": [], "ari": [], "work": {"overdue": [], "due_today": [{"key": "ACME-14", "title": "Send the invoice"}],
                               "focus": [{"key": "ACME-9", "title": "Checkout redesign"}]},
        "reminders": [{"text": "Dentist appointment", "time": "15:30", "mentioned_on": "2026-11-17"},
                      {"text": "Call Kasun about the trip", "time": None, "mentioned_on": "2026-11-18"}]}
    if kind == "quiet":
        wx = {**wx, "rain": 10, "sky": "clear", "now": 26.0}
        parts["reminders"] = []
        parts["work"] = {"overdue": [], "due_today": [], "focus": []}
        day = hours({})
    elif kind == "trouble":
        parts.update(dead=["vault.tidy"], dead_n=1, waiting=["Approve email draft", "Delete old logs",
                                                              "Install update"],
                     backup={"ok": False, "at": now.timestamp(), "problem": "the target drive is full"},
                     lab=["D: has 6% free"], bills=[{"name": "Rent", "amount": 45000, "currency": "LKR", "days": 1}],
                     alerts=["Sony WH-1000XM5 dropped to LKR 89,900"], ari=["Whisper isn't loading"],
                     work={"overdue": [{"key": "ACME-12", "title": "Fix the checkout bug"}],
                           "due_today": [{"key": "ACME-14", "title": "Send the invoice"}], "focus": []})
        wx = {**wx, "sky": "thunderstorms"}
        day = hours({11: 50, 12: 70, 13: 90, 14: 90, 15: 70, 16: 40}, code=95, mm=5.0)
    if kind == "normal":
        parts["waiting"] = ["Approve email draft"]
    return {"day": today_key(now), "at": now.timestamp(), "parts": parts, "name": "Sas",
            "weather": {**wx, "outlook": rain_outlook(day)}}
