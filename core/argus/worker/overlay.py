"""Ari's frame, cursor and Take over button over a Windows window Ari is working in.

While Ari works in an app (`in_app`, `fill`), a soft lilac frame sits round that window with a pill on top: what
Ari is doing, and a Take over button. Ari's cursor (the same lilac pointer with an "Ari" tag as in its browser)
glides to each control before Ari uses it. Your own mouse never moves for any of this: Ari still acts through UI
Automation and window messages, and the frame and cursor never take a click (only the button does).

The drawing runs in its own small process (`python -m argus.worker.overlay`, tkinter), so a stuck window can't
stall the worker. The worker talks to it with one JSON line per command on its stdin:

    {"follow": hwnd, "label": "Ari: typing your list"}   frame that window (it follows the window as it moves)
    {"point": [x, y], "click": true}                     the cursor goes there (screen pixels), a ripple on a click
    {"hide": true}                                       frame and cursor away
and the overlay answers {"take": true} on its stdout when you press Take over. The frame only shows while the
window is on the desktop you're looking at, and the animations are off when Windows' animation effects are off.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger("argus.overlay")

LILAC = "#f8d8fe"  # Ari's colour (Material 3 tertiary container); the frame, the cursor
PLUM = "#573e5c"  # on-tertiary: the pill, the cursor's outline
KEY = "#010203"  # the see-through colour of the frame and cursor windows
PAD = 4  # the frame sits this many pixels outside the window
GLIDE_S = 0.45  # the cursor's glide, waited for before Ari acts so you see where
IDLE_HIDE_S = 4.0  # the cursor fades after this long without a new point
POINTED = ("click", "type", "select", "mouse")
LABEL_MAX = 44


def frame_rect(rect: tuple[int, int, int, int], pad: int = PAD) -> tuple[int, int, int, int]:
    """The frame's (left, top, right, bottom) round a window's screen rectangle."""
    left, top, right, bottom = rect
    return left - pad, top - pad, right + pad, bottom + pad


def pill_text(goal: str, limit: int = LABEL_MAX) -> str:
    """What the pill says: "Ari: <the goal>", cut at a word to fit."""
    g = " ".join(str(goal or "").split())
    if not g:
        return "Ari is working here"
    if len(g) > limit:
        cut = g[:limit].rsplit(" ", 1)[0] or g[:limit]
        g = cut.rstrip(",;:.") + "..."
    return f"Ari: {g}"


def glide(a: tuple[int, int], b: tuple[int, int], steps: int = 12) -> list[tuple[int, int]]:
    """Points from a to b, fast then settling (the emphasized decelerate feel); the last one is b."""
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        e = 1 - (1 - t) ** 3
        out.append((round(a[0] + (b[0] - a[0]) * e), round(a[1] + (b[1] - a[1]) * e)))
    return out


def centre(box: tuple[int, int, int, int]) -> tuple[int, int]:
    left, top, right, bottom = box
    return (left + right) // 2, (top + bottom) // 2


def encode(cmd: dict) -> str:
    return json.dumps(cmd, separators=(",", ":")) + "\n"


class NoOverlay:
    """When the overlay is off (setting show_cursor) or can't start: Ari works the same, unseen."""

    shows = False

    def follow(self, hwnd: int, label: str) -> None:
        return None

    def point(self, x: int, y: int, click: bool) -> None:
        return None

    def hide(self) -> None:
        return None

    def close(self) -> None:
        return None

    def taken(self) -> bool:
        return False


class Overlay:
    """The worker's side: starts the overlay process and sends it commands. Never raises: a broken overlay just
    stops showing."""

    shows = True

    def __init__(self, popen: Callable[..., Any] = subprocess.Popen):
        exe = sys.executable
        if exe.lower().endswith("python.exe"):
            exe = exe[: -len("python.exe")] + "pythonw.exe"  # no console window
        self.proc = popen([exe, "-m", "argus.worker.overlay"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self._taken = False
        self.alive = True
        threading.Thread(target=self._read, daemon=True, name="ari-overlay-read").start()

    def _read(self) -> None:
        try:
            for line in self.proc.stdout:
                try:
                    if json.loads(line).get("take"):
                        self._taken = True
                except ValueError:
                    continue
        except (OSError, ValueError):  # the pipe closed with the process
            pass

    def _send(self, cmd: dict) -> None:
        if not self.alive:
            return
        try:
            self.proc.stdin.write(encode(cmd))
            self.proc.stdin.flush()
        except (OSError, ValueError):  # the overlay went away: Ari carries on unseen
            self.alive = False
            log.info("Ari's overlay stopped; carrying on without it")

    def follow(self, hwnd: int, label: str) -> None:
        self._taken = False
        self._send({"follow": int(hwnd), "label": label})

    def point(self, x: int, y: int, click: bool) -> None:
        self._send({"point": [int(x), int(y)], "click": bool(click)})

    def hide(self) -> None:
        self._send({"hide": True})

    def close(self) -> None:
        self._send({"quit": True})
        try:
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        self.alive = False

    def taken(self) -> bool:
        return self._taken


def start(enabled: bool, popen: Callable[..., Any] | None = None) -> Overlay | NoOverlay:
    """The overlay when it's on and this is Windows; NoOverlay otherwise, when it can't start, or with
    ARGUS_NO_OVERLAY set (the tests)."""
    if not enabled or os.environ.get("ARGUS_NO_OVERLAY") or (popen is None and sys.platform != "win32"):
        return NoOverlay()
    try:
        return Overlay(popen) if popen is not None else Overlay()
    except OSError as e:
        log.warning("Ari's frame and cursor are off: the overlay didn't start (%s)", e)
        return NoOverlay()


def boxes_of(surface: Any) -> dict:
    """The controls' screen boxes of a UI Automation surface (directly, or under a vision surface)."""
    got = getattr(surface, "boxes", None)
    if isinstance(got, dict):
        return got
    inner = getattr(surface, "uia", None)
    got = getattr(inner, "boxes", None) if inner is not None else None
    return got if isinstance(got, dict) else {}


class Shown:
    """A surface (an app's controls) with Ari's cursor shown before each step, and Take over."""

    def __init__(self, surface: Any, overlay: Overlay | NoOverlay, sleep: Callable[[float], None] = time.sleep):
        self.__dict__["_s"], self.__dict__["_o"], self.__dict__["_sleep"] = surface, overlay, sleep

    def __getattr__(self, name: str) -> Any:
        return getattr(self.__dict__["_s"], name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self.__dict__["_s"], name, value)

    def taken(self) -> bool:
        return self.__dict__["_o"].taken()

    def act(self, step: dict) -> dict:
        s, o = self.__dict__["_s"], self.__dict__["_o"]
        if step.get("do") in POINTED and step.get("n") is not None and getattr(o, "shows", False):
            box = boxes_of(s).get(step["n"])
            if box:
                o.point(*centre(box), click=step.get("do") in ("click", "mouse"))
                self.__dict__["_sleep"](GLIDE_S)
        return s.act(step)


# ------------------------------------------------------------------ the overlay process (Windows, tkinter)


def main() -> None:  # pragma: no cover - draws on the screen
    import ctypes
    import tkinter as tk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # pixels match GetWindowRect's
    except (AttributeError, OSError):
        pass
    u = ctypes.windll.user32
    dwm = ctypes.windll.dwmapi
    cmds: queue.Queue = queue.Queue()

    def read() -> None:
        for line in sys.stdin:
            try:
                cmds.put(json.loads(line))
            except ValueError:
                continue
        cmds.put({"quit": True})  # the worker went away

    threading.Thread(target=read, daemon=True).start()

    anim = ctypes.c_int(1)
    u.SystemParametersInfoW(0x1042, 0, ctypes.byref(anim), 0)  # SPI_GETCLIENTAREAANIMATION: Windows' animation effects
    moving = bool(anim.value)

    root = tk.Tk()
    root.withdraw()

    def hwnd_of(w: Any) -> int:
        w.update_idletasks()
        return int(w.wm_frame(), 16)

    def setup(w: Any, through: bool) -> None:
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        h = hwnd_of(w)
        ex = u.GetWindowLongW(h, -20) | 0x80 | 0x08000000  # WS_EX_TOOLWINDOW (no taskbar) | WS_EX_NOACTIVATE
        if through:
            ex |= 0x80000 | 0x20  # WS_EX_LAYERED | WS_EX_TRANSPARENT: clicks go to the window underneath
        u.SetWindowLongW(h, -20, ex)
        try:
            from pyvda import AppView

            AppView(h).pin()  # on every virtual desktop, like the window it follows can be
        except Exception:  # noqa: BLE001 - no pyvda (Ari's child session has no desktops to follow)
            pass

    frame = tk.Toplevel(root, bg=KEY)
    frame.attributes("-transparentcolor", KEY)
    canvas = tk.Canvas(frame, bg=KEY, highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    setup(frame, through=True)

    pill = tk.Toplevel(root, bg=PLUM)
    label = tk.Label(pill, text="", bg=PLUM, fg=LILAC, font=("Segoe UI", 10), padx=12, pady=5)
    label.pack(side="left")
    taken = {"sent": False}

    def take() -> None:
        if not taken["sent"]:
            taken["sent"] = True
            sys.stdout.write(encode({"take": True}))
            sys.stdout.flush()
            label.config(text="Stopping, it's yours")

    button = tk.Button(pill, text="Take over", command=take, bg=LILAC, fg=PLUM, activebackground="#ffffff",
                       activeforeground=PLUM, relief="flat", bd=0, font=("Segoe UI Semibold", 10), padx=12, pady=3,
                       cursor="hand2")
    button.pack(side="left", padx=(0, 6), pady=4)
    setup(pill, through=False)
    try:
        corner = ctypes.c_int(2)  # DWMWCP_ROUND: Windows 11 rounds the pill
        dwm.DwmSetWindowAttribute(hwnd_of(pill), 33, ctypes.byref(corner), ctypes.sizeof(corner))
    except OSError:
        pass

    cur = tk.Toplevel(root, bg=KEY)
    cur.attributes("-transparentcolor", KEY)
    cc = tk.Canvas(cur, width=70, height=48, bg=KEY, highlightthickness=0)
    cc.pack()
    cc.create_polygon(2, 2, 2, 19, 7, 14.5, 10.5, 22, 13.5, 20.6, 10, 13.4, 17, 13.4, fill=LILAC, outline=PLUM, width=2)
    cc.create_oval(16, 18, 32, 34, fill=PLUM, outline=PLUM)
    cc.create_oval(34, 18, 50, 34, fill=PLUM, outline=PLUM)
    cc.create_rectangle(24, 18, 42, 34, fill=PLUM, outline=PLUM)
    cc.create_text(33, 26, text="Ari", fill=LILAC, font=("Segoe UI Semibold", 9))
    ring = cc.create_oval(0, 0, 0, 0, outline="#8a5a92", width=2)
    setup(cur, through=True)
    for w in (frame, pill, cur):
        w.withdraw()

    state: dict[str, Any] = {"hwnd": 0, "at": None, "path": [], "last": 0.0, "ripple": 0}

    def on_this_desktop(h: int) -> bool:
        try:
            from pyvda import AppView

            return bool(AppView(h).is_on_current_desktop())
        except Exception:  # noqa: BLE001 - no pyvda, or Ari's child session: one desktop
            return True

    def window_rect(h: int) -> tuple[int, int, int, int] | None:
        if not u.IsWindow(h) or not u.IsWindowVisible(h) or u.IsIconic(h) or not on_this_desktop(h):
            return None
        r = (ctypes.c_long * 4)()
        if not u.GetWindowRect(h, r):
            return None
        return r[0], r[1], r[2], r[3]

    def round_rect(c: Any, x1: int, y1: int, x2: int, y2: int, r: int) -> None:
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
               x1, y2 - r, x1, y1 + r, x1, y1]
        c.create_polygon(pts, smooth=True, outline=LILAC, fill=KEY, width=2)

    def place() -> None:
        h = state["hwnd"]
        rect = window_rect(h) if h else None
        if rect is None:
            for w in (frame, pill):
                w.withdraw()
            return
        left, top, right, bottom = frame_rect(rect)
        w_, h_ = max(right - left, 10), max(bottom - top, 10)
        frame.geometry(f"{w_}x{h_}+{left}+{top}")
        canvas.delete("all")
        round_rect(canvas, 1, 1, w_ - 2, h_ - 2, 14)
        frame.deiconify()
        pill.update_idletasks()
        pw, ph = pill.winfo_reqwidth(), pill.winfo_reqheight()
        py = top - ph - 6 if top - ph - 6 > 0 else top + 10
        pill.geometry(f"+{left + (w_ - pw) // 2}+{py}")
        pill.deiconify()

    def tick() -> None:
        try:
            while True:
                c = cmds.get_nowait()
                if c.get("quit"):
                    root.destroy()
                    return
                if c.get("hide"):
                    state["hwnd"] = 0
                    cur.withdraw()
                if "follow" in c:
                    state["hwnd"] = int(c["follow"])
                    taken["sent"] = False
                    label.config(text=str(c.get("label") or "Ari is working here"))
                if "point" in c:
                    x, y = c["point"]
                    start_at = state["at"] or (x - 60, y + 40)
                    state["path"] = glide(start_at, (x, y)) if moving else [(x, y)]
                    state["click"] = bool(c.get("click"))
                    state["last"] = time.monotonic()
        except queue.Empty:
            pass
        place()
        if state["path"]:
            x, y = state["path"].pop(0)
            state["at"] = (x, y)
            cur.geometry(f"+{x - 2}+{y - 2}")
            cur.deiconify()
            if not state["path"] and state.get("click"):
                state["ripple"] = 8 if moving else 0
        if state["ripple"]:
            r = 3 + (8 - state["ripple"]) * 2
            cc.coords(ring, 2 - r, 2 - r, 2 + r, 2 + r)
            state["ripple"] -= 1
            if not state["ripple"]:
                cc.coords(ring, 0, 0, 0, 0)
        if state["at"] and time.monotonic() - state["last"] > IDLE_HIDE_S:
            cur.withdraw()
            state["at"] = None
        root.after(35, tick)

    root.after(35, tick)
    root.mainloop()


if __name__ == "__main__":  # pragma: no cover
    main()
