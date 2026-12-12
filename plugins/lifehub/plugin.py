"""Life Hub: the shopping list, the wishlist and this month's money, through Life Hub's API (header X-API-Key).

Money is read only here, and private: what Cashly says never goes to Claude (the tool is marked private, so Ari's
thinking stays on the local models). Marking something bought and logging the expense stays in Life Hub, where you
see the new balance first.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from typing import Any

from argus.worker import Context, PermanentError, workflow

PLUGIN = "lifehub"
LISTS = ("shopping", "wishlist")


def call(ctx: Context, method: str, path: str, body: Any = None) -> Any:
    base = str(ctx.config.get("url") or "http://127.0.0.1:8081").rstrip("/")
    key = ctx.secrets.get("LIFEHUB_API_KEY")
    if not key:
        raise PermanentError("put Life Hub's API_KEY in Argus's .env as LIFEHUB_API_KEY")
    try:
        status, raw = ctx.http.request(method, base + path, json_body=body,
                                       headers={"X-API-Key": key, "Accept": "application/json"})
    except OSError:
        raise PermanentError(f"Life Hub isn't answering at {base} (docker compose up -d in its folder)") from None
    if status in (401, 403):
        raise PermanentError("Life Hub refused the key: LIFEHUB_API_KEY must equal API_KEY in lifehub/.env")
    if status >= 400:
        try:
            detail = json.loads(raw).get("detail")
        except (ValueError, AttributeError):
            detail = None
        raise PermanentError(f"Life Hub: {detail or f'HTTP {status}'}")
    return json.loads(raw) if raw else None


def which(ctx: Context) -> str:
    lst = str(ctx.input.get("list") or "shopping").strip().lower()
    if lst not in LISTS:
        raise PermanentError("the list is shopping or wishlist")
    return lst


def item(i: dict) -> dict:
    out = {k: i.get(k) for k in ("name", "quantity", "store", "price", "currency", "status") if i.get(k)}
    if i.get("insight"):
        out["affordable"] = i["insight"]
    return out


@workflow(PLUGIN, "lists")
def lists(ctx: Context):
    lst = which(ctx)

    def go():
        rows = call(ctx, "GET", f"/api/items?list={lst}") or []
        rows = [r for r in rows if r.get("status") != "bought"]
        return {"list": lst, "items": [item(r) for r in rows[:40]], "more": max(0, len(rows) - 40)}

    return ctx.step("list", go)


@workflow(PLUGIN, "add")
def add(ctx: Context):
    lst = which(ctx)
    text = " ".join(str(ctx.input.get("text") or "").split())
    if not text:
        raise PermanentError("add what?")

    def go():
        if ctx.dry_run:
            return {"would_add": text, "list": lst, "dry_run": True}
        return {"added": item(call(ctx, "POST", "/api/items/quick", {"list": lst, "text": text}) or {}), "list": lst}

    return ctx.step("add", go)


@workflow(PLUGIN, "money")
def money(ctx: Context):
    def go():
        m = call(ctx, "GET", "/api/money") or {}
        if not m.get("connected"):
            return {"connected": False, "why": m.get("error") or "Cashly isn't connected to Life Hub"}
        month = m.get("month") or {}
        return {"currency": m.get("home_currency"), "safe_to_spend": m.get("spare"),
                "until_days": m.get("spare_horizon_days"), "bills_before_payday": m.get("bills_before_payday"),
                "spent_this_month": month.get("expense"), "budget": month.get("budget"),
                "income_this_month": month.get("income"), "day": month.get("day"),
                "days_in_month": month.get("days_in_month"), "payday": m.get("payday")}

    return ctx.step("money", go)


@workflow(PLUGIN, "bills")
def bills(ctx: Context):
    """Bills (subscriptions, loans, rent) due in the next week and not paid yet, from Cashly through Life Hub. Runs at
    04:30; the morning brief and Ari's greeting read the result (and say the amount, never act on it)."""
    def go():
        m = call(ctx, "GET", "/api/money") or {}
        if not m.get("connected"):
            return {"connected": False, "bills": []}
        keep = [{"name": b.get("name"), "kind": b.get("kind"), "amount": b.get("amount"),
                 "currency": b.get("currency"), "due": b.get("due"), "paid_on": b.get("paid_on")}
                for b in m.get("bills") or []
                if isinstance(b, dict) and not b.get("paid_on") and (b.get("days") if b.get("days") is not None
                                                                      else 99) <= 7]
        return {"connected": True, "currency": m.get("home_currency"), "bills": keep}

    return ctx.step("bills", go)


@workflow(PLUGIN, "advice")
def advice(ctx: Context):
    """Life Hub's advisor answers common questions from its numbers; for the rest it hands back the totals."""
    question = " ".join(str(ctx.input.get("question") or "").split())[:500]
    if not question:
        raise PermanentError("ask what?")

    def go():
        r = call(ctx, "POST", "/api/advisor/ask", {"question": question, "facts_only": True}) or {}
        if r.get("answer"):
            return {"answer": r["answer"], "why": r.get("why") or "", "risks": r.get("risks") or []}
        return {"facts": r.get("facts") or {},
                "note": "Answer from these facts only (Sri Lankan rupees); don't make up amounts."}

    return ctx.step("ask", go)



# ------------------------------------------------------------------ the daily time check-in (Life Hub + Tracker)

OUT_OF_REACH = "Tracker is out of reach."
NOTHING = re.compile(r"^\W*(?:no|nope|nothing|nothing else|that'?s (?:all|it)|all good|all done"
                     r"|it'?s (?:fine|right|correct)"
                     r"|looks (?:right|good|fine)|that is all|no(?:,| )?\s*that'?s (?:all|it))\W*$", re.I)
SKIP = re.compile(r"\b(?:skip(?: today| it)?|not today|no check[- ]?in|leave it today)\b", re.I)
HAS_TIME = re.compile(r"\d|\b(?:an?|half|quarter|one|two|three|four|five|six|seven|eight|nine|ten) "
                      r"(?:hour|hr|minute|min)", re.I)


def checkin_get(ctx: Context) -> dict | None:
    """Life Hub's check-in card for today, or None when Life Hub or Tracker can't be reached."""
    try:
        card = call(ctx, "GET", "/api/time/checkin")
    except PermanentError:
        return None
    if not isinstance(card, dict) or not card.get("connected"):
        return None
    return card


def parts_of(corrections: Any, said: str) -> list[str]:
    """The corrections to post: the ones the model listed (one short sentence each), else the answer itself when it
    talks about an amount of time; "that's all" adds nothing. Life Hub reads them; nothing is worked out here."""
    if isinstance(corrections, str):
        corrections = re.split(r"[;\n]+", corrections)
    out = [" ".join(str(c).split())[:200] for c in (corrections or []) if str(c).strip()][:10]
    if not out and said and not NOTHING.match(said) and HAS_TIME.search(said):
        out = [said[:200]]
    return out


@workflow(PLUGIN, "checkin")
def checkin(ctx: Context):
    """Ari's time check-in. Without an answer: read today's card, say its facts and ask "Anything missing?". With the
    answer (what Sas said, or skip): post it once (a fresh request id, kept across retries of this job) and say back
    Life Hub's facts and any errors word for word. The numbers are Life Hub's; nothing here adds them up."""
    said = " ".join(str(ctx.input.get("answer") or "").split())[:500]
    skip = bool(ctx.input.get("skip")) or bool(said and SKIP.search(said) and len(said) < 40)
    if not said and not skip:
        def read():
            card = checkin_get(ctx)
            if card is None:
                return {"say": OUT_OF_REACH, "connected": False}
            if card.get("done") or card.get("skipped"):
                return {"say": "Today's check-in is already done. " + str(card.get("facts") or "").strip(),
                        "done": True}
            return {"say": str(card.get("facts") or "").strip(), "ask": "Anything missing?", "done": False,
                    "next": "When Sas answers, call time_checkin again with answer set to his words "
                            "(skip true for skip or not today). Say the facts, then ask the question."}

        return ctx.step("read", read)

    def post():
        if ctx.dry_run:
            return {"would_post": said or "skip", "dry_run": True}
        body = {"said": said or "skip", "skipped": skip, "request_id": "ari-" + str(ctx.job_id)[-20:],
                "corrections": [] if skip else parts_of(ctx.input.get("corrections"), said)}
        try:
            r = call(ctx, "POST", "/api/time/checkin", body) or {}
        except PermanentError:
            return {"say": OUT_OF_REACH + " I didn't record that; try again later.", "connected": False}
        failed = [str(f.get("error") if isinstance(f, dict) else f) for f in r.get("failed") or []]
        facts = str(r.get("facts") or "").strip()
        say = " ".join(x for x in [facts, *failed] if x) or ("Okay, skipped today." if skip else "Noted.")
        return {"say": say, "failed": failed, "recorded": bool(r.get("ok", True)), "skipped": skip,
                "done": bool(r.get("ok", True))}

    return ctx.step("answer", post)


def minutes_of(hhmm: Any) -> int | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(hhmm or "").strip())
    return int(m[1]) * 60 + int(m[2]) if m and int(m[1]) < 24 and int(m[2]) < 60 else None


def nudge_due(card: dict, configured: str, now: datetime) -> bool:
    """Is it time to ask, and is there anything to ask about? After the check-in time (the configured one, else the
    one Life Hub shows), not done or skipped; a day with no time logged, no timer and nothing moved stays quiet when
    Life Hub's card shows those lists empty (a card without them still asks)."""
    if card.get("done") or card.get("skipped"):
        return False
    at = next((m for m in (minutes_of(configured), minutes_of(card.get("time"))) if m is not None), 18 * 60 + 30)
    if now.hour * 60 + now.minute < at:
        return False
    today, moved = card.get("today"), card.get("moved")
    if isinstance(today, dict) and isinstance(moved, list) and not today.get("projects") and not moved \
            and not card.get("timer"):
        return False
    return True


@workflow(PLUGIN, "checkin_nudge")
def checkin_nudge(ctx: Context):
    """Every 10 minutes in the evening: is the check-in due? Argus reads this result and asks once a day (aloud at the
    PC, else a phone message). Quiet when Life Hub or Tracker is out of reach (a failed run would be a loud notice)."""
    if ctx.config.get("nudge") is False:
        return {"due": False, "why": "off"}

    def go():
        card = checkin_get(ctx)
        if card is None:
            return {"due": False, "why": "out of reach"}
        now = datetime.now()
        due = nudge_due(card, str(ctx.config.get("checkin_time") or ""), now)
        link = str(ctx.config.get("public_url") or "").strip().rstrip("/")
        return {"due": due, "day": str(card.get("day") or now.strftime("%Y-%m-%d")),
                "facts": str(card.get("facts") or "").strip(), "click": f"{link}/#/work" if link else None,
                "at": time.time()}

    return ctx.step("nudge", go)
