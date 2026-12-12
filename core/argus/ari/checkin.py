"""The daily time check-in nudge: when Life Hub's check-in is due, Ari asks once a day.

The lifehub plugin looks at Life Hub every 10 minutes in the evening (workflow `checkin_nudge`) and says whether the
check-in is due, with the sentence of facts Life Hub built. This reads that result, like the morning brief reads the
bills: if it is fresh, due and not asked today, Ari says it on the PC when Sas is at it, else one phone message. Pure
functions here; Argus.checkin_tick does the writing.
"""

from __future__ import annotations

FRESH_S = 900.0  # a result older than this is not "now" (the plugin runs every 10 minutes)


def spoken(facts: str) -> str:
    """What Ari says at the PC."""
    return f"{facts.strip()} Anything missing?".strip()


def phone_text(facts: str) -> str:
    """The phone message: the facts and where to answer."""
    return f"Time check-in: {facts.strip()} Reply in Life Hub or tell Ari."


def pick(result: dict | None, day: str, asked_today: bool) -> dict | None:
    """The nudge to send now, or None: a due result for today with facts, not asked yet today."""
    if asked_today or not isinstance(result, dict) or not result.get("due"):
        return None
    if str(result.get("day") or day) != day or not str(result.get("facts") or "").strip():
        return None
    return result


def at_pc(listener_seen_ago: float, busy: object, idle: float | None, listening: bool, speak_up: bool) -> bool:
    """May Ari speak to Sas now: her PC listener is running, he is at the keyboard (input in the last 5 minutes), not
    in a call or a game, Ari is not paused and speaking up is on."""
    return bool(speak_up and listening and listener_seen_ago < 75 and not busy and (idle is None or idle < 300))
