"""Ari's frame, cursor and Take over button over the window Ari works in (argus/worker/overlay.py): the geometry,
the worker's side of the pipe, and the surface wrapper. The drawing itself needs a screen."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

from argus.worker import overlay as ov


def test_frame_sits_just_outside_the_window():
    assert ov.frame_rect((100, 50, 900, 650)) == (96, 46, 904, 654)


def test_pill_text_says_what_ari_does_and_cuts_long_goals_at_a_word():
    assert ov.pill_text("type my shopping list") == "Ari: type my shopping list"
    long = ov.pill_text("fill in the delivery address and the phone number on this form please")
    assert long.startswith("Ari: fill in the delivery address") and long.endswith("...")
    assert len(long) <= len("Ari: ") + ov.LABEL_MAX + 3
    assert ov.pill_text("  ") == "Ari is working here"


def test_glide_ends_on_the_target_and_slows_down():
    pts = ov.glide((0, 0), (120, 0), steps=6)
    assert pts[-1] == (120, 0) and len(pts) == 6
    gaps = [b[0] - a[0] for a, b in zip([(0, 0)] + pts, pts, strict=False)]
    assert gaps == sorted(gaps, reverse=True)  # fast first, then settling


class FakeProc:
    def __init__(self, out: str = ""):
        self.stdin = io.StringIO()
        self.stdout = io.StringIO(out)
        self.argv = None


def fake_popen(out: str = ""):
    made = {}

    def popen(argv, **kw):
        made["proc"] = p = FakeProc(out)
        p.argv = argv
        return p

    return popen, made


def test_the_overlay_gets_one_json_line_per_command():
    popen, made = fake_popen()
    o = ov.Overlay(popen)
    o.follow(42, "Ari: typing")
    o.point(10, 20, True)
    o.hide()
    lines = [json.loads(x) for x in made["proc"].stdin.getvalue().splitlines()]
    assert lines == [{"follow": 42, "label": "Ari: typing"}, {"point": [10, 20], "click": True}, {"hide": True}]
    assert made["proc"].argv[1:] == ["-m", "argus.worker.overlay"]


def test_take_over_is_read_from_the_overlay():
    popen, _ = fake_popen('{"take": true}\n')
    o = ov.Overlay(popen)
    for _ in range(100):  # the reader thread
        if o.taken():
            break
        import time

        time.sleep(0.01)
    assert o.taken()


def test_a_dead_overlay_never_breaks_the_task():
    popen, made = fake_popen()
    o = ov.Overlay(popen)
    made["proc"].stdin.close()
    o.point(1, 2, False)  # no exception
    assert o.alive is False


def test_start_is_off_in_tests_when_disabled_and_off_windows(monkeypatch):
    popen, _ = fake_popen()
    assert isinstance(ov.start(True, popen), ov.NoOverlay)  # ARGUS_NO_OVERLAY (conftest)
    monkeypatch.delenv("ARGUS_NO_OVERLAY")
    assert isinstance(ov.start(False, popen), ov.NoOverlay)
    assert isinstance(ov.start(True, popen), ov.Overlay)

    def broken(argv, **kw):
        raise OSError("no pythonw")

    assert isinstance(ov.start(True, broken), ov.NoOverlay)


class Surface:
    def __init__(self):
        self.boxes = {3: (100, 100, 200, 140)}
        self.did = []
        self.around = None

    def act(self, step):
        self.did.append(step)
        return {"ok": True}


class Spy(ov.NoOverlay):
    shows = True

    def __init__(self):
        self.points, self.take = [], False

    def point(self, x, y, click):
        self.points.append((x, y, click))

    def taken(self):
        return self.take


def test_shown_points_the_cursor_at_the_control_before_acting():
    s, o, slept = Surface(), Spy(), []
    shown = ov.Shown(s, o, sleep=slept.append)
    assert shown.act({"do": "click", "n": 3}) == {"ok": True}
    assert o.points == [(150, 120, True)] and slept == [ov.GLIDE_S] and s.did == [{"do": "click", "n": 3}]
    shown.act({"do": "type", "n": 3, "text": "milk"})
    assert o.points[-1] == (150, 120, False)
    shown.act({"do": "press", "key": "Enter"})  # no control: no cursor
    assert len(o.points) == 2


def test_shown_passes_everything_else_to_the_surface_and_reports_take_over():
    s, o = Surface(), Spy()
    shown = ov.Shown(s, o, sleep=lambda x: None)
    shown.around = "mouse"
    assert s.around == "mouse" and shown.boxes is s.boxes
    assert shown.taken() is False
    o.take = True
    assert shown.taken() is True


def test_boxes_come_from_under_a_vision_surface_too():
    inner = SimpleNamespace(boxes={1: (0, 0, 10, 10)})
    assert ov.boxes_of(SimpleNamespace(uia=inner)) == {1: (0, 0, 10, 10)}
    assert ov.boxes_of(SimpleNamespace()) == {}
