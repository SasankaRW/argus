"""Ari's note on its own day: what it did for you, what came up, what it remembered. Made from Argus's own data by
code, never from anything private, read by Life Hub over /ari/days, and optionally pushed to it by the diary plugin."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from argus.ari import ari, day_note
from conftest import run
from test_ari_think import make
from test_diary import dy  # the diary plugin, loaded once
from test_worker import Server, client

DAY = "2026-12-10"


def at(h: int, m: int = 0, day: str = DAY) -> float:
    y, mo, d = (int(x) for x in day.split("-"))
    return datetime(y, mo, d, h, m).timestamp()


def chat(c, conv, lines, when, results=None):
    """Turns ("you: ..." / "ari: ...") from `when`, a minute apart; `results`: the job result of each Ari turn."""
    results = list(results or [])
    for i, line in enumerate(lines):
        role, text = line.split(": ", 1)
        job = None
        if role == "ari" and results:
            res = results.pop(0)
            job = f"j-{conv}-{i}"
            c.execute("INSERT INTO jobs (id, plugin, workflow, input, state, priority, attempt, max_attempts, needs,"
                      " run_after, created_at, updated_at, result) VALUES (?,'ari','think','{}','succeeded',90,1,1,"
                      "'[]',?,?,?,?)", (job, when, when, when, json.dumps(res)))
        tid = ari.add_turn(c, conv, role, text, job_id=job)
        c.execute("UPDATE ari_turns SET created_at = ? WHERE id = ?", (when + 60 * i, tid))


def test_the_note_says_what_ari_did_what_came_up_and_what_it_kept(tmp_path):
    a = make(tmp_path).open()
    try:
        def seed(c):
            chat(c, "c1", ["you: open spotify", "ari: Opening Spotify.", "you: play something", "ari: Playing.",
                           "you: and the weather", "ari: Sunny."], at(10),
                 [{"used": [{"tool": "open_app", "args": {"name": "spotify"}, "result": {}}],
                   "thread": {"topic": "playing music on Spotify"}},
                  {"used": [{"tool": "open_app", "args": {}, "result": {}}, {"tool": "spotify_play", "error": "no"}],
                   "thread": {"topic": "playing music on Spotify"}},
                  {"used": [{"tool": "weather", "result": {}}], "thread": {"topic": "the weather"}}])
            chat(c, "c2", ["you: sort downloads", "ari: Shall I?"], at(15))
            c.execute("UPDATE ari_turns SET pending = ? WHERE conv = 'c2' AND role = 'ari'",
                      (json.dumps({"kind": "tool", "name": "sort_downloads", "args": {}}),))
            chat(c, "yesterday", ["you: hi", "ari: Hey"], at(22, day="2026-12-09"))  # another day
            ari.remember(c, "I moved to Kandy")
            c.execute("UPDATE ari_memory SET created_at = ?, updated_at = ?", (at(11), at(11)))
        run(a.store.write(seed))
        got = run(a.store.read(lambda c: day_note.build(c, DAY)))
        note = got["note"]
        assert got["day"] == DAY
        assert "Used open app (2 times)" in note["did"] and "Used weather" in note["did"]
        assert "Couldn't finish spotify play" in note["did"]
        assert "Asked before using sort downloads; no answer yet" in note["did"]
        assert note["talked_about"] == ["playing music on Spotify", "the weather"]
        assert note["remembered"] == ["I moved to Kandy"]
        assert note["counts"]["chats"] == 2 and note["counts"]["messages"] == 4
        assert [m["fact"] for m in got["memories"]] == ["I moved to Kandy"]
        assert set(got["memories"][0]) == {"id", "fact", "kind", "created_at"} and got["memories"][0]["kind"] == "fact"
        assert got["updated_at"] == pytest.approx(at(15, 1))
        quiet = run(a.store.read(lambda c: day_note.build(c, "2026-12-01")))
        assert quiet["updated_at"] is None and quiet["note"]["did"] == [] and quiet["memories"] == []
    finally:
        a.store.close()


def test_private_chats_leave_no_trace_in_the_note(tmp_path):
    a = make(tmp_path).open()
    try:
        def seed(c):
            chat(c, "p", ["you: read my mail", "ari: Kaancha says the invoice is 4,000 and the code is ZEBRA.",
                          "you: what's on my screen", "ari: A bank page."], at(9),
                 [{"used": [{"tool": "read_email", "private": True, "result": {"body": "invoice ZEBRA"}}],
                   "thread": {"topic": "Kaancha's invoice"}},
                  {"used": [{"tool": "look_at_screen", "result": "bank page"}], "thread": {"topic": "the screen"}}])
            chat(c, "m", ["you: how much did I spend", "ari: 40,000."], at(12),
                 [{"used": [{"tool": "my_ledger", "result": {"total": 40000}}], "thread": {"topic": "my spending"}}])
            chat(c, "ok", ["you: hi", "ari: Hello"], at(13), [{"used": [], "thread": {"topic": "saying hello"}}])
            ari.remember(c, "my card number is 4111111111111111")  # asked for by the user: kept, but not shown
            ari.remember(c, "From my diary, 9 Dec 2026: dentist on the 14th")
            ari.remember(c, "prefers tea")
            c.execute("UPDATE ari_memory SET created_at = ?, updated_at = ?", (at(14), at(14)))
        run(a.store.write(seed))
        got = run(a.store.read(lambda c: day_note.build(c, DAY, {"my_ledger"})))
        blob = json.dumps(got)
        for secret in ("ZEBRA", "invoice", "Kaancha", "bank page", "spending", "4111", "dentist", "40000",
                       "read my mail"):
            assert secret not in blob, secret
        assert "Helped with something private (nothing is kept) (2 chats)" in got["note"]["did"]
        assert got["note"]["talked_about"] == ["saying hello"]
        assert got["note"]["remembered"] == ["prefers tea"] and got["note"]["counts"]["kept_back"] == 1
        assert not any("read email" in line or "look at screen" in line for line in got["note"]["did"])
    finally:
        a.store.close()


def test_a_change_to_an_old_memory_shows_as_the_new_fact(tmp_path):
    a = make(tmp_path).open()
    try:
        def seed(c):
            ari.remember(c, "I live in Colombo")
            c.execute("UPDATE ari_memory SET created_at = ?, updated_at = ?", (at(8, day="2026-12-01"),) * 2)
            ari.remember(c, "I moved to Kandy")
            c.execute("UPDATE ari_memory SET created_at = ?, updated_at = ? WHERE fact LIKE '%Kandy'",
                      (at(18),) * 2)
        run(a.store.write(seed))
        got = run(a.store.read(lambda c: day_note.build(c, DAY)))
        assert [m["fact"] for m in got["memories"]] == ["I moved to Kandy"]
        assert run(a.store.read(lambda c: day_note.build(c, "2026-12-01")))["memories"] == []  # the old one is gone
        ev = run(a.store.read(lambda c: c.execute("SELECT kind, data FROM events WHERE kind = ?",
                                                  (ari.REPLACED,)).fetchall()))
        assert len(ev) == 1 and json.loads(ev[0][1]) == {"id": 1, "old": "I live in Colombo",
                                                         "new": "I moved to Kandy", "rule": "slot"}
        run(a.store.write(lambda c: c.execute("UPDATE events SET at = ? WHERE kind = ?", (at(18), ari.REPLACED))))
        again = run(a.store.read(lambda c: day_note.build(c, DAY)))  # the event happened that evening
        assert "Replaced: I live in Colombo -> I moved to Kandy" in again["note"]["remembered"]
    finally:
        a.store.close()


def test_the_routes_give_one_day_and_a_range(tmp_path):
    a = make(tmp_path).open()
    run(a.store.write(lambda c: chat(c, "c1", ["you: hi", "ari: Hello"], at(10),
                                     [{"used": [{"tool": "weather"}], "thread": {"topic": "the weather"}}])))
    with Server(a) as srv:
        cl = client(srv.url)
        one = cl.get(f"/ari/days/{DAY}")
        assert one["day"] == DAY and one["note"]["did"] == ["Used weather"] and one["memories"] == []
        assert set(one["note"]) == {"did", "talked_about", "remembered", "counts"} and one["updated_at"]
        listed = cl.get("/ari/days?start=2026-12-08&end=2026-12-12")
        assert [d["day"] for d in listed] == [DAY]  # days with nothing are left out
        assert cl.get("/ari/days/2026-12-02")["updated_at"] is None  # asking for one day always answers
        with pytest.raises(Exception, match="422"):
            cl.get("/ari/days/yesterday")
        with pytest.raises(Exception, match="422"):
            cl.get("/ari/days?start=2026-12-12&end=2026-12-08")
        with pytest.raises(Exception, match="422"):
            cl.get("/ari/days?start=2026-01-01&end=2026-12-08")
        assert cl.get("/ari-memory") == []  # the chat route "/ari/{conv}" didn't swallow /ari/days


# ------------------------------------------------------------------ pushing to Life Hub

def fake_ctx(status, store=None, day_note_=None):
    calls = SimpleNamespace(put=[], logs=[])

    class Http:
        def request(self, method, url, json_body=None, headers=None):
            calls.put.append((method, url))
            return status, b'{"ok": true}'

    class Store:
        def __init__(self):
            self.d = dict(store or {})

        def get(self, k, default=None):
            return self.d.get(k, default)

        def set(self, k, v):
            self.d[k] = v

    note = day_note_ or {"day": DAY, "note": {"did": ["Used weather"]}, "memories": [], "updated_at": 5.0}
    ctx = SimpleNamespace(config={"push_ari_notes": True, "lifehub_url": "http://lh"}, secrets={"LIFEHUB_API_KEY": "k"},
                          http=Http(), dry_run=False, store=Store(), step=lambda name, fn, *a: fn(*a),
                          tool=lambda name, args: note,
                          log=SimpleNamespace(info=lambda msg, **kw: calls.logs.append(msg)))
    return ctx, calls


def test_the_push_is_off_until_it_is_turned_on():
    ctx, calls = fake_ctx(200)
    ctx.config["push_ari_notes"] = False
    assert "off" in dy.ari_notes(ctx)["skipped"] and calls.put == []


def test_the_push_sends_a_changed_note_once():
    ctx, calls = fake_ctx(200)
    first = dy.ari_notes(ctx)
    assert len(first["sent"]) == 2 and all(u.startswith("http://lh/api/ari-days/2026-") for _, u in calls.put)
    assert {m for m, _ in calls.put} == {"PUT"}
    n = len(calls.put)
    assert dy.ari_notes(ctx)["sent"] == [] and len(calls.put) == n  # nothing changed: nothing sent


def test_a_life_hub_without_the_page_is_skipped_quietly_and_logged_once():
    ctx, calls = fake_ctx(404)
    r = dy.ari_notes(ctx)
    assert "no ari-days page" in r["skipped"] and r["sent"] == []
    dy.ari_notes(ctx)
    assert len(calls.logs) == 1  # said once
    ctx.http.request = lambda *a, **k: (200, b"{}")  # the page arrived
    assert dy.ari_notes(ctx)["sent"]
