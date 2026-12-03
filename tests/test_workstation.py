"""Ari's Workstation (P7 part 1): Ari's own virtual desktop. A fake Windows here: windows, desktops, the keyboard."""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from argus.config import load_config
from argus.plugins import PluginHost
from argus.worker.think import straight_to

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("t_workstation", ROOT / "plugins" / "workstation" / "plugin.py")
ws = importlib.util.module_from_spec(spec)
sys.modules["t_workstation"] = ws  # as the worker loads it (its dataclass needs it)
spec.loader.exec_module(ws)

NEVER = ["directfn", "1password"]


@pytest.fixture(autouse=True)
def no_real_browser(monkeypatch):
    """On the PC Playwright is installed: without this, a test would start the real Chrome (and time out)."""
    monkeypatch.setattr(ws, "have_playwright", lambda: False)


class FakeDesk:
    """Two desktops ("you" and Ari's, made on first use), windows on them, and which one has the keyboard."""

    def __init__(self, wins: list[tuple[int, str, str, str]]):
        self.wins = {h: ws.Win(h, title, exe) for h, title, exe, _ in wins}
        self.on = {h: d for h, _, _, d in wins}
        self.fg = wins[0][0] if wins else 0
        self.made = False
        self.launched: list[list[str]] = []
        self.opens: list[tuple[int, str, str]] = []  # what a launch makes appear (and grab the keyboard)
        self.renames: dict[int, str] = {}  # titles that change after a while (a page loading)

    def windows(self):
        for h, t in list(self.renames.items()):
            if h in self.wins:
                self.wins[h].title = t
        return list(self.wins.values())

    def foreground(self):
        return self.fg

    def current(self):
        return "you"

    def workstation(self):
        self.made = True
        return "ari"

    def desktop_of(self, h):
        return self.on.get(h)

    def move(self, h, d):
        self.on[h] = d

    def show_quietly(self, h):
        pass

    def bring_front(self, h):
        self.fg = h

    def launch(self, argv):
        self.launched.append(argv)
        for h, title, exe in self.opens:
            self.wins[h] = ws.Win(h, title, exe)
            self.on[h] = "you"  # new windows open where you are
            self.fg = h  # and take the keyboard


def ctx(desk, inp=None, store=None, **config):
    st = dict(store or {})
    return SimpleNamespace(
        input=inp or {}, desk=desk, dry_run=False, log=logging.getLogger("t_workstation"),
        config={"never_touch": NEVER, "browser": "chrome", **config},
        store=SimpleNamespace(get=lambda k, d=None: st.get(k, d), set=lambda k, v: st.__setitem__(k, v), data=st),
        step=lambda name, fn, *a, **k: fn(*a, **k))


def instant(monkeypatch):
    t = [0.0]
    monkeypatch.setattr(ws.time, "monotonic", lambda: t[0])
    monkeypatch.setattr(ws.time, "sleep", lambda s: t.__setitem__(0, t[0] + s))


def test_a_search_opens_on_the_workstation_and_you_keep_the_keyboard(monkeypatch):
    instant(monkeypatch)
    monkeypatch.setattr(ws, "browser_exe", lambda which: r"C:\Chrome\chrome.exe")
    d = FakeDesk([(1, "report.docx - Word", "winword", "you")])
    d.opens = [(9, "New Tab - Google Chrome", "chrome")]
    d.renames = {9: "cheap flights bangkok - Google Search - Google Chrome"}
    c = ctx(d, {"query": "cheap flights Bangkok"})
    out = ws.search(c)
    assert out["done"] and out["on"] == ws.NAME and "Google Search" in out["window"]
    assert d.on[9] == "ari" and d.fg == 1  # on Ari's desktop; your Word still has the keyboard
    argv = d.launched[0]
    assert "--new-window" in argv and any(a.startswith("--user-data-dir=") and "Argus" in a for a in argv)
    assert argv[-1] == "https://www.google.com/search?q=cheap+flights+Bangkok"
    assert c.store.data["last"]["hwnd"] == 9


def test_the_result_is_checked(monkeypatch):
    instant(monkeypatch)
    d = FakeDesk([(9, "Oops - Google Chrome", "chrome", "ari")])
    assert ws.settled(d, 9, ["flights"]) == {"ok": False, "title": "Oops - Google Chrome",
                                             "why": "the page shows 'Oops - Google Chrome'"}
    d.on[9] = "you"
    assert ws.settled(d, 9, [])["why"] == "it isn't on the Workstation"
    assert ws.settled(d, 7, [])["why"] == "the window closed"


def test_move_that_window_to_me_and_take_this():
    d = FakeDesk([(1, "inbox - Outlook", "outlook", "you"), (9, "flights - Google Chrome", "chrome", "ari"),
                  (5, "Spotify Premium", "spotify", "ari")])
    c = ctx(d, {}, store={"last": {"hwnd": 9}})
    out = ws.give(c)  # "move that window to me": the one Ari last worked in
    assert out["done"] and d.on[9] == "you" and d.fg == 9
    assert ws.give(ctx(d, {"name": "spotify"}))["done"] and d.on[5] == "you"
    d.fg = 1
    c2 = ctx(d, {})
    out = ws.take(c2)  # "take this": the window in front
    assert out["done"] and d.on[1] == "ari" and c2.store.data["last"]["hwnd"] == 1


def test_office_and_password_windows_are_never_touched():
    d = FakeDesk([(3, "DirectFN Pro - Market Watch", "directfn", "you"), (4, "1Password", "1password", "you")])
    d.fg = 3
    assert not ws.take(ctx(d, {}))["done"] and d.on[3] == "you"
    assert not ws.take(ctx(d, {"name": "directfn"}))["done"]
    assert not ws.give(ctx(d, {"name": "1password"}))["done"]
    assert ws.open_app(ctx(d, {"name": "DirectFN"}))["problem"] == "I don't work in DirectFN"


def test_an_app_already_open_on_your_desktop_stays_yours(monkeypatch):
    instant(monkeypatch)
    d = FakeDesk([(5, "Spotify Premium", "spotify", "you")])
    out = ws.open_app(ctx(d, {"name": "spotify"}))
    assert not out["done"] and "take this" in out["problem"] and d.on[5] == "you"
    d2 = FakeDesk([(1, "notes - Notepad", "notepad", "you")])
    d2.opens = [(8, "Calculator", "calculatorapp")]
    c = ctx(d2, {"name": "calculator"})
    c.find_app = lambda name: {"name": "Calculator", "id": "Microsoft.WindowsCalculator!App"}
    out = ws.open_app(c)
    assert out["done"] and d2.on[8] == "ari" and d2.fg == 1
    assert d2.launched == [["explorer.exe", "shell:AppsFolder\\Microsoft.WindowsCalculator!App"]]


def test_what_is_on_the_workstation():
    d = FakeDesk([(1, "Word", "winword", "you"), (9, "flights - Google Chrome", "chrome", "ari")])
    assert ws.status(ctx(d))["windows"] == ["flights - Google Chrome"]


def test_web_addresses():
    assert ws.page_url("example.com/a") == "https://example.com/a"
    assert ws.page_url("https://x.org") == "https://x.org"
    with pytest.raises(Exception, match="isn't a web address"):
        ws.page_url("cat videos")
    assert ws.search_words("is it a cat or a dog") == ["cat", "dog"]


@pytest.mark.parametrize("said,tool,args", [
    ("move that window to me", "move_window_to_me", {}),
    ("Hey Ari, give me that", "move_window_to_me", {}),
    ("move the spotify window to me", "move_window_to_me", {"name": "spotify"}),
    ("take this", "take_window", {}),
    ("take the chrome window", "take_window", {"name": "chrome"}),
    ("google cheap flights to Bangkok", "search_in_browser", {"query": "cheap flights to Bangkok"}),
    ("search for laptops in the browser", "search_in_browser", {"query": "laptops"}),
])
def test_said_plainly_goes_straight_to_the_tool(said, tool, args):
    tools = {t: {} for t in ("move_window_to_me", "take_window", "search_in_browser", "web_search", "open_app")}
    assert straight_to(tools, said) == (tool, args)


WS_TOOLS = ("move_window_to_me", "take_window", "search_in_browser", "web_search", "open_app", "do_in_browser",
            "open_on_workstation", "switch_to_window")


@pytest.mark.parametrize("said,tool,args", [
    # what you said on 9 Oct (from logs/ari.log), and the like
    ("Take this screen", "take_window", {}),
    ("Take the Spotify screen", "take_window", {"name": "spotify"}),
    ("Take the Chrome window to your workstation", "take_window", {"name": "chrome"}),
    ("Can you bring Claude to this workstation", "move_window_to_me", {"name": "claude"}),
    ("Now move it to this workstation", "move_window_to_me", {}),
    ("bring the claude window to my desktop", "move_window_to_me", {"name": "claude"}),
    ("take the claude window off my screen", "take_window", {"name": "claude"}),
    ("send spotify to your desktop", "take_window", {"name": "spotify"}),
    ("bring me the vs code window", "move_window_to_me", {"name": "vs code"}),
    ("put this on your desktop", "take_window", {}),
    ("Can you open Chrome and check for my emails", "do_in_browser",
     {"goal": "check for my emails", "url": "https://mail.google.com/"}),
    ("open the browser and find the opening hours of Keells", "do_in_browser",
     {"goal": "find the opening hours of Keells"}),
    ("open notepad on your workstation", "open_on_workstation", {"name": "notepad"}),
    ("open spotify", "open_app", {"name": "spotify"}),  # plain "open X": on your desktop, as before
])
def test_moving_windows_and_browser_tasks_said_loosely(said, tool, args):
    assert straight_to({t: {} for t in WS_TOOLS}, said) == (tool, args)


@pytest.mark.parametrize("said", ["take a note", "take me to the settings", "bring up my calendar", "get the weather",
                                  "give me a joke", "send the report to Kaancha", "put on some music",
                                  "take a screenshot", "take the bins out", "move the chrome window"])
def test_not_a_window_move(said):
    got = straight_to({t: {} for t in WS_TOOLS}, said)
    assert got is None or got[0] not in ("take_window", "move_window_to_me"), got


def test_argus_own_island_is_never_taken_and_app_nicknames_work():
    d = FakeDesk([(2, "Ari", "pythonw", "you"), (3, "main.py - Visual Studio Code", "code", "you")])
    d.fg = 2
    assert not ws.take(ctx(d, {}))["done"] and d.on[2] == "you"  # the island in front: not moved
    assert ws.take(ctx(d, {"name": "vs code"}))["done"] and d.on[3] == "ari"


def test_search_for_alone_is_still_a_question():
    tools = {t: {} for t in ("search_in_browser", "web_search")}
    assert straight_to(tools, "search for the latest python release") is None


def test_the_manifest_loads(tmp_path):
    (tmp_path / "argus.yaml").write_text(f"plugins:\n  dirs: ['{(ROOT / 'plugins').as_posix()}']\n")
    host = PluginHost(load_config(tmp_path / "argus.yaml"))
    host.load()
    assert not host.errors, host.errors
    m = host.plugins["workstation"].manifest
    assert {t.name for t in m.ari.tools} == {"search_in_browser", "browse_on_workstation", "open_on_workstation",
                                            "move_window_to_me", "take_window", "workstation_windows",
                                            "do_in_browser", "play_on_spotify", "do_in_app", "fill_form",
                                            "do_in_my_chrome"}
    assert m.job_needs() == ["workstation"]  # the desktop worker, or the worker in Ari's child session


# ---- "play X on Spotify": the Spotify app first (you're signed in there), Ari's browser only without the app

def test_spotify_is_played_in_the_app(monkeypatch):
    seen = {}

    def fake_in_app(c):
        seen.update(c.input)
        return {"done": True, "window": "Spotify Premium"}

    monkeypatch.setattr(ws, "in_app", fake_in_app)
    c = ctx(FakeDesk([]), {"query": "Famous by Kanye West"})
    c.find_app = lambda name: {"name": "Spotify", "id": "SpotifyAB.SpotifyMusic_x!Spotify"}
    out = ws.spotify(c)
    assert out["done"] and out["in"] == "the Spotify app"
    assert seen["app"] == "Spotify" and "Famous by Kanye West" in seen["goal"]


def test_spotify_in_the_app_that_fails_says_why_and_does_not_open_the_web_player(monkeypatch):
    monkeypatch.setattr(ws, "in_app", lambda c: {"done": False, "problem": "I couldn't find the Search box"})
    monkeypatch.setattr(ws, "browser_for", lambda *a, **k: pytest.fail("the web player must not open"))
    c = ctx(FakeDesk([]), {"query": "Famous"})
    c.find_app = lambda name: {"name": "Spotify", "id": "x"}
    out = ws.spotify(c)
    assert not out["done"] and "Search box" in out["problem"]


def test_spotify_without_the_app_uses_the_web_player(monkeypatch):
    class Stop(Exception):
        pass

    def web(*a, **k):
        raise Stop

    monkeypatch.setattr(ws, "browser_for", web)
    c = ctx(FakeDesk([]), {"query": "Famous"})
    c.find_app = lambda name: None
    with pytest.raises(Stop):
        ws.spotify(c)
    c2 = ctx(FakeDesk([]), {"query": "Famous"}, spotify="web")  # set to the web player: the app isn't even looked for
    c2.find_app = lambda name: pytest.fail("not looked for")
    with pytest.raises(Stop):
        ws.spotify(c2)


# ---- an app that lists its controls only after the first look (Spotify, Discord, VS Code: Chromium)

class LateUia:
    def __init__(self, counts, unnamed=False):
        self.counts = list(counts)
        self.looks = 0
        self.unnamed = unnamed

    def snapshot(self):
        self.looks += 1
        n = self.counts.pop(0) if len(self.counts) > 1 else self.counts[0]
        return {"items": [{"n": i, "name": "" if self.unnamed else f"button {i}"} for i in range(n)]}


def test_an_app_that_lists_its_controls_late_is_looked_at_again(monkeypatch):
    u = LateUia([0, 1, 12])
    monkeypatch.setattr(ws, "surface_for", lambda c, h: u)
    c = ctx(FakeDesk([]))
    c.sleep = lambda s: None
    assert ws.pick_surface(c, 5) is u and u.looks == 3  # the third look had its controls: no picture needed


def test_an_app_with_no_controls_goes_to_the_picture_after_four_looks(monkeypatch):
    u = LateUia([0])
    monkeypatch.setattr(ws, "surface_for", lambda c, h: u)
    c = ctx(FakeDesk([]))
    c.sleep = lambda s: None
    made = []
    c.vision_for = lambda hwnd, uia: made.append((hwnd, uia)) or "pictured"
    assert ws.pick_surface(c, 5) == "pictured" and u.looks == 4 and made == [(5, u)]


def test_mostly_nameless_controls_or_always_look_go_to_the_picture(monkeypatch):
    for u, cfg in ((LateUia([12], unnamed=True), {}), (LateUia([12]), {"always_look": True})):
        monkeypatch.setattr(ws, "surface_for", lambda c, h, u=u: u)
        c = ctx(FakeDesk([]))
        c.config = cfg
        c.vision_for = lambda hwnd, uia: "pictured"
        assert ws.pick_surface(c, 5) == "pictured"


def test_spotify_open_on_your_desktop_is_brought_over_and_played(monkeypatch):
    monkeypatch.setattr(ws, "in_app", lambda c: {"done": True})
    d = FakeDesk([(5, "Spotify Premium", "spotify", "you")])
    c = ctx(d, {"query": "Famous by Kanye West"})
    c.find_app = lambda name: pytest.fail("the open window is enough")
    out = ws.spotify(c)
    assert out["done"] and d.on[5] == "ari"


def test_spotify_questions_to_you_run_inside_a_real_step(monkeypatch):
    steps = []

    def fake_in_app(c):  # what run_task does when Ari has to ask you: a step of the job itself
        c.step("spotify ask 1", lambda: "asked")
        return {"done": True}

    monkeypatch.setattr(ws, "in_app", fake_in_app)
    d = FakeDesk([(5, "Spotify Premium", "spotify", "ari")])
    c = ctx(d, {"query": "Famous"})
    c.step = lambda name, fn, *a, **k: (steps.append(name), fn(*a, **k))[1]
    assert ws.spotify(c)["done"] and "spotify ask 1" in steps


# ---- Ari's Workstation as its own Windows session (ari.workstation: child)

def test_workstation_jobs_go_to_the_child_session_while_its_worker_is_online():
    from argus.tools import Tools

    class Reg:
        def __init__(self, workers):
            self.w = workers

        async def workers(self):
            return self.w

    t = Tools.__new__(Tools)
    from argus.plugins import Manifest, Plugin, PluginHost

    host = PluginHost(None)  # type: ignore[arg-type]
    for pid, caps in (("workstation", {"needs_child_session": True}), ("pc-apps", {})):
        m = Manifest.model_validate({"id": pid, "name": pid, "version": "1", "kind": "workflow",
                                     "argus_api": ">=1.0 <2.0", "permissions": {}, "capabilities": caps,
                                     "ari": {"tools": [{"name": "do_it", "description": "does it", "workflow": "w"}]}})
        host.plugins[pid] = Plugin(manifest=m, path=Path("."), live=True, config={})
    t.argus = type("A", (), {"registry": Reg([{"state": "online", "capabilities": ["workstation", "childsession"]}]),
                             "plugin_host": host})()
    assert asyncio.run(t.needs_now(["workstation"], "workstation")) == ["childsession", "workstation"]
    assert asyncio.run(t.needs_now(["desktop", "session"], "pc-apps")) == ["desktop", "session"]  # your desktop
    assert asyncio.run(t.needs_now(["workstation"], "pc-apps")) == ["workstation"]  # not declared: stays put
    assert asyncio.run(t.needs_now(["workstation"])) == ["workstation"]
    t.argus.registry = Reg([{"state": "offline", "capabilities": ["workstation", "childsession"]}])
    assert asyncio.run(t.needs_now(["workstation"], "workstation")) == ["workstation"]  # it's away: the virtual desktop


def test_in_the_child_session_the_mouse_needs_no_trip_to_another_desktop():
    did = []
    desk = SimpleNamespace(single=True, bring_front=lambda h: did.append(("front", h)),
                           go=lambda d: did.append(("go", d)), current=lambda: "x", workstation=lambda: "y")
    ws.mouse_around(desk, 42, sleep=lambda s: None)(lambda: did.append("click"))
    assert did == [("front", 42), "click"]  # no going over and back
