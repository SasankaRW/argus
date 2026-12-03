"""Which tools Ari is offered for a message (without the embedding model, by words): one word mustn't fill the list
with one kind of tool, and everyday words find the tool they mean."""

from __future__ import annotations

from argus.worker.think import FAMILY, closest

PHONE = {f"phone_{x}": {"does": f"Do {x} on the phone."} for x in
         ("status", "dnd", "torch", "timer", "open_app", "open_link", "volume", "media", "lock", "press", "screen_text",
          "tap_text", "tap", "swipe", "type")}
OTHERS = {f"tool_{i}": {"does": f"thing {i}"} for i in range(20)}
TOOLS = {**PHONE, **OTHERS,
         "money_advice": {"does": "Money questions for Life Hub's advisor: can I afford a 45k phone?, how much can I "
                                  "spend this weekend?"},
         "play_on_spotify": {"does": "Play a song, artist or playlist on Spotify."},
         "web_search": {"does": "Search the web."}}


def test_one_word_cannot_fill_the_list_with_one_kind_of_tool():
    got = closest(TOOLS, "can I afford a new phone for like 45k")
    assert "money_advice" in got  # was pushed out by 15 phone tools
    assert sum(n.startswith("phone_") for n in got) <= FAMILY


def test_a_message_about_the_phone_still_gets_the_right_phone_tool():
    assert "phone_torch" in closest(TOOLS, "turn on the torch on my phone")


def test_everyday_words_find_what_they_mean():
    assert "play_on_spotify" in closest(TOOLS, "I wanna hear some lo-fi beats")
    assert "money_advice" in closest(TOOLS, "how much did I spend, is the budget okay")
