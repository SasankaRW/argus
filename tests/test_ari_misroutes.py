"""Asks that went to the wrong place before a model saw them (harder test set, 10 Dec 2026): "start the clock on
ACME-7" opened an app, "what's on my phone screen" looked at the PC's screen, "fill this in" wasn't the form, and a
message about the phone was offered the PC's twins (the loop refused them, costing a step)."""

from __future__ import annotations

from argus.worker.think import offered, straight_to

TOOLS = {n: {"does": d} for n, d in [
    ("open_app", "Open an app on the PC"), ("look_at_screen", "Look at the PC's screen"),
    ("phone_screen_text", "Read what is on the phone's screen"), ("fill_form", "Fill in the form in front"),
    ("media_control", "Control what is playing on the PC"), ("phone_media", "Play, pause or skip on the phone"),
    ("set_volume", "Change the PC's volume"), ("phone_volume", "Change the phone's volume"),
    ("issue_timer", "Start the time tracker on an issue"), ("run_routine", "Run a saved routine"),
    ("merge_pdfs", "Join PDFs into one"), ("web_search", "Search the web")]}


def test_starting_a_timer_or_a_routine_is_not_opening_an_app():
    assert straight_to(TOOLS, "start the clock on ACME-7") != ("open_app", {"name": "the clock on ACME-7"})
    assert straight_to(TOOLS, "start movie night") is None
    assert straight_to(TOOLS, "start work mode") is None
    assert straight_to(TOOLS, "open spotify") == ("open_app", {"name": "spotify"})  # apps still open at once


def test_starting_the_clock_on_an_issue_is_trackers_timer():
    assert straight_to(TOOLS, "start the clock on ACME-7") == ("issue_timer", {"key": "ACME-7"})
    assert straight_to(TOOLS, "please start the timer for acme-12") == ("issue_timer", {"key": "ACME-12"})
    assert straight_to(TOOLS, "start a timer for 10 minutes") is None  # the phone's timer: the model picks it


def test_the_phone_screen_is_not_the_pc_screen():
    assert straight_to(TOOLS, "what's on my phone screen") is None  # the model picks phone_screen_text
    assert straight_to(TOOLS, "what's on my screen")[0] == "look_at_screen"


def test_fill_this_in_is_the_form():
    assert straight_to(TOOLS, "fill this in for me") == ("fill_form", {})
    assert straight_to(TOOLS, "fill the form") == ("fill_form", {})


def test_a_message_about_the_phone_is_not_offered_the_pcs_twins():
    got = offered(TOOLS, "skip this song on my phone", [])
    assert "phone_media" in got and "media_control" not in got and "set_volume" not in got
    assert "look_at_screen" not in offered(TOOLS, "what's on my phone screen", [])
    assert "media_control" in offered(TOOLS, "skip this song", [])
