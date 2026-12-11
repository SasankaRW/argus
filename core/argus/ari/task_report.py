"""What Ari says after a task on its Workstation: what it did, and what it found (or how far it got and why it
stopped). Pure: it reads the tool's result (the trace the task kept, or the short `did` list `think._clip` leaves
in its place) and writes the words. Never repeats typed values, ids or web addresses with a query."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

TASK_TOOLS = ("do_in_browser", "do_in_my_chrome", "do_in_app", "fill_form")
SAY_MAX = 220      # what is said aloud
TEXT_MAX = 1400    # the chat version
SAY_ACTIONS = 3
TEXT_ACTIONS = 6

_URL = re.compile(r"https?://\S+", re.I)
_EMAIL = re.compile(r"\S+@\S+\.\S+")
_LONG_DIGITS = re.compile(r"\d[\d ().-]{4,}\d")


def _clean(s: str) -> str:
    """Words fit to say: no addresses, emails or long numbers (a goal may hold what you asked it to type)."""
    s = _URL.sub("", s)
    s = _EMAIL.sub("", s)
    s = _LONG_DIGITS.sub("", s)
    return re.sub(r"\s{2,}", " ", s).strip(" ,;:")


def _typed(trace: list[dict]) -> list[str]:
    """The values typed during the task (the trace keeps the first 40 characters), so they are never repeated."""
    out = []
    for t in trace:
        if isinstance(t, dict) and t.get("do") in ("type", "select") and t.get("detail"):
            v = str(t["detail"]).rstrip("…").strip()
            if len(v) >= 3:
                out.append(v)
    return out


def _scrub(s: str, secrets: list[str]) -> str:
    for v in secrets:
        s = re.sub(re.escape(v), "that", s, flags=re.I)
    return s


def _host(url: str) -> str:
    h = urlparse(url if "//" in url else "//" + url).hostname or ""
    return re.sub(r"^www\.", "", h)


def _label_ok(label: str, secrets: list[str]) -> bool:
    return bool(label) and len(label) <= 40 and not _URL.search(label) and not _EMAIL.search(label) \
        and not _LONG_DIGITS.search(label) and label.lower() not in {s.lower() for s in secrets}


def task_actions(trace: Any) -> list[str]:
    """The steps that worked, as short plain phrases ("opened shop.example", "searched", "filled in the form"),
    in order, each once. Typed values and field contents are never in them."""
    if not isinstance(trace, list):
        return []
    secrets = _typed(trace)
    out: list[str] = []

    def add(p: str) -> None:
        if p not in out:
            out.append(p)

    for t in trace:
        if not isinstance(t, dict) or t.get("kind") != "act" or not t.get("worked"):
            continue
        do, on = str(t.get("do") or ""), str(t.get("on") or "")
        low = on.lower()
        if do == "goto":
            h = _host(str(t.get("detail") or ""))
            add(f"opened {h}" if h else "opened a page")
        elif do in ("type", "select"):
            if "sort" in low:
                add("sorted the results")
            elif "search" in low:
                add("searched")
            else:
                add("filled in the form")
        elif do == "click":
            if "sort" in low:
                add("sorted the results")
            elif "search" in low:
                add("searched")
            elif _label_ok(on, secrets):
                add(f"pressed {on}")
    return out


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _first_last(items: list[str], n: int) -> list[str]:
    return items if len(items) <= n else [items[0]] + items[-(n - 1):]


def _fit(s: str, n: int) -> str:
    if len(s) <= n:
        return s
    cut = s[:n - 1]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > n // 3 else cut.rstrip(" ,;:") + "…"


def task_report(name: str, args: dict, result: Any) -> dict | None:
    """{say, text} for a Workstation task tool's result, or None (another tool, a dry run, no result).
    say: one or two short sentences to speak. text: the fuller version for the chat."""
    from ..worker.think import spoken  # (late: think imports this module)

    if name not in TASK_TOOLS or not isinstance(result, dict) or result.get("dry_run"):
        return None
    trace = result.get("trace")
    secrets = _typed(trace) if isinstance(trace, list) else []
    acts = task_actions(trace) if isinstance(trace, list) else [str(a) for a in result.get("did") or []]
    goal = _clean(_scrub(str(args.get("goal") or ""), secrets))[:80].rstrip(" .")
    answer = _scrub(_clean(str(result.get("answer") or "")), secrets)
    problem = _scrub(_clean(str(result.get("problem") or "")), secrets).rstrip(".")
    handed = bool(result.get("handover") or result.get("handed_to_you"))

    def did(n: int) -> str:
        return ("I " + _join(_first_last(acts, n))) if acts else ""

    if result.get("done"):
        head = did(SAY_ACTIONS) or (f"I did that: {goal}" if goal else "I did that")
        found = spoken(answer, 300).rstrip(".!?") if answer else ""
        say = f"{head}. {found}." if found else f"{head}. Nothing more to report."
        full = (f"What I did: {did(TEXT_ACTIONS)[2:]}." if acts else f"What I did: {goal or 'the task'}.") \
            + (f"\nWhat I found: {answer}" if answer else "\nWhat I found: nothing more to report.")
    else:
        why = problem or "it didn't work"
        if result.get("taken"):
            end, why = "you took over, so I stopped", ""
        elif handed:
            end = "I handed the window over to you"
        else:
            end = "I stopped"
        say = (f"{did(SAY_ACTIONS)}, then {end}" if acts else end[0].upper() + end[1:]) \
            + (f": {spoken(why, 200).rstrip('.')}" if why else "") + "."
        said_did = f"What I did: {did(TEXT_ACTIONS)[2:]}." if acts else \
            f"What I did: nothing yet{f' on {goal}' if goal else ''}."
        full = f"{said_did}\n{end[0].upper() + end[1:]}" + (f": {why}." if why else ".")
    return {"say": _fit(say, SAY_MAX), "text": _fit(full, TEXT_MAX)}
