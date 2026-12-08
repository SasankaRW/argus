"""The Ari pill and the PC's popup: Argus says what Ari is doing (event ari.state) from every surface."""

from __future__ import annotations

from argus.ari.ari_popup import (
    MAX_H,
    AriState,
    Spring,
    W,
    island_shape,
    next_schedule,
    open_target,
    outline,
    placement,
    target_size,
)
from argus.worker import Worker
from fakes import FakeOllama
from test_ask import make
from test_worker import Server, client, wait_for


def states(cl) -> list[tuple[str, str]]:
    evs = cl.get("/events?kinds=ari.state&limit=100")["events"]
    return [(e["data"]["phase"], e["data"]["text"]) for e in evs]


def test_the_island_helpers():
    assert placement(0, 0, 1920)[1] == 0 and placement(0, 0, 1920)[2] == W  # centred, touching the top edge
    assert placement(0, 0, 1920)[0] == (1920 - W) // 2
    # joined, the outline starts and ends on the screen's edge (y = 0) and stays within PAD of its width
    pts = outline(100, 36, False)
    assert abs(pts[0][2]) < 1e-9 and abs(pts[-1][2]) < 1e-9
    assert all(-1e-9 <= c[1] <= 120 + 1e-9 for c in pts)
    sp = Spring(96, 8)
    frames = 0
    while sp.step(300, 36, 1 / 60):
        frames += 1
    assert (sp.w, sp.h) == (300, 36) and 10 < frames < 120  # settles in well under two seconds
    st = AriState()
    assert st.apply([{"kind": "ari.state", "job_id": "j1", "data": {"phase": "thinking", "text": "hi"}}], 0.0)
    st.apply([{"kind": "step.running", "job_id": "j1", "step": "tool 1: search_my_files", "data": {}}], 1.0)
    assert (st.phase, st.text) == ("working", "searching your files")
    assert not st.apply([{"kind": "step.running", "job_id": "other", "step": "tool 1: x", "data": {}}], 2.0)
    st.apply([{"kind": "ari.state", "job_id": "j1", "data": {"phase": "done", "text": "Done."}}], 3.0)
    assert not st.fold_due(4.0) and st.fold_due(10.0)
    assert target_size("idle", "", False, 0) == (46, 5) and target_size("details", "", False, 999)[1] == MAX_H == 470
    assert next_schedule([{"enabled": True, "next_run_at": 9}, {"enabled": True, "next_run_at": 5},
                          {"enabled": False, "next_run_at": 1}])["next_run_at"] == 5
    assert open_target("http://x:8600", "show:inbox") == "http://x:8600/helios/#inbox"
    assert open_target("http://x:8600", "show:map") == "http://x:8600/helios/"
    assert open_target("http://x", "url:https://github.com") == "https://github.com"
    assert open_target("http://x", "url:file:///c:/windows") is None
    assert open_target("http://x", "run:downloads-organizer:sort") is None  # Argus runs it


def test_the_talk_button_wakes_the_pcs_listener(tmp_path, monkeypatch):
    with Server(make(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        assert cl.post("/ari/wake") == {"listener": False}  # nobody listening: the island uses Helios's mic
        cl.post("/ari/listener")
        assert cl.post("/ari/wake") == {"listener": True}
        assert [e["kind"] for e in cl.get("/events?kinds=ari.wake")["events"]] == ["ari.wake"]


def test_ari_says_what_it_is_doing(tmp_path, monkeypatch):
    replies = {"qwen2.5-coder:7b": [{"reply": "I'm Ari, your assistant."}]}
    with FakeOllama(replies) as ol, Server(make(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        cl.post("/ari/state", {"phase": "listening", "by": "pc"})
        r = cl.post("/ari", {"text": "remember that the router password is on the fridge"})
        assert states(cl) == [("listening", ""), ("done", "Got it, I'll remember that.")]
        # a model's answer: thinking (with the job), then done with the reply when the job ends
        m = cl.post("/ari", {"text": "who are you?", "conv": r["conv"]})
        ev = cl.get("/events?kinds=ari.state&limit=100")["events"][-1]
        assert ev["data"]["phase"] == "thinking" and ev["job_id"] == m["job_id"]
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        assert w.run_once(wait=2)
        wait_for(lambda: states(cl)[-1][0] == "done")
        assert states(cl)[-1] == ("done", "I'm Ari, your assistant.")


def test_helios_leaves_the_pill_to_the_popup_on_its_pc(tmp_path, monkeypatch):
    with Server(make(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        assert cl.get("/ari-voice")["popup_here"] is False
        cl.post("/ari/popup")
        assert cl.get("/ari-voice")["popup_here"] is True


def test_shortcut_icons_follow_what_they_do():
    from argus.ari.ari_popup import icon_for
    assert [icon_for(a) for a in ("show:inbox", "show:map", "routine:work mode", "run:downloads-organizer:sort",
                                  "power:sleep", "power:shutdown", "url:https://x.y", "phone:ring", "odd")] == \
        ["inbox", "grid", "spark", "bolt", "moon", "power", "globe", "bell", "dot"]


def test_after_answering_the_island_shows_it_still_listens():
    from argus.ari.ari_popup import FOLLOW_S

    st = AriState()
    st.apply([{"kind": "ari.state", "data": {"phase": "done", "text": "It's 31 degrees."}}], 0.0)
    st.apply([{"kind": "ari.state", "data": {"phase": "following"}}], 1.0)
    assert st.phase == "following" and st.text == "It's 31 degrees."  # the answer stays on show
    assert not st.fold_due(1.0 + FOLLOW_S - 1) and st.fold_due(1.0 + FOLLOW_S + 1)


def test_talk_reports_the_follow_up_window_once_the_answer_is_spoken():
    import numpy as np

    from argus.voice import voice_live as vl

    said = []

    class P:
        busy, text = False, ""

        def say(self, parts):
            pass

        def pause(self):
            pass

        def resume(self):
            pass

        def stop(self):
            pass

    now = [0.0]
    talk = vl.Talk(turns=vl.Turns(), transcribe=lambda a: "Hey Ari, what time is it", wake_rest=lambda t: "what time",
                   ask=lambda q: {"reply": "Half past three."}, player=P(), report=said.append,
                   clock=lambda: now[0])
    talk._turn(np.zeros(10, np.float32))
    talk.tick()
    talk.tick()
    assert said[-1] == "following" and said.count("following") == 1
    now[0] = 1000
    talk.tick()
    assert said[-1] == "idle"


def test_the_stop_button_quietens_ari_and_drops_the_answer(tmp_path, monkeypatch):
    from argus.ari import ari_listen
    from argus.ari.ari_listen import AriClient
    from argus.ari.ari_popup import STOPPABLE

    assert "speaking" in STOPPABLE and "thinking" in STOPPABLE and "listening" not in STOPPABLE
    with Server(make(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        r = cl.post("/ari/stop", {"job": ""})
        assert r == {"ok": True, "cancelled": False}
        assert [e["kind"] for e in cl.get("/events?kinds=ari.stop")["events"]] == ["ari.stop"]
        assert states(cl)[-1][0] == "idle"  # the island and the pill go quiet too
        # a job being worked on is cancelled
        job = cl.post("/ari", {"text": "what is a mutex in one line"})["job_id"]
        assert cl.post("/ari/stop", {"job": job})["cancelled"] is True
        assert cl.get(f"/jobs/{job}")["state"] == "cancelled"

    # the listener: an answer still being waited for is dropped when Stop was pressed meanwhile
    client_ = AriClient("http://127.0.0.1:9", None, tmp_path / "conv")
    calls = []

    def fake_req(method, path, body=None, timeout=30):
        calls.append(path)
        if method == "POST":
            return b'{"conv": "c1", "job_id": "j1", "reply": null}'
        ari_listen.STOPPED_AT[0] = ari_listen.time.monotonic() + 1  # pressed while waiting
        return b'{"events": [], "turns": []}'

    client_._req = fake_req  # type: ignore[method-assign]
    out = client_.say("explain mutex")
    assert out == {"reply": "", "stopped": True}


def test_the_island_flips_pages_and_says_whats_on_hover():
    from argus.ari.ari_popup import hover_label, pages_of

    widgets = [{"id": "clock", "on": True}, {"id": "calendar", "on": True}, {"id": "media", "on": True},
               {"id": "system", "on": False}, {"id": "privacy", "on": True}]
    assert pages_of(widgets) == ["ari", "calendar", "media"]  # Ari's first, then in the order set in Helios
    song = {"title": "Midnight City", "artist": "M83", "playing": True}
    assert hover_label(False, False, {}, song) == "♪ Midnight City — M83"
    assert hover_label(False, False, {}, {**song, "playing": False}) == "Ari"  # paused: nothing to say
    assert hover_label(False, False, {"mic": ["Discord"]}, song) == "mic: Discord"  # who listens comes first
    assert hover_label(True, True, {"mic": ["Discord"]}, song) == "Ari · game mode"
    w, h = target_size("idle", "", True, 0, "♪ Midnight City — M83")
    assert h == 22 and w > 126  # wide enough for the song
    assert target_size("idle", "", True, 0) == (126, 22)


def test_the_island_keeps_its_keys(tmp_path):
    import sqlite3

    import pytest

    from argus import island

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT, created_at REAL, updated_at REAL)")
    cfg = {**island.load(conn), "shortcuts": []}
    assert cfg["keys"] == {"ask": "ctrl+alt+space", "hide": "ctrl+alt+d"}
    assert {"media", "system", "calendar", "privacy"} <= {w["id"] for w in cfg["widgets"]}
    saved = island.check({**cfg, "keys": {"ask": "Ctrl + Shift + A", "hide": ""}}, set())
    assert saved["keys"] == {"ask": "ctrl+shift+a", "hide": ""}  # "" turns that key off
    island.save(conn, saved)
    assert island.load(conn)["keys"] == saved["keys"]
    with pytest.raises(island.IslandError):
        island.check({**cfg, "keys": {"ask": "space"}}, set())  # a global key needs ctrl / alt / shift / win
    # an older island setting (no keys, no new widgets) gets them
    conn.execute("UPDATE settings SET value = ? WHERE key = 'island'",
                 ('{"widgets": [{"id": "clock", "on": true}], "shortcuts": []}',))
    old = island.load(conn)
    assert old["keys"]["ask"] == "ctrl+alt+space" and any(w["id"] == "media" for w in old["widgets"])


def test_helios_keeps_the_island_keys_and_the_weather_page(tmp_path, monkeypatch):
    with Server(make(tmp_path, monkeypatch).open()) as srv:
        cl = client(srv.url)
        cfg = cl.get("/island")
        body = {"widgets": cfg["widgets"], "shortcuts": cfg["shortcuts"]}
        cl.call("PUT", "/island", {**body, "keys": {"ask": "ctrl+alt+k", "hide": "ctrl+alt+d"}})
        assert cl.call("PUT", "/island", body)[1]["keys"]["ask"] == "ctrl+alt+k"  # a Helios that sends no keys
        assert cl.get("/island/weather") == {}  # no town set: the calendar page goes without


def test_the_island_ships_its_fonts_and_every_icon_it_names():
    import os
    import re

    import pytest

    from argus.ari import ari_popup

    for name in ari_popup.FONT_FILES:
        assert (ari_popup.FONT_DIR / name).stat().st_size > 1000
    # every icon name the island draws is in the cut-down icon font's list (scripts/island_fonts.py)
    wanted = set(ari_popup.ICON_NAMES.values())
    wanted |= set(re.findall(r'symbol\(qp, "([a-z_]+)"', open(ari_popup.__file__, encoding="utf-8").read()))
    wanted |= {"mic", "hub", "sports_esports", "power_settings_new", "play_arrow", "pause", "skip_previous",
               "skip_next"}
    root = ari_popup.FONT_DIR.parents[2]
    script = (root / "scripts" / "island_fonts.py").read_text(encoding="utf-8")
    listing = script.split("ICONS = [", 1)[1].split("]", 1)[0]
    assert wanted <= set(re.findall(r'"([a-z_]+)"', listing))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no screen needed (CI)
    qtgui = pytest.importorskip("PySide6.QtGui")
    qtwidgets = pytest.importorskip("PySide6.QtWidgets")
    app = qtwidgets.QApplication.instance() or qtwidgets.QApplication([])
    families = {f for n in ari_popup.FONT_FILES
                for i in [qtgui.QFontDatabase.addApplicationFont(str(ari_popup.FONT_DIR / n))] if i >= 0
                for f in qtgui.QFontDatabase.applicationFontFamilies(i)}
    assert {"Inter", "Inter Medium", "Inter SemiBold", "Inter Display", "Island Symbols",
            "Island Symbols Filled"} <= families
    assert app is not None


def test_the_island_floats_then_joins_the_edge():
    """Collapsed it is a pill below the screen's edge; as it grows to the hover size it joins the edge, with no jump
    between the two ways of drawing it."""
    rest, body = island_shape(46, 5)
    assert min(y for _, y in rest) >= 2.9 and body[1] >= 2.9  # floats GAP px below the edge
    joined, _ = island_shape(126, 22)
    assert min(y for _, y in joined) < 1e-6  # touches the edge
    below, _ = island_shape(126, 22 - 1e-6)
    above, _ = island_shape(126, 22 + 1e-6)
    assert max(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(below, above, strict=True)) < 0.01
    big, (x0, y0, x1, y1) = island_shape(336, 300, True)
    assert (x0, x1, y1) == (-168, 168, 300) and max(y for _, y in big) <= 300 + 1e-6


def test_the_island_shows_a_moving_file():
    from argus.ari.ari_popup import LIVE_SMALL, moving_transfer, send_device_icon, transfer_words

    a = {"offer_id": "a", "state": "done", "started": 5, "to": "pc", "label": "x", "done": 1, "total": 1}
    b = {"offer_id": "b", "state": "moving", "started": 3, "to": "calypso", "label": "3 files", "done": 41,
         "total": 100, "eta": 12.2}
    c = {**b, "offer_id": "c", "started": 4, "to": "phone", "label": "IMG_0971.jpg", "eta": 125.0}
    assert moving_transfer([a]) is None and moving_transfer([a, b, c])["offer_id"] == "c"  # the newest still moving
    assert transfer_words(b, {"calypso": "Calypso"}) == ("3 files to Calypso", "41% · 12 s left")
    assert transfer_words(c, {}) == ("IMG_0971.jpg to Phone", "41% · 2 min left")
    assert transfer_words({**b, "state": "verifying"}, {})[1] == "checking"
    assert [send_device_icon(d) for d in ("phone", "pc", "calypso", "tv")] == [
        "smartphone", "desktop_windows", "laptop_chromebook", "devices"]
    assert target_size("live", "", False, 0) == LIVE_SMALL  # at rest: the small pill


def test_the_live_pill_helpers():
    from argus.ari.ari_popup import (
        LIVE,
        LIVE_ROW,
        LIVE_SMALL,
        activity_action,
        countdown,
        elapsed_words,
        live_icon,
        live_line,
        live_scenario,
        live_tone,
        live_view,
        live_words,
        timer_pulse,
    )

    assert [countdown(s) for s in (272, 271.2, 9, 0, -3, 3905)] == ["4:32", "4:32", "0:09", "0:00", "0:00", "1:05:05"]
    assert [elapsed_words(s) for s in (3, 59.9, 60, 600, 3900)] == ["3 s", "59 s", "1 min", "10 min", "1 h 05 min"]
    now = 1000.0
    timer = {"kind": "timer", "title": "Pasta", "detail": "10 min timer", "ends_at": now + 300,
             "started_at": now - 300, "progress": None}
    assert live_words(timer, now) == ("Pasta", "10 min timer", "5:00")
    assert live_words({**timer, "ends_at": now - 1}, now)[2] == "done"
    assert live_line(timer, now) == ("drain", 0.5)
    assert live_words({"kind": "job", "title": "J", "detail": "scan", "started_at": now - 125}, now)[2] == "2 min"
    assert live_line({"kind": "job", "progress": None, "ends_at": None}, now) == ("shimmer", 0.0)
    assert live_line({"kind": "custom", "progress": 0.25}, now) == ("fill", 0.25)
    assert live_words({"kind": "custom", "title": "T", "progress": 0.25}, now)[2] == "25%"
    assert live_line({"kind": "custom", "progress": None, "ends_at": None}, now)[0] == "none"
    assert live_tone(timer, now) != live_tone({**timer, "ends_at": now + 30}, now)  # the last minute turns coral
    assert live_icon({"icon": "timer"}) == "timer" and live_icon({"icon": "nope"}) == "bolt"
    assert activity_action({"kind": "transfer"}) == "show:transfers" and activity_action({"kind": "timer"}) is None
    # ranking: a timer in its last minute first, then transfers, timers, jobs, custom; more than 4 rows are cut
    items = [{"id": "c", "kind": "custom", "started_at": 1}, {"id": "j", "kind": "job", "started_at": 2},
             {"id": "t", "kind": "timer", "started_at": 3, "ends_at": now + 900},
             {"id": "x", "kind": "transfer", "started_at": 4},
             {"id": "s", "kind": "timer", "started_at": 5, "ends_at": now + 20},
             {"id": "k", "kind": "custom", "started_at": 0}]
    rows, extra = live_view(items, now)
    assert [r["id"] for r in rows] == ["s", "x", "t", "j"] and extra == 5
    assert live_view(items[:1], now)[1] == 0
    assert target_size("live", "", False, 0, "", 4) == LIVE_SMALL  # not hovered: the small pill
    assert target_size("live", "", True, 0, "", 1) == LIVE
    assert target_size("live", "", True, 0, "", 3) == (LIVE[0], 12 + 3 * LIVE_ROW)
    assert target_size("live", "", True, 0, "", 9)[1] == 12 + 4 * LIVE_ROW  # at most four rows
    assert timer_pulse(10.0, 10.0) == 1.0 and 0 < timer_pulse(10.6, 10.0) < 1 and timer_pulse(12, 10) == 0.0
    assert timer_pulse(5, None) == 0.0 and timer_pulse(9, 10.0) == 0.0
    for name in ("timer", "soon", "timerend", "job", "custom", "transfer", "stack", "plus"):
        acts, _ = live_scenario(name, now)  # every preview scenario is well-formed
        assert acts and all({"id", "kind", "title", "detail", "icon"} <= set(a) for a in acts)


def test_the_island_draws_a_page_mid_flip(tmp_path):
    """Flipping draws the page leaving and the page arriving; the picture is made without a screen."""
    import os
    import subprocess
    import sys

    import pytest

    pytest.importorskip("PySide6.QtWidgets")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    for page, flip in (("system", "0.3"), ("calendar", "1"), ("ari", None), ("media", "0.1")):  # media: leaves ari
        out = tmp_path / f"{page}.png"
        cmd = [sys.executable, "-m", "argus.ari.ari_popup", "--preview", str(out), "--details", "--page", page,
               "--url", "http://127.0.0.1:9"] + (["--flip", flip] if flip else [])
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr[-800:]
        assert out.stat().st_size > 2000


def test_the_start_page_shows_whats_playing_only_while_it_plays(tmp_path):
    import json
    import os
    import subprocess
    import sys

    import pytest

    pytest.importorskip("PySide6.QtWidgets")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}

    def keys(*extra):
        cmd = [sys.executable, "-m", "argus.ari.ari_popup", "--preview", str(tmp_path / "a.png"), "--details",
               "--page", "ari", "--keys", "--url", "http://127.0.0.1:9", *extra]
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr[-800:]
        return json.loads(r.stdout.strip().splitlines()[-1])

    playing, quiet = keys(), keys("--text", "nomusic")
    assert playing.count("page:1") == 2  # the strip (opens the music page) and its page dot
    assert quiet.count("page:1") == 1  # nothing playing: only the dot
    for k in ("talk", "game", "power", "clip", "gameauto", "show:inbox", "cliplink", "helios:#ari"):
        assert k in playing
