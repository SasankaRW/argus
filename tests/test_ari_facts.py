"""What Ari keeps about you: facts about you (not Ari describing itself), and one memory per fact (the same fact in
newer words replaces the older one)."""

from __future__ import annotations

import time

import pytest

from argus.api.app import create_app
from argus.ari import ari
from argus.tools import ToolError
from argus.worker.think import worth_keeping
from conftest import run
from test_ari_think import make
from test_worker import Server, client

# kept on 1 Oct 2026 from a model's own description of itself
ARI_ABOUT_ITSELF = [
    "I can assist with tasks such as opening apps, controlling media, checking PC status, managing the clipboard",
    "I can also help you with tasks like taking screenshots, checking phone status, ringing the phone",
    "As your assistant I keep track of your reminders",
    "I'm Ari, the assistant that lives on your PC",
]
ABOUT_THE_USER = [
    "prefers tea, no sugar",
    "sister Nimali lives in Kandy",
    "I prefer dark mode in every app",  # the user's own words, first person
    "works on Argus most evenings after 8",
    "I can't eat peanuts",
    "my job is at the bank in Kandy",
    "I help with my mum's shop on weekends",
]


def test_ari_describing_itself_is_not_a_fact_about_the_user():
    assert all(ari.not_a_fact(f) for f in ARI_ABOUT_ITSELF)
    assert not any(ari.not_a_fact(f) for f in ABOUT_THE_USER)
    assert ari.not_a_fact("what's my sister's name?")


def test_ari_never_offers_to_remember_its_own_words():
    assert worth_keeping(ARI_ABOUT_ITSELF[1], []) == ""
    assert worth_keeping("sister Nimali lives in Kandy", []) == "sister Nimali lives in Kandy"


def test_the_same_fact_in_newer_words_replaces_the_older_one(tmp_path):
    a = make(tmp_path).open()
    try:
        first = run(a.store.write(lambda c: ari.remember(c, "sister Nimali lives in Kandy with her two cats")))
        again = run(a.store.write(lambda c: ari.remember(c, "sister Nimali lives in Kandy with her two dogs and cats")))
        other = run(a.store.write(lambda c: ari.remember(c, "brother Kasun lives in Galle")))
        facts = run(a.store.read(ari.memories))
        assert again == first and other != first
        assert sorted(f["fact"] for f in facts) == ["brother Kasun lives in Galle",
                                                    "sister Nimali lives in Kandy with her two dogs and cats"]
        assert run(a.store.read(lambda c: ari.recall(c, "Nimali")))[0]["fact"].endswith("dogs and cats")
    finally:
        a.store.close()


def test_a_different_fact_that_shares_most_words_is_kept_too(tmp_path):
    a = make(tmp_path).open()
    try:
        first = run(a.store.write(lambda c: ari.remember(c, "brother Kasun lives in Galle")))
        second = run(a.store.write(lambda c: ari.remember(c, "brother Nimal lives in Galle")))
        assert first != second and len(run(a.store.read(ari.memories))) == 2
    finally:
        a.store.close()


def test_a_style_memory_is_never_merged_with_a_fact(tmp_path):
    a = make(tmp_path).open()
    try:
        run(a.store.write(lambda c: ari.remember(c, ari.STYLE + "keep answers short when I am working")))
        run(a.store.write(lambda c: ari.remember(c, "keep answers short when I am working on Argus")))
        assert len(run(a.store.read(ari.memories))) == 2
    finally:
        a.store.close()


def test_the_remember_tool_refuses_ari_s_own_words_and_the_list_flags_old_ones(tmp_path):
    a = make(tmp_path).open()
    run(a.store.write(lambda c: ari.remember(c, ARI_ABOUT_ITSELF[0])))  # kept before this check existed
    tools = create_app(a).state.tools
    with pytest.raises(ToolError, match="about Ari"):
        run(tools.run_now("remember", {"fact": ARI_ABOUT_ITSELF[1]}))
    assert run(tools.run_now("remember", {"fact": "prefers tea, no sugar"}))["id"]
    with Server(a) as srv:
        listed = {m["fact"]: m for m in client(srv.url).get("/ari-memory")}
    assert "doubt" in listed[ARI_ABOUT_ITSELF[0]] and "doubt" not in listed["prefers tea, no sugar"]


# ------------------------------------------------------------------ taking memories: changes, copies, dates

def _kept(a, *facts, at=None):
    for f in facts:
        run(a.store.write(lambda c, f=f: ari.remember(c, f, at)))
    return sorted(m["fact"] for m in run(a.store.read(ari.memories)))


def test_a_move_replaces_where_they_lived_instead_of_piling_up(tmp_path):
    a = make(tmp_path).open()
    try:
        assert _kept(a, "I live in Colombo", "brother Kasun lives in Galle") == ["I live in Colombo",
                                                                                  "brother Kasun lives in Galle"]
        assert _kept(a, "I moved to Kandy") == ["I moved to Kandy", "brother Kasun lives in Galle"]
        assert _kept(a, "sister Nimali works at the library", "sister Nimali works for the council")[-1] == \
            "sister Nimali works for the council"
        assert len(run(a.store.read(ari.memories))) == 3  # one job per person: Kasun's home stayed
    finally:
        a.store.close()


def test_the_opposite_of_a_fact_replaces_it_and_a_future_wish_does_not(tmp_path):
    a = make(tmp_path).open()
    try:
        assert _kept(a, "likes tea", "doesn't like tea") == ["doesn't like tea"]
        import json
        ev = run(a.store.read(lambda c: c.execute("SELECT data FROM events WHERE kind = 'ari.memory_replaced'")
                              .fetchall()))
        assert json.loads(ev[0][0])["rule"] == "opposite" and json.loads(ev[0][0])["old"] == "likes tea"
        assert _kept(a, "I want to live in Kandy someday") == ["I want to live in Kandy someday", "doesn't like tea"]
        exam = _kept(a, "my exam is on Friday", "my exam is on Monday", at=1.8e9)[-1]
        assert exam.startswith("my exam is on Monday (")
    finally:
        a.store.close()


def test_a_shorter_copy_of_a_known_fact_adds_nothing(tmp_path):
    a = make(tmp_path).open()
    try:
        first = run(a.store.write(lambda c: ari.remember(c, "sister Nimali lives in Kandy with her two cats")))
        again = run(a.store.write(lambda c: ari.remember(c, "Nimali lives in Kandy")))
        assert again == first and len(run(a.store.read(ari.memories))) == 1
    finally:
        a.store.close()


def test_a_day_that_moves_is_kept_with_its_date_worked_out_from_when_it_was_said(tmp_path):
    friday = time.mktime((2026, 12, 11, 21, 30, 0, 0, 0, -1))  # a Friday evening
    assert ari.resolve_dates("my exam is on Monday", friday)[0] == "my exam is on Monday (Mon 14 Dec 2026)"
    assert ari.resolve_dates("dentist tomorrow at 4", friday) == ("dentist tomorrow (Sat 12 Dec 2026) at 4",
                                                                 "2026-12-12")
    assert "(Fri 18 Dec 2026)" in ari.resolve_dates("conference next Friday", friday)[0]
    assert "(Fri 11 Dec 2026)" in ari.resolve_dates("my flight is on Friday", friday)[0]  # said on the day
    assert "(Mon 14 Dec 2026)" in ari.resolve_dates("a check-up in 3 days", friday)[0]
    assert ari.resolve_dates("I go to church every Sunday", friday)[0] == "I go to church every Sunday"
    again = ari.resolve_dates("my exam is on Monday", friday)[0]
    assert ari.resolve_dates(again, friday + 86400 * 5)[0] == again  # never dated twice
    a = make(tmp_path).open()
    try:
        _kept(a, "my exam is on Monday", at=friday)
        m = run(a.store.read(ari.memories))[0]["fact"]
        assert m == "my exam is on Monday (Mon 14 Dec 2026)" and ari.memory_kind(m) == "event"
        assert ari.memory_kind("From my diary, 2 Dec 2026: dentist tomorrow") == "diary"
        assert ari.memory_kind(ari.STYLE + "keep it short") == "style"
    finally:
        a.store.close()


def test_vague_and_unanchored_facts_are_not_kept():
    for f in ("Kandy", "it is fine", "he lives in Kandy", "that works for me", "yes please"):
        assert ari.not_a_fact(f), f
    assert worth_keeping("she works at the library", []) == ""
    assert worth_keeping("sister Nimali works at the library", []) == "sister Nimali works at the library"


def test_a_change_is_worth_offering_but_a_known_fact_is_not():
    known = [{"fact": "I live in Colombo"}]
    assert worth_keeping("I live in Kandy", known) == "I live in Kandy"  # not dropped as "mostly known"
    assert worth_keeping("I live in Colombo", known) == ""
    assert worth_keeping("my exam is on Friday", [], time.mktime((2026, 12, 7, 9, 0, 0, 0, 0, -1))) == \
        "my exam is on Friday (Fri 11 Dec 2026)"
    assert worth_keeping("my bank pin is 4411", []) == ""  # the privacy rules stay


def test_facts_said_in_passing_are_spotted_in_code_and_questions_are_not():
    from argus.worker.think import stated_fact
    assert stated_fact("play Famous, I live in Kandy now") == "I live in Kandy now" or \
        stated_fact("play Famous, I live in Kandy now").startswith("I live in Kandy")
    assert stated_fact("I moved to Kandy last week, can you open spotify") == "I moved to Kandy last week" or \
        stated_fact("I moved to Kandy last week, can you open spotify").startswith("I moved to Kandy")
    assert stated_fact("my exam is on Friday, remind me") == "my exam is on Friday"
    assert stated_fact("do I live in Kandy?") == "" and stated_fact("open spotify") == ""


def test_a_task_turn_still_offers_the_fact_and_a_private_one_does_not():
    from types import SimpleNamespace

    from argus.worker.think import _offer_fact
    ctx = SimpleNamespace(input={"now": "Friday 11 December 2026, 21:30", "you_remember": []})
    out = {"reply": "Opening Spotify.", "used": [{"tool": "open_app"}]}
    _offer_fact(ctx, out, "open spotify, my exam is on Monday", [])
    assert out["pending"] == {"kind": "remember", "fact": "my exam is on Monday (Mon 14 Dec 2026)"}
    assert out["reply"].endswith("Want me to remember that?")
    held = {"reply": "Done.", "used": []}
    _offer_fact(ctx, held, "play Famous", ["prefers Famous when working"])  # the model noted it while using a tool
    assert held["pending"]["fact"] == "prefers Famous when working"
    private = {"reply": "It says hi.", "used": [{"tool": "read_email", "private": True}]}
    _offer_fact(ctx, private, "read my mail, I live in Kandy", [])
    assert "pending" not in private
    asking = {"reply": "Shall I open it?", "used": []}
    _offer_fact(ctx, asking, "I live in Kandy", [])
    assert "pending" not in asking


def test_a_fact_never_replaces_a_diary_note_or_a_style_memory(tmp_path):
    a = make(tmp_path).open()
    try:
        diary = f"{ari.DIARY} 2026-12-10: I live in Colombo with Kasun"
        style = f"{ari.STYLE}I live in short sentences, keep it brief"
        _kept(a, diary, style)
        _kept(a, "I moved to Kandy")
        facts = [f["fact"] for f in run(a.store.read(ari.memories))]
        assert diary in facts and style in facts and "I moved to Kandy" in facts
        _kept(a, f"{ari.DIARY} 2026-12-11: I live in Kandy now")  # a diary note never removes a fact about you
        assert "I moved to Kandy" in [f["fact"] for f in run(a.store.read(ari.memories))]
    finally:
        a.store.close()
