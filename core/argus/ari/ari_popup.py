"""Ari's island on the PC: a dark shape grown out of the top edge of the main screen, over every app.

    python -m argus.ari.ari_popup     (dev.ps1 up starts it when ari.popup is on; needs: pip install -e .[popup])

Native Qt (no browser inside), in the Sonoma look (Inter, Material Symbols Rounded, the five tones): a few MB of
memory, and nothing runs while it sits idle. It follows Ari through Argus's event stream (a light poll):
  idle     a slim lip under the edge; hover shows "Ari"
  active   it widens: listening / thinking / working / speaking, with what Ari is on
  done     the answer, two lines, then it folds back
  click    it opens down: the time, Talk (the PC's "Hey Ari" listener starts listening), how Argus is doing, what
           waits for you, the next job, your shortcuts (set up in Helios > Ari > island). Clicking anywhere else
           folds it again. Scroll on it to flip pages: what's playing (play / pause / next), the PC's load (CPU,
           memory, GPU, disk, network), this month with today's weather.
  dots     an orange dot on the lip while an app uses the mic, a green one for the camera (Argus's own listener
           doesn't count); hover says which app, or the song that's playing
  keys     Ctrl+Alt+Space: a box to type to Ari; Ctrl+Alt+D: hide the island / bring it back (Helios > Ari >
           island to change them)
It runs on the machine with your desktop session (the PC), also after Argus itself moves to the laptop: set
ARGUS_URL to the laptop's address.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import http.client
import json
import logging
import math
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .. import gcal
from ..activities import rank as rank_activities
from ..island_live import (
    Hardware,
    Media,
    clock,
    level,
    listen_hotkeys,
    month_grid,
    position_now,
    privacy,
    rate,
    weekday_letters,
)
from . import island_brief as ib
from . import island_motion as im
from .ari_mark import Mark, mark_state

log = logging.getLogger("argus.ari_popup")

# What a call to argusd can raise: the connection (OSError covers URLError, HTTPError and timeouts), a body that
# isn't JSON (ValueError), a response cut short (http.client's own errors, which are not OSErrors).
_API_ERRORS = (OSError, ValueError, http.client.HTTPException)
# ...and a reply of another shape than we expect (an older or newer Argus).

_SHAPE_ERRORS = (KeyError, TypeError, AttributeError, IndexError)

# ------------------------------------------------------------------ sizes (logical px)

SHOULDER_MAX = 13     # room kept for the curves into the screen's edge, each side (the window's mask)
GAP = 3               # collapsed, the island floats this far below the screen's edge (the minimal pill)
PAD = 10              # the joins into the edge reach at most this far beyond the island's width, each side
MARGIN = 28           # room round the shape for its shadow (the window is this much bigger on 3 sides)
SH_SCALE = 8          # the shadow is drawn at 1/8 size and scaled up: about 8 px of soft fade
SH_DROP = 3           # how far below the island it sits
SH_ALPHA = 120        # how dark it is at its darkest
IDLE = (46, 5)        # the floating pill, at rest
HOVER = (126, 22)     # joined to the edge: the pill Ari's mark sits in
DETAILS_W = 336
MAX_W = 430
MAX_H = 470  # the tallest the island opens (the daily greeting card; other pages are shorter)
STRIP_H = 62  # the rain bars on the brief card, with their hour labels
W, H = MAX_W + 2 * 30 + 2 * MARGIN, MAX_H + MARGIN  # the window (room for the widest shoulders)

FOLLOW_S = 10.0  # how long Ari listens for a follow-up after answering (ari.talk_idle_s)
WORDS = {"listening": "Listening", "thinking": "Thinking", "working": "On it", "speaking": "Speaking",
         "starting": "Starting"}
NICE = {"search_my_files": "searching your files", "find_file": "looking for the file", "open_app": "opening it",
        "set_volume": "setting the volume", "argus_status": "checking Argus", "add_note": "writing it down",
        "run_routine": "running the routine", "lab_status": "checking the lab", "repo_status": "checking your repos",
        "look_at_screen": "looking at your screen", "summarise_clipboard": "reading what you copied",
        "weather": "checking the weather", "web_search": "searching the web", "read_page": "reading the page",
        "search_everything": "finding the file"}
# The Sonoma look (design/sonoma/SPEC.md). Surfaces and ink, then the tones: a tone means something, it never decorates.
SURFACE = "#000000"   # the island: true black, so it reads as part of the screen's edge
CARD = "#1a1a1e"      # a card or tile inside it (still visible on black)
KEY = "#26262d"       # a round key
ACCENT = "#a6c8ff"
ON_ACCENT = "#141418"  # text on an accent fill
GREEN, AMBER, CORAL = "#8fe3ad", "#ffc58f", "#ff9d94"
VIOLET = "#d4b8f5"  # the weather beside the date
MIC_DOT, CAM_DOT = "#fb923c", "#4ade80"  # the privacy dots keep their own colours: orange mic, green camera
INK = (255, 255, 255)  # ink at 100 / 68 / 55 %: white, DIM, FAINT
DIM, FAINT = 0.68, 0.55
TONE = {"listening": GREEN, "done": GREEN, "working": ACCENT, "thinking": AMBER,
        "speaking": AMBER, "idle": AMBER, "starting": "#8c8c92"}
ICON_NAMES = {"inbox": "inbox", "grid": "grid_view", "chat": "chat_bubble", "page": "description", "moon": "bedtime",
              "power": "power_settings_new", "spark": "auto_awesome", "bolt": "bolt", "globe": "language",
              "bell": "notifications", "dot": "circle"}
# Inter and Material Symbols Rounded, cut by scripts/island_fonts.py
FONT_DIR = Path(__file__).resolve().parent.parent / "island_fonts"
FONT_FILES = ("Inter-Regular.ttf", "Inter-Medium.ttf", "Inter-SemiBold.ttf", "Inter-Display.ttf",
              "Symbols-Rounded.ttf", "Symbols-Rounded-Filled.ttf")


def sample_calendar(now: datetime) -> dict:
    """Made-up Google Calendar events for --preview: two events today, one in two days, a holiday in three."""
    day = now.date()

    def at(n: int, h: int, m: int = 0) -> str:
        d = datetime.combine(day + timedelta(n), datetime.min.time()).replace(hour=h, minute=m)
        return d.astimezone().isoformat()

    evs = [{"title": "Poya day", "start": (day + timedelta(3)).isoformat(), "end": (day + timedelta(4)).isoformat(),
            "all_day": True, "calendar": "holidays"},
           {"title": "Dentist", "start": at(0, 15, 30), "end": at(0, 16, 15), "all_day": False, "calendar": "events"},
           {"title": "Call with Kaancha", "start": at(0, 18), "end": at(0, 18, 30), "all_day": False,
            "calendar": "events"},
           {"title": "Rent due", "start": at(2, 9), "end": at(2, 9, 30), "all_day": False, "calendar": "events"},
           {"title": "Christmas Day", "start": f"{day.year}-12-25", "end": f"{day.year}-12-26", "all_day": True,
            "calendar": "holidays"}]
    return {"connected": True, "updated": time.time(), "events": gcal.merge(evs)}


def reduced_motion() -> bool:
    """Windows' "Animation effects" switched off (Settings > Accessibility > Visual effects): Ari's mark holds still."""
    if sys.platform != "win32":
        return False
    try:
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
        return not on.value
    except (AttributeError, OSError):
        return False


def placement(x: int, y: int, width: int) -> tuple[int, int, int, int]:
    """The window: top middle of the screen, touching its top edge."""
    return x + (width - W) // 2, y, W, H


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _sstep(a: float, b: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def _arc(pts: list, cx: float, cy: float, r: float, a0: float, a1: float, n: int = 28) -> None:
    for i in range(n + 1):
        a = a0 + (a1 - a0) * i / n
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))


def island_shape(w: float, h: float, big: bool = False) -> tuple[list[tuple[float, float]], tuple]:
    """The island's outline as points (x from its centre, y down from the screen's edge) and its body (x0, y0, x1,
    y1): where its content goes. Exact curves, so it stays sharp at any size (approved 2026-11-17):
    - below the hover height it is the minimal pill floating GAP px under the edge; as it grows it rises, a neck
      forms and it joins the edge with round joins (each tangent to the edge and to the pill's end);
    - from the hover height up it is a joined shape: bottom corners of radius up to 22 (26 for the details) and
      round joins into the edge, so the shape stays continuous however big it opens."""
    hi = HOVER[1]
    xl, xr = -w / 2, w / 2
    pts: list[tuple[float, float]] = []
    if h < hi:
        t = max(0.0, min(1.0, (h - IDLE[1]) / (hi - IDLE[1])))
        top = _lerp(GAP, -h, _sstep(0.2, 1, t))
        bottom = _lerp(GAP + IDLE[1], h, _sstep(0.05, 1, t))
        r = (bottom - top) / 2
        cy = top + r
        f = _lerp(0.25, 0.42 * hi, _sstep(0.08, 1, t))
        dy, dist = cy - f, r + f
        if top > 2 * f or abs(dy) > dist:  # still floating: a plain pill
            _arc(pts, xl + r, cy, r, -math.pi / 2, -math.pi * 1.5)
            _arc(pts, xr - r, cy, r, math.pi / 2, -math.pi / 2)
            return pts, (xl, max(0.0, top), xr, bottom)
        rc, ccy = r, cy
    else:
        rc = min(h, 26.0 if big else float(hi))
        ccy = h - rc
        f = 0.42 * hi
        if ccy >= f:  # the sides run straight down: the joins meet them, then the bottom corners
            _arc(pts, xl - f, f, f, -math.pi / 2, 0)
            _arc(pts, xl + rc, ccy, rc, math.pi, math.pi / 2)
            _arc(pts, xr - rc, ccy, rc, math.pi / 2, 0)
            _arc(pts, xr + f, f, f, math.pi, math.pi * 1.5)
            return pts, (xl, 0.0, xr, h)
    dx = math.sqrt(max(0.0, (rc + f) ** 2 - (ccy - f) ** 2))
    tt = math.atan2(ccy - f, dx)  # from the left join's centre towards the left end
    _arc(pts, xl + rc - dx, f, f, -math.pi / 2, tt)
    _arc(pts, xl + rc, ccy, rc, tt + math.pi, math.pi / 2)
    _arc(pts, xr - rc, ccy, rc, math.pi / 2, -tt)
    _arc(pts, xr - rc + dx, f, f, math.pi - tt, math.pi * 1.5)
    return pts, (xl, 0.0, xr, max(h, ccy + rc))


def floating(h: float) -> bool:
    """Collapsed (or on its way): the pill hangs below the edge, so no shadow and no content but its dots."""
    return h < HOVER[1] * 0.75


def shoulder_w(_h: float = 0.0) -> float:
    return PAD


def outline(w: float, h: float, big: bool) -> list[tuple]:
    """The shape as path commands with the origin at its top-left, PAD included: ("M", x, y), ("L", x, y)."""
    pts, _ = island_shape(w, h, big)
    ox = PAD + w / 2
    return [("M", pts[0][0] + ox, pts[0][1])] + [("L", x + ox, y) for x, y in pts[1:]]


@dataclass
class Spring:
    """A spring towards a target size: a little overshoot, then it settles."""
    w: float
    h: float
    vw: float = 0.0
    vh: float = 0.0
    k: float = 260.0
    c: float = 26.0

    def step(self, tw: float, th: float, dt: float) -> bool:
        """Advance dt seconds. True while it still moves."""
        dt = min(dt, 0.032)
        for _ in range(2):
            d = dt / 2
            self.vw += (self.k * (tw - self.w) - self.c * self.vw) * d
            self.w += self.vw * d
            self.vh += (self.k * (th - self.h) - self.c * self.vh) * d
            self.h += self.vh * d
        if abs(tw - self.w) < 0.3 and abs(th - self.h) < 0.3 and abs(self.vw) + abs(self.vh) < 2:
            self.w, self.h, self.vw, self.vh = tw, th, 0.0, 0.0
            return False
        return True


@dataclass
class AriState:
    """What Ari is doing, from the event stream (like Helios's pill)."""
    phase: str = "idle"
    text: str = ""
    since: float = 0.0
    think_job: str | None = None
    off: bool = False  # Ari turned off (or paused): not listening anywhere until turned back on
    game: bool = False  # game mode: the GPU is the game's (Ari off, models unloaded)
    game_auto: bool = True  # game mode turns itself on while a game is open

    def apply(self, events: list[dict], now: float) -> bool:
        """Feed events (oldest first). True when what shows changed."""
        changed = False
        for e in events:
            data = e.get("data") or {}
            if e["kind"] == "ari.game":
                g, auto = bool(data.get("on")), bool(data.get("auto", True))
                if (g, auto) != (self.game, self.game_auto):
                    self.game, self.game_auto, changed = g, auto, True
                continue
            if e["kind"] == "ari.listening":
                off = not data.get("listening", True)
                if off != self.off:
                    self.off, changed = off, True
                if off:
                    self.phase, self.text, self.since = "idle", "", now
                continue
            if e["kind"] == "ari.state":
                phase = str(data.get("phase") or "idle")
                if phase == "off":  # the island shows "off" itself (see draw): fold back
                    self.off, self.phase, self.text, self.since = True, "idle", "", now
                    changed = True
                    continue
                if phase == "thinking":
                    self.think_job = e.get("job_id")
                text = str(data.get("text") or "")
                if phase == "following" and not text:
                    text = self.text  # the answer stays on show while Ari listens for a follow-up
                self.phase, self.text, self.since = phase, text, now
                changed = True
            elif e["kind"] == "step.running" and e.get("job_id") and e.get("job_id") == self.think_job:
                step = str(e.get("step") or "")
                if step.startswith("tool ") and ": " in step:
                    name = step.split(": ", 1)[1]
                    self.phase, self.text, self.since = "working", NICE.get(name, name.replace("_", " ")), now
                    changed = True
                elif step == "web":
                    self.phase, self.text, self.since = "working", "searching the web", now
                    changed = True
        return changed

    def fold_due(self, now: float) -> bool:
        """An answer shows for a while (longer for longer ones), then the island folds. After a spoken answer
        ("following": Ari still listens for a follow-up, no "Hey Ari" needed) it stays while that lasts."""
        if self.phase == "following":
            return now - self.since > FOLLOW_S
        return self.phase == "done" and now - self.since > min(9.0, 3.5 + len(self.text) * 0.04)


LIVE = (300, 54)  # the island while something is live (a file moving, a job, a timer): icon, text, line, time
TRANSFER = LIVE  # the transfer is the live pill's first look: same size
LIVE_SMALL = (200, 28)  # at rest something live shows small (its width fits what it holds); hovered it opens to LIVE
LIVE_ICONS = ("swap_horiz", "timer", "play_circle", "fitness_center", "bolt", "notifications", "bedtime",
              "auto_awesome", "language", "description", "chat_bubble", "inbox", "circle")  # in the icon font
LIVE_ROW = 34  # one row of the hover list
STACK_MAX = 4  # the hover list shows at most this many
FINISHED = ("done", "failed", "cancelled")


LOCAL_SEND = "http://127.0.0.1:8610"  # this PC's own Send agent: clipboard sync (token only)


def clipboard_url(text: str) -> str | None:
    """The text when it is one http(s) link and nothing else (what "Send link to phone" offers), else None."""
    t = (text or "").strip()
    return t if len(t) < 2000 and t.lower().startswith(("http://", "https://")) and len(t.split()) == 1 else None


def send_device_icon(dev: str) -> str:
    if dev.startswith("phone"):
        return "smartphone"
    if dev == "pc" or "desktop" in dev:
        return "desktop_windows"
    if dev == "calypso" or "laptop" in dev:
        return "laptop_chromebook"
    return "devices"


def moving_transfer(items: list[dict]) -> dict | None:
    """The transfer the island shows: the newest one still moving."""
    live = [t for t in items if t.get("state") not in FINISHED]
    return max(live, key=lambda t: t.get("started") or 0) if live else None


def transfer_words(t: dict, names: dict[str, str]) -> tuple[str, str]:
    """("Home Lab review.pdf to PC", "41% · 12 s left") for the island's second line."""
    to = names.get(t.get("to", ""), str(t.get("to", "")).capitalize())
    pct = round(100 * t["done"] / t["total"]) if t.get("total") else 0
    if t.get("state") == "verifying":
        right = "checking"
    elif t.get("eta") is not None:
        eta = float(t["eta"])
        right = f"{pct}% · {max(1, round(eta))} s left" if eta < 60 else f"{pct}% · {round(eta / 60)} min left"
    else:
        right = f"{pct}%"
    return f"{t.get('label') or 'Files'} to {to}", right


# ------------------------------------------------------------------ live activities (Argus core: activities.py)

def countdown(secs: float) -> str:
    """4:32, 0:09, 1:05:00 (rounded up, so 0:00 only once it is over)."""
    s = max(0, math.ceil(secs))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def elapsed_words(secs: float) -> str:
    """12 s, 3 min, 1 h 05 min: how long a job has been running."""
    s = int(max(0, secs))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    return f"{s // 3600} h {s % 3600 // 60:02d} min"


def live_words(a: dict, now: float) -> tuple[str, str, str]:
    """(title, detail, right) for the pill's lines: a timer's right side counts down, a job's shows how long it
    has run, anything with progress shows the percent."""
    title, detail = str(a.get("title") or ""), str(a.get("detail") or "")
    ends, kind = a.get("ends_at"), a.get("kind")
    if ends is not None and kind != "transfer":
        left = float(ends) - now
        return title, detail, countdown(left) if left > 0 else "done"
    if a.get("progress") is not None:
        return title, detail, f"{round(100 * float(a['progress']))}%"
    if kind == "job":
        return title, detail, elapsed_words(now - float(a.get("started_at") or now))
    return title, detail, ""


def live_line(a: dict, now: float) -> tuple[str, float]:
    """The thin line under the text: ("drain", 0..1) for a timer, ("fill", 0..1) for progress, ("shimmer", 0) for
    a job with no progress to show, ("none", 0) for nothing."""
    ends, start = a.get("ends_at"), a.get("started_at")
    if a.get("progress") is not None:
        return "fill", max(0.0, min(1.0, float(a["progress"])))
    if ends is not None:
        span = float(ends) - float(start if start is not None else now)
        return "drain", max(0.0, min(1.0, (float(ends) - now) / span)) if span > 0 else 0.0
    return ("shimmer", 0.0) if a.get("kind") == "job" else ("none", 0.0)


def live_tone(a: dict, now: float) -> str:
    """The island's own tones: a timer is amber (coral in its last minute), jobs and transfers the accent blue,
    custom ones green."""
    kind = a.get("kind")
    if kind == "timer":
        ends = a.get("ends_at")
        return CORAL if ends is not None and float(ends) - now < 60 else AMBER
    return ACCENT if kind in ("job", "transfer") else GREEN


def live_icon(a: dict) -> str:
    """The activity's icon if the island's icon font has it (a custom one may name any), else a bolt."""
    name = str(a.get("icon") or "")
    return name if name in LIVE_ICONS else "bolt"


def activity_action(a: dict) -> str | None:
    """Where a click on this row goes in Helios: Transfers, the runs, nothing for a timer."""
    return {"transfer": "show:transfers", "job": "show:runs"}.get(str(a.get("kind")))


def live_view(items: list[dict], now: float) -> tuple[list[dict], int]:
    """(the rows, how many beyond the top one): most urgent first (re-ranked here, because a timer becomes urgent
    as the clock moves), at most STACK_MAX rows for the hover list."""
    ranked = rank_activities(items, now)
    return ranked[:STACK_MAX], max(0, len(ranked) - 1)


def timer_pulse(now: float, ended: float | None, length: float = 1.2) -> float:
    """0..1 while a timer's end is being announced (1 at the moment, fading out), else 0."""
    if ended is None or now < ended or now - ended >= length:
        return 0.0
    return 1.0 - (now - ended) / length


STOPPABLE = ("thinking", "working", "speaking")  # while Ari is doing any of these, the island has a Stop key


def target_size(mode: str, text: str, hover: bool, details_h: float, hover_text: str = "",
                rows: int = 1, small: float = LIVE_SMALL[0]) -> tuple[float, float]:
    if mode == "live":  # small at rest (`small`: its width; 0 = a moving file, which keeps its full look)
        if not hover:
            return (small, LIVE_SMALL[1]) if small else LIVE
        return (LIVE[0], 12 + LIVE_ROW * min(rows, STACK_MAX)) if rows > 1 else LIVE
    if mode == "details":
        return DETAILS_W, min(MAX_H, details_h)
    if mode in ("active", "done"):  # one look for both: Ari's answer stays in the same pill it spoke from
        return max(220, min(MAX_W, (100 if mode == "active" else 50) + len(text) * 7.0)), 36
    if hover and hover_text:  # the song that's playing, or which app has the mic: wide enough to read
        return max(HOVER[0], min(330, 44 + len(hover_text) * 6.4)), HOVER[1]
    return HOVER if hover else IDLE


PAGE_IDS = ("media", "system", "calendar")  # pages of the opened island after Ari's own (island.PAGES_IDS)


def pages_of(widgets: list[dict]) -> list[str]:
    """The opened island's pages, in the order set in Helios: Ari's first, then the ones turned on."""
    return ["ari"] + [w["id"] for w in widgets if w.get("on") and w.get("id") in PAGE_IDS]


def hover_label(game: bool, off: bool, priv: dict, media: dict | None) -> str:
    """What the island says on hover: who has the mic or camera first, then the song, else just "ari"."""
    if game:
        return "Ari · game mode"
    if off:
        return "Ari · off"
    used = [("mic", a) for a in priv.get("mic") or []] + [("camera", a) for a in priv.get("camera") or []]
    if used:
        return " · ".join(f"{k}: {a}" for k, a in used[:2])
    if media and media.get("playing") and media.get("title"):
        return "♪ " + media["title"] + (f" — {media['artist']}" if media.get("artist") else "")
    return "Ari"


def icon_for(action: str) -> str:
    """The little picture on a shortcut chip, from what it does."""
    kind, _, rest = action.partition(":")
    if kind == "show":
        return "inbox" if rest == "inbox" else "grid" if rest in ("", "map") else "chat" if rest == "ari" else "page"
    if kind == "power":
        return "moon" if rest in ("sleep", "hibernate") else "power"
    return {"routine": "spark", "run": "bolt", "url": "globe", "phone": "bell", "helios": "page"}.get(kind, "dot")


def next_schedule(schedules: list[dict]) -> dict | None:
    live = [s for s in schedules if s.get("enabled") and s.get("next_run_at")]
    return min(live, key=lambda s: s["next_run_at"]) if live else None


def open_target(base: str, action: str) -> str | None:
    """Where a shortcut or link goes in the browser; None when Argus runs it instead."""
    if action.startswith("url:") and action[4:].startswith(("http://", "https://")):
        return action[4:]
    if action.startswith("show:"):
        page = action[5:]
        return f"{base.rstrip('/')}/helios/" + ("" if page in ("", "map") else f"#{page}")
    if action.startswith("helios:"):
        return f"{base.rstrip('/')}/helios/{action[7:]}"
    return None


def live_scenario(name: str, now: float) -> tuple[list[dict], list[dict]]:
    """Fake activities for --preview --live <name>: (activities, Send's transfer records)."""
    def act(kind: str, title: str, detail: str, icon: str, **kw: Any) -> dict:
        return {"id": f"{kind}:{title}", "kind": kind, "title": title, "detail": detail, "icon": icon,
                "progress": None, "ends_at": None, "started_at": now - 60, "device": None, "priority": 0, **kw}

    timer = act("timer", "Pasta", "10 min timer", "timer", started_at=now - 328, ends_at=now + 272)
    soon = act("timer", "Pasta", "10 min timer", "timer", started_at=now - 575, ends_at=now + 25)
    job = act("job", "Downloads organizer: sort", "Moving files \u00b7 step 3", "play_circle", started_at=now - 84)
    custom = act("custom", "Laundry", "Washer", "timer", started_at=now - 1500, ends_at=now + 1200)
    xfer = {"offer_id": "ab12cd34", "leg": "send", "from": "phone", "to": "pc", "label": "IMG_0971.jpg",
            "done": 41, "total": 100, "eta": 12.2, "state": "moving", "started": now - 5}
    move = act("transfer", "IMG_0971.jpg to PC", "41%", "swap_horiz", id="transfer:ab12cd34:send", progress=0.41,
               started_at=now - 5)
    return {"timer": ([timer], []), "soon": ([soon], []), "timerend": ([{**soon, "ends_at": now - 0.2}], []),
            "job": ([job], []), "custom": ([custom], []), "transfer": ([move], [xfer]),
            "stack": ([soon, move, timer, job, custom], [xfer]), "plus": ([timer, custom], [])}[name]


LIVE_SCENARIOS = ("timer", "soon", "timerend", "job", "custom", "transfer", "stack", "plus")

# ------------------------------------------------------------------ talking to Argus (a background thread)

class Api:
    def __init__(self, url: str, token: str | None):
        self.url, self.token = url.rstrip("/"), token

    def call(self, method: str, path: str, body: Any = None, timeout: float = 6) -> Any:
        req = urllib.request.Request(self.url + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json",
                                              **({"Authorization": f"Bearer {self.token}"} if self.token else {})})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else None


def ask_parts(d: dict) -> dict[str, Any]:
    """An Ari task's question (event ari.ask) as the island shows it: the lines, the choices as buttons, a text box
    when it wants an answer, a remember box when it may keep it, or Yes / No for a confirmation."""
    lines = [str(x) for x in d.get("summary") or []]
    choices: list[str] = []
    for ln in list(lines):
        if ln.startswith("Choices: "):
            choices = [c.strip() for c in ln[len("Choices: "):].split(",") if c.strip()][:6]
            lines.remove(ln)
    fields = list(d.get("fields") or [])
    return {"title": str(d.get("title") or "Ari needs you"), "lines": [ln for ln in lines if ln][:4],
            "choices": choices, "answer": "answer" in fields, "remember": "remember" in fields,
            "confirm": "answer" not in fields, "picture": bool(d.get("picture")), "approval": d.get("approval")}


def decision(parts: dict, text: str | None, remember: bool = False, yes: bool = True) -> dict:
    """The body for POST /approvals/{id}/decide from the island."""
    if parts["confirm"]:
        return {"answer": "approve" if yes else "reject", "by": "island"}
    if not yes or not (text or "").strip():
        return {"answer": "reject", "by": "island"}
    fields: dict[str, Any] = {"answer": text.strip()}
    if parts["remember"]:
        fields["remember"] = bool(remember)
    return {"answer": "approve", "fields": fields, "by": "island"}


@dataclass
class Info:
    """What the opened island shows (fetched when it opens, and every 15 s while open)."""
    status: dict | None = None
    waiting: int = 0
    next: dict | None = None
    last: str | None = None
    widgets: list[dict] = field(default_factory=lambda: [{"id": w, "on": True} for w in
                                                        ("clock", "status", "inbox", "next", "shortcuts",
                                                         "media", "system", "calendar", "privacy")])
    shortcuts: list[dict] = field(default_factory=list)
    keys: dict[str, str] = field(default_factory=lambda: {"ask": "ctrl+alt+space", "hide": "ctrl+alt+d"})
    clip: dict | None = None  # clipboard sync on this PC (the Send agent's GET /send/clip), None: no agent


def fetch_info(api: Api, local: Api | None = None) -> Info:
    info = Info()
    if local:
        try:
            info.clip = local.call("GET", "/send/clip", timeout=2)
        except (*_API_ERRORS, *_SHAPE_ERRORS):  # no Send agent here: the rows are simply not shown
            pass
    for path, fn in (
        ("/island", lambda r: (setattr(info, "widgets", r.get("widgets") or info.widgets),
                               setattr(info, "shortcuts", r.get("shortcuts") or []),
                               setattr(info, "keys", r.get("keys") or info.keys))),
        ("/status", lambda r: setattr(info, "status", r)),
        ("/inbox", lambda r: setattr(info, "waiting", len(r.get("items") or []))),
        ("/schedules", lambda r: setattr(info, "next", next_schedule(r or []))),
    ):
        try:
            fn(api.call("GET", path))
        except (*_API_ERRORS, *_SHAPE_ERRORS):  # one part missing is fine
            pass
    if any(w.get("id") == "last" and w.get("on") for w in info.widgets):
        try:
            chats = api.call("GET", "/ari-chats")
            if chats:
                turns = api.call("GET", f"/ari/{chats[0]['conv']}")["turns"]
                last = next((t["text"] for t in reversed(turns) if t["role"] == "ari" and t.get("text")), None)
                info.last = last.strip() if last else None
        except (*_API_ERRORS, *_SHAPE_ERRORS):
            pass
    return info


# ------------------------------------------------------------------ the window

def main(argv: list[str] | None = None) -> int:  # noqa: C901 - one window, drawn by hand
    from ..config import parse_env_file

    p = argparse.ArgumentParser(prog="ari-popup", description="Ari's island at the top of the screen")
    p.add_argument("--url", default=os.environ.get("ARGUS_URL", "http://127.0.0.1:8600"))
    p.add_argument("--preview", help=argparse.SUPPRESS)  # render one state to a PNG and exit (for checking the look)
    p.add_argument("--phase", default="idle", help=argparse.SUPPRESS)
    p.add_argument("--text", default="", help=argparse.SUPPRESS)
    p.add_argument("--details", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--hover", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--live", choices=sorted(LIVE_SCENARIOS), help=argparse.SUPPRESS)  # with --preview: fake activities
    p.add_argument("--page", default="ari", help=argparse.SUPPRESS)  # with --details: media, system, calendar
    p.add_argument("--flip", type=float, help=argparse.SUPPRESS)  # with --details: drawn this far (0..1) into a flip
    p.add_argument("--keys", action="store_true", help=argparse.SUPPRESS)  # with --preview: print the keys drawn
    p.add_argument("--brief", choices=("normal", "quiet", "trouble", "row"),
                   help=argparse.SUPPRESS)  # with --preview: the morning brief card (row: the Ari page's row)
    p.add_argument("--at", help=argparse.SUPPRESS)  # with --preview: a clock time (HH:MM) today, e.g. 14:30
    p.add_argument("--ask", action="store_true", help=argparse.SUPPRESS)  # the type-to-Ari box
    p.add_argument("--question", action="store_true", help=argparse.SUPPRESS)  # Ari's question box
    args = p.parse_args(argv)
    token = os.environ.get("ARGUS_WORKER_TOKEN") or parse_env_file(Path(".env")).get("ARGUS_WORKER_TOKEN")
    try:
        from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer, Signal  # type: ignore
        from PySide6.QtGui import (  # type: ignore[import-not-found]
            QColor,
            QCursor,
            QFont,
            QFontMetrics,
            QImage,
            QPainter,
            QPainterPath,
            QPen,
            QRegion,
        )
        from PySide6.QtWidgets import (  # type: ignore[import-not-found]
            QApplication,
            QCheckBox,
            QHBoxLayout,
            QLabel,
            QLineEdit,
            QPushButton,
            QVBoxLayout,
            QWidget,
        )
    except ImportError as e:
        print(f"ari-popup needs its extras: pip install -e .[popup]  ({e})", file=sys.stderr)
        return 2

    api = Api(args.url, token)
    local = Api(LOCAL_SEND, token)

    class Bus(QObject):
        events = Signal(list)
        info = Signal(object)
        flash = Signal(str)
        ask = Signal(dict)
        answered = Signal(str)
        live = Signal(str, object)  # what the PC itself says: media, hw, priv, weather, calendar
        activities = Signal(list, list, dict)  # live activities, Send's transfer details, the devices' names
        activity_done = Signal(dict)  # a timer reached its end
        hotkey = Signal(str)
        keys = Signal(dict)
        brief = Signal(object, bool)  # GET /brief/today, and whether the sit-down check asked for it
        skip = Signal()  # "Ari, skip" (event brief.skip): close the greeting's card

    bus = Bus()

    class Live:
        """Reads the PC for the island on its own thread, only what is on show (Island.want): the mic/camera dots
        every 2 s, what's playing every second, the load every 1.5 s, the weather every half hour, Google Calendar
        every 5 minutes."""

        EVERY = {"priv": 2.0, "media": 1.0, "hw": 1.5, "weather": 1800.0, "calendar": 60.0}

        def __init__(self) -> None:
            self.media = Media()
            self.hw = Hardware()
            self.last: dict[str, float] = {}
            self.wake = threading.Event()

        def poke(self, kind: str) -> None:
            """Read this now (after a click on play, say)."""
            self.last.pop(kind, None)
            self.wake.set()

        def read(self, kind: str) -> Any:
            if kind == "priv":
                return privacy() if sys.platform == "win32" else {"mic": [], "camera": []}
            if kind == "media":
                return self.media.read()
            if kind == "hw":
                return self.hw.read()
            if kind == "calendar":
                return api.call("GET", "/island/calendar")
            return api.call("GET", "/island/weather")

        def run(self) -> None:
            while True:
                want = set(getattr(island, "want", set()))
                now = time.monotonic()
                for kind in want:
                    if now - self.last.get(kind, -1e9) < self.EVERY[kind]:
                        continue
                    self.last[kind] = now
                    try:
                        data = self.read(kind)
                    except Exception:  # noqa: BLE001  # boundary: a reader is any call (Argus, psutil, Qt); try again in a minute
                        log.warning("live read failed: %s", kind, exc_info=True)
                        self.last[kind] = now - self.EVERY[kind] + 60
                        continue
                    bus.live.emit(kind, data)
                self.wake.wait(0.5)
                self.wake.clear()

    live = Live()

    from PySide6.QtGui import QFontDatabase  # type: ignore[import-not-found]

    fonts_ok = [False]

    def load_fonts() -> None:
        """Inter and the icon font ship with the package (island_fonts/): nothing is read from the system."""
        got = [QFontDatabase.addApplicationFont(str(FONT_DIR / n)) for n in FONT_FILES]
        fonts_ok[0] = all(i >= 0 for i in got)

    app = QApplication(sys.argv[:1])  # the fonts below need it
    app.setQuitOnLastWindowClosed(False)
    load_fonts()

    FALLBACK = ["Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", "Arial"]

    def font(px: float, weight: int = 400, *, display: bool = False, tnum: bool = False,
             spacing: float = 0.0) -> QFont:
        """Inter at this size. Each weight is its own family (see scripts/island_fonts.py), so a family is
        never bolded or thinned by the system; Inter's tabular digits for clocks and amounts."""
        family = ("Inter Display" if display else "Inter SemiBold" if weight >= 600 else
                  "Inter Medium" if weight >= 500 else "Inter")
        f = QFont()
        f.setFamilies([family, *FALLBACK])
        f.setPixelSize(max(1, round(px)))
        f.setWeight(QFont.Weight.Normal if fonts_ok[0] else QFont.Weight(weight))
        f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        if spacing:
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
        if tnum:
            try:
                f.setFeature(QFont.Tag("tnum"), 1)
            except (AttributeError, TypeError, ValueError):  # Qt before 6.7: proportional digits
                pass
        return f

    def symbol_font(px: float, filled: bool = False) -> QFont:
        """Material Symbols Rounded: draw an icon's name and the font turns it into the picture."""
        f = QFont()
        f.setFamilies(["Island Symbols Filled" if filled else "Island Symbols"])
        f.setPixelSize(max(1, round(px)))
        f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        return f

    def ink(alpha: float = 1.0) -> QColor:
        return QColor(255, 255, 255, round(255 * alpha))

    def tint(color: str, alpha: float = 0.16) -> QColor:
        """A tone's background: the tone at 16 % (the Sonoma tonal fill)."""
        c = QColor(color)
        c.setAlphaF(alpha)
        return c

    F_TEXT = font(13)
    F_SMALL = font(12.5)
    F_LABEL = font(12.5, 500)
    F_EYE = font(11, 600, spacing=2.2)
    F_CLOCK = font(30, display=True, tnum=True, spacing=-1.0)
    F_CHIP = font(12, 500)
    F_TITLE = font(15, 600)
    F_PILL = font(11, 600, spacing=0.3)
    F_TINY = font(11, tnum=True)
    F_DAY = font(12, tnum=True)
    F_VALUE = font(13, tnum=True)
    BAR = {"ok": GREEN, "warm": AMBER, "hot": CORAL}
    RIGHT_MID = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

    class Island(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("Ari")
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                                | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self._shadow_key: Any = None
            self._shadow: Any = None
            self.setMouseTracking(True)
            self.ari = AriState()
            self.info = Info()
            self.details = False
            self.hover = False
            self.hot: str | None = None  # the button under the mouse
            self.hot_row: str | None = None  # the live row under the mouse
            self.rows: list[tuple[Any, dict]] = []  # the live pill's rows, as last drawn (for clicks)
            self.flash_text: str | None = None
            self.spring = Spring(*IDLE)
            self.acts: list[dict] = []  # live activities (GET /activities)
            self.transfers: list[dict] = []  # Argus Send's transfers, for the transfer look (GET /send/live)
            self.send_names: dict[str, str] = {}
            self.tx_frac = 0.0  # the line's fill, eased toward the real progress between reports
            self.tx_id = ""
            self.ended: float | None = None  # when a timer last reached its end (monotonic): the pill pulses
            self.fake_now: float | None = None  # --preview --live: a frozen clock
            bus.activities.connect(self.on_activities)
            bus.activity_done.connect(self.on_activity_done)
            self.mark = Mark()  # Ari's animated mark (ari_mark.py): a move for each job
            self.mark_t = time.monotonic()
            self.still = reduced_motion()
            self.buttons: list[tuple[QRectF, str]] = []
            self.details_h = 120.0
            self.clip_url: str | None = None  # a web link on the clipboard, read when the island opens
            # One frame per screen refresh (120 Hz screens get 120 fps), on precise timers: Qt's default coarse
            # timer slips to Windows' ~15.6 ms ticks, so a 16 ms timer often ran at ~32 fps and looked choppy.
            hz = self.screen().refreshRate() if self.screen() else 60.0
            frame_ms = max(4, round(1000 / min(240.0, max(60.0, hz or 60.0))))
            self.anim = QTimer(self, interval=frame_ms, timerType=Qt.TimerType.PreciseTimer)
            self.anim.timeout.connect(self.frame)
            self.last_frame = time.monotonic()
            self.pulse = QTimer(self, interval=frame_ms, timerType=Qt.TimerType.PreciseTimer)  # Ari busy, a transfer
            self.pulse.timeout.connect(self.update)
            self.tx_t = time.monotonic()
            self.fold = QTimer(self, singleShot=True)
            self.fold.timeout.connect(self.check_fold)
            self.away = QTimer(self, interval=60)  # while open: a click anywhere else folds it
            self.away.timeout.connect(self.click_away)
            self.was_down = False
            self.leave = QTimer(self, singleShot=True, interval=4000)
            self.leave.timeout.connect(self.close_details)
            self.refresh = QTimer(self, interval=15000)
            self.refresh.timeout.connect(self.load_info)
            self.clock = QTimer(self, interval=1000)
            self.clock.timeout.connect(self.update)
            self.sec = QTimer(self, interval=1000)  # a countdown's seconds: the only redraw a calm live pill needs
            self.sec.timeout.connect(self.update)
            bus.events.connect(self.on_events)
            bus.info.connect(self.on_info)
            bus.flash.connect(self.on_flash)
            bus.live.connect(self.on_live)
            self.card = False  # the morning brief card is on show (inside the opened island)
            self.welcome = False  # it opened by itself at the first sit-down of the day
            self.brief: dict | None = None  # GET /brief/today
            self.brief_row: bool | None = None  # --preview: force the "Morning brief" row on or off
            self.shown_day = ib.load_shown()
            self.sit = ib.Sit()
            self.fetching = False
            bus.brief.connect(self.on_brief)
            bus.skip.connect(lambda: self.close_details() if self.card else None)
            self.sitdown = QTimer(self, interval=int(ib.EVERY_S * 1000))  # runs only 05:00-12:00, until shown
            self.sitdown.timeout.connect(self.sit_check)
            self.card_hide = QTimer(self, singleShot=True, interval=int(ib.HIDE_S * 1000))
            self.card_hide.timeout.connect(self.close_details)
            self.window = QTimer(self, singleShot=True)  # until the window opens again
            self.window.timeout.connect(self.arm)
            self.page = 0
            self.flip_from: int | None = None  # the page a flip is leaving (drawn sliding out until it's done)
            self.flip_dir, self.flip_t0 = 1, 0.0
            self.prev_page = 0  # the page dot that shrinks while the new one stretches
            self.ripples: list[tuple[Any, Any, float]] = []  # (the key's rect, where you pressed, when)
            self.bars: dict[str, float] = {}  # each load bar as drawn, easing toward its value
            self.bars_t = time.monotonic()
            self.cpu_hist: list[float] = []  # the last 40 CPU readings: a line under its bar
            self.page_t0 = time.monotonic()  # when this page appeared: its rows rise in
            self.leaving = False  # drawing the page a flip is leaving: settled, nothing rises
            self.wheel_acc, self.wheel_at = 0.0, 0.0
            self.media: dict | None = None
            self.art: Any = None  # the album art (QImage)
            self.art_key: Any = None
            self.hw: dict = {}
            self.priv: dict = {"mic": [], "camera": []}
            self.weather: dict = {}
            self.weather_at = 0.0
            self.cal: dict = {}  # Google Calendar: {connected, events}; empty until connected (nothing extra shown)
            self.tick = QTimer(self, interval=500)  # the media page's position moves on its own
            self.tick.timeout.connect(self.update)
            self.place()
            self.set_mask()

        # -------------------------------------------------------------- state

        def mode(self) -> str:
            if self.details:
                return "details"
            if self.ari.phase == "idle":
                return "live" if self.acts else "idle"  # Ari always comes first
            return "done" if self.ari.phase in ("done", "following") else "active"

        def now(self) -> float:
            return self.fake_now if self.fake_now is not None else time.time()

        def live_rows(self) -> tuple[list[dict], int]:
            return live_view(self.acts, self.now())

        def transfer_of(self, a: dict) -> dict | None:
            """The Send record behind a transfer activity (it carries the two devices), else None."""
            if a.get("kind") != "transfer":
                return None
            return next((t for t in self.transfers if str(a.get("id", "")) == f"transfer:{t.get('offer_id')}:"
                         f"{t.get('leg', 'send')}"), None)

        def live_animated(self) -> bool:
            """Something on the pill moves between seconds: beads on a transfer, the shimmer of a job."""
            rows, _ = self.live_rows()
            return bool(rows) and not self.still and (rows[0].get("kind") in ("transfer", "job")
                                                      or timer_pulse(time.monotonic(), self.ended) > 0)

        def shown_text(self) -> str:
            return self.ari.text or ("say what you need" if self.ari.phase == "listening" else "")

        def hover_text(self) -> str:
            label = hover_label(self.ari.game, self.ari.off, self.priv, self.media)
            return "" if label == "Ari" else label

        def pages(self) -> list[str]:
            return pages_of(self.info.widgets)

        def page_id(self) -> str:
            ps = self.pages()
            self.page = max(0, min(self.page, len(ps) - 1))
            return ps[self.page]

        def wants(self) -> set[str]:
            """What the sampler thread should read now (nothing while the island is hidden)."""
            if not self.isVisible():
                return set()
            out = set()
            if any(w.get("id") == "privacy" and w.get("on") for w in self.info.widgets):
                out.add("priv")
            if self.details:
                pid = self.page_id()
                out |= {"media": {"media"}, "system": {"hw"}, "calendar": {"weather", "calendar"}}.get(pid, set())
            elif self.hover and self.mode() == "idle":
                out.add("media")
            return out

        def target(self) -> tuple[float, float]:
            label = WORDS.get(self.ari.phase, "")
            live = self.live_rows()[0] if self.mode() == "live" else []
            small = 0.0 if not live or live[0].get("kind") == "transfer" else self.small_width(live[0], len(live) - 1)
            return target_size(self.mode(), f"{label}  {self.shown_text()}", self.hover, self.details_h,
                               self.hover_text(), len(live) or 1, small)

        def kick(self) -> None:
            """Something changed: animate to the new size (the timer stops by itself once it settles)."""
            self.want = self.wants()
            self.set_mask()
            if not self.anim.isActive():
                self.last_frame = time.monotonic()
                self.anim.start()
            # the indicators, the follow-up ring and Talk's breathing ring move
            live = self.mode() == "live"
            moving = live and self.live_animated()
            busy = (self.mode() in ("active", "details") or self.ari.phase == "following" or moving
                    or (self.hover and self.mode() == "idle" and not self.still))
            if live and not moving and not self.sec.isActive():  # only the countdown's seconds change
                self.sec.start()
            elif not live or moving:
                self.sec.stop()
            if busy and not self.pulse.isActive():
                self.pulse.start()
            elif not busy and self.pulse.isActive():
                self.pulse.stop()
            self.update()

        def frame(self) -> None:
            now = time.monotonic()
            moving = self.spring.step(*self.target(), now - self.last_frame)
            self.last_frame = now
            self.set_mask()
            self.update()
            if not moving:
                self.anim.stop()

        def on_activities(self, items: list, transfers: list, names: dict) -> None:
            was = self.live_rows()[0][:1]
            self.acts, self.transfers, self.send_names = items, transfers, names or self.send_names
            top = self.live_rows()[0][:1]
            if top and top[0].get("kind") == "transfer" and (not was or was[0].get("id") != top[0].get("id")):
                self.tx_frac = 0.0
            self.kick()

        def on_activity_done(self, data: dict) -> None:
            """A timer ran out: the pill pulses (the island has no sound of its own to chime with)."""
            self.ended = time.monotonic()
            self.kick()
            QTimer.singleShot(1300, self.kick)

        def on_events(self, evs: list) -> None:
            if self.ari.apply(evs, time.monotonic()):
                if self.ari.phase == "done":
                    self.fold.start(int(min(9.0, 3.5 + len(self.ari.text) * 0.04) * 1000) + 50)
                elif self.ari.phase == "following":
                    self.fold.start(int(FOLLOW_S * 1000) + 50)
                self.kick()

        def check_fold(self) -> None:
            if self.ari.fold_due(time.monotonic()):
                self.ari.phase, self.ari.text = "idle", ""
                self.kick()

        def on_info(self, info: Info) -> None:
            self.info = info
            self.kick()

        def on_flash(self, text: str) -> None:
            self.flash_text = text or None
            if text:
                QTimer.singleShot(2600, lambda: self.on_flash(""))
            self.update()

        def on_live(self, kind: str, data: Any) -> None:
            if kind == "media":
                self.media = data
                key = (data or {}).get("art") and hash(data["art"])
                if key != self.art_key:
                    self.art_key = key
                    self.art = None
                    if data and data.get("art"):
                        img = QImage.fromData(data["art"])
                        if not img.isNull():
                            self.art = img
            elif kind == "hw":
                self.hw = data or {}
                if isinstance(self.hw, dict) and self.hw.get("cpu") is not None:
                    self.cpu_hist = (self.cpu_hist + [float(self.hw["cpu"])])[-40:]
            elif kind == "priv":
                if data == self.priv:
                    return
                self.priv = data
            elif kind == "weather":
                self.weather = data or {}
            elif kind == "calendar":
                self.cal = data if isinstance(data, dict) and data.get("connected") else {}
            self.kick()

        def load_info(self) -> None:
            threading.Thread(target=lambda: bus.info.emit(fetch_info(api, local)), daemon=True).start()

        def open_details(self) -> None:
            self.details = True
            self.page_t0, self.flip_from = time.monotonic(), None
            self.clip_url = clipboard_url(QApplication.clipboard().text())
            self.load_info()
            self.refresh.start()
            self.clock.start()
            self.away.start()
            self.tick.start()
            self.kick()

        def close_details(self) -> None:
            if not self.details:
                return
            self.details = self.card = False
            for t in (self.refresh, self.clock, self.away, self.leave, self.tick, self.card_hide):
                t.stop()
            self.kick()

        def click_away(self) -> None:
            """Windows: a mouse press outside the island folds it (it never takes the keyboard, so no focus)."""
            if self.card and esc_down():
                self.close_details()
                return
            down = mouse_down()
            if down and not self.was_down:
                pos = self.mapFromGlobal(QCursor.pos())
                if not self.shape_rect().adjusted(-2, -2, 2, 2).contains(QPointF(pos)):
                    self.close_details()
            self.was_down = down

        # -------------------------------------------------------------- the morning brief

        def arm(self) -> None:
            """Run the 5 s sit-down check only while it can matter (05:00-12:00, not shown today); otherwise wait
            for the window to open (looked at again at least every half hour, in case the PC slept)."""
            wait = ib.seconds_to_watch(datetime.now(), self.shown_day)
            if wait <= 0:
                self.window.stop()
                if not self.sitdown.isActive():
                    self.sitdown.start()
            else:
                self.sitdown.stop()
                self.sit = ib.Sit(0.0)  # at 05:00 someone already at the PC has not just sat down
                self.window.start(int(min(wait, 1800) * 1000) + 500)

        def blocked(self) -> bool:
            """Game mode, a fullscreen app in front, Ari busy, or the island already open."""
            if self.details or self.ari.game or self.ari.phase != "idle" or not self.isVisible():  # (Ctrl+Alt+D)
                return True
            try:
                from ..busy import front_window

                return bool((front_window() or {}).get("fullscreen"))
            except Exception:  # noqa: BLE001  # boundary: the window API or psutil; not knowing is not blocking
                return False

        def sit_check(self) -> None:
            from .ari_listen import idle_seconds

            now = datetime.now()
            if not ib.watching(now, self.shown_day):
                self.arm()
                return
            idle = idle_seconds()
            _, show = ib.decide(self.sit, idle, now, self.shown_day, False)
            self.sit, show = ib.decide(self.sit, idle, now, self.shown_day, show and self.blocked())
            if show and not self.fetching:
                self.fetch_brief(True)

        def fetch_brief(self, auto: bool) -> None:
            self.fetching = True

            def go() -> None:
                try:
                    bus.brief.emit(api.call("GET", "/brief/today", timeout=40), auto)
                except (*_API_ERRORS, *_SHAPE_ERRORS):
                    bus.brief.emit(None, auto)
            threading.Thread(target=go, daemon=True).start()

        def on_brief(self, data: Any, auto: bool) -> None:
            self.fetching = False
            if not isinstance(data, dict) or "parts" not in data:
                if not auto:
                    bus.flash.emit("Couldn't reach Argus")
                else:  # still owed: asked again at the next free look
                    self.sit = ib.Sit(self.sit.prev_idle, True)
                return
            if auto:
                if self.blocked():  # something got in the way meanwhile: still owed, shown at the next free look
                    self.sit = ib.Sit(self.sit.prev_idle, True)
                    return
                self.shown_day = ib.today_key(datetime.now())  # shown once a day, kept across restarts
                ib.save_shown(self.shown_day)
                self.arm()
                self.greet(bool(data.get("greet")))
            self.open_card(data, auto)

        def greet(self, greet_on: bool) -> None:
            """The first sit-down of the day: tell Argus (no phone fallback today), and have Ari say it aloud
            unless you're in a call or a game (then the card alone). The card stays open while Ari talks."""
            def go() -> None:
                try:
                    from ..busy import now as busy_now

                    kind = busy_now()[0]
                except Exception:  # noqa: BLE001  # boundary: the window API or registry; not knowing is not busy
                    kind = None
                try:
                    api.call("POST", "/brief/greet", {"speak": ib.speak_greeting(greet_on, kind)}, timeout=60)
                except _API_ERRORS:
                    pass  # an older Argus, or out of reach: the card was the greeting
            threading.Thread(target=go, daemon=True).start()

        def open_card(self, data: dict, auto: bool) -> None:
            self.brief, self.card, self.details = data, True, True
            self.welcome = auto  # the first sit-down of the day: "Welcome back"
            self.leave.stop()
            self.away.start()
            if auto and not self.hover:  # closes itself unless the pointer comes in (once in, it stays)
                self.card_hide.start()
            self.kick()

        def read_brief(self) -> None:
            """Ari says it: the route behind "good morning" (POST /ari, the spoken brief); source island-read has the
            PC's listener say the answer aloud."""
            self.close_details()

            def go() -> None:
                try:
                    api.call("POST", "/ari", {"text": "good morning", "source": "island-read"}, timeout=60)
                except _API_ERRORS:
                    bus.flash.emit("Couldn't reach Argus")
            threading.Thread(target=go, daemon=True).start()

        def draw_brief(self, qp: Any, x0: float, x1: float, y: float) -> float:
            """The card: "Welcome back, Sas" (or the hour's greeting) with the date and time, today's weather on the
            right, the rain (bars only when it is likely), then two sections: "Needs you" on the tertiary tone and
            "Today" (your tasks) on a card, each row with its icon; a calm green line when nothing needs you. Then
            "Read it to me" and "Done"."""
            data = self.brief or {}
            now = datetime.fromtimestamp(self.now())
            icon, temp, under = ib.weather_line(data.get("weather"))
            tw = QFontMetrics(F_TITLE).horizontalAdvance(temp) if icon else 0
            qp.setFont(F_TITLE)
            qp.setPen(ink())
            name = str(data.get("name") or "")
            head = QFontMetrics(F_TITLE).elidedText(ib.title(now, name, self.welcome), Qt.TextElideMode.ElideRight,
                                                    int(x1 - x0 - tw - 30))
            qp.drawText(QRectF(x0, y, x1 - x0 - tw - 26, 24), Qt.AlignmentFlag.AlignVCenter, head)
            qp.setFont(F_SMALL)
            qp.setPen(ink(DIM))
            uw = QFontMetrics(F_SMALL).horizontalAdvance(under) + 6 if icon else 0
            qp.drawText(QRectF(x0, y + 24, x1 - x0 - uw, 18), Qt.AlignmentFlag.AlignVCenter,
                        QFontMetrics(F_SMALL).elidedText(f"{now:%a} {now.day} {now:%b} · "
                                                         f"{ib._hm(now.strftime('%H:%M'))}",
                                                         Qt.TextElideMode.ElideRight, int(x1 - x0 - uw)))
            if icon:
                qp.setFont(F_TITLE)
                qp.setPen(ink())
                qp.drawText(QRectF(x1 - tw - 2, y, tw + 2, 24), Qt.AlignmentFlag.AlignVCenter, temp)
                self.symbol(qp, icon, x1 - tw - 18, y + 12, 22, QColor(ACCENT), filled=True)
                qp.setFont(F_SMALL)
                qp.setPen(ink(DIM))
                qp.drawText(QRectF(x1 - uw, y + 24, uw, 18), RIGHT_MID, under)
            y += 52
            rain, strip = ib.outlook(data)
            if rain:  # when it rains, in words; the hours as bars only when rain is likely
                qp.setFont(F_SMALL)
                qp.setPen(ink(0.8))
                qp.drawText(QRectF(x0, y, x1 - x0, 18), Qt.AlignmentFlag.AlignVCenter,
                            QFontMetrics(F_SMALL).elidedText(rain, Qt.TextElideMode.ElideRight, int(x1 - x0)))
                y += 24
            full = ib.card_rows(data, now)
            sections = len({r["group"] for r in full})
            need = sum(26 if "head" in r else 30 for r in full) + 20 * sections

            def room_at(top: float) -> int:  # rows that fit between `top` and the buttons
                return max(3, int((MAX_H - top - 50 - 20 * sections) // 30))

            if strip and ib.show_strip(strip) and y + STRIP_H + need + 50 <= MAX_H:  # tasks before the bars
                y = self.draw_rain_strip(qp, x0, x1, y, strip) + 6
            rows = ib.card_rows(data, now, room_at(y))
            i = 0
            while i < len(rows):  # one section at a time: its tone behind, then its rows
                group = rows[i]["group"]
                j = i
                while j < len(rows) and rows[j]["group"] == group:
                    j += 1
                part = rows[i:j]
                h = sum(26 if "head" in r else 30 for r in part) + 12
                bg = {"needs": ib.NEEDS_BG, "today": ib.TODAY_BG, "calm": ib.CALM_BG}[group]
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(QColor(bg))
                box = QRectF(x0 - 6, y, x1 - x0 + 12, h)
                qp.drawRoundedRect(box, 20 if group != "calm" else h / 2, 20 if group != "calm" else h / 2)
                yy = y + 6
                for r in part:
                    if "head" in r:
                        qp.setFont(F_CHIP)
                        qp.setPen(QColor(ib.NEEDS_INK) if group == "needs" else ink(DIM))
                        qp.drawText(QRectF(x0 + 8, yy + 2, x1 - x0 - 16, 22), Qt.AlignmentFlag.AlignVCenter,
                                    r["head"])
                        qp.setPen(ink(DIM))
                        qp.drawText(QRectF(x0 + 8, yy + 2, x1 - x0 - 16, 22), RIGHT_MID, str(r.get("count") or ""))
                        yy += 26
                        continue
                    key = r["action"]
                    if key:
                        rect = QRectF(x0 - 2, yy, x1 - x0 + 4, 30)
                        self.buttons.append((rect, key))
                        if self.hot == key:  # the M3 state layer
                            qp.setPen(Qt.PenStyle.NoPen)
                            qp.setBrush(ink(0.08))
                            qp.drawRoundedRect(rect, 14, 14)
                    yy = self.draw_brief_row(qp, x0 + 8, x1 - 8, yy, r, hot=key is not None and self.hot == key)
                y += h + 8
                i = j
            y += 4
            done = QRectF(x1 - 84, y, 84, 38)
            read = QRectF(x0, y, done.x() - 8 - x0, 38)
            for rect, key, fill, fg in ((read, "brief:read", ACCENT, ON_ACCENT), (done, "brief:done", KEY, None)):
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(QColor(fill))
                qp.drawRoundedRect(rect, 19, 19)
                if self.hot == key:  # the M3 state layer: +8 %
                    qp.setBrush(ink(0.08) if fg is None else QColor(0, 0, 0, 20))
                    qp.drawRoundedRect(rect, 19, 19)
                if key == "brief:read":
                    self.symbol(qp, "volume_up", rect.x() + 22, rect.center().y(), 18, QColor(fg), filled=True)
                qp.setFont(F_CHIP)
                qp.setPen(QColor(fg) if fg else ink())
                if key == "brief:read":
                    qp.drawText(rect.adjusted(38, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter, "Read it to me")
                else:
                    qp.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Done")
                self.buttons.append((rect, key))
            return y + 38 + 8

        def draw_brief_row(self, qp: Any, x0: float, x1: float, y: float, r: dict, hot: bool = False) -> float:
            """One row of the card: its icon in the row's tone, the text, and the time, amount or key (or a
            chevron) on the right."""
            cy = y + 15
            self.symbol(qp, r["icon"], x0 + 8, cy, 18, QColor(r["dot"]), filled=r["group"] == "calm")
            qp.setFont(F_VALUE)
            right = r.get("right") or ""
            if right == "›":
                rw = 22
                self.symbol(qp, "chevron_right", x1 - 9, cy, 18, ink(0.8 if hot else 0.5))
            else:
                rw = QFontMetrics(F_VALUE).horizontalAdvance(right) + 4
                qp.setPen(ink(0.85 if hot else DIM))
                qp.drawText(QRectF(x1 - rw, y, rw, 30), RIGHT_MID, right)
            qp.setFont(F_TEXT)
            qp.setPen(QColor(ib.CALM_INK) if r["group"] == "calm" else ink())
            text = QFontMetrics(F_TEXT).elidedText(r["text"], Qt.TextElideMode.ElideRight, int(x1 - x0 - 30 - rw - 8))
            qp.drawText(QRectF(x0 + 26, y, x1 - x0 - 26 - rw, 30), Qt.AlignmentFlag.AlignVCenter, text)
            return y + 30

        def draw_rain_strip(self, qp: Any, x0: float, x1: float, y: float, strip: list[tuple[int, int]]) -> float:
            """The chance of rain for each hour, 6 am to 11 pm, as thin bars (the island's tones: accent when it
            is likely, the accent at half strength when it may be, a faint stub when it is dry), with a few
            hour labels under them. Returns the y under the strip."""
            top, height = y, 30.0
            n = max(1, len(strip))
            step = (x1 - x0) / n
            bar = max(4.0, step - 4)
            qp.setPen(Qt.PenStyle.NoPen)
            for i, (_h, p) in enumerate(strip):
                bh = max(3.0, height * p / 100)
                qp.setBrush(QColor(ACCENT) if p >= 60 else tint(ACCENT, 0.5) if p >= 30 else ink(0.14))
                qp.drawRoundedRect(QRectF(x0 + i * step + (step - bar) / 2, top + height - bh, bar, bh), 2, 2)
            qp.setFont(F_SMALL)
            qp.setPen(ink(FAINT))
            for i, (h, _p) in enumerate(strip):
                if h in (6, 12, 18, 22):
                    label = {6: "6 am", 12: "12 pm", 18: "6 pm", 22: "11 pm"}[h]
                    cx = x0 + i * step + step / 2
                    left = max(x0, min(x1 - 40, cx - 20))
                    al = (Qt.AlignmentFlag.AlignLeft if h == 6 else Qt.AlignmentFlag.AlignRight if h == 22
                          else Qt.AlignmentFlag.AlignHCenter)
                    box = QRectF(x0, top + height + 2, 40, 16) if h == 6 else \
                        QRectF(x1 - 40, top + height + 2, 40, 16) if h == 22 else QRectF(left, top + height + 2, 40, 16)
                    qp.drawText(box, al | Qt.AlignmentFlag.AlignVCenter, label)
            return top + height + 20

        # -------------------------------------------------------------- geometry

        def place(self) -> None:
            g = QApplication.primaryScreen().geometry()  # the whole screen: it touches its very top edge
            self.setGeometry(*placement(g.x(), g.y(), g.width()))

        def shape_rect(self) -> QRectF:
            w, h = self.spring.w, self.spring.h
            sw = shoulder_w(h)
            # collapsed, the pill floats below the edge: the hover area covers it and a little round it
            return QRectF((W - w) / 2 - sw, 0, w + 2 * sw, max(h, GAP + IDLE[1] + 5))

        def set_mask(self) -> None:
            """Only the island (and room for its shadow) is part of the window; clicks elsewhere go to the app
            below. While it grows, the whole new size at once, so nothing is cut off."""
            tw, th = self.target()
            w, h = max(self.spring.w, tw), max(self.spring.h, th)
            sh = SHOULDER_MAX * 2.6
            x = int((W - w) / 2 - sh - MARGIN)
            self.setMask(QRegion(QRect(max(0, x), 0, min(W, int(w + 2 * sh + 2 * MARGIN) + 2), int(h + MARGIN))))

        # -------------------------------------------------------------- drawing

        def path(self, open_top: bool = False) -> Any:
            """The shape; open_top: only the part below the screen's edge (for the shadow)."""
            r = self.shape_rect()
            p = QPainterPath()
            cmds = outline(self.spring.w, self.spring.h, self.mode() == "details")
            if open_top:  # start at the right shoulder's tip, go round the bottom, end at the left tip
                cmds = [("M", cmds[1][1], cmds[1][2])] + cmds[2:]
            for cmd in cmds:
                pts = [QPointF(r.x() + cmd[i], r.y() + cmd[i + 1]) for i in range(1, len(cmd), 2)]
                if cmd[0] == "M":
                    p.moveTo(pts[0])
                elif cmd[0] == "L":
                    p.lineTo(pts[0])
                else:
                    p.cubicTo(pts[0], pts[1], pts[2])
            if not open_top:
                p.closeSubpath()
            return p

        def shadow(self) -> Any:
            """The shadow under the island, blurred by drawing it at 1/SH_SCALE size and scaling it back up
            (twice, so the edge fades smoothly). Kept while the size doesn't change."""
            key = (round(self.spring.w, 1), round(self.spring.h, 1), self.mode() == "details")
            if self._shadow_key == key:
                return self._shadow
            k = SH_SCALE
            small = QImage(max(1, W // k), max(1, H // k), QImage.Format.Format_ARGB32_Premultiplied)
            small.fill(Qt.GlobalColor.transparent)
            sp = QPainter(small)
            sp.setRenderHint(QPainter.RenderHint.Antialiasing)
            sp.scale(1 / k, 1 / k)
            sp.translate(0, SH_DROP)
            sp.setPen(Qt.PenStyle.NoPen)
            sp.setBrush(QColor(0, 0, 0, SH_ALPHA))
            sp.drawPath(self.path())
            sp.end()
            smooth = Qt.TransformationMode.SmoothTransformation
            ratio = Qt.AspectRatioMode.IgnoreAspectRatio
            half = small.scaled(max(1, W * 2 // k), max(1, H * 2 // k), ratio, smooth)
            self._shadow = half.scaled(W, H, ratio, smooth)
            self._shadow_key = key
            return self._shadow

        def paintEvent(self, _e: Any) -> None:  # noqa: N802 - Qt's name
            qp = QPainter(self)
            qp.setRenderHint(QPainter.RenderHint.Antialiasing)
            qp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            path = self.path()
            mode = self.mode()
            tone = QColor(TONE.get(self.ari.phase, AMBER))
            # soft shadow once it has joined the edge (the floating pill has none): the shape drawn small and
            # scaled up smoothly (a cheap blur that fades to nothing, no hard ends)
            if not floating(self.spring.h):
                qp.drawImage(0, 0, self.shadow())
            # the shape itself: true black, exact curves
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(QColor(SURFACE))
            qp.drawPath(path)
            qp.setClipPath(path)
            _, (bx0, by0, bx1, by1) = island_shape(self.spring.w, self.spring.h, mode == "details")
            body = QRectF(W / 2 + bx0, by0, bx1 - bx0, by1 - by0)
            self.buttons = []
            if mode == "idle":
                mic, cam = bool(self.priv.get("mic")), bool(self.priv.get("camera"))
                if self.hover and self.spring.h > 16:
                    self.draw_hover(qp, body, mic, cam)
                else:
                    if self.ari.off:  # a small dot on the lip: Ari is off (amber: game mode)
                        qp.setPen(Qt.PenStyle.NoPen)
                        qp.setBrush(QColor(AMBER if self.ari.game else CORAL))
                        qp.drawEllipse(QPointF(body.center().x(), body.center().y()), 1.7, 1.7)
                    # privacy: orange while an app has the mic, green while one has the camera (still dots: no
                    # redraws while you sit in a call)
                    dots = [c for c, on in ((MIC_DOT, mic), (CAM_DOT, cam)) if on]
                    for i, col in enumerate(dots):
                        qp.setPen(Qt.PenStyle.NoPen)
                        qp.setBrush(QColor(col))
                        qp.drawEllipse(QPointF(body.right() - 5 - i * 5.5, body.center().y()), 1.6, 1.6)
            elif mode in ("active", "done") and self.spring.h > 24:
                self.draw_active(qp, body, tone, mode)
            elif mode == "details":
                self.draw_details(qp, body)
                self.draw_ripples(qp)
            elif mode == "live" and self.spring.h > 18:
                self.draw_live(qp, body)
            qp.end()

        def draw_hover(self, qp: Any, body: Any, mic: bool, cam: bool) -> None:
            """The one line on hover: a dot for who has the mic or camera, a note for the song, else "Ari"."""
            label = hover_label(self.ari.game, self.ari.off, self.priv, self.media)
            if label == "Ari":  # nothing else to say: Ari's mark, resting
                qp.setOpacity(max(0.0, min(1.0, (self.spring.h - 16) / 6)))
                self.draw_mark(qp, body.center().x(), body.center().y(), 1.0, "ready")
                qp.setOpacity(1)
                return
            used = label.startswith(("mic:", "camera:"))
            song = label.startswith("♪")
            text = label[2:] if song else label
            lead_w = 14 if used or song else 0
            color = ink(0.85) if used or song else QColor(AMBER) if self.ari.game else QColor(CORAL) \
                if self.ari.off else ink(FAINT)
            qp.setFont(F_CHIP)
            fm = QFontMetrics(qp.font())
            text = fm.elidedText(text, Qt.TextElideMode.ElideRight, int(body.width() - 24 - lead_w))
            tw = fm.horizontalAdvance(text)
            x = body.center().x() - (tw + lead_w) / 2
            cy = body.center().y()
            if used:
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(QColor(MIC_DOT if label.startswith("mic:") else CAM_DOT))
                qp.drawEllipse(QPointF(x + 3, cy), 3, 3)
            elif song:
                self.symbol(qp, "music_note", x + 5, cy, 14, ink(DIM))
            qp.setFont(F_CHIP)
            qp.setPen(color)
            qp.drawText(QRectF(x + lead_w, body.y(), tw + 4, body.height()), Qt.AlignmentFlag.AlignVCenter, text)

        def symbol(self, qp: Any, name: str, cx: float, cy: float, px: float, color: Any,
                   filled: bool = False) -> None:
            """A Material Symbols Rounded icon, centred on (cx, cy), px tall."""
            qp.setFont(symbol_font(px, filled))
            qp.setPen(color)
            qp.drawText(QRectF(cx - px, cy - px, 2 * px, 2 * px), Qt.AlignmentFlag.AlignCenter, name)

        def draw_mark(self, qp: Any, cx: float, cy: float, scale: float, state: str) -> None:
            """Ari's mark (ari_mark.py) centred on (cx, cy): five round-capped pieces on springs, plus any shapes."""
            now = time.monotonic()
            self.mark.set(state, now)
            pieces, extras, tone = self.mark.step(now, now - self.mark_t, self.still)
            self.mark_t = now
            col, base = QColor(tone), qp.opacity()
            for sgm in pieces:
                if sgm.o < 0.03:
                    continue
                pen = QPen(col, sgm.w * scale)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                qp.setPen(pen)
                qp.setOpacity(base * sgm.o)
                a = QPointF(cx + sgm.x1 * scale, cy + sgm.y1 * scale)
                b = QPointF(cx + sgm.x2 * scale, cy + sgm.y2 * scale)
                qp.drawLine(a, b) if (a - b).manhattanLength() > 0.01 else qp.drawPoint(a)
            qp.setOpacity(base)
            for ex in extras:
                path = QPainterPath()
                pts = [QPointF(cx + x * scale, cy + y * scale) for x, y in ex[1]]
                path.moveTo(pts[0])
                for pt in pts[1:]:
                    path.lineTo(pt)
                if ex[0] == "fill":
                    path.closeSubpath()
                    qp.setPen(Qt.PenStyle.NoPen)
                    qp.setBrush(QColor(ex[2]))
                    qp.drawPath(path)
                else:
                    c = QColor(ex[2])
                    c.setAlphaF(c.alphaF() * ex[4])
                    pen = QPen(c, ex[3] * scale)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                    qp.setPen(pen)
                    qp.setBrush(Qt.BrushStyle.NoBrush)
                    qp.drawPath(path)

        def draw_indicator(self, qp: Any, cx: float, cy: float, tone: Any) -> None:
            t = time.monotonic()
            ph = self.ari.phase
            if ph == "following":  # still listening for a follow-up: a ring that runs down with the time left
                left = max(0.0, 1.0 - (t - self.ari.since) / FOLLOW_S)
                ring = QPen(tone, 1.6)
                ring.setCapStyle(Qt.PenCapStyle.RoundCap)
                qp.setPen(ring)
                qp.setBrush(Qt.BrushStyle.NoBrush)
                qp.setOpacity(0.35 + 0.65 * left)
                qp.drawArc(QRectF(cx - 11, cy - 11, 22, 22), 90 * 16, int(left * 360 * 16))
                qp.setOpacity(1)
            self.draw_mark(qp, cx, cy, 1.25, mark_state(ph, self.ari.text))

        def draw_live(self, qp: Any, body: Any) -> None:
            """Live activities: the most urgent one (a file moving keeps its own look), a +N chip when there are more,
            and while hovered a list of up to four."""
            rows, extra = self.live_rows()
            if not rows:
                return
            self.rows = []
            if self.spring.h < LIVE[1] - 12:  # at rest (or folding back): the small pill
                self.draw_small(qp, body, rows[0], extra)
                self.rows = [(QRectF(body), rows[0])]
                return
            if self.hover and extra and self.spring.h > LIVE[1] + 12:
                self.draw_stack(qp, body, rows)
                return
            top = rows[0]
            t = self.transfer_of(top)
            if t:
                self.draw_transfer(qp, body, t, extra)
            else:
                self.draw_pill(qp, body, top, extra)
            self.rows = [(QRectF(body), top)]

        def live_chip(self, qp: Any, right: float, cy: float, n: int) -> float:
            """The small "+2" chip at the right edge; returns the room it takes."""
            qp.setFont(F_TINY)
            text = f"+{n}"
            w = QFontMetrics(F_TINY).horizontalAdvance(text) + 12
            r = QRectF(right - w, cy - 9, w, 18)
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(QColor(CARD))
            qp.drawRoundedRect(r, 9, 9)
            qp.setPen(ink(0.85))
            qp.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
            return w + 8

        def live_bar(self, qp: Any, a: dict, x0: float, x1: float, y: float, tone: Any, now: float,
                 shimmer: bool = True) -> None:
            """The thin line: draining (timer), filling (progress), or a soft shimmer sweeping along (a job)."""
            how, frac = live_line(a, now)
            if how == "none":
                return
            track = QPen(ink(0.12), 3)
            track.setCapStyle(Qt.PenCapStyle.RoundCap)
            qp.setPen(track)
            qp.drawLine(QPointF(x0, y), QPointF(x1, y))
            fill = QPen(tone, 3)
            fill.setCapStyle(Qt.PenCapStyle.RoundCap)
            if how == "shimmer":
                if self.still or not shimmer:  # reduced motion: a short still dash in the middle, nothing sweeping
                    frac_a, frac_b = 0.4, 0.6
                else:
                    p = (time.monotonic() / 1.6) % 1.0
                    frac_a, frac_b = p * 1.35 - 0.35, p * 1.35
                a0, b0 = max(0.0, frac_a), min(1.0, frac_b)
                if b0 > a0:
                    qp.setPen(fill)
                    qp.drawLine(QPointF(x0 + (x1 - x0) * a0, y), QPointF(x0 + (x1 - x0) * b0, y))
                return
            if frac > 0:
                qp.setPen(fill)
                qp.drawLine(QPointF(x0, y), QPointF(x0 + (x1 - x0) * max(0.02, frac), y))

        def small_parts(self, a: dict, extra: int) -> tuple[str, str, float, float, float]:
            """(title, time, title width, time width, +N width) for the small pill, in its own fonts."""
            title, _detail, right = live_words(a, self.now())
            tw = QFontMetrics(F_CHIP).horizontalAdvance(title) if title else 0.0
            rw = QFontMetrics(F_VALUE).horizontalAdvance(right) if right else 0.0
            cw = QFontMetrics(F_TINY).horizontalAdvance(f"+{extra}") + 6 if extra else 0.0
            return title, right, tw, rw, cw

        def small_width(self, a: dict, extra: int) -> float:
            """The small pill's width: just what it holds (ring, name, time), so there is no empty middle."""
            _t, _r, tw, rw, cw = self.small_parts(a, extra)
            name = (tw + 10) if tw else 4
            return max(110.0, min(260.0, 14 + 18 + 8 + name + rw + 12 + cw + 14))  # 12: the time's capsule

        def draw_small(self, qp: Any, body: Any, a: dict, extra: int) -> None:
            """Something live, at rest, on one line: the icon in a thin ring that drains (a timer) or fills
            (progress), the name, and the time in a capsule of its tone (+N when there are more). The pill is only
            as wide as that (small_width)."""
            now = self.now()
            tone = QColor(live_tone(a, now))
            title, right, tw, rw, cw = self.small_parts(a, extra)
            pulse = timer_pulse(time.monotonic(), self.ended) if a.get("kind") == "timer" else 0.0
            qp.setOpacity(max(0.0, min(1.0, (self.spring.h - 14) / 10)))
            cy = body.center().y()
            rr = 9.0 + (1.5 * pulse if not self.still else 0)
            ix = body.x() + 14 + 9
            ring = QRectF(ix - rr, cy - rr, 2 * rr, 2 * rr)
            how, frac = live_line(a, now)
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(tint(tone.name(), 0.16 + 0.3 * pulse))
            qp.drawEllipse(ring.adjusted(1.5, 1.5, -1.5, -1.5))
            if how in ("fill", "drain") and frac > 0:
                track = QPen(tint(tone.name(), 0.28), 2)
                qp.setBrush(Qt.BrushStyle.NoBrush)
                qp.setPen(track)
                qp.drawEllipse(ring)
                arc = QPen(tone, 2)
                arc.setCapStyle(Qt.PenCapStyle.RoundCap)
                qp.setPen(arc)
                qp.drawArc(ring, 90 * 16, -int(360 * 16 * max(0.03, frac)))  # from the top, clockwise
            self.symbol(qp, live_icon(a), ix, cy, 11, tone, filled=True)
            x = body.right() - 14
            if extra:
                qp.setFont(F_TINY)
                qp.setPen(ink(DIM))
                qp.drawText(QRectF(x - cw, cy - 8, cw, 16), RIGHT_MID, f"+{extra}")
                x -= cw
            if right:
                qp.setFont(F_VALUE)
                cap = QRectF(x - rw - 12, cy - 10, rw + 12, 20)  # the time in a tinted capsule
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(tint(tone.name(), 0.2))
                qp.drawRoundedRect(cap, 10, 10)
                qp.setPen(tone)
                qp.drawText(cap, Qt.AlignmentFlag.AlignCenter, right)
                x = cap.x()
            if title:
                tx = ix + rr + 8
                room = x - 10 - tx
                qp.setFont(F_CHIP)
                qp.setPen(ink(0.95))
                qp.drawText(QRectF(tx, cy - 9, max(0.0, room), 18), Qt.AlignmentFlag.AlignVCenter,
                            QFontMetrics(F_CHIP).elidedText(title, Qt.TextElideMode.ElideRight, int(max(0, room))))
            qp.setOpacity(1)

        def draw_pill(self, qp: Any, body: Any, a: dict, extra: int) -> None:
            """The live pill: the activity's icon in its tone, the title, the detail and a thin line under it, and the
            time or percent on the right."""
            qp.setOpacity(max(0.0, min(1.0, (self.spring.h - 30) / 16)))
            now = self.now()
            tone = QColor(live_tone(a, now))
            title, detail, right = live_words(a, now)
            pulse = timer_pulse(time.monotonic(), self.ended) if a.get("kind") == "timer" else 0.0
            cy = body.y() + 27
            ix = body.x() + 28
            r = 14 + (3 * pulse if not self.still else 0)
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(tint(tone.name(), 0.22 + 0.4 * pulse))
            qp.drawEllipse(QPointF(ix, cy), r, r)
            self.symbol(qp, live_icon(a), ix, cy, 17, tone, filled=True)
            if pulse:  # the end of a timer: a ring round the pill, fading out
                ring = QPen(tone, 1.6)
                qp.setPen(ring)
                qp.setBrush(Qt.BrushStyle.NoBrush)
                qp.setOpacity(qp.opacity() * pulse)
                qp.drawRoundedRect(body.adjusted(2, 2, -2, -2), 14, 14)
                qp.setOpacity(max(0.0, min(1.0, (self.spring.h - 30) / 16)))
            right_edge = body.right() - 16
            if extra:
                right_edge -= self.live_chip(qp, right_edge, cy, extra)
            qp.setFont(F_VALUE)
            fm = QFontMetrics(F_VALUE)
            rw = fm.horizontalAdvance(right) if right else 0
            if right:
                qp.setPen(ink(0.92))
                qp.drawText(QRectF(right_edge - rw - 2, cy - 11, rw + 2, 22),
                            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), right)
            tx = ix + 24
            tw = right_edge - tx - (rw + 12 if right else 0)
            qp.setFont(F_LABEL)
            qp.setPen(ink(0.95))
            qp.drawText(QRectF(tx, body.y() + 6, tw, 18), Qt.AlignmentFlag.AlignVCenter,
                        QFontMetrics(F_LABEL).elidedText(title, Qt.TextElideMode.ElideRight, int(tw)))
            qp.setFont(F_CHIP)
            qp.setPen(ink(DIM))
            qp.drawText(QRectF(tx, body.y() + 23, tw, 16), Qt.AlignmentFlag.AlignVCenter,
                        QFontMetrics(F_CHIP).elidedText(detail, Qt.TextElideMode.ElideRight, int(tw)))
            self.live_bar(qp, a, tx, tx + tw, body.y() + 46, tone, now)
            qp.setOpacity(1)

        def draw_stack(self, qp: Any, body: Any, rows: list[dict]) -> None:
            """Hovered with several activities: up to four rows, each a click away from its Helios page."""
            qp.setOpacity(max(0.0, min(1.0, (self.spring.h - LIVE[1]) / 16)))
            now = self.now()
            y = body.y() + 6
            for a in rows[:STACK_MAX]:
                row = QRectF(body.x() + 8, y, body.width() - 16, LIVE_ROW)
                self.rows.append((row, a))
                hot = self.hot_row == a.get("id")
                if hot:
                    qp.setPen(Qt.PenStyle.NoPen)
                    qp.setBrush(QColor(CARD))
                    qp.drawRoundedRect(row, 12, 12)
                tone = QColor(live_tone(a, now))
                title, detail, right = live_words(a, now)
                cy = row.y() + 14
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(tint(tone.name(), 0.22))
                qp.drawEllipse(QPointF(row.x() + 16, cy), 11, 11)
                self.symbol(qp, live_icon(a), row.x() + 16, cy, 14, tone, filled=True)
                fm = QFontMetrics(F_VALUE)
                rw = fm.horizontalAdvance(right) if right else 0
                qp.setFont(F_VALUE)
                qp.setPen(ink(0.92))
                qp.drawText(QRectF(row.right() - 10 - rw - 2, cy - 11, rw + 2, 22),
                            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), right)
                tw = row.width() - 44 - rw - 20
                qp.setFont(F_LABEL)
                qp.setPen(ink(0.95))
                qp.drawText(QRectF(row.x() + 36, cy - 9, tw, 18), Qt.AlignmentFlag.AlignVCenter,
                            QFontMetrics(F_LABEL).elidedText(title, Qt.TextElideMode.ElideRight, int(tw)))
                self.live_bar(qp, a, row.x() + 36, row.right() - 10, row.y() + LIVE_ROW - 5, tone, now, shimmer=False)
                y += LIVE_ROW
            qp.setOpacity(1)

        def draw_transfer(self, qp: Any, body: Any, t: dict, extra: int = 0) -> None:
            """A file moving (approved animation B): sending device, a line that fills with beads running ahead, the
            receiving device; the name and progress under it."""
            if self.tx_id != str(t.get("offer_id")):
                self.tx_id, self.tx_frac = str(t.get("offer_id")), 0.0
            qp.setOpacity(max(0.0, min(1.0, (self.spring.h - 30) / 16)))
            want = (t["done"] / t["total"]) if t.get("total") else 0.0
            now = time.monotonic()  # eased by time, not per frame, so it looks the same at any frame rate
            dt, self.tx_t = min(0.1, now - self.tx_t), now
            self.tx_frac += (want - self.tx_frac) * (1.0 if self.still else 1.0 - math.exp(-3.8 * dt))
            x0, x1, cy = body.x() + 22, body.right() - 22, body.y() + 18
            for x, dev, to in ((x0, t.get("from", ""), False), (x1, t.get("to", ""), True)):
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(tint(GREEN, 0.22) if to else QColor(CARD))
                qp.drawEllipse(QPointF(x, cy), 12, 12)
                self.symbol(qp, send_device_icon(str(dev)), x, cy, 15, QColor(GREEN) if to else ink(0.92))
            a, b = x0 + 20, x1 - 20
            track = QPen(ink(0.12), 3)
            track.setCapStyle(Qt.PenCapStyle.RoundCap)
            qp.setPen(track)
            qp.drawLine(QPointF(a, cy), QPointF(b, cy))
            fill = QPen(QColor(ACCENT), 3)
            fill.setCapStyle(Qt.PenCapStyle.RoundCap)
            qp.setPen(fill)
            qp.drawLine(QPointF(a, cy), QPointF(a + (b - a) * max(0.02, min(1.0, self.tx_frac)), cy))
            if not self.still:  # three beads running ahead
                base = qp.opacity()
                for k in range(3):
                    p = ((time.monotonic() / 1.2) + k / 3) % 1.0
                    qp.setOpacity(base * math.sin(p * math.pi))
                    qp.setPen(Qt.PenStyle.NoPen)
                    qp.setBrush(QColor(ACCENT))
                    qp.drawEllipse(QPointF(a + (b - a) * p, cy), 2.6, 2.6)
                qp.setOpacity(base)
            left, right = transfer_words(t, self.send_names)
            qp.setFont(F_CHIP)
            fm = QFontMetrics(F_CHIP)
            rw = fm.horizontalAdvance(right)
            row = QRectF(body.x() + 14, body.y() + 32, body.width() - 28, 16)
            if extra:
                row.setRight(row.right() - self.live_chip(qp, row.right(), row.center().y(), extra))
            qp.setPen(ink(DIM))
            qp.drawText(row, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), right)
            qp.setPen(ink(0.92))
            qp.drawText(QRectF(row.x(), row.y(), row.width() - rw - 10, row.height()), Qt.AlignmentFlag.AlignVCenter,
                        fm.elidedText(left, Qt.TextElideMode.ElideRight, int(row.width() - rw - 10)))
            qp.setOpacity(1)

        def draw_active(self, qp: Any, body: Any, tone: Any, mode: str) -> None:
            fade = max(0.0, min(1.0, (self.spring.h - 24) / 10))
            qp.setOpacity(fade)
            x = body.x() + 16
            cy = body.y() + 18
            self.draw_indicator(qp, x + 9, cy, tone)
            x += 28
            right = body.right() - 16
            if mode == "active" and self.ari.phase in STOPPABLE:  # a round Stop key at the right end
                stop = QRectF(right - 26, body.y() + 5, 26, 26)
                self.stop_key(qp, stop)
                right -= 34
            if mode == "active":
                label = WORDS.get(self.ari.phase, "")
                qp.setFont(F_LABEL)
                qp.setPen(tone)
                lw = QFontMetrics(F_LABEL).horizontalAdvance(label)
                qp.drawText(QRectF(x, body.y(), lw + 2, 36), Qt.AlignmentFlag.AlignVCenter, label)
                x += lw + 10
                qp.setFont(F_TEXT)
                qp.setPen(ink(0.85))
                text = self.shown_text()
                text = QFontMetrics(F_TEXT).elidedText(text, Qt.TextElideMode.ElideRight, int(right - x))
                qp.drawText(QRectF(x, body.y(), right - x, 36), Qt.AlignmentFlag.AlignVCenter, text)
            else:  # done: the same line, the answer instead of the label (the whole answer is in Helios)
                qp.setFont(F_TEXT)
                qp.setPen(ink(0.85))
                text = QFontMetrics(F_TEXT).elidedText(" ".join(self.ari.text.split()), Qt.TextElideMode.ElideRight,
                                                       int(right - x))
                qp.drawText(QRectF(x, body.y(), right - x, 36), Qt.AlignmentFlag.AlignVCenter, text)
            qp.setOpacity(1)

        def stop_key(self, qp: Any, rect: Any) -> None:
            """A round Stop key: a coral square on a coral tint (Ari stops talking and drops what it is on)."""
            hot = self.hot == "stop"
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(tint(CORAL, 0.26 if hot else 0.16))
            qp.drawEllipse(rect)
            c = rect.center()
            qp.setBrush(QColor(CORAL))
            qp.drawRoundedRect(QRectF(c.x() - 4.5, c.y() - 4.5, 9, 9), 2, 2)
            self.buttons.append((rect.adjusted(-4, -4, 4, 4), "stop"))  # a bit larger to hit

        def draw_details(self, qp: Any, body: Any) -> None:
            fade = max(0.0, min(1.0, (self.spring.h - 70) / 40))
            qp.setOpacity(fade)
            x0, x1 = body.x() + 20, body.right() - 20
            y = body.y() + 18
            pid = "brief" if self.card else self.page_id()
            t = (time.monotonic() - self.flip_t0) / im.FLIP_S
            ps = self.pages()
            if self.flip_from is not None and (t >= 1 or self.card or not 0 <= self.flip_from < len(ps)):
                self.flip_from = None  # done (or the page it left is gone)
            if self.flip_from is not None:
                old, new = im.flip_frame(t, self.flip_dir, self.still)
                if not self.still:  # under reduced motion it's gone at once: not drawn at all
                    keep = list(self.buttons)  # the page sliding away is only drawn: its keys don't count
                    self.leaving = True
                    try:
                        self.posed(qp, body, old, fade, lambda: self.draw_page(qp, ps[self.flip_from], x0, x1, y))
                    finally:
                        self.leaving = False
                    self.buttons = keep
                y = self.posed(qp, body, new, fade, lambda: self.draw_page(qp, pid, x0, x1, y))
            else:
                y = self.draw_page(qp, pid, x0, x1, y)
            if self.flash_text:
                qp.setFont(F_SMALL)
                qp.setPen(QColor(GREEN))
                qp.drawText(QRectF(x0, y + 2, x1 - x0, 18), Qt.AlignmentFlag.AlignLeft, self.flash_text)
                y += 22
            y = y if self.card else self.draw_dots(qp, body, y)
            qp.setOpacity(1)
            h = y - body.y() + 8
            if abs(h - self.details_h) > 1:
                self.details_h = h
                QTimer.singleShot(0, self.kick)

        def draw_ripples(self, qp: Any) -> None:
            """Press ripples: a soft circle spreading from where you pressed, kept inside the key, 600 ms."""
            now, keep = time.monotonic(), []
            for rect, at, t0 in self.ripples:
                r = im.ripple(now - t0)
                if r is None:
                    continue
                keep.append((rect, at, t0))
                grow, alpha = r
                qp.save()
                clip = QPainterPath()
                clip.addRoundedRect(rect, min(16.0, rect.height() / 2), min(16.0, rect.height() / 2))
                qp.setClipPath(clip)
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(ink(alpha))
                reach = max(rect.width(), rect.height()) * 1.1 * grow
                qp.drawEllipse(at, reach, reach)
                qp.restore()
            self.ripples = keep

        def draw_page(self, qp: Any, pid: str, x0: float, x1: float, y: float) -> float:
            if pid == "brief":
                return self.draw_brief(qp, x0, x1, y)
            if pid == "media":
                return self.draw_media(qp, x0, x1, y)
            if pid == "system":
                return self.draw_system(qp, x0, x1, y)
            if pid == "calendar":
                return self.draw_calendar(qp, x0, x1, y)
            return self.draw_ari(qp, x0, x1, y)

        def posed(self, qp: Any, body: Any, pose: im.Pose, fade: float, draw: Any) -> float:
            """Draw a page moved, faded and scaled (about the island's middle) for a flip."""
            dx, alpha, scale = pose
            qp.save()
            c = body.center()
            qp.translate(c.x() + dx, c.y())
            qp.scale(scale, scale)
            qp.translate(-c.x(), -c.y())
            qp.setOpacity(fade * alpha)
            y = draw()
            qp.restore()
            qp.setOpacity(fade)
            return y

        def draw_dots(self, qp: Any, body: Any, y: float) -> float:
            """Which page is on show, as dots under it (click one, or scroll, to flip)."""
            n = len(self.pages())
            if n < 2:
                return y
            y += 4
            t = (time.monotonic() - self.flip_t0) / im.FLIP_S
            widths = im.dot_widths(n, self.page, self.prev_page, t, self.still)
            space = 6
            x = body.center().x() - (sum(widths) + space * (n - 1)) / 2
            for i, w in enumerate(widths):
                on = i == self.page
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(ink(1.0 if on else 0.5 if self.hot == f"page:{i}" else 0.35))
                qp.drawRoundedRect(QRectF(x, y + 3.5, w, 5), 2.5, 2.5)
                self.buttons.append((QRectF(x + w / 2 - 6, y - 1, 12, 14), f"page:{i}"))
                x += w + space
            return y + 14

        def pill(self, qp: Any, x: float, y: float, text: str, tone: str) -> float:
            """A status tag: 22 px, the tone at 16 % with the tone's text. Returns its right edge."""
            qp.setFont(F_PILL)
            w = QFontMetrics(F_PILL).horizontalAdvance(text) + 18
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(tint(tone))
            qp.drawRoundedRect(QRectF(x, y, w, 22), 11, 11)
            qp.setPen(QColor(tone))
            qp.drawText(QRectF(x, y, w, 22), Qt.AlignmentFlag.AlignCenter, text)
            return x + w

        def tile(self, qp: Any, x: float, y: float, icon: str, tone: str) -> None:
            """A leading tile: 36 px, radius 12, the tone at 16 % with a filled glyph in the tone."""
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(tint(tone))
            qp.drawRoundedRect(QRectF(x, y, 36, 36), 12, 12)
            self.symbol(qp, icon, x + 18, y + 18, 20, QColor(tone), filled=True)

        def draw_ari(self, qp: Any, x0: float, x1: float, y: float) -> float:
            """The start page, compact (approved preview, 2026-11-21): the time, date and weather beside game mode,
            power and Ari's orb; three tiles (how Argus is, what waits for you, the next job); what's playing, only
            while it plays; the switches; your shortcuts. Each block rises in as the page appears."""
            info = self.info
            on = {w["id"] for w in info.widgets if w.get("on")}
            since = 99.0 if self.leaving else time.monotonic() - self.page_t0
            block = [0]
            base = qp.opacity()

            def lift() -> None:  # the next block: a little below its place and faint, rising in
                dy, a = im.rise(since, block[0], self.still)
                block[0] += 1
                qp.restore() if block[0] > 1 else None
                qp.save()
                qp.translate(0, dy)
                qp.setOpacity(base * a)

            lift()
            # header: the time (the colon blinks once a second) over the date and the weather; keys on the right
            orb = QRectF(x1 - 44, y + 3, 44, 44)
            power = QRectF(orb.x() - 44, y + 7, 36, 36)
            game = QRectF(power.x() - 44, y + 7, 36, 36)
            helios = QRectF(game.x() - 44, y + 7, 36, 36)
            if "clock" in on:
                now = time.localtime()
                qp.setFont(F_CLOCK)
                fm = QFontMetrics(F_CLOCK)
                cx = x0
                blink = 1.0 if self.still or int(time.time() * 2) % 2 == 0 else 0.3
                for part, color in ((time.strftime("%H", now), ink()), (":", QColor(ACCENT)),
                                    (time.strftime("%M", now), ink(0.6))):
                    pw = fm.horizontalAdvance(part)
                    if part == ":":
                        color.setAlphaF(blink)
                    qp.setPen(color)
                    qp.drawText(QRectF(cx, y - 2, pw + 4, 34), Qt.AlignmentFlag.AlignVCenter, part)
                    cx += pw
                qp.setFont(F_EYE)
                qp.setPen(QColor(ACCENT))
                date = time.strftime("%a %d %b", now).upper()
                qp.drawText(QRectF(x0, y + 31, helios.x() - x0 - 8, 16), Qt.AlignmentFlag.AlignVCenter, date)
                icon, temp, _ = ib.weather_line(self.weather)
                wx = x0 + QFontMetrics(F_EYE).horizontalAdvance(date) + 12
                if temp and wx + 52 <= helios.x():  # only where it fits beside the keys
                    self.symbol(qp, icon, wx + 7, y + 39, 15, QColor(VIOLET), filled=True)
                    qp.setFont(F_PILL)
                    qp.setPen(QColor(VIOLET))
                    qp.drawText(QRectF(wx + 17, y + 31, 50, 16), Qt.AlignmentFlag.AlignVCenter, temp)
            else:
                qp.setFont(F_TITLE)
                qp.setPen(ink())
                qp.drawText(QRectF(x0, y, 120, 46), Qt.AlignmentFlag.AlignVCenter, "Ari")
            self.round_key(qp, helios, "helios:#ari", "more")
            self.round_key(qp, game, "game", "game-on" if self.ari.game else "game")
            self.round_key(qp, power, "power", "start" if self.ari.off else "power")
            self.draw_orb(qp, orb)
            y += 58
            # three tiles: how Argus is doing, what waits for you, the next job
            st = info.status or {}
            jobs = st.get("jobs") or {}
            tiles = []
            if "status" in on:
                running = (jobs.get("running") or 0) + (jobs.get("leased") or 0)
                queued = (jobs.get("queued") or 0) + (jobs.get("retry") or 0)
                ok = st.get("status") == "ok"
                sub = "idle" if not running and not queued else \
                    " · ".join(x for x in (f"{running} running" if running else "",
                                           f"{queued} queued" if queued else "") if x)
                pid = self.pages().index("system") if "system" in self.pages() else None
                tiles.append((GREEN if ok else AMBER, "check_circle" if ok else "error",
                              "All good" if ok else "Needs a look", sub, f"page:{pid}" if pid is not None else None,
                              None, ok))
            if "inbox" in on:
                tiles.append((AMBER, "inbox", f"{info.waiting} waiting" if info.waiting else "Nothing waiting",
                              "for you" if info.waiting else "all done", "show:inbox", None, False))
            if "next" in on and info.next and info.next.get("next_run_at"):
                nxt = info.next
                at = time.localtime(nxt["next_run_at"])
                same_day = time.strftime("%Y%m%d", at) == time.strftime("%Y%m%d")
                ring = im.countdown(time.time(), float(nxt["next_run_at"]))
                pid = self.pages().index("calendar") if "calendar" in self.pages() else None
                tiles.append((ACCENT, "schedule", time.strftime("%H:%M" if same_day else "%a %H:%M", at),
                              nxt.get("label") or f"{nxt['plugin']} · {nxt['workflow']}",
                              f"page:{pid}" if pid is not None else None, ring, False))
            if tiles:
                lift()
                gap = 8
                tw = (x1 - x0 - gap * (len(tiles) - 1)) / len(tiles)
                for i, t in enumerate(tiles):
                    self.draw_tile3(qp, QRectF(x0 + i * (tw + gap), y, tw, 90), *t)
                y += 90 + 8
            # what's playing: only while something plays
            m = self.media
            if "media" in on and m and m.get("playing") and m.get("title"):
                lift()
                self.draw_now_playing(qp, QRectF(x0, y, x1 - x0, 44), m)
                y += 44 + 8
            # the switches: clipboard sync with the phone (and Send link while a link is copied), auto game mode
            lift()
            clip = info.clip
            half = (x1 - x0 - 8) / 2
            sx = x0
            if clip is not None:
                self.switch(qp, QRectF(sx, y, half, 36), "clip", "content_paste", "Clipboard",
                            bool(clip.get("enabled")), GREEN)
                sx += half + 8
            self.switch(qp, QRectF(sx, y, x1 - sx, 36), "gameauto", "sports_esports", "Auto game",
                        bool(self.ari.game_auto), AMBER)
            y += 36 + 8
            if clip is not None and clip.get("enabled") and self.clip_url:  # a link copied: send it to the phone
                lift()
                r = QRectF(x0 - 8, y, x1 - x0 + 16, 30)
                self.buttons.append((r, "cliplink"))
                if self.hot == "cliplink":
                    qp.setPen(Qt.PenStyle.NoPen)
                    qp.setBrush(ink(0.06))
                    qp.drawRoundedRect(r, 10, 10)
                self.line(qp, x0, x1, y, ACCENT, "Send the copied link to your phone", "›",
                          hot=self.hot == "cliplink")
                y += 34
            if self.brief_row if self.brief_row is not None else ib.row_open(datetime.now(), self.shown_day):
                lift()
                r = QRectF(x0 - 8, y, x1 - x0 + 16, 30)
                self.buttons.append((r, "brief"))
                if self.hot == "brief":
                    qp.setPen(Qt.PenStyle.NoPen)
                    qp.setBrush(ink(0.06))
                    qp.drawRoundedRect(r, 10, 10)
                self.line(qp, x0, x1, y, ACCENT, "Today's brief", "›", hot=self.hot == "brief")
                y += 34
            if "last" in on and info.last:
                lift()
                qp.setFont(F_SMALL)
                qp.setPen(ink(DIM))
                qp.drawText(QRectF(x0, y, x1 - x0, 34), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                            two_lines("Ari: " + info.last, QFontMetrics(F_SMALL), int(x1 - x0)))
                y += 42
            # your shortcuts: a row of icon + label, four to a row
            if "shortcuts" in on and info.shortcuts:
                lift()
                cols, cw, ch = 4, (x1 - x0) / 4, 52
                for i, sc in enumerate(info.shortcuts):
                    r = QRectF(x0 + (i % cols) * cw, y + (i // cols) * (ch + 4), cw, ch)
                    self.shortcut_cell(qp, r, "sc:" + sc["action"], sc["label"], ICON_NAMES[icon_for(sc["action"])])
                y += ((len(info.shortcuts) + cols - 1) // cols) * (ch + 4) + 2
            if block[0]:
                qp.restore()
            qp.setOpacity(base)
            return y

        def draw_orb(self, qp: Any, rect: Any) -> None:
            """Talk, as Ari's orb: the accent circle with a small waveform that idles (quicker while you point at
            it), and two rings breathing outward."""
            c = rect.center()
            r = rect.width() / 2
            now = time.monotonic()
            if not self.still:
                for k in (0.0, 1.7):
                    p = ((now + k) % 3.4) / 3.4
                    grow = im.ease(p)
                    ring = QColor(ACCENT)
                    ring.setAlphaF(0.55 * (1 - grow))
                    qp.setPen(QPen(ring, 2))
                    qp.setBrush(Qt.BrushStyle.NoBrush)
                    qp.drawEllipse(c, r + 12 * grow, r + 12 * grow)
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(QColor(ACCENT))
            qp.drawEllipse(c, r, r)
            if self.hot == "talk":
                qp.setBrush(ink(0.12))
                qp.drawEllipse(c, r, r)
            hs = [0.5] * 5 if self.still else im.wave(now * (2.2 if self.hot == "talk" else 1.0))
            qp.setBrush(QColor(ON_ACCENT))
            for i, h in enumerate(hs):
                bh = 18 * h
                qp.drawRoundedRect(QRectF(c.x() - 11 + i * 5, c.y() - bh / 2, 3, bh), 1.5, 1.5)
            self.buttons.append((rect, "talk"))

        def draw_tile3(self, qp: Any, rect: Any, tone: str, icon: str, title: str, sub: str, key: str | None,
                       ring: tuple[float, str] | None, ping: bool) -> None:
            """A start page tile: the tone at 13 %, its icon in a small tile (a ping while all is good, a ring that
            closes over the next job's last hour), a bold line and a small one under it."""
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(tint(tone, 0.13))
            qp.drawRoundedRect(rect, 16, 16)
            if key and self.hot == key:
                qp.setBrush(ink(0.06))
                qp.drawRoundedRect(rect, 16, 16)
            ix, iy = rect.x() + 10, rect.y() + 10
            ic = QPointF(ix + 12, iy + 12)
            if ping and not self.still:
                p = (time.monotonic() % 2.6) / 2.6
                g = im.ease(p)
                halo = QColor(tone)
                halo.setAlphaF(0.45 * (1 - g))
                qp.setBrush(halo)
                qp.drawRoundedRect(QRectF(ix - 6 * g, iy - 6 * g, 24 + 12 * g, 24 + 12 * g), 8 + 4 * g, 8 + 4 * g)
            if ring is not None:
                frac, words = ring
                qp.setBrush(Qt.BrushStyle.NoBrush)
                qp.setPen(QPen(ink(0.12), 2.4))
                qp.drawEllipse(ic, 12, 12)
                pen = QPen(QColor(tone), 2.4)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                qp.setPen(pen)
                qp.drawArc(QRectF(ic.x() - 12, ic.y() - 12, 24, 24), 90 * 16, int(-360 * 16 * frac))
                qp.setFont(F_PILL)
                qp.setPen(QColor(tone))
                qp.drawText(QRectF(ix + 28, iy, rect.right() - ix - 38, 24),
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, words)
                self.symbol(qp, icon, ic.x(), ic.y(), 13, QColor(tone), filled=True)
            else:
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(tint(tone, 0.24))
                qp.drawRoundedRect(QRectF(ix, iy, 24, 24), 8, 8)
                self.symbol(qp, icon, ic.x(), ic.y(), 15, QColor(tone), filled=True)
            tx, tw = rect.x() + 10, rect.width() - 20
            qp.setFont(F_LABEL)
            qp.setPen(ink())
            fm = QFontMetrics(F_LABEL)
            qp.drawText(QRectF(tx, rect.y() + 40, tw, 18), Qt.AlignmentFlag.AlignVCenter,
                        fm.elidedText(title, Qt.TextElideMode.ElideRight, int(tw)))
            qp.setFont(F_TINY)
            qp.setPen(ink(DIM))
            qp.drawText(QRectF(tx, rect.y() + 58, tw, 28), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
                        | Qt.TextFlag.TextWordWrap, two_lines(sub, QFontMetrics(F_TINY), int(tw)))
            if key:
                self.buttons.append((rect, key))

        def draw_now_playing(self, qp: Any, rect: Any, m: dict) -> None:
            """What's playing, in one strip (only drawn while it plays): the art, the song, moving bars and how far
            it is. A click opens the music page."""
            pid = self.pages().index("media") if "media" in self.pages() else None
            key = f"page:{pid}" if pid is not None else None
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(ink(0.06 if self.hot != key or key is None else 0.1))
            qp.drawRoundedRect(rect, 14, 14)
            art = QRectF(rect.x() + 7, rect.y() + 7, 30, 30)
            if self.art is not None:
                qp.save()
                clip = QPainterPath()
                clip.addRoundedRect(art, 9, 9)
                qp.setClipPath(clip)
                qp.drawImage(art, self.art)
                qp.restore()
            else:
                qp.setBrush(QColor(KEY))
                qp.drawRoundedRect(art, 9, 9)
                self.symbol(qp, "music_note", art.center().x(), art.center().y(), 17, ink(DIM))
            tx = art.right() + 10
            right = rect.right() - 34
            qp.setFont(F_LABEL)
            qp.setPen(ink())
            qp.drawText(QRectF(tx, rect.y() + 6, right - tx, 17), Qt.AlignmentFlag.AlignVCenter,
                        QFontMetrics(F_LABEL).elidedText(m["title"], Qt.TextElideMode.ElideRight, int(right - tx)))
            qp.setFont(F_TINY)
            qp.setPen(ink(DIM))
            qp.drawText(QRectF(tx, rect.y() + 22, right - tx, 15), Qt.AlignmentFlag.AlignVCenter,
                        QFontMetrics(F_TINY).elidedText(m.get("artist") or m.get("app") or "",
                                                        Qt.TextElideMode.ElideRight, int(right - tx)))
            self.eq_bars(qp, rect.right() - 26, rect.center().y() + 7, GREEN)
            end = float(m.get("end") or 0)
            pos = position_now(m.get("pos"), m.get("end"), m.get("updated"), bool(m.get("playing"))) or 0.0
            if end > 0:
                bar = QRectF(rect.x() + 12, rect.bottom() - 5, rect.width() - 24, 2)
                qp.setBrush(ink(0.1))
                qp.drawRoundedRect(bar, 1, 1)
                qp.setBrush(QColor(GREEN))
                qp.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * max(0.0, min(1.0, pos / end)), 2), 1, 1)
            if key:
                self.buttons.append((rect, key))

        def eq_bars(self, qp: Any, x: float, base: float, tone: str) -> None:
            """Four little music bars that move while something plays (still under reduced motion)."""
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(QColor(tone))
            now = time.monotonic()
            for i, period in enumerate((0.9, 0.64, 1.1, 0.76)):
                h = 0.5 if self.still else 0.25 + 0.75 * (0.5 + 0.5 * math.sin(2 * math.pi * now / period + i))
                qp.drawRoundedRect(QRectF(x + i * 5, base - 14 * h, 3, 14 * h), 1.5, 1.5)

        def switch(self, qp: Any, rect: Any, key: str, icon: str, label: str, on: bool, tone: str) -> None:
            """A switch pill: its icon (in the tone while on), the label, a small switch on the right."""
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(ink(0.1 if self.hot == key else 0.06))
            qp.drawRoundedRect(rect, 14, 14)
            self.symbol(qp, icon, rect.x() + 19, rect.center().y(), 17, QColor(tone) if on else ink(DIM),
                        filled=on)
            sw = QRectF(rect.right() - 36, rect.center().y() - 7.5, 26, 15)
            qp.setFont(F_CHIP)
            qp.setPen(ink())
            lw = sw.x() - rect.x() - 38
            qp.drawText(QRectF(rect.x() + 34, rect.y(), lw, rect.height()), Qt.AlignmentFlag.AlignVCenter,
                        QFontMetrics(F_CHIP).elidedText(label, Qt.TextElideMode.ElideRight, int(lw)))
            qp.setPen(Qt.PenStyle.NoPen)
            track = QColor(tone)
            track.setAlphaF(0.55)
            qp.setBrush(track if on else ink(0.2))
            qp.drawRoundedRect(sw, 7.5, 7.5)
            qp.setBrush(ink() if on else ink(0.75))
            qp.drawEllipse(QPointF(sw.right() - 7.5 if on else sw.x() + 7.5, sw.center().y()), 5.5, 5.5)
            self.buttons.append((rect, key))

        def shortcut_cell(self, qp: Any, rect: Any, key: str, label: str, icon: str) -> None:
            """A shortcut: its icon over its name (two short lines at most), lit while you point at it."""
            if self.hot == key:
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(ink(0.08))
                qp.drawRoundedRect(rect.adjusted(2, 0, -2, 0), 14, 14)
            self.symbol(qp, icon, rect.center().x(), rect.y() + 16, 19, ink(), filled=True)
            qp.setFont(F_TINY)
            qp.setPen(ink() if self.hot == key else ink(DIM))
            fm = QFontMetrics(F_TINY)
            qp.drawText(QRectF(rect.x() + 2, rect.y() + 28, rect.width() - 4, 26),
                        Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                        two_lines(label, fm, int(rect.width() - 4)))
            self.buttons.append((rect, key))

        def draw_media(self, qp: Any, x0: float, x1: float, y: float) -> float:
            """What's playing: the cover, title and artist, where it is in the song, and back / play / next."""
            m = self.media or {}
            app = str(m.get("app") or "")
            tx = x0
            if app:  # Spotify's tag is green; any other player's is the accent
                tx = self.pill(qp, x0, y, app, GREEN if "spotify" in app.lower() else ACCENT) + 8
            qp.setFont(F_LABEL)
            qp.setPen(ink(0.6))
            qp.drawText(QRectF(tx, y, 150, 22), Qt.AlignmentFlag.AlignVCenter, "Now playing")
            if m.get("playing"):
                self.eq_bars(qp, x1 - 18, y + 18, GREEN)
            y += 34
            art = QRectF(x0, y, 60, 60)
            clip = QPainterPath()
            clip.addRoundedRect(art, 14, 14)
            qp.save()
            qp.setClipPath(clip, Qt.ClipOperation.IntersectClip)
            if self.art is not None:
                qp.drawImage(art, self.art)
            else:
                qp.fillRect(art, QColor(CARD))
                self.symbol(qp, "music_note", art.center().x(), art.center().y(), 26, ink(0.35), filled=True)
            qp.restore()
            tx = x0 + 74
            if m.get("title"):
                qp.setFont(F_TITLE)
                qp.setPen(ink())
                qp.drawText(QRectF(tx, y + 8, x1 - tx, 22), Qt.AlignmentFlag.AlignVCenter,
                            QFontMetrics(F_TITLE).elidedText(m["title"], Qt.TextElideMode.ElideRight, int(x1 - tx)))
                qp.setFont(F_TEXT)
                qp.setPen(ink(DIM))
                who = " · ".join(x for x in (m.get("artist"), m.get("album")) if x)
                qp.drawText(QRectF(tx, y + 32, x1 - tx, 20), Qt.AlignmentFlag.AlignVCenter,
                            QFontMetrics(F_TEXT).elidedText(who, Qt.TextElideMode.ElideRight, int(x1 - tx)))
            else:
                qp.setFont(F_TEXT)
                qp.setPen(ink(DIM))
                qp.drawText(QRectF(tx, y, x1 - tx, 60), Qt.AlignmentFlag.AlignVCenter,
                            "Nothing playing" if self.media is not None or sys.platform == "win32" else "No media here")
            y += 74
            pos = position_now(m.get("pos"), m.get("end"), m.get("updated"), bool(m.get("playing")))
            end = m.get("end")
            if pos is not None and end:  # the song's progress
                bar = QRectF(x0, y, x1 - x0, 4)
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(ink(0.12))
                qp.drawRoundedRect(bar, 2, 2)
                qp.setBrush(QColor(ACCENT))
                qp.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * max(0.0, min(1.0, pos / end)), 4), 2, 2)
                qp.setFont(F_TINY)
                qp.setPen(ink(FAINT))
                qp.drawText(QRectF(x0, y + 8, 80, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                            clock(pos))
                qp.drawText(QRectF(x1 - 80, y + 8, 80, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                            clock(end))
                y += 30
            # back / play-pause / next
            cx = (x0 + x1) / 2
            for key, dx, big in (("media:previous", -64, False), ("media:play_pause", 0, True),
                                 ("media:next", 64, False)):
                r = 23 if big else 20
                rect = QRectF(cx + dx - r, y + (23 - r), 2 * r, 2 * r)
                self.media_key(qp, rect, key, playing=bool(m.get("playing")))
            return y + 46

        def media_key(self, qp: Any, rect: Any, key: str, playing: bool) -> None:
            """Previous / next are quiet keys, play-pause is the one white key."""
            hot = self.hot == key
            big = key == "media:play_pause"
            qp.setPen(Qt.PenStyle.NoPen)
            if big:
                qp.setBrush(QColor("#ffffff"))
                qp.drawEllipse(rect)
            if hot:  # the M3 state layer: +8 % white
                qp.setBrush(QColor(20, 20, 24, 20) if big else ink(0.08))
                qp.drawEllipse(rect)
            act = key.split(":", 1)[1]
            name = ("pause" if playing else "play_arrow") if act == "play_pause" else "skip_" + act
            self.symbol(qp, name, rect.center().x(), rect.center().y(), 24 if big else 22,
                        QColor(ON_ACCENT) if big else ink(), filled=True)
            self.buttons.append((rect.adjusted(-3, -3, 3, 3), key))

        def draw_system(self, qp: Any, x0: float, x1: float, y: float) -> float:
            """The PC's load: a bar per part, amber past 75 %, coral past 90 %."""
            hw = self.hw
            self.tile(qp, x0, y, "memory", ACCENT)
            qp.setFont(F_LABEL)
            qp.setPen(ink(0.6))
            qp.drawText(QRectF(x0 + 46, y, 150, 36), Qt.AlignmentFlag.AlignVCenter, "PC")
            y += 48
            rows: list[tuple[str, str, float | None]] = []
            if "cpu" in hw:
                rows.append(("CPU", f"{hw['cpu']:.0f}%", hw["cpu"]))
            if "ram" in hw:
                rows.append(("Memory", f"{hw['ram_used']:.1f} of {hw['ram_total']:.0f} GB", hw["ram"]))
            g = hw.get("gpu")
            if g:
                temp = f" · {g['temp']:.0f}°" if g.get("temp") is not None else ""
                rows.append(("GPU", f"{g['util']:.0f}%{temp}", g["util"]))
                rows.append(("Video memory", f"{g['mem_used']:.1f} of {g['mem_total']:.0f} GB", g.get("mem")))
            if "disk" in hw:
                rows.append(("Disk", f"{hw['disk_free']:.0f} GB free", hw["disk"]))
            if not rows:
                qp.setFont(F_TEXT)
                qp.setPen(ink(DIM))
                qp.drawText(QRectF(x0, y, x1 - x0, 30), Qt.AlignmentFlag.AlignVCenter, "Reading…")
                return y + 34
            now = time.monotonic()
            dt, self.bars_t = now - self.bars_t, now
            for label, value, pct in rows:
                if pct is not None:  # ease toward the new reading (at once under reduced motion)
                    was = self.bars.get(label, pct)
                    pct = pct if self.still else im.approach(was, pct, dt)
                    self.bars[label] = pct
                qp.setFont(F_TEXT)
                qp.setPen(ink())
                qp.drawText(QRectF(x0, y, 140, 18), Qt.AlignmentFlag.AlignVCenter, label)
                qp.setFont(F_VALUE)
                qp.setPen(ink(DIM))
                qp.drawText(QRectF(x1 - 160, y, 160, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                            value)
                bar = QRectF(x0, y + 24, x1 - x0, 4)
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(ink(0.12))
                qp.drawRoundedRect(bar, 2, 2)
                if pct is not None:
                    qp.setBrush(QColor(BAR[level(pct)]))
                    qp.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * max(0.02, min(1.0, pct / 100)), 4),
                                       2, 2)
                y += 36
                if label == "CPU" and len(self.cpu_hist) >= 2:  # the last readings as a small line
                    pts, n = self.cpu_hist, len(self.cpu_hist)
                    top = max(50.0, max(pts))  # scaled to the recent peak, so a quiet PC's line still has a shape
                    path = QPainterPath()
                    for i, v in enumerate(pts):
                        pt = QPointF(x0 + (x1 - x0) * i / (n - 1), y + 14 - 13 * max(0.0, min(1.0, v / top)))
                        path.moveTo(pt) if i == 0 else path.lineTo(pt)
                    pen = QPen(QColor(GREEN), 1.5)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    qp.setPen(pen)
                    qp.setBrush(Qt.BrushStyle.NoBrush)
                    qp.drawPath(path)
                    y += 20
            if "down" in hw:
                qp.setFont(F_TEXT)
                qp.setPen(ink())
                qp.drawText(QRectF(x0, y, 100, 18), Qt.AlignmentFlag.AlignVCenter, "Network")
                qp.setFont(F_VALUE)
                qp.setPen(ink(DIM))
                qp.drawText(QRectF(x1 - 200, y, 200, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                            f"↓ {rate(hw['down'])}   ↑ {rate(hw['up'])}")
                y += 26
            return y + 2

        def draw_calendar(self, qp: Any, x0: float, x1: float, y: float) -> float:
            """This month, today marked; today's weather (Helios > Settings > weather town) above it."""
            now = time.localtime()
            qp.setFont(F_TITLE)
            qp.setPen(ink())
            qp.drawText(QRectF(x0, y, 200, 24), Qt.AlignmentFlag.AlignVCenter, time.strftime("%B %Y", now))
            w = self.weather
            if w.get("place"):
                temp = f"{round(w['now'])}°" if w.get("now") is not None else ""
                qp.setFont(F_TITLE)
                tw = QFontMetrics(F_TITLE).horizontalAdvance(temp)
                qp.drawText(QRectF(x1 - tw - 2, y, tw + 2, 24), Qt.AlignmentFlag.AlignVCenter, temp)
                qp.setFont(F_SMALL)
                qp.setPen(ink(DIM))
                line = ", ".join(x for x in (
                    w.get("sky"), f"{round(w['low'])}–{round(w['high'])}°" if w.get("low") is not None else "",
                    f"{round(w['rain'])}% rain" if (w.get("rain") or 0) >= 30 else "") if x)
                qp.drawText(QRectF(x0, y + 24, x1 - x0, 18), RIGHT_MID,
                            QFontMetrics(F_SMALL).elidedText(f"{w['place']} · {line}", Qt.TextElideMode.ElideRight,
                                                              int(x1 - x0)))
            else:
                qp.setFont(F_SMALL)
                qp.setPen(ink(FAINT))
                qp.drawText(QRectF(x0, y + 24, x1 - x0, 18), RIGHT_MID,
                            "Weather: set your town in Helios > Settings")
            y += 50
            first = 0  # Monday, as Sri Lanka's calendars do
            evs = self.cal.get("events") or []
            marked = gcal.marks(evs, now.tm_year, now.tm_mon)  # day -> {"events", "holidays"}
            cw = (x1 - x0) / 7
            qp.setFont(F_TINY)
            qp.setPen(ink(FAINT))
            for i, d in enumerate(weekday_letters(first)):
                qp.drawText(QRectF(x0 + i * cw, y, cw, 14), Qt.AlignmentFlag.AlignCenter, d)
            y += 18
            for week in month_grid(now.tm_year, now.tm_mon, first):
                for i, d in enumerate(week):
                    if not d:
                        continue
                    cell = QRectF(x0 + i * cw, y, cw, 22)
                    today = d == now.tm_mday
                    if today:
                        qp.setPen(Qt.PenStyle.NoPen)
                        if not self.still:
                            g = im.ease((time.monotonic() % 2.8) / 2.8)
                            ring = QColor(ACCENT)
                            ring.setAlphaF(0.6 * (1 - g))
                            qp.setPen(QPen(ring, 2))
                            qp.setBrush(Qt.BrushStyle.NoBrush)
                            qp.drawEllipse(cell.center(), 10.5 + 5 * g, 10.5 + 5 * g)
                            qp.setPen(Qt.PenStyle.NoPen)
                        qp.setBrush(QColor(ACCENT))
                        qp.drawEllipse(cell.center(), 10.5, 10.5)
                    qp.setFont(font(12, 600, tnum=True) if today else F_DAY)
                    holiday = "holidays" in marked.get(d, ())
                    qp.setPen(QColor(ON_ACCENT) if today else QColor(AMBER) if holiday
                              else ink(FAINT) if i >= 5 else ink(0.85))
                    qp.drawText(cell, Qt.AlignmentFlag.AlignCenter, str(d))
                    dot = QColor(AMBER) if holiday else QColor(GREEN) if "events" in marked.get(d, ()) else None
                    if dot is not None and not today:  # a small dot under the number: amber holiday, green event
                        qp.setPen(Qt.PenStyle.NoPen)
                        qp.setBrush(dot)
                        qp.drawEllipse(QPointF(cell.center().x(), cell.y() + 21.5), 1.6, 1.6)
                y += 24
            y += 4
            if evs:
                weeks = len(month_grid(now.tm_year, now.tm_mon, first))
                y = self.draw_agenda(qp, x0, x1, y, evs, 3 if weeks <= 5 else 2)
            return y

        def draw_agenda(self, qp: Any, x0: float, x1: float, y: float, evs: list, rows: int) -> float:
            """Today's holidays and events as rows (a holiday's dot amber, an event's green), then what comes next
            with its day on the right, up to `rows` in all."""
            today = datetime.now().date()
            shown = []
            for ev in evs:
                days = gcal.days_of(ev)
                if not days or days[-1] < today:
                    continue
                if today in days:
                    shown.append((today, ev, "all day" if ev.get("all_day") else gcal.clock(ev)))
                else:
                    shown.append((days[0], ev, days[0].strftime("%a ") + str(days[0].day)))
            shown.sort(key=lambda t: (t[0], 0 if t[1].get("all_day") else 1))
            for _day, ev, right in shown[:rows]:
                y = self.line(qp, x0, x1, y, AMBER if ev.get("calendar") == "holidays" else GREEN,
                              ev.get("title", ""), right)
            return y

        def line(self, qp: Any, x0: float, x1: float, y: float, dot: str, text: str, right: str,
                 hot: bool = False) -> float:
            cy = y + 15
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(ink(0.07))
            qp.drawEllipse(QPointF(x0 + 4, cy), 6.5, 6.5)  # the soft ring round the dot
            qp.setBrush(QColor(dot))
            qp.drawEllipse(QPointF(x0 + 4, cy), 3.5, 3.5)
            qp.setFont(F_VALUE)
            fm = QFontMetrics(F_VALUE)
            if right == "›":  # a chevron: this row opens something
                rw = 22
                self.symbol(qp, "chevron_right", x1 - 9, cy, 18, ink(0.8 if hot else 0.5))
            else:
                rw = fm.horizontalAdvance(right) + 4
                qp.setPen(ink(0.85 if hot else DIM))
                qp.drawText(QRectF(x1 - rw, y, rw, 30), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                            right)
            qp.setFont(F_TEXT)
            qp.setPen(ink())
            left = QFontMetrics(F_TEXT).elidedText(text, Qt.TextElideMode.ElideRight, int(x1 - x0 - 22 - rw - 8))
            qp.drawText(QRectF(x0 + 20, y, x1 - x0 - 20 - rw, 30), Qt.AlignmentFlag.AlignVCenter, left)
            return y + 30

        def chip(self, qp: Any, rect: Any, key: str, text: str) -> None:
            """A shortcut: a filter chip (30 px, white at 7 %, no outline) with its icon."""
            hot = self.hot == key
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(ink(0.15 if hot else 0.07))
            qp.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
            self.symbol(qp, ICON_NAMES.get(icon_for(key[3:]), "circle"), rect.x() + 17, rect.center().y(), 17,
                        ink(0.85 if hot else DIM))
            qp.setPen(ink(0.85))
            qp.setFont(F_CHIP)
            qp.drawText(rect.adjusted(31, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter, text)
            self.buttons.append((rect, key))

        def round_key(self, qp: Any, rect: Any, key: str, icon: str) -> None:
            """A round key (40 px): Talk is the accent's one filled key and breathes; game mode is amber while on,
            Ari's power green when it would turn it back on, coral when you hover the off switch."""
            hot = self.hot == key
            c = rect.center()
            qp.setPen(Qt.PenStyle.NoPen)
            if icon == "mic":  # the soft accent ring that grows out every 2.6 s
                p = (time.monotonic() % 2.6) / 2.6
                grow = 1 - (1 - p) ** 3
                spread = 14 * grow
                if spread > 0.5:
                    ring = QColor(ACCENT)
                    ring.setAlphaF(0.5 * (1 - grow))
                    qp.setPen(QPen(ring, spread))
                    qp.setBrush(Qt.BrushStyle.NoBrush)
                    qp.drawEllipse(c, rect.width() / 2 + spread / 2, rect.width() / 2 + spread / 2)
                qp.setPen(Qt.PenStyle.NoPen)
                qp.setBrush(QColor(ACCENT))
                glyph, name, filled = QColor(ON_ACCENT), "mic", True
            elif icon == "game-on":
                qp.setBrush(tint(AMBER))
                glyph, name, filled = QColor(AMBER), "sports_esports", True
            elif icon == "start":
                qp.setBrush(tint(GREEN))
                glyph, name, filled = QColor(GREEN), "power_settings_new", False
            else:
                qp.setBrush(QColor(KEY))
                glyph = QColor(CORAL) if icon == "power" and hot else ink()
                name = {"game": "sports_esports", "power": "power_settings_new", "more": "hub"}[icon]
                filled = False
            qp.drawEllipse(rect)
            if hot:  # the M3 state layer: +8 % white
                qp.setBrush(ink(0.08))
                qp.drawEllipse(rect)
            self.symbol(qp, name, c.x(), c.y(), 22, glyph, filled=filled)
            self.buttons.append((rect, key))

        def key_at(self, pos: Any) -> str | None:
            for rect, key in self.buttons:
                if rect.contains(QPointF(pos)):
                    return key
            return None

        def enterEvent(self, _e: Any) -> None:  # noqa: N802
            self.leave.stop()
            self.card_hide.stop()  # the pointer is on the card: it stays until you close it
            if not self.hover:
                self.hover = True
                self.kick()

        def leaveEvent(self, _e: Any) -> None:  # noqa: N802
            self.hover, self.hot = False, None
            if self.details and not self.card:
                self.leave.start()
            self.kick()

        def mouseMoveEvent(self, e: Any) -> None:  # noqa: N802
            inside = self.shape_rect().contains(QPointF(e.position()))
            key = self.key_at(e.position()) if inside else None
            if key != self.hot:
                self.hot = key
                self.setCursor(Qt.CursorShape.PointingHandCursor if (key or inside) else Qt.CursorShape.ArrowCursor)
                self.update()
            hot_row = next((a.get("id") for r, a in self.rows if r.contains(QPointF(e.position()))), None) \
                if self.mode() == "live" and inside else None
            if hot_row != self.hot_row:
                self.hot_row = hot_row
                self.update()
            if inside != self.hover:
                self.hover = inside
                self.kick()

        def mousePressEvent(self, e: Any) -> None:  # noqa: N802
            if not self.shape_rect().contains(QPointF(e.position())):
                return
            if self.mode() == "live":  # a row: its Helios page (Transfers, the runs, nothing for a timer)
                hit = next((a for r, a in self.rows if r.contains(QPointF(e.position()))), None)
                target = open_target(args.url, activity_action(hit) or "") if hit else None
                if target:
                    webbrowser.open(target)
                return
            key = self.key_at(e.position()) if (self.details or self.mode() == "active") else None
            if key and self.details and not self.still:
                pos = QPointF(e.position())
                rect = next((r for r, k in self.buttons if k == key and r.contains(pos)), None)
                if rect is not None:
                    self.ripples.append((QRectF(rect), QPointF(e.position()), time.monotonic()))
            if key == "stop":
                self.stop_ari()
                return
            if key is None:
                (self.close_details if self.details else self.open_details)()
                return
            if key == "brief":
                if self.brief:
                    self.open_card(self.brief, False)
                else:
                    self.fetch_brief(False)
            elif key == "brief:read":
                self.read_brief()
            elif key == "brief:done":
                self.close_details()
            elif key == "power":
                self.toggle_power()
            elif key == "game":
                self.toggle_game()
            elif key == "gameauto":
                self.toggle_game_auto()
            elif key == "clip":
                self.toggle_clip()
            elif key == "cliplink":
                self.send_link()
            elif key == "talk":
                self.talk()
            elif key.startswith(("helios:", "show:")):
                target = open_target(args.url, key)
                if target:
                    webbrowser.open(target)
                self.close_details()
            elif key.startswith("sc:"):
                self.shortcut(key[3:])
            elif key.startswith("page:"):
                self.flip(int(key[5:]) - self.page)
            elif key.startswith("media:"):
                self.media_do(key[6:])

        def wheelEvent(self, e: Any) -> None:  # noqa: N802
            """Scroll on the opened island to flip its pages (a mouse notch or a touchpad swipe, one page at a
            time)."""
            if not self.details or self.card:
                return
            now = time.monotonic()
            if now - self.wheel_at > 0.4:
                self.wheel_acc = 0.0
            self.wheel_acc += e.angleDelta().y() or -e.angleDelta().x()
            if abs(self.wheel_acc) >= 100 and now - self.wheel_at > 0.22:
                self.flip(-1 if self.wheel_acc > 0 else 1)
                self.wheel_acc, self.wheel_at = 0.0, now
            e.accept()

        def flip(self, step: int) -> None:
            n = len(self.pages())
            new = max(0, min(n - 1, self.page + step))
            if new != self.page:
                now = time.monotonic()
                self.flip_from, self.flip_dir, self.flip_t0 = self.page, 1 if new > self.page else -1, now
                self.prev_page, self.page_t0 = self.page, now
                self.page = new
                self.leave.stop()
                self.kick()

        def media_do(self, action: str) -> None:
            if self.media and action == "play_pause":  # show it at once; the next read confirms
                self.media = {**self.media, "playing": not self.media.get("playing"),
                              "paused": bool(self.media.get("playing")),
                              "pos": position_now(self.media.get("pos"), self.media.get("end"),
                                                  self.media.get("updated"), bool(self.media.get("playing"))),
                              "updated": time.time()}
                self.update()

            def go() -> None:
                live.media.control(action)
                time.sleep(0.35)
                live.poke("media")
            threading.Thread(target=go, daemon=True).start()

        def toggle_hidden(self) -> None:
            """Ctrl+Alt+D: the island goes away (nothing runs while it's hidden) or comes back."""
            if self.isVisible():
                self.close_details()
                self.hide()
            else:
                self.show()
                self.place()
            self.kick()

        def stop_ari(self) -> None:
            """Stop: Ari goes quiet at once and the answer it was working on is dropped."""
            job = self.ari.think_job if self.ari.phase in ("thinking", "working") else None
            self.ari.phase, self.ari.text = "idle", ""
            self.kick()

            def go() -> None:
                try:
                    api.call("POST", "/ari/stop", {"job": job or ""})
                except _API_ERRORS:  # Argus out of reach: say so
                    bus.flash.emit("Stop didn't reach Argus")
            threading.Thread(target=go, daemon=True).start()

        def toggle_game(self) -> None:
            """Game mode on (Ari off, the GPU freed for the game) or off (Ari back)."""
            on = not self.ari.game
            self.ari.game = on
            self.kick()

            def go() -> None:
                try:
                    api.call("POST", "/ari/game", {"on": on, "by": "you"})
                except _API_ERRORS:
                    bus.flash.emit("Couldn't reach Argus")
            threading.Thread(target=go, daemon=True).start()

        def toggle_game_auto(self) -> None:
            auto = not self.ari.game_auto
            self.ari.game_auto = auto
            self.kick()

            def go() -> None:
                try:
                    api.call("POST", "/ari/game", {"auto": auto})
                except _API_ERRORS:
                    bus.flash.emit("Couldn't reach Argus")
            threading.Thread(target=go, daemon=True).start()

        def toggle_clip(self) -> None:
            """Clipboard sync on or off (the Send agent keeps the choice)."""
            if not self.info.clip:
                return
            on = not self.info.clip.get("enabled")
            self.info.clip = {**self.info.clip, "enabled": on}
            self.kick()

            def go() -> None:
                try:
                    local.call("POST", "/send/clip/enabled", {"enabled": on})
                except _API_ERRORS:
                    bus.flash.emit("Couldn't reach the Send agent")
            threading.Thread(target=go, daemon=True).start()

        def send_link(self) -> None:
            """The link on the clipboard goes to the phone as a notification."""
            url = self.clip_url
            self.close_details()
            if not url:
                return
            bus.flash.emit("Sending link…")

            def go() -> None:
                try:
                    local.call("POST", "/send/clip/link", {"url": url}, timeout=15)
                    bus.flash.emit("Link sent ✓")
                except urllib.error.HTTPError as e:
                    bus.flash.emit("Link not sent: sync is off" if e.code == 409
                                   else "Link not sent: phone not reachable")
                except _API_ERRORS:
                    bus.flash.emit("Couldn't reach the Send agent")
            threading.Thread(target=go, daemon=True).start()

        def toggle_power(self) -> None:
            """Ari off (no listening, quiet, answers on their way dropped) or back on."""
            on = self.ari.off
            self.ari.off = not on
            self.kick()

            def go() -> None:
                try:
                    api.call("POST", "/ari/power", {"on": on})
                except _API_ERRORS:  # Argus out of reach: say so
                    bus.flash.emit("Couldn't reach Argus")
            threading.Thread(target=go, daemon=True).start()

        def talk(self) -> None:
            def go() -> None:
                try:
                    r = api.call("POST", "/ari/wake")
                except _API_ERRORS:
                    r = {"listener": False}
                if not r.get("listener"):  # no "Hey Ari" listener on this PC: Helios's mic instead
                    webbrowser.open(f"{args.url.rstrip('/')}/helios/?app=1&mic=1#ari")
            threading.Thread(target=go, daemon=True).start()
            self.close_details()

        def shortcut(self, action: str) -> None:
            target = open_target(args.url, action)
            if target:
                webbrowser.open(target)
                self.close_details()
                return
            label = next((s["label"] for s in self.info.shortcuts if s["action"] == action), action)
            bus.flash.emit(f"{label}…")

            def go() -> None:
                try:
                    api.call("POST", "/island/run", {"action": action}, timeout=15)
                    bus.flash.emit(f"{label} ✓")
                except _API_ERRORS as e:  # shown on the island
                    bus.flash.emit(f"{label}: {str(e)[:60]}")
            threading.Thread(target=go, daemon=True).start()

    def two_lines(text: str, fm: Any, width: int) -> str:
        """The text in at most two lines; the second is cut with … when there is more."""
        words = text.split()
        first = ""
        while words and (not first or fm.horizontalAdvance(f"{first} {words[0]}") <= width):
            first = f"{first} {words.pop(0)}".strip()
        first = fm.elidedText(first, Qt.TextElideMode.ElideRight, width)  # one long word still fits its line
        if not words:
            return first
        return first + "\n" + fm.elidedText(" ".join(words), Qt.TextElideMode.ElideRight, width)

    def mouse_down() -> bool:
        if sys.platform != "win32":
            return bool(QApplication.mouseButtons() & Qt.MouseButton.LeftButton)
        import ctypes

        return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)

    def esc_down() -> bool:
        if sys.platform != "win32":
            return False
        import ctypes

        return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)

    PAD = 22  # room round a box for its shadow

    def paint_card(w: Any, radius: float = 22) -> None:
        """A box in the island's look: the surface, the lit top edge, a soft shadow (layers of black fading out)."""
        qp = QPainter(w)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QRectF(w.rect()).adjusted(PAD, PAD, -PAD, -PAD)
        qp.setPen(Qt.PenStyle.NoPen)
        for i in range(9):  # the shadow: widest and faintest first, sitting 5 px low
            grow = 17 - i * 2
            qp.setBrush(QColor(0, 0, 0, 8 + i))
            qp.drawRoundedRect(card.adjusted(-grow, -grow + 5, grow, grow + 5), radius + grow, radius + grow)
        path = QPainterPath()
        path.addRoundedRect(card, radius, radius)
        qp.setBrush(QColor(SURFACE))
        qp.drawPath(path)
        qp.setClipPath(path)
        qp.fillRect(QRectF(card.x(), card.y(), card.width(), 1), ink(0.07))
        qp.end()

    FIELD_QSS = ("QLineEdit{background:transparent;color:#ffffff;border:none;border-bottom:1px solid "
                 "rgba(255,255,255,0.26);padding:8px 4px;font-family:'Inter';font-size:16px;"
                 "selection-background-color:rgba(166,200,255,0.35)}"
                 "QLineEdit:focus{border-bottom:2px solid #a6c8ff}")

    class AskBox(QWidget):
        """Ari's task needs you: the question under the island, with a text box, choices, or Yes / No. Answering
        here is the same as in Helios or on the phone; answered elsewhere, it goes away."""

        STYLE = ("QLabel{color:#ffffff;font-family:'Inter';font-size:13px;background:transparent}"
                 "QLabel#t{font-family:'Inter SemiBold';font-size:15px}"
                 + FIELD_QSS +
                 "QPushButton{background:rgba(255,255,255,0.07);color:rgba(255,255,255,0.85);border:none;"
                 "border-radius:14px;padding:7px 16px;min-height:18px;font-family:'Inter Medium';font-size:13px}"
                 "QPushButton:hover{background:rgba(255,255,255,0.15)}"
                 "QPushButton:pressed{background:rgba(255,255,255,0.19)}"
                 "QPushButton#go{background:#a6c8ff;color:#141418;font-family:'Inter SemiBold'}"
                 "QPushButton#go:hover{background:#b4d0ff} QPushButton#go:pressed{background:#bfd7ff}"
                 "QCheckBox{color:rgba(255,255,255,0.68);font-family:'Inter';font-size:12.5px;spacing:8px}"
                 "QCheckBox::indicator{width:18px;height:18px;border-radius:6px;background:rgba(255,255,255,0.12)}"
                 "QCheckBox::indicator:checked{background:#a6c8ff}")

        def __init__(self) -> None:
            super().__init__()
            self.setObjectName("ask")
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                                | Qt.WindowType.Tool)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # round corners, nothing behind them
            self.setStyleSheet(self.STYLE)
            self.parts: dict = {}
            bus.ask.connect(self.show_ask)
            bus.answered.connect(self.answered)

        def paintEvent(self, _e: Any) -> None:  # noqa: N802 - Qt's name
            paint_card(self)

        def show_ask(self, d: dict) -> None:
            for c in self.findChildren(QWidget):
                c.deleteLater()
            if self.layout() is not None:
                QWidget().setLayout(self.layout())  # drop the old layout
            self.parts = p = ask_parts(d)
            box = QVBoxLayout(self)
            box.setContentsMargins(PAD + 20, PAD + 18, PAD + 20, PAD + 16)
            box.setSpacing(10)
            t = QLabel(p["title"])
            t.setObjectName("t")
            box.addWidget(t)
            for ln in p["lines"]:
                lab = QLabel(ln)
                lab.setWordWrap(True)
                box.addWidget(lab)
            if p["picture"]:
                pic = QLabel()
                box.addWidget(pic)
                threading.Thread(target=self.load_picture, args=(pic, p["approval"]), daemon=True).start()
            self.text = self.keep = None
            if p["choices"]:
                row = QHBoxLayout()
                for c in p["choices"]:
                    b = QPushButton(c)
                    b.clicked.connect(lambda _=False, c=c: self.send(c))
                    row.addWidget(b)
                box.addLayout(row)
            if p["answer"]:
                self.text = QLineEdit()
                self.text.setPlaceholderText("Type your answer")
                self.text.returnPressed.connect(lambda: self.send(self.text.text()))
                box.addWidget(self.text)
            if p["remember"]:
                self.keep = QCheckBox("Remember this for next time")
                box.addWidget(self.keep)
            row = QHBoxLayout()
            no = QPushButton("No" if p["confirm"] else "Skip")
            no.clicked.connect(lambda: self.send(None, yes=False))
            go = QPushButton("Yes" if p["confirm"] else "Send")
            go.setObjectName("go")
            go.clicked.connect(lambda: self.send(self.text.text() if self.text is not None else None))
            row.addStretch(1)
            row.addWidget(no)
            row.addWidget(go)
            box.addLayout(row)
            self.setFixedWidth(420 + 2 * PAD)
            self.adjustSize()
            g = QApplication.primaryScreen().geometry()
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 64 - PAD)
            self.show()

        def load_picture(self, label: Any, aid: str | None) -> None:
            try:
                img = str(api.call("GET", f"/approvals/{aid}")["payload"].get("image") or "")
                raw = base64.b64decode(img.split(",", 1)[1]) if "," in img else b""
            except (*_API_ERRORS, *_SHAPE_ERRORS):
                return
            q = QImage.fromData(raw)
            if not q.isNull():
                from PySide6.QtGui import QPixmap  # type: ignore[import-not-found]

                QTimer.singleShot(0, lambda: (label.setPixmap(QPixmap.fromImage(q).scaledToWidth(380)),
                                              self.adjustSize()))

        def send(self, text: str | None, yes: bool = True) -> None:
            p = self.parts
            body = decision(p, text, bool(self.keep and self.keep.isChecked()), yes)
            if not p["confirm"] and yes and not (text or "").strip():
                return  # Send with nothing typed: wait for an answer
            self.hide()
            threading.Thread(target=lambda: api.call("POST", f"/approvals/{p['approval']}/decide", body),
                             daemon=True).start()

        def answered(self, aid: str) -> None:
            if self.parts.get("approval") == aid:
                self.hide()

    class QuickAsk(QWidget):
        """Ctrl+Alt+Space: a box under the island to type to Ari. Enter sends it (the island shows Ari thinking and
        the answer, as when you speak), Esc or a click elsewhere closes it. What you copied is one click away."""

        STYLE = (FIELD_QSS +
                 "QPushButton{background:rgba(255,255,255,0.08);color:rgba(255,255,255,0.75);border:none;"
                 "border-radius:14px;padding:7px 14px;min-height:16px;font-family:'Inter';font-size:12px}"
                 "QPushButton:hover{background:rgba(255,255,255,0.15)}"
                 "QLabel{color:rgba(255,255,255,0.5);font-family:'Inter';font-size:11px;background:transparent}")

        def __init__(self) -> None:
            super().__init__()
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                                | Qt.WindowType.Tool)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # round corners, nothing behind them
            self.setStyleSheet(self.STYLE)
            box = QVBoxLayout(self)
            box.setContentsMargins(PAD + 24, PAD + 22, PAD + 24, PAD + 18)
            box.setSpacing(14)
            self.edit = QLineEdit()
            self.edit.setPlaceholderText("Ask Ari")
            self.edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.edit.returnPressed.connect(self.send)
            box.addWidget(self.edit)
            self.copied = QPushButton()
            self.copied.clicked.connect(self.use_copied)
            box.addWidget(self.copied, alignment=Qt.AlignmentFlag.AlignHCenter)
            self.hint = QLabel("Enter to send · Esc to close")
            self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(self.hint)
            self.setFixedWidth(400 + 2 * PAD)

        def paintEvent(self, _e: Any) -> None:  # noqa: N802 - Qt's name
            paint_card(self)

        def open(self) -> None:
            text = (QApplication.clipboard().text() or "").strip()
            self.clip = " ".join(text.split())[:900] if 0 < len(text) < 2000 else ""
            self.copied.setVisible(bool(self.clip))
            if self.clip:
                fm = QFontMetrics(self.copied.font())
                self.copied.setText(fm.elidedText(f"What you copied: “{self.clip}”", Qt.TextElideMode.ElideRight, 330))
            self.edit.clear()
            self.adjustSize()
            g = QApplication.primaryScreen().geometry()
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 46 - PAD)
            self.show()
            self.raise_()
            self.activateWindow()
            if sys.platform == "win32":  # the key press lets this window take the keyboard
                import ctypes

                ctypes.windll.user32.SetForegroundWindow(int(self.winId()))
            self.edit.setFocus()

        def use_copied(self) -> None:
            cur = self.edit.text().strip()
            self.edit.setText(f"{cur} {self.clip}".strip() if cur else self.clip)
            self.edit.setFocus()

        def send(self) -> None:
            text = self.edit.text().strip()[:1000]
            self.hide()
            if not text:
                return

            def go() -> None:
                try:
                    api.call("POST", "/ari", {"text": text, "source": "island"}, timeout=60)
                except _API_ERRORS:
                    bus.flash.emit("Couldn't reach Argus")
            threading.Thread(target=go, daemon=True).start()

        def keyPressEvent(self, e: Any) -> None:  # noqa: N802
            if e.key() == Qt.Key.Key_Escape:
                self.hide()
            else:
                super().keyPressEvent(e)

        def changeEvent(self, e: Any) -> None:  # noqa: N802 - a click elsewhere closes it
            from PySide6.QtCore import QEvent  # type: ignore[import-not-found]

            if e.type() == QEvent.Type.ActivationChange and not self.isActiveWindow() and self.isVisible():
                QTimer.singleShot(150, lambda: None if self.isActiveWindow() else self.hide())
            super().changeEvent(e)

    island = Island()
    island.asker = AskBox()  # kept alive with the island
    quick = QuickAsk()
    if args.preview and args.question:
        island.asker.show_ask({"title": "Which account should I use?", "approval": "a1",
                               "summary": ["The invoice export found two matching accounts.",
                                           "Choices: Personal, Work"],
                               "fields": ["answer", "remember"]})
        island.asker.grab()
        island.asker.grab().save(args.preview)
        return 0
    if args.preview and args.ask:
        QApplication.clipboard().setText("the router keeps dropping the 5 GHz band every evening")
        quick.open()
        quick.grab().save(args.preview)
        return 0
    if args.preview:
        island.ari.phase, island.ari.text = args.phase, args.text
        island.hover = args.hover
        if args.at:  # e.g. the afternoon greeting
            h, m = map(int, args.at.split(":"))
            island.fake_now = datetime.now().replace(hour=h, minute=m, second=0, microsecond=0).timestamp()
        if args.live:  # a frozen moment: the same clock for the text, the lines and the pulse
            island.fake_now = time.time()
            island.acts, island.transfers = live_scenario(args.live, island.fake_now)
            island.send_names = {"pc": "PC", "phone": "Phone"}
            island.still = True
            if args.live == "timerend":
                island.ended = time.monotonic() - 0.3
            if args.live == "stack":
                island.hover = True
        if args.hover and args.text.startswith("♪"):
            island.media = {"title": args.text[2:], "artist": "M83", "playing": True}
        elif args.hover and args.text == "mic":
            island.priv = {"mic": ["Discord"], "camera": []}
        elif args.text == "dots":
            island.priv = {"mic": ["Discord"], "camera": ["WindowsCamera"]}
        if args.brief and args.brief != "row":
            island.brief, island.card, island.details = ib.sample(args.brief, datetime.now()), True, True
            island.welcome = True
        if args.brief == "row":
            island.brief_row = True
        if args.details or args.brief == "row":
            island.details = True
            island.page = max(0, pages_of(island.info.widgets).index(args.page)
                              if args.page in pages_of(island.info.widgets) else 0)
            island.media = {"title": "Midnight City", "artist": "M83", "album": "Hurry Up, We're Dreaming",
                            "app": "Spotify", "playing": True, "pos": 97.0, "end": 243.0, "updated": None}
            island.hw = {"cpu": 23.0, "ram": 78.0, "ram_used": 24.9, "ram_total": 32, "disk": 93.0,
                         "disk_free": 61, "down": 2_400_000, "up": 180_000,
                         "gpu": {"util": 41.0, "mem_used": 7.4, "mem_total": 12, "mem": 62.0, "temp": 58.0}}
            island.cpu_hist = [18, 22, 19, 25, 31, 27, 24, 29, 35, 30, 26, 23, 28, 33, 38, 31, 27, 24, 21, 23]
            island.weather = {"place": "Colombo", "now": 29.4, "low": 25.1, "high": 31.2, "rain": 80,
                              "sky": "thunderstorms"}
            island.info = Info(status={"status": "ok", "jobs": {"running": 1, "queued": 2}}, waiting=3,
                               next={"label": "homelab · check", "plugin": "homelab", "workflow": "check",
                                     "next_run_at": time.time() + 1800},
                               shortcuts=[{"label": "Sort downloads", "action": "run:x"},
                                          {"label": "Work mode", "action": "routine:work mode"},
                                          {"label": "Inbox", "action": "show:inbox"},
                                          {"label": "Helios", "action": "show:map"}],
                               clip={"enabled": True, "peer": "phone"})
            island.clip_url = "https://example.com/a-link"
            if args.text == "nomusic":
                island.media = {**island.media, "playing": False}
            if args.text != "nocal":  # sample Google Calendar events (nocal: not connected, nothing extra)
                island.cal = sample_calendar(datetime.now())
            if args.flip is not None and island.page > 0:  # coming from the page before, this far in
                island.still = False
                island.flip_from, island.flip_dir, island.prev_page = island.page - 1, 1, island.page - 1
                island.flip_t0 = time.monotonic() - args.flip * im.FLIP_S
        for _ in range(3):  # lay out (the details measure themselves), then settle the size
            island.spring.w, island.spring.h = island.target()
            island.grab()
        if args.flip is not None and island.flip_from is not None:  # laying out took time: the picture is this far in
            island.flip_t0 = time.monotonic() - args.flip * im.FLIP_S
        island.grab().save(args.preview)
        if args.keys:
            print(json.dumps([k for _r, k in island.buttons]))
        return 0
    island.show()
    island.arm()  # the morning brief: the sit-down check, 05:00-12:00
    app.primaryScreen().geometryChanged.connect(lambda _g: island.place())

    def on_hotkey(name: str) -> None:
        if name == "hide":
            island.toggle_hidden()
        elif name == "ask":
            quick.hide() if quick.isVisible() else quick.open()

    bus.hotkey.connect(on_hotkey)
    bus.keys.connect(lambda keys: listen_hotkeys({k: v for k, v in keys.items() if v}, bus.hotkey.emit,
                                                 lambda n: print(f"island: the {n} key is taken by another app",
                                                                 file=sys.stderr, flush=True)))

    def first_info() -> None:
        """The island's settings once at the start (its keys); Argus may still be starting."""
        while True:
            try:
                info = fetch_info(api, local)
                if info.status is not None:
                    bus.info.emit(info)
                    bus.keys.emit(info.keys)
                    return
            except Exception:  # noqa: BLE001  # boundary: thread top level; fetch_info handles Argus being away itself
                log.warning("first look at Argus failed", exc_info=True)
            time.sleep(5)

    threading.Thread(target=first_info, daemon=True, name="island-info").start()
    threading.Thread(target=live.run, daemon=True, name="island-live").start()

    def feed() -> None:
        """Follow Ari: a long poll of the event stream (Argus answers the moment something happens, else after 20 s,
        so nothing is asked every second all day), and "I'm here" every 30 s."""
        seq, last_ping = -1, 0.0
        while True:
            t0 = time.monotonic()
            try:
                if time.monotonic() - last_ping > 30:
                    api.call("POST", "/ari/popup")
                    last_ping = time.monotonic()
                if seq < 0:
                    seq = int(api.call("GET", "/events?kinds=ari.state&limit=1&newest=true").get("seq") or 0)
                    ears = api.call("GET", "/ari/listening")  # off already? (the red dot from the start)
                    bus.events.emit([{"kind": "ari.listening", "data": ears}])
                    try:
                        bus.events.emit([{"kind": "ari.game", "data": api.call("GET", "/ari/game")}])
                    except _API_ERRORS:  # an older Argus without game mode
                        pass
                r = api.call("GET", "/events?kinds=ari.state,ari.listening,ari.game,step.running,ari.ask,activity.,"
                             f"brief.skip,approval.approved,approval.rejected,approval.expired&after={seq}&limit=200&wait=20",
                             timeout=30)
                evs = r.get("events") or []
                if evs:
                    seq = max(int(e["seq"]) for e in evs)
                    for e in evs:  # Ari's questions: the box under the island (gone once answered anywhere)
                        if e.get("kind") == "activity.changed":  # something live started, moved or ended: look
                            act_wake.set()
                        elif e.get("kind") == "activity.done":
                            bus.activity_done.emit(e.get("data") or {})
                        elif e.get("kind") == "ari.ask":
                            bus.ask.emit(e.get("data") or {})
                        elif e.get("kind") == "brief.skip":  # "Ari, skip": the greeting's card closes too
                            bus.skip.emit()
                        elif str(e.get("kind")).startswith("approval."):
                            bus.answered.emit(str((e.get("data") or {}).get("approval") or ""))
                    bus.events.emit([e for e in evs if e.get("kind") in ("ari.state", "ari.listening", "ari.game",
                                                                         "step.running")])
                elif time.monotonic() - t0 < 1:  # an older Argus that doesn't wait: don't ask in a tight loop
                    time.sleep(1.2)
            except (*_API_ERRORS, *_SHAPE_ERRORS):  # Argus restarting or out of reach: look again later
                time.sleep(4)
            except Exception:  # noqa: BLE001  # boundary: the feed thread must outlive a Qt signal or handler fault
                log.warning("Ari feed failed", exc_info=True)
                time.sleep(4)

    act_wake = threading.Event()
    act_wake.set()  # look once at the start, in case something is already going on

    def act_feed() -> None:
        """Live activities: woken by "activity.changed" on the event stream above (nothing is asked while nothing
        is live), read GET /activities; for a transfer, also Send's record of it (its devices)."""
        names: dict[str, str] = {}
        timeout: float | None = None  # None: idle, nothing shown: sleep until an event
        while True:
            act_wake.wait(timeout)  # woken by an event; else a retry after a failure, or a 30 s refresh
            act_wake.clear()
            try:
                items = api.call("GET", "/activities").get("items") or []
                moving: list[dict] = []
                if any(a.get("kind") == "transfer" for a in items):
                    names = {d["id"]: d["name"] for d in api.call("GET", "/send/devices")} or names
                    moving = api.call("GET", "/send/live")
                bus.activities.emit(list(items), list(moving), names)
                timeout = 30.0 if items else None
            except (*_API_ERRORS, *_SHAPE_ERRORS):  # an older Argus without activities, or out of reach
                timeout = 3.0  # keep what is shown and ask again soon

    threading.Thread(target=act_feed, daemon=True, name="activity-feed").start()
    threading.Thread(target=feed, daemon=True, name="ari-feed").start()
    print("Ari's island is on (top of the screen).", flush=True)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
