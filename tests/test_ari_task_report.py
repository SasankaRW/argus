"""After a Workstation task Ari says what it did and what it found (item C3)."""

from __future__ import annotations

from argus.ari.task_report import SAY_MAX, TASK_TOOLS, task_actions, task_report
from argus.worker.think import _clip, said_back


def act(do, on="", detail="", worked=True, step=1):
    return {"kind": "act", "step": step, "do": do, "on": on, "role": "", "detail": detail, "why": "", "where": "",
            "worked": worked, "changed": True}


SHOP = [act("goto", detail="https://www.shop.example/?q=lamps&session=abc123"),
        act("type", on="Search", detail="desk lamps"), act("click", on="Sort by price"),
        {"kind": "plan", "said": "x"}, {"kind": "done", "said": "ok"}]


def test_done_with_an_answer_says_what_it_did_and_found():
    r = task_report("do_in_browser", {"goal": "find desk lamps"},
                    {"done": True, "answer": "The cheapest is the Lumo at 3,400 rupees.", "trace": SHOP})
    assert r["say"] == ("I opened shop.example, searched and sorted the results. "
                        "The cheapest is the Lumo at 3,400 rupees.")
    assert r["text"].startswith("What I did: opened shop.example, searched and sorted the results.")
    assert "What I found: The cheapest is the Lumo" in r["text"]
    assert "session" not in r["say"] + r["text"] and "?q=" not in r["say"] + r["text"]


def test_done_without_an_answer_still_reports_the_steps():
    r = task_report("do_in_app", {"goal": "save the note"}, {"done": True, "trace": [act("click", on="Save")]})
    assert r["say"] == "I pressed Save. Nothing more to report."


def test_done_with_no_steps_uses_the_goal():
    r = task_report("do_in_browser", {"goal": "check the weather"}, {"done": True, "answer": "Sunny."})
    assert r["say"] == "I did that: check the weather. Sunny."


def test_failed_after_some_steps_says_how_far_and_why():
    r = task_report("do_in_browser", {"goal": "buy a lamp"},
                    {"done": False, "problem": "the page needs a login", "trace": SHOP[:2]})
    assert r["say"] == "I opened shop.example and searched, then I stopped: the page needs a login."
    assert "I stopped: the page needs a login." in r["text"]


def test_failed_with_nothing_done():
    r = task_report("do_in_my_chrome", {"goal": "open my bank"}, {"done": False, "problem": "Chrome said no"})
    assert r["say"] == "I stopped: Chrome said no."
    assert "nothing yet on open my bank" in r["text"]


def test_handover_says_the_window_was_handed_over_and_why():
    r = task_report("do_in_browser", {"goal": "pay"}, {"done": False, "handover": True, "handed_to_you": True,
                                                       "problem": "it needs your card number", "trace": SHOP[:1]})
    assert r["say"] == "I opened shop.example, then I handed the window over to you: it needs your card number."
    t = task_report("do_in_app", {"goal": "x"}, {"done": False, "handover": True, "taken": True,
                                                  "problem": "you took over, so I stopped"})
    assert t["say"] == "You took over, so I stopped."


def test_typed_values_are_never_repeated():
    trace = [act("type", on="Email", detail="sas.secret@example.com"), act("type", on="Password", detail="hunter2pass"),
             act("click", on="hunter2pass"), act("type", on="Name", detail="Sas Perera")]
    r = task_report("fill_form", {"goal": "fill it with sas.secret@example.com and card 4111 1111 1111 1111"},
                    {"done": False, "problem": "I typed Sas Perera but it wanted hunter2pass", "trace": trace})
    both = r["say"] + r["text"]
    for leak in ("hunter2pass", "sas.secret", "4111", "Sas Perera"):
        assert leak not in both
    assert "filled in the form" in both
    assert task_actions(trace) == ["filled in the form"]


def test_labels_with_addresses_or_long_numbers_are_left_out():
    assert task_actions([act("click", on="https://x.example/a?id=9"), act("click", on="Order 20481234"),
                         act("click", on="Next")]) == ["pressed Next"]


def test_failed_steps_do_not_count_as_done():
    assert task_actions([act("click", on="Save", worked=False)]) == []


def test_length_limits():
    long_answer = "The cheapest lamp is great. " * 80
    many = [act("goto", detail=f"https://s{i}.example") for i in range(9)]
    r = task_report("do_in_browser", {"goal": "g" * 400}, {"done": True, "answer": long_answer, "trace": many})
    assert len(r["say"]) <= SAY_MAX and len(r["text"]) <= 1400
    assert r["say"].count("opened") <= 3
    assert len(task_report("do_in_browser", {"goal": "g" * 400}, {"done": True})["say"]) <= SAY_MAX


def test_said_back_uses_the_report_for_task_tools_only():
    res = {"done": True, "answer": "Three.", "trace": SHOP}
    assert said_back("do_in_browser", {"goal": "g"}, res) == task_report("do_in_browser", {"goal": "g"}, res)["say"]
    filled = {"done": True, "answer": "Filled it in. Check it.", "trace": [act("type", on="A", detail="bob")]}
    assert said_back("fill_form", {}, filled).startswith("I filled in the form.")
    assert said_back("search_in_browser", {"query": "lamps"}, {"done": True}) == \
        "Searched lamps on my workstation. Want it over here?"
    assert said_back("play_on_spotify", {"query": "Dune"}, {"done": True, "playing": "Dune"}) == "Playing Dune."
    assert said_back("set_volume", {"level": 30}, {"volume": 30}) == "Volume's at 30."
    assert said_back("do_in_browser", {"goal": "g"}, {"dry_run": True}).startswith("I would, but")
    assert task_report("set_volume", {}, {"done": True}) is None
    assert set(TASK_TOOLS) == {"do_in_browser", "do_in_my_chrome", "do_in_app", "fill_form"}


def test_a_clipped_result_still_gives_the_same_report():
    res = {"done": True, "answer": "Three.", "trace": SHOP, "url": "https://shop.example"}
    clipped = _clip(res)
    assert "trace" not in clipped and clipped["did"]
    assert task_report("do_in_browser", {"goal": "g"}, clipped) == task_report("do_in_browser", {"goal": "g"}, res)
