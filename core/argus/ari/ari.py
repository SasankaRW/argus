"""Ari: Argus as a personal assistant you talk to (Helios, the phone, "Hey Ari" on the PC).

A conversation is a list of turns (table `ari_turns`). Each message you send goes through, in order:

1. An answer to a question Ari asked ("Shall I?"): yes does it, no drops it.
2. A time ("every morning at 7", "tomorrow at 5 pm", "in 20 minutes") plus something to do ("sort downloads",
   "shut down the PC", "remind me to call mum"): Ari says what it understood and asks you to confirm; then it
   becomes a schedule of yours (Helios > Schedules), run by the scheduler.
3. The common asks (rules in `argus.ask`): answered at once; a suggested action waits for your yes.
4. Anything else: a model answers as Ari, with the last few turns as context (a job; the turn fills in when it
   finishes).

Nothing runs without your yes (or a tap on Do it).
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ..cron import next_run
from ..ids import new_id

YES = re.compile(r"^\s*(yes|yeah|yep|yup|sure|ok|okay|do it|go ahead|please do|confirm|correct|right|sounds good)\b",
                 re.I)
# "no, I meant ...", "that's wrong", "not that one": the last answer missed (its model calls count as wrong)
CORRECTION = re.compile(r"^\s*(no+[,.!]?\s+(i meant|i said|not|it'?s|that'?s|the|i wanted)\b|nope\b|not that\b|"
                        r"wrong\b|that'?s (wrong|not (it|right|what i (meant|asked)))|i meant\b|i said\b)", re.I)
NO = re.compile(r"^\s*(no|nope|nah|cancel|don'?t|do not|never ?mind|stop|forget it)\b", re.I)
WAKE = re.compile(r"^\s*(hey|hi|ok|okay)?[\s,]*(ari|arie|harry|artie|argus)\b[\s,.!?]*", re.I)
TURN_OFF = re.compile(r"^\s*(?:please\s+)?(?:turn (?:yourself )?off|switch (?:yourself )?off|go to sleep|"
                      r"stop listening(?: to me)?|power (?:down|off))\b[\s.!]*$", re.I)
DAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
PARTS = {"morning": 8, "afternoon": 14, "evening": 19, "night": 22, "tonight": 20}
TIME = r"(?:(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ap>a\.?\s?m\.?|p\.?\s?m\.?)?|(?P<word>noon|midday|midnight))"
TIME_AP = (r"\b(?:(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ap>a\.?\s?m\.?|p\.?\s?m\.?)|(?P<word>noon|midday|midnight))"
           r"(?=\s)")
HISTORY = 8  # turns the model sees
HISTORY_S = 30 * 60  # ... from the last half hour only: an old chat doesn't steer a new question


@dataclass
class When:
    cron: str
    once: bool
    say: str  # "every day at 07:00", "tomorrow at 17:00"
    rest: str  # the text without the time words: what to do


def clock(h: int, m: int) -> str:
    """7 am, 7:30 pm, noon, midnight: how people say it (and how it reads aloud)."""
    if (h, m) == (12, 0):
        return "noon"
    if (h, m) == (0, 0):
        return "midnight"
    ap = "am" if h < 12 else "pm"
    h12 = h % 12 or 12
    return f"{h12} {ap}" if m == 0 else f"{h12}:{m:02d} {ap}"


def _hm(m: re.Match, part: str | None) -> tuple[int, int] | None:
    if m.group("word"):
        return (12, 0) if m.group("word") in ("noon", "midday") else (0, 0)
    h, mi = int(m.group("h")), int(m.group("m") or 0)
    ap = (m.group("ap") or "").replace(".", "").replace(" ", "").lower()
    if h > 23 or mi > 59 or (ap and not 1 <= h <= 12):
        return None
    if ap == "pm" and h < 12:
        h += 12
    elif ap == "am" and h == 12:
        h = 0
    elif not ap and h < 12 and part in ("afternoon", "evening", "night", "tonight"):
        h += 12
    return h, mi


_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                     "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_NUM = (r"(?:(?:twenty|thirty|forty|fifty)(?:[\s-](?:one|two|three|four|five|six|seven|eight|nine))?|"
        r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
        r"sixteen|seventeen|eighteen|nineteen)")


def _num(w: str) -> int:
    parts = re.split(r"[\s-]", w.strip().lower())
    return sum(_TENS.get(p, _ONES.get(p, 0)) for p in parts)


def digits(text: str) -> str:
    """Spoken numbers as digits, as a voice transcript writes them: "at eleven thirty" -> "at 11:30", "at five
    oh five" -> "at 5:05", "in twenty minutes" -> "in 20 minutes", "half an hour" -> "30 minutes"."""
    t = re.sub(r"\bhalf an hour\b", "30 minutes", text, flags=re.I)
    t = re.sub(r"\ban hour\b", "1 hour", t, flags=re.I)
    t = re.sub(rf"\b({_NUM})\s+(?:oh\s+({_NUM})|((?:twenty|thirty|forty|fifty)(?:[\s-][a-z]+)?|ten|eleven|"
               rf"twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen))\b(?=\s*(?:am|pm|a\.m|"
               rf"p\.m|tonight|today|tomorrow|in the|o'?clock|$|[.,!?]|\s+(?:to|and|every|on|for)\b))",
               lambda m: (f"{_num(m.group(1))}:{_num(m.group(2) or m.group(3)):02d}"
                          if 1 <= _num(m.group(1)) <= 23 and _num(m.group(2) or m.group(3)) < 60 else m.group(0)),
               t, flags=re.I)
    return re.sub(rf"\b{_NUM}\b", lambda m: str(_num(m.group(0))), t, flags=re.I)


def parse_when(text: str, now: float) -> When | None:
    """Find a time in plain words ("at 5 pm", or as spoken: "at five pm"). None when there is none."""
    t = " " + digits(text).lower().strip() + " "
    t = re.sub(r"[?!,]", " ", t)
    at = re.search(rf"\b(?:at|@|by)\s*{TIME}(?=\s)", t) or re.search(TIME_AP, t)
    part_m = re.search(r"\b(morning|afternoon|evening|night|tonight)s?\b", t)
    part = part_m.group(1) if part_m else None
    used: list[str] = []

    def cut(s: str) -> None:
        used.append(s)

    hm = None
    if at:
        hm = _hm(at, part)
        if hm is None:
            return None
        cut(at.group(0))
    now_dt = datetime.fromtimestamp(now)

    # every N minutes / hours; every hour
    m = re.search(r"\bevery\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)\b", t)
    if m:
        n = int(m.group(1))
        if m.group(2).startswith("m") and 1 <= n <= 59:
            cut(m.group(0))
            return When(f"*/{n} * * * *", False, f"every {n} minutes", _rest(t, used))
        if m.group(2).startswith("h") and 1 <= n <= 23:
            cut(m.group(0))
            return When(f"0 */{n} * * *", False, f"every {n} hours", _rest(t, used))
        return None
    m = re.search(r"\b(every hour|hourly|each hour)\b", t)
    if m:
        cut(m.group(0))
        return When("0 * * * *", False, "every hour", _rest(t, used))

    # in N minutes / hours (once)
    m = re.search(r"\bin\s+(\d+|an?|one|half an?)\s*(minutes?|mins?|hours?|hrs?)\b", t)
    if m:
        q = {"a": 1, "an": 1, "one": 1}.get(m.group(1), None)
        if m.group(1).startswith("half"):
            mins = 30
        else:
            n = q if q is not None else int(m.group(1))
            mins = n if m.group(2).startswith("m") else n * 60
        if not 1 <= mins <= 7 * 24 * 60:
            return None
        cut(m.group(0))
        at_dt = now_dt + timedelta(minutes=mins)
        return When(f"{at_dt.minute} {at_dt.hour} {at_dt.day} {at_dt.month} *", True,
                    f"at {clock(at_dt.hour, at_dt.minute)}" + ("" if at_dt.date() == now_dt.date() else " tomorrow"),
                    _rest(t, used))

    # repeating days
    days = None
    m = re.search(r"\b(every ?day|daily|each day|every (morning|afternoon|evening|night)|each (morning|evening|night)"
                  r"|(?:in the )?(mornings|evenings|nights))\b", t)
    if m:
        days, say_days = "*", "every day"
        cut(m.group(0))
    m = re.search(r"\b(every weekday|on weekdays|weekdays|every work ?day)\b", t)
    if m:
        days, say_days = "1-5", "every weekday"
        cut(m.group(0))
    m = re.search(r"\b(every weekend|on weekends|weekends)\b", t)
    if m:
        days, say_days = "0,6", "every weekend"
        cut(m.group(0))
    named = [i for i, d in enumerate(DAYS) if re.search(rf"\b(every |on )?{d}s?\b", t)]
    if named and days is None:
        days = ",".join(str(i) for i in named)
        say_days = "every " + " and ".join(DAYS[i].capitalize() for i in named)
        for d in (DAYS[i] for i in named):
            cut(re.search(rf"\b(every |on )?{d}s?\b", t).group(0))  # type: ignore[union-attr]
    if days is not None:
        if hm is None:
            hm = (PARTS.get(part or "", 9), 0)
        if part_m:
            cut(part_m.group(0))
        return When(f"{hm[1]} {hm[0]} * * {days}", False, f"{say_days} at {clock(*hm)}", _rest(t, used))

    # once: today / tonight / tomorrow at ..., or just "at 5 pm"
    m = re.search(r"\b(tomorrow|today|tonight|this (morning|afternoon|evening))\b", t)
    if hm is None and not (m and part):
        return None
    if hm is None:
        hm = (PARTS[part], 0)  # type: ignore[index]
    day = now_dt.date()
    if m:
        cut(m.group(0))
        if m.group(1) == "tomorrow":
            day += timedelta(days=1)
    if part_m:
        cut(part_m.group(0))
    target = datetime(day.year, day.month, day.day, hm[0], hm[1])
    if target <= now_dt and not (m and m.group(1) == "tomorrow"):
        if at and not at.group("ap") and hm[0] < 12 and target.replace(hour=hm[0] + 12) > now_dt:
            target = target.replace(hour=hm[0] + 12)  # "at 5" said at 14:00 means 17:00
        else:
            target += timedelta(days=1)
    when = "today" if target.date() == now_dt.date() else "tomorrow" if target.date() == now_dt.date() + \
        timedelta(days=1) else f"on {target:%a %d %b}"
    return When(f"{target.minute} {target.hour} {target.day} {target.month} *", True,
                f"{when} at {clock(target.hour, target.minute)}", _rest(t, used))


def _rest(t: str, used: list[str]) -> str:
    for u in used:
        t = t.replace(u, " ", 1)
    t = re.sub(r"\b(please|can you|could you|would you|will you|i want you to|and|then|also)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip(" .")


REMIND = re.compile(r"^(?:remind me|tell me|ping me|notify me)\s*(?:to|about|that|of)?\s*(?P<what>.*)$", re.I)


def action_for(rest: str, actions: list[dict[str, Any]]) -> tuple[str, dict[str, Any]] | None:
    """What to do at that time: (action id, extra input), from the text left after the time words."""
    from ..ask import POWER, POWER_WORDS, rules

    m = REMIND.match(rest)
    if m:
        what = m.group("what").strip() or "your reminder"
        return f"remind:{what[:300]}", {}
    for a, rx in POWER_WORDS.items():
        if a in ("sleep", "shutdown", "restart", "wake") and re.search(rx, rest) and \
                re.search(r"\b(pc|computer|machine|desktop)\b", rest):
            return f"power:{a}", {"label": POWER[a]}
    hit = rules(rest, actions, {"queue": {"running": [], "queued": []}, "approvals": [], "recent": []})
    if hit and str(hit.get("action") or "").startswith("run:"):
        return hit["action"], {}
    return None


def label_of(action: str, actions: list[dict[str, Any]]) -> str:
    if action.startswith("remind:"):
        return f'remind you: "{action[7:]}"'
    lab = next((a["label"] for a in actions if a["id"] == action), action)
    lab = re.sub(r"\s+now$", "", lab, flags=re.I)  # "Sort Downloads now" -> "sort Downloads" at a later time
    return lab[0].lower() + lab[1:] if lab else action


# ------------------------------------------------------------------ storage

def add_turn(conn: sqlite3.Connection, conv: str, role: str, text: str | None, *, action: str | None = None,
             pending: dict | None = None, job_id: str | None = None) -> int:
    cur = conn.execute("INSERT INTO ari_turns (conv, role, text, action, pending, job_id, created_at)"
                       " VALUES (?,?,?,?,?,?,?)",
                       (conv, role, text, action, json.dumps(pending) if pending else None, job_id, time.time()))
    return int(cur.lastrowid or 0)


def mark_corrected(conn: sqlite3.Connection, conv: str, text: str, now: float, within: float = 300) -> list[int]:
    """You corrected Ari's last answer: the model answers of the job behind it (if any, in the last 5 minutes)
    count as wrong, with what you said (the guidance loop learns from them)."""
    from .. import guidance

    r = conn.execute("SELECT job_id, created_at FROM ari_turns WHERE conv = ? AND role = 'ari' ORDER BY id DESC"
                     " LIMIT 1", (conv,)).fetchone()
    if r is None or not r["job_id"] or now - r["created_at"] > within:
        return []
    return guidance.implicit(conn, r["job_id"], None, "wrong", f"the user said: {text.strip()[:300]}", "ari")


def turns(conn: sqlite3.Connection, conv: str, limit: int = 200) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM (SELECT * FROM ari_turns WHERE conv = ? ORDER BY id DESC LIMIT ?)"
                        " ORDER BY id", (conv, limit)).fetchall()
    out = []
    for r in rows:
        if is_ignored(r["meta"]):
            continue  # heard, but not said to Ari: not part of the chat
        d = dict(r)
        d["pending"] = json.loads(d["pending"]) if d["pending"] else None
        d["used"] = json.loads(d["used"]) if d.get("used") else None
        out.append(d)
    return out


IGNORED = '{"ignored": true}'  # a turn's meta: heard without "Hey Ari" and not said to Ari


def is_ignored(meta: str | None) -> bool:
    """Is this turn's meta marked ignored? (parsed, so keys added later, like the listener's timings, don't matter)"""
    if not meta or '"ignored"' not in meta:
        return False
    try:
        m = json.loads(meta)
    except ValueError:
        return False
    return isinstance(m, dict) and m.get("ignored") is True


def mark_ignored(conn: sqlite3.Connection, conv: str, ari_turn: int, heard: str, why: str = "") -> None:
    """What the mic heard wasn't said to Ari (the TV, a call): Ari's turn stays empty and both turns are marked, so
    they never show in the chat or reach the next answer as context (`turns` leaves them out)."""
    conn.execute("UPDATE ari_turns SET text = '', meta = ? WHERE id = ?",
                 (json.dumps({"ignored": True, "why": why[:120]}), ari_turn))
    r = conn.execute("SELECT id, text FROM ari_turns WHERE conv = ? AND role = 'you' AND id < ? ORDER BY id DESC"
                     " LIMIT 1", (conv, ari_turn)).fetchone()
    if r is not None and WAKE.sub("", str(r["text"] or "")).strip() == heard.strip():
        conn.execute("UPDATE ari_turns SET meta = ? WHERE id = ?", (IGNORED, r["id"]))


def ignored_turns(conn: sqlite3.Connection, conv: str) -> list[int]:
    """Ari's turns in this chat that went unanswered because what was heard wasn't for Ari (newest 20)."""
    rows = conn.execute("SELECT id, meta FROM ari_turns WHERE conv = ? AND role = 'ari' AND meta LIKE '%\"ignored\"%'"
                        " ORDER BY id DESC LIMIT 20", (conv,))
    return [int(r[0]) for r in rows if is_ignored(r[1])]


def open_question(conn: sqlite3.Connection, conv: str, max_age: float | None = None) -> dict[str, Any] | None:
    """The last thing Ari asked you to confirm, if it is still open (the newest Ari turn has it) and, with `max_age`,
    asked within that many seconds: a "yes" an hour later is about something new, not that old question."""
    r = conn.execute("SELECT id, pending, created_at FROM ari_turns WHERE conv = ? AND role = 'ari'"
                     " ORDER BY id DESC LIMIT 1", (conv,)).fetchone()
    if r and r["pending"] and (max_age is None or time.time() - float(r["created_at"] or 0) <= max_age):
        return {"turn": r["id"], **json.loads(r["pending"])}
    return None


def close_question(conn: sqlite3.Connection, turn_id: int) -> None:
    conn.execute("UPDATE ari_turns SET pending = NULL WHERE id = ?", (turn_id,))


def history(conn: sqlite3.Connection, conv: str) -> list[dict[str, Any]]:
    """The chat so far for the model. Ari's last answer also carries what its tools found (clipped), so a
    follow-up like "open it" or "and the other one?" knows what "it" was."""
    recent = time.time() - HISTORY_S
    out: list[dict[str, Any]] = [{"role": t["role"], "text": t["text"], "job_id": t.get("job_id")}
                                 for t in turns(conn, conv, HISTORY)
                                 if t["text"] and float(t.get("created_at") or 0) >= recent]
    # words Sas went on from while Ari was still thinking ("Yeah." then "Yeah. Read it"): only the combined question
    out = [t for i, t in enumerate(out) if not (t["role"] == "you" and i + 1 < len(out) and out[i + 1]["role"] == "you"
                                                and out[i + 1]["text"].startswith(t["text"].rstrip(".!? ")))]
    last = next((t for t in reversed(out) if t["role"] == "ari" and t["job_id"]), None)
    for t in out:
        if t["role"] != "ari" or not t["job_id"]:
            continue
        row = conn.execute("SELECT result FROM jobs WHERE id = ?", (t["job_id"],)).fetchone()
        try:
            used = (json.loads(row[0]) or {}).get("used") if row and row[0] else None
        except (ValueError, AttributeError):
            used = None
        if not isinstance(used, list):
            continue
        if any(isinstance(u, dict) and u.get("private") for u in used):
            t["private"] = True  # the screen or clipboard was in this chat: Ari's thinking stays local
        public = [u for u in used if isinstance(u, dict) and not u.get("private")]
        if t is last and public:
            found = [{k: u[k] for k in ("tool", "args", "result", "error") if k in u} for u in public[-3:]]
            s = json.dumps(found, ensure_ascii=False, default=str)
            t["found"] = found if len(s) <= 1200 else s[:1200] + "…"
    for t in out:
        t.pop("job_id")
    return out


def thread(conn: sqlite3.Connection, conv: str) -> dict[str, Any] | None:
    """Where this chat stands (argus.thread): the newest one kept in the last half hour."""
    rows = conn.execute("SELECT t.meta, j.result FROM ari_turns t LEFT JOIN jobs j ON j.id = t.job_id"
                        " WHERE t.conv = ? AND t.role = 'ari' AND t.created_at >= ? ORDER BY t.id DESC LIMIT 6",
                        (conv, time.time() - HISTORY_S)).fetchall()
    for r in rows:
        for raw in r:  # argusd's own answers (the weather, ...) keep it on the turn; Ari's thinking in its job
            try:
                th = (json.loads(raw) or {}).get("thread") if raw else None
            except (ValueError, AttributeError):
                th = None
            if isinstance(th, dict):
                return th
    return None


# ------------------------------------------------------------------ memory over time: summaries and episodes

DAY_STARTS_H = 4  # a "day" of chatting runs from 4 am: talk at 1 am still belongs to the evening before
SUMMARY_AFTER = 4  # turns that fell out of the window before a summary is (re)written
EPISODE_QUIET_S = 10 * 60  # a chat this quiet has ended: its episode is written
_PRIVATE_TOOLS = ("look_at_screen", "summarise_clipboard", "check_email", "read_email", "money_this_month")


def day_start(now: float) -> float:
    """When today's chatting started (4 am, or yesterday's 4 am before then)."""
    t = time.localtime(now)
    start = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, DAY_STARTS_H, 0, 0, 0, 0, -1))
    return start if start <= now else start - 86400


def private_chat(conn: sqlite3.Connection, conv: str) -> bool:
    """Something private was used in this chat (the screen, the clipboard, mail, money): nothing of it is kept."""
    for r in conn.execute("SELECT j.result FROM ari_turns t JOIN jobs j ON j.id = t.job_id WHERE t.conv = ? AND"
                          " t.role = 'ari'", (conv,)):
        try:
            used = (json.loads(r[0]) or {}).get("used") if r[0] else None
        except (ValueError, AttributeError):
            used = None
        if isinstance(used, list) and any(isinstance(u, dict) and (u.get("private") or u.get("tool") in _PRIVATE_TOOLS)
                                          for u in used):
            return True
    return False


def summary(conn: sqlite3.Connection, conv: str) -> dict[str, Any] | None:
    r = conn.execute("SELECT summary, upto, updated_at FROM ari_summaries WHERE conv = ?", (conv,)).fetchone()
    return {"summary": r[0], "upto": int(r[1]), "at": float(r[2])} if r else None


def keep_summary(conn: sqlite3.Connection, conv: str, text: str, upto: int) -> None:
    conn.execute("INSERT INTO ari_summaries (conv, summary, upto, updated_at) VALUES (?,?,?,?) ON CONFLICT(conv)"
                 " DO UPDATE SET summary = excluded.summary, upto = excluded.upto, updated_at = excluded.updated_at"
                 " WHERE excluded.upto >= ari_summaries.upto", (conv, text.strip()[:1200], int(upto), time.time()))


def earlier_today(conn: sqlite3.Connection, conv: str, now: float) -> str:
    """The running summary of this chat's earlier turns today (what the model no longer sees word for word)."""
    s = summary(conn, conv)
    return s["summary"] if s and s["at"] >= day_start(now) else ""


def to_summarize(conn: sqlite3.Connection, conv: str, now: float) -> dict[str, Any] | None:
    """Today's turns of this chat that fell out of the model's window (older than the last HISTORY turns, or than
    HISTORY_S) and aren't in the summary yet, once there are SUMMARY_AFTER of them: {conv, summary, turns, upto}.
    None for a private chat."""
    rows = conn.execute("SELECT id, role, text, created_at FROM ari_turns WHERE conv = ? AND created_at >= ? AND"
                        " text IS NOT NULL ORDER BY id", (conv, day_start(now))).fetchall()
    seen = rows[-HISTORY:]
    keep = {r["id"] for r in seen if float(r["created_at"]) >= now - HISTORY_S}
    old = [r for r in rows if r["id"] not in keep]
    have = summary(conn, conv)
    if have and have["at"] < day_start(now):
        have = None  # yesterday's: start again
    new = [r for r in old if not have or r["id"] > have["upto"]]
    if len(new) < SUMMARY_AFTER or private_chat(conn, conv):
        return None
    return {"conv": conv, "summary": have["summary"] if have else "", "upto": new[-1]["id"],
            "turns": [{"who": "you" if r["role"] == "you" else "Ari", "said": str(r["text"])[:400]} for r in new]}


def ended_chats(conn: sqlite3.Connection, now: float, limit: int = 3) -> list[dict[str, Any]]:
    """Chats that went quiet (EPISODE_QUIET_S) in the last two days, with two or more of your turns, and no episode
    written since their last turn: {conv, turns, started, ended}. Private chats are left out."""
    rows = conn.execute(
        "SELECT conv, MIN(created_at) AS started, MAX(created_at) AS ended,"
        " SUM(role = 'you') AS asked FROM ari_turns WHERE text IS NOT NULL GROUP BY conv"
        " HAVING ended < ? AND ended >= ? AND asked >= 2 ORDER BY ended DESC LIMIT 20",
        (now - EPISODE_QUIET_S, now - 2 * 86400)).fetchall()
    out = []
    for r in rows:
        done = conn.execute("SELECT ended_at FROM ari_episodes WHERE conv = ?", (r["conv"],)).fetchone()
        if done and float(done[0]) >= float(r["ended"]):
            continue
        if private_chat(conn, r["conv"]):
            continue
        said = conn.execute("SELECT role, text FROM ari_turns WHERE conv = ? AND text IS NOT NULL ORDER BY id"
                            " LIMIT 40", (r["conv"],)).fetchall()
        out.append({"conv": r["conv"], "started": float(r["started"]), "ended": float(r["ended"]),
                    "turns": [{"who": "you" if t["role"] == "you" else "Ari", "said": str(t["text"])[:300]}
                              for t in said]})
        if len(out) >= limit:
            break
    return out


def keep_episode(conn: sqlite3.Connection, conv: str, text: str, left_open: str, started: float,
                 ended: float) -> int:
    now = time.time()
    conn.execute("INSERT INTO ari_episodes (conv, text, left_open, started_at, ended_at, created_at)"
                 " VALUES (?,?,?,?,?,?) ON CONFLICT(conv) DO UPDATE SET text = excluded.text,"
                 " left_open = excluded.left_open, ended_at = excluded.ended_at, created_at = excluded.created_at",
                 (conv, text.strip()[:600], (left_open or "").strip()[:300] or None, started, ended, now))
    r = conn.execute("SELECT id FROM ari_episodes WHERE conv = ?", (conv,)).fetchone()
    return int(r[0]) if r else 0


def _when(t: float, now: float) -> str:
    days = int((day_start(now) - day_start(t)) // 86400)
    day = "today" if days <= 0 else "yesterday" if days == 1 else time.strftime("%A %d %B", time.localtime(t))
    return f"{day} {time.strftime('%H:%M', time.localtime(t))}"


def episodes_like(conn: sqlite3.Connection, query: str, now: float, *, not_conv: str = "", k: int = 2,
                  days: int = 60) -> list[dict[str, Any]]:
    """Past chats that share words with `query`, best first: {when, what, left_open}."""
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2 and w not in _STOP][:12]
    if not words:
        return []
    q = " OR ".join(f'"{w}"' for w in words)
    rows = conn.execute("SELECT e.conv, e.text, e.left_open, e.ended_at FROM ari_episodes_fts f JOIN ari_episodes e"
                        " ON e.id = f.rowid WHERE ari_episodes_fts MATCH ? AND e.conv != ? AND e.ended_at >= ?"
                        " ORDER BY bm25(ari_episodes_fts) LIMIT ?", (q, not_conv, now - days * 86400, k)).fetchall()
    return [{"when": _when(float(r["ended_at"]), now), "what": r["text"],
             **({"left_open": r["left_open"]} if r["left_open"] else {})} for r in rows]


def add_schedule(conn: sqlite3.Connection, now: float, when: When, action: str, *, plugin: str, workflow: str,
                 input: dict, needs: list[str], priority: int, label: str) -> dict[str, Any]:
    sid = "you-" + new_id().lower()[:12]
    spec = {"input": input, "needs": needs, "priority": priority, "model": None, "window": None, "once": when.once,
            "action": action, "when": when.say}
    nxt = next_run(when.cron, now)
    conn.execute("INSERT INTO schedules (id, plugin, workflow, cron, spec, enabled, next_run_at, created_at,"
                 " updated_at, owner, label) VALUES (?,?,?,?,?,1,?,?,?,'you',?)",
                 (sid, plugin, workflow, when.cron, json.dumps(spec, sort_keys=True), nxt, now, now, label[:200]))
    return {"id": sid, "cron": when.cron, "next_run_at": nxt, "label": label}


# "good morning" (and "brief me", "what's my day look like?"): the morning brief, spoken
BRIEF = re.compile(r"^\s*(?:(?:good\s+)?morning(?:[,\s]+ari)?|brief\s+me"
                   r"|what'?s\s+(?:on\s+)?(?:my|the)\s+day(?:\s+look\s+like)?"
                   r"|how'?s\s+my\s+day(?:\s+looking)?)\s*[.!?]*\s*$", re.I)

# "Ari, skip" while (or just after) the island's greeting is said: stop it and close the card. Only right after a
# spoken brief, so "skip" stays free for the media keys at other times.
SKIP = re.compile(r"^\s*(?:(?:hey\s+)?ari[,\s]+)?skip(?:\s+(?:it|that|this|the\s+brief))?(?:[,\s]+ari)?\s*[.!?]*\s*$",
                  re.I)
SKIP_S = 120  # a spoken brief this recent can be skipped

# ------------------------------------------------------------------ what you asked Ari to remember

WEATHER = re.compile(r"\b(?:weather|forecast|temperature|umbrella|(?:will|is) it (?:rain|be (?:hot|cold|sunny))|"
                     r"raining|going to rain)\b", re.I)
_PLACE = re.compile(r"\b(?:in|at|for)\s+(?P<p>[A-Za-z][\w .,'-]{1,40}?)\s*(?:today|tomorrow|now|right now|"
                    r"this (?:morning|afternoon|evening)|tonight)?\s*[?.!]*\s*$", re.I)


def weather_ask(text: str) -> tuple[str, int] | None:
    """("Kandy" or "" for the usual place, 0 today / 1 tomorrow) when this is a plain weather question."""
    t = text.strip()
    if not WEATHER.search(t) or len(t) > 70 or re.match(r"\W*(?:why|explain|what (?:is|are) (?:a |the )?"
                                                       r"(?:weather|forecast)s?\b|how (?:do|does|are|is) "
                                                       r"(?:the )?(?:weather|forecast))", t, re.I):
        return None
    m = _PLACE.search(t)
    place = m.group("p").strip(" ,.") if m else ""
    if place.lower() in {"the morning", "the evening", "the afternoon", "the weekend", "my area", "here", "home"}:
        place = ""
    return place, 1 if re.search(r"\btomorrow\b", t, re.I) else 0


REMEMBER = re.compile(r"^\s*(?:please\s+)?(?:remember|note|keep in mind|don'?t forget)\s+(?:that\s+)?(?P<fact>.{3,})$",
                      re.I)


# How you want Ari to talk: "call me Sas", "keep it shorter", "don't joke when I'm working". Kept after your yes,
# as a memory starting with STYLE, and given to Ari with every message (not only when the words match).
PREFERENCE = re.compile(
    r"^\W*(?:(?:hey ari|ari|please|and|also)[,\s]+)*(?:from now on[,\s]+)?(?P<pref>"
    r"call me\s+(?!(?:at|in|on|later|back|when|tomorrow|tonight|after|before|now|again|if|up)\b)\w[\w'-]{0,19}"
    r"(?:\s\w[\w'-]{0,19})?|(?:don'?t call me|stop calling me)\s+\S.{0,40}|"
    r"(?:be|keep (?:it|things|your (?:answers|replies))|make (?:it|your (?:answers|replies)))\s+"
    r"(?:a bit |much |more |less )?(?:short(?:er)?|brief(?:er)?|concise|formal|casual|serious|funn(?:y|ier)|"
    r"polite)\b.{0,60}|"
    r"(?:don'?t|do not|stop|no more|never)\s+(?:joke|joking|jokes|making jokes|swear|swearing|use emoji|"
    r"say \S.{0,30}|talk so much|ramble|rambling)\b.{0,60}|"
    r"(?:talk|speak) (?:less|more|slower|faster|more slowly|more quietly)\b.{0,40})\W*$", re.I)
STYLE = "How to talk to them: "


def preference_of(text: str) -> str | None:
    """"don't joke when I'm working" -> that, as a style memory ("How to talk to them: ..."), or None."""
    m = PREFERENCE.match(text.strip())
    if not m:
        return None
    pref = re.sub(r"\s+", " ", m.group("pref")).strip().rstrip(".!")
    return STYLE + pref[0].lower() + pref[1:]


def preferences(conn: sqlite3.Connection) -> list[str]:
    """How you asked Ari to talk (newest last): given to Ari with every message."""
    return [r["fact"][len(STYLE):] for r in conn.execute(
        "SELECT fact FROM ari_memory WHERE fact LIKE ? ORDER BY updated_at", (STYLE + "%",)).fetchall()][-12:]


def search_memory(conn: sqlite3.Connection, query: str, now: float, days: int = 365,
                  k: int = 8) -> dict[str, list[dict[str, Any]]]:
    """"Search my memory": what you asked Ari to remember, and what was said in past conversations, with dates."""
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2 and w not in _STOP][:8]
    facts = recall(conn, query, k)
    said: list[dict[str, Any]] = []
    if words:
        where = " AND ".join("lower(text) LIKE ?" for _ in words[:4])
        rows = conn.execute(f"SELECT conv, role, text, created_at FROM ari_turns WHERE text IS NOT NULL AND"
                            f" created_at >= ? AND {where} ORDER BY id DESC LIMIT ?",
                            (now - days * 86400, *[f"%{w}%" for w in words[:4]], k)).fetchall()
        if not rows and len(words) > 1:  # not all of them: any
            where = " OR ".join("lower(text) LIKE ?" for _ in words)
            rows = conn.execute(f"SELECT conv, role, text, created_at FROM ari_turns WHERE text IS NOT NULL AND"
                                f" created_at >= ? AND ({where}) ORDER BY id DESC LIMIT ?",
                                (now - days * 86400, *[f"%{w}%" for w in words], k)).fetchall()
        said = [{"when": time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created_at"])),
                 "who": "you" if r["role"] == "you" else "Ari", "said": r["text"][:300]} for r in rows]
    return {"remembered": facts, "said_before": said, "past_chats": episodes_like(conn, query, now, k=4, days=days)}


# What a model sometimes offers as "a fact about the user" but is Ari talking about itself ("I can assist with
# tasks such as opening apps…", kept twice on 1 Oct 2026), or isn't a fact at all.
ARI_ABOUT_ITSELF = re.compile(r"\b(?:assist|help) you\b|\bas (?:an?|your) (?:ai|assistant|language model)\b|"
                              r"^(?:i|ari) (?:can|could|will|am able to|'?m able to|'?ll)\b.*\b(?:you|your)\b|"
                              r"^(?:i am|i'?m) (?:ari|an? (?:ai|assistant|bot))\b|"
                              r"\bmy (?:purpose|job|role) (?:is|here is) to (?:help|assist|serve)\b|"
                              r"^i can (?:also )?assist with\b", re.I)


def not_a_fact(fact: str) -> str | None:
    """Why this shouldn't be kept as a memory about the user, or None (Ari talking about itself, a question)."""
    f = " ".join(fact.split()).strip()
    if len(f) < 4:
        return "too short to be a fact"
    if ARI_ABOUT_ITSELF.search(f):
        return "that is about Ari, not the user: keep only what the user told you about themselves"
    if f.endswith("?"):
        return "a question, not a fact"
    return None


def _words_of(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if w not in _STOP}


def remember(conn: sqlite3.Connection, fact: str) -> int:
    """Keep a fact. A fuller wording of a fact already kept (every word of the old one is in the new one: "sister
    Nimali lives in Kandy" -> "sister Nimali lives in Kandy with two cats") updates it instead of adding a near copy.
    Anything else is a new memory: telling "brother Nimal lives in Galle" from an update of "brother Kasun lives in
    Galle" takes more than shared words, so both are kept."""
    fact = re.sub(r"\s+", " ", fact).strip().rstrip(".")[:500]
    now = time.time()
    row = conn.execute("SELECT id FROM ari_memory WHERE lower(fact) = lower(?)", (fact,)).fetchone()
    if row:
        conn.execute("UPDATE ari_memory SET updated_at = ? WHERE id = ?", (now, row[0]))
        return int(row[0])
    new = _words_of(fact)
    for old in recall(conn, fact, 5) if len(new) >= 3 else []:
        have = _words_of(old["fact"])
        if have and have <= new and not _kinds_differ(old["fact"], fact):
            conn.execute("UPDATE ari_memory SET fact = ?, updated_at = ? WHERE id = ?", (fact, now, old["id"]))
            return int(old["id"])
    cur = conn.execute("INSERT INTO ari_memory (fact, created_at, updated_at) VALUES (?,?,?)", (fact, now, now))
    return int(cur.lastrowid or 0)


def _kinds_differ(a: str, b: str) -> bool:
    """One is a style memory ("How to talk to them: …") and the other isn't: never merged."""
    return a.startswith(STYLE) != b.startswith(STYLE)


def doubtful(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Memories already kept that don't look like facts about the user (to show, never deleted on their own)."""
    return [{**m, "why": why} for m in memories(conn) if (why := not_a_fact(m["fact"]))]


def recall(conn: sqlite3.Connection, query: str, k: int = 6) -> list[dict[str, Any]]:
    """The facts that share words with `query`, best first."""
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2 and w not in _STOP][:12]
    if not words:
        return []
    q = " OR ".join(f'"{w}"' for w in words)
    rows = conn.execute("SELECT m.id, m.fact, m.updated_at FROM ari_memory_fts f JOIN ari_memory m ON m.id = f.rowid"
                        " WHERE ari_memory_fts MATCH ? ORDER BY bm25(ari_memory_fts) LIMIT ?", (q, k)).fetchall()
    return [{"id": r["id"], "fact": r["fact"],
             "noted": time.strftime("%Y-%m-%d", time.localtime(r["updated_at"]))} for r in rows]


def memories(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [{"id": r["id"], "fact": r["fact"], "noted": time.strftime("%Y-%m-%d", time.localtime(r["updated_at"]))}
            for r in conn.execute("SELECT * FROM ari_memory ORDER BY updated_at DESC")]


def forget(conn: sqlite3.Connection, memory_id: int) -> bool:
    return conn.execute("DELETE FROM ari_memory WHERE id = ?", (int(memory_id),)).rowcount > 0


_STOP = {"the", "and", "for", "you", "your", "what", "when", "where", "who", "how", "is", "are", "was", "my", "me",
         "did", "does", "can", "about", "that", "this", "with", "have", "has", "tell", "please", "ari", "do"}


def chats(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    """Every conversation, newest first: its first question (the title), the last thing said, how many turns."""
    rows = conn.execute(
        "SELECT conv, COUNT(*) AS turns, MIN(created_at) AS started, MAX(created_at) AS updated,"
        " COALESCE((SELECT text FROM ari_turns f WHERE f.conv = t.conv AND f.role = 'you' ORDER BY f.id LIMIT 1),"
        "  CASE WHEN t.conv = 'updates' THEN 'Updates from Argus' END) AS title,"
        " (SELECT text FROM ari_turns l WHERE l.conv = t.conv AND l.text IS NOT NULL"
        "  ORDER BY l.id DESC LIMIT 1) AS last"
        " FROM ari_turns t GROUP BY conv ORDER BY updated DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def delete_chat(conn: sqlite3.Connection, conv: str) -> int:
    return conn.execute("DELETE FROM ari_turns WHERE conv = ?", (conv,)).rowcount


def open_questions(conn: sqlite3.Connection, since: float) -> list[dict]:
    """Every chat whose newest Ari turn still waits for your yes / no (for Helios's inbox)."""
    rows = conn.execute(
        "SELECT t.conv, t.id, t.text, t.pending, t.created_at,"
        " (SELECT text FROM ari_turns f WHERE f.conv = t.conv AND f.role = 'you' ORDER BY f.id LIMIT 1) AS title"
        " FROM ari_turns t WHERE t.role = 'ari' AND t.pending IS NOT NULL AND t.created_at >= ?"
        " AND t.id = (SELECT MAX(id) FROM ari_turns x WHERE x.conv = t.conv)"
        " ORDER BY t.created_at DESC", (since,)).fetchall()
    return [{"conv": r["conv"], "turn": r["id"], "text": r["text"], "title": r["title"], "at": r["created_at"]}
            for r in rows]
