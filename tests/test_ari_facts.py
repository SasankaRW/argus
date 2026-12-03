"""What Ari keeps about you: facts about you (not Ari describing itself), and one memory per fact (the same fact in
newer words replaces the older one)."""

from __future__ import annotations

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
