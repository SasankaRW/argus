"""Ari's first-login greeting: what needs you (lab, bills, watchers, overdue issues), today's plan (diary, Tracker),
the once-a-day guard, the phone's fallback note when you never sat at the PC, and "Ari, skip"."""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from argus.ari import ari as ari_mod
from argus.config import load_config
from argus.context import Argus
from argus.daily import brief_parts, fallback_note, greeted_today, say_brief
from argus.events import insert_event
from conftest import run
from test_worker import Server, client


def make(tmp_path: Path, extra: str = "") -> Argus:
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\njobs:\n  watchdog_interval_seconds: 30\n" + extra,
                                         encoding="utf-8")
    return Argus(load_config(tmp_path / "argus.yaml"))


def ts(h, m=0, day=30):
    return datetime(2026, 9, day, h, m).timestamp()


def job(a: Argus, plugin: str, workflow: str, result: dict, finished: float, state: str = "succeeded") -> str:
    jid, _ = run(a.jobs.enqueue(plugin, workflow))
    run(a.store.write(lambda c: c.execute("UPDATE jobs SET state = ?, result = ?, finished_at = ? WHERE id = ?",
                                          (state, json.dumps(result), finished, jid))))
    return jid


def parts(a: Argus, now: float) -> dict:
    return run(a.store.read(lambda c: brief_parts(c, now, last_backup=None)))


def test_lab_warnings_bills_watchers_and_tracker_come_from_the_plugins_runs(tmp_path):
    a = make(tmp_path).open()
    now = ts(8)
    job(a, "homelab", "check", {"attention": ["D: has 6% free", "GPU at 88°"]}, now - 1800)
    job(a, "lifehub", "bills", {"currency": "LKR", "bills": [
        {"name": "Rent", "amount": 45000, "currency": "LKR", "due": "2026-10-01", "paid_on": None},
        {"name": "Netflix", "amount": 2500, "currency": "LKR", "due": "2026-10-03", "paid_on": None},
        {"name": "Gym", "amount": 6000, "currency": "LKR", "due": "2026-10-04", "paid_on": None},  # 4 days: later
        {"name": "Phone", "amount": 1500, "currency": "LKR", "due": "2026-09-30", "paid_on": "2026-09-29"},  # paid
        {"name": "Old", "amount": 10, "currency": "LKR", "due": "2026-09-29", "paid_on": None}]},  # past: not "soon"
        ts(4, 30))
    job(a, "tracker", "check", {"focus": [
        {"key": "ACME-12", "title": "Fix checkout", "status": "todo", "due": "2026-09-28"},
        {"key": "ACME-14", "title": "Send the invoice", "status": "in_progress", "due": "2026-09-30"},
        {"key": "ACME-9", "title": "Checkout redesign", "status": "in_progress", "due": None},
        {"key": "ACME-1", "title": "Done already", "status": "done", "due": "2026-09-30"}]}, ts(5, 12))
    w = job(a, "watchers", "check", {}, now - 3600)
    run(a.store.write(lambda c: c.execute(
        "INSERT INTO outbox (id, kind, payload, state, next_try_at, job_id, created_at, updated_at)"
        " VALUES ('o1', 'phone', ?, 'sent', ?, ?, ?, ?)",
        (json.dumps({"title": "Watcher: Sony WH-1000XM5", "message": "dropped"}), now, w, now - 3600, now - 3600))))
    p = parts(a, now)
    assert p["lab"] == ["D: has 6% free", "GPU at 88°"]
    assert [(b["name"], b["days"]) for b in p["bills"]] == [("Rent", 1), ("Netflix", 3)]
    assert p["alerts"] == ["Sony WH-1000XM5"]
    assert p["work"] == {"overdue": [{"key": "ACME-12", "title": "Fix checkout"}],
                         "due_today": [{"key": "ACME-14", "title": "Send the invoice"}],
                         "focus": [{"key": "ACME-9", "title": "Checkout redesign"}]}  # each issue in one list
    # after the greeting, the watcher alert counts as seen
    run(a.store.write(lambda c: insert_event(c, now - 60, "brief.greeted", src="island")))
    assert parts(a, now)["alerts"] == []
    a.store.close()


def test_stale_runs_are_left_out(tmp_path):
    a = make(tmp_path).open()
    now = ts(8)
    job(a, "homelab", "check", {"attention": ["old warning"]}, now - 30 * 3600)  # over a day old
    job(a, "lifehub", "bills", {"bills": [{"name": "Rent", "amount": 1, "due": "2026-10-01"}]}, ts(23, day=29))
    job(a, "tracker", "check", {"focus": [{"key": "A-1", "title": "x", "due": "2026-09-28"}]}, ts(23, day=29))
    job(a, "homelab", "check", {"attention": ["failed run"]}, now - 60, state="dead")
    p = parts(a, now)
    assert p["lab"] == [] and p["bills"] == [] and p["work"] == {"overdue": [], "due_today": [], "focus": []}
    a.store.close()


def full(**kw):
    p = {"weather": "Kandy: 21 to 30°, showers. Rain likely 2–5 pm (80%), dry morning.",
         "reminders": [{"text": "Dentist", "time": "15:30"}, {"text": "Call Kasun", "time": None}],
         "waiting": ["Approve email draft", "Delete old logs"], "dead": [], "dead_n": 0, "backup": None,
         "lab": ["D: has 6% free"],
         "bills": [{"name": "Rent", "amount": 45000, "currency": "LKR", "days": 1},
                   {"name": "Netflix", "amount": 2500, "currency": "LKR", "days": 3},
                   {"name": "Gym", "amount": 6000, "currency": "LKR", "days": 3}],
         "alerts": ["Sony WH-1000XM5"],
         "work": {"overdue": [{"key": "ACME-12", "title": "Fix checkout"}],
                  "due_today": [{"key": "ACME-14", "title": "Send the invoice"}],
                  "focus": [{"key": "ACME-9", "title": "Checkout redesign"}]}}
    return {**p, **kw}


def test_the_greeting_says_what_needs_you_then_todays_plan_in_about_20_seconds():
    at8 = datetime(2026, 9, 30, 8, 5).timestamp()
    said = say_brief(full(), at8, "Sas")
    assert said == (
        "Good morning, Sas. It's 8:05 am. Kandy: 21 to 30°, showers. Rain likely 2–5 pm (80%), dry morning. "
        "Two things wait for you, starting with Approve email draft. The lab: D: has 6% free. "
        "Bills due: Rent LKR 45,000 tomorrow; Netflix LKR 2,500 in 3 days, and one more. "
        "A watcher went off: Sony WH-1000XM5. Overdue: Fix checkout. "
        "From your diary: 3:30 pm Dentist; Call Kasun. For work: Send the invoice, due today; Checkout redesign.")
    assert len(said.split()) <= 85  # a busy day; about 20-30 s spoken
    assert "Nothing needs you" not in said


def test_empty_sections_are_skipped():
    at8 = datetime(2026, 9, 30, 8, 5).timestamp()
    empty = full(weather="", reminders=[], waiting=[], lab=[], bills=[], alerts=[],
                 work={"overdue": [], "due_today": [], "focus": []})
    assert say_brief(empty, at8) == "Good morning. It's 8:05 am. Nothing needs you."
    plan_only = full(weather="", waiting=[], lab=[], bills=[], alerts=[],
                     work={"overdue": [], "due_today": [], "focus": []})
    assert say_brief(plan_only, at8) == (
        "Good morning. It's 8:05 am. Nothing needs you. From your diary: 3:30 pm Dentist; Call Kasun.")
    for word in ("lab", "Bill", "watcher", "Overdue", "For work"):
        assert word not in say_brief(plan_only, at8)


def test_the_phone_fallback_note_is_short_and_has_no_weather():
    title, text = fallback_note(full())
    assert title == "Not at the PC yet - something needs you"
    assert "Kandy" not in text
    assert text.splitlines() == [
        "Waiting for you: 2.", "Lab: D: has 6% free.",
        "Bills due: Rent LKR 45,000 tomorrow; Netflix LKR 2,500 in 3 days; Gym LKR 6,000 in 3 days.",
        "Watchers: Sony WH-1000XM5.", "Overdue: ACME-12 Fix checkout.",
        "Today: 3:30 pm Dentist; Call Kasun; Send the invoice (due today); Checkout redesign."]
    assert fallback_note(full(reminders=[], waiting=[], lab=[], bills=[], alerts=[],
                              work={})) == ("Not at the PC yet", "Nothing needs you, nothing planned.")


def phone_notes(a: Argus) -> list[str]:
    return run(a.store.read(lambda c: [r[0] for r in c.execute(
        "SELECT dedupe_key FROM outbox WHERE dedupe_key LIKE 'greet:%'")]))


def test_the_fallback_goes_once_and_not_after_a_greeting_even_across_a_restart(tmp_path):
    a = make(tmp_path).open()
    out = run(a.send_fallback("2026-09-30"))
    assert out["queued"] and phone_notes(a) == ["greet:2026-09-30"]
    assert not run(a.send_fallback("2026-09-30"))["queued"]  # once a day
    assert a.fallback_sent == "2026-09-30"
    a.store.close()

    b = make(tmp_path).open()  # argusd restarted the next day; the island greeted you before 09:00
    day = datetime.now().strftime("%Y-%m-%d")
    run(b.greet(speak=False))
    assert run(b.store.read(lambda c: greeted_today(c, time.time())))
    b.store.close()
    c = make(tmp_path).open()  # and restarted again: the greeting is in the database, not in memory
    out = run(c.send_fallback(day))
    assert out == {"queued": False, "why": "greeted at the PC"}
    assert f"greet:{day}" not in phone_notes(c)
    c.store.close()


def test_greeting_off_means_no_fallback(tmp_path, monkeypatch):
    import argus.context

    monkeypatch.setattr(argus.context, "brief_due", lambda at, *a, **k: "2026-09-30" if at == "09:00" else None)
    a = make(tmp_path, "brief:\n  greet_on_login: false\n").open()
    run(a.daily_tick())
    assert phone_notes(a) == []
    a.store.close()
    b = make(tmp_path).open()
    run(b.daily_tick())
    assert phone_notes(b) == ["greet:2026-09-30"]
    b.store.close()


def test_skip_is_only_for_the_greeting():
    for t in ("skip", "Ari, skip", "skip it", "Skip the brief.", "hey ari skip"):
        assert ari_mod.SKIP.match(t), t
    for t in ("skip this song", "skip to the next track", "don't skip leg day"):
        assert not ari_mod.SKIP.match(t), t


def test_ari_skip_stops_a_spoken_greeting_and_closes_its_card(tmp_path):
    a = make(tmp_path).open()
    with Server(a) as srv:
        cl = client(srv.url)
        a.listener_seen = lambda: time.time()  # the PC's listener is running
        g = cl.post("/brief/greet", {"speak": True})
        assert g["spoken"] and g["said"].startswith("Welcome back.")
        r = cl.post("/ari", {"text": "Ari, skip"})
        assert r["reply"] == "Okay."
        kinds = [e["kind"] for e in cl.get("/events?kinds=brief.,ari.say,ari.stop")["events"]]
        assert kinds == ["brief.greeted", "ari.say", "ari.stop", "brief.skip"]


def test_tracker_pings_overdue_issues_only_from_nine():
    import importlib.util

    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("t_tracker", root / "plugins" / "tracker" / "plugin.py")
    mod = importlib.util.module_from_spec(spec)
    from argus.worker import workflows

    saved = dict(workflows.REGISTRY.items)  # loading the plugin again would register its workflows twice
    workflows.REGISTRY.items.clear()
    try:
        spec.loader.exec_module(mod)
    finally:
        workflows.REGISTRY.items.clear()
        workflows.REGISTRY.items.update(saved)
    assert not mod.pings_now(5) and not mod.pings_now(8)  # the early runs fill the brief, no phone pings
    assert mod.pings_now(9) and mod.pings_now(19)


def test_the_good_morning_chat_turn_leaves_bill_amounts_out():
    at8 = datetime(2026, 9, 30, 8, 5).timestamp()
    said = say_brief(full(), at8, amounts=False)
    assert "Bills due: Rent tomorrow; Netflix in 3 days, and one more." in said and "LKR" not in said


def test_what_ari_has_for_you_since_the_last_greeting(tmp_path):
    a = make(tmp_path).open()
    now = ts(8)

    def msg(oid, title, prio, key=None, job=None, at=None):
        return lambda c: c.execute(
            "INSERT INTO outbox (id, kind, dedupe_key, payload, state, next_try_at, job_id, created_at, updated_at)"
            " VALUES (?, 'phone', ?, ?, 'sent', ?, ?, ?, ?)",
            (oid, key, json.dumps({"title": title, "message": "x", "priority": prio}), now, job, at or now - 600,
             at or now - 600))
    run(a.store.write(msg("o1", "Disk on Calypso is almost full", 4)))
    run(a.store.write(msg("o2", "Ordinary news", 3)))  # not important
    run(a.store.write(msg("o3", "Approve this", 4, key="approval:x")))  # an approval: said as "waiting"
    t = job(a, "tracker", "check", {}, now - 700)
    run(a.store.write(msg("o4", "Overdue in Tracker", 5, job=t)))  # said as "overdue"
    run(a.store.write(msg("o5", "Yesterday's alarm", 5, at=now - 30 * 3600)))  # over a day old
    run(a.store.write(lambda c: insert_event(c, now - 3600, "ari.health", src="argus", data={
        "ok": False, "checks": [{"name": "whisper", "level": "bad", "detail": "the model isn't loading"},
                                {"name": "searx", "level": "warn", "detail": "slow"}]})))
    assert parts(a, now)["ari"] == ["whisper: the model isn't loading", "Disk on Calypso is almost full"]
    run(a.store.write(lambda c: insert_event(c, now - 60, "brief.greeted", src="island")))
    assert parts(a, now)["ari"] == ["whisper: the model isn't loading"]  # the message was before the greeting
    a.store.close()


def test_the_first_sit_down_says_welcome_back_and_your_tasks():
    at8 = datetime(2026, 9, 30, 8, 5).timestamp()
    said = say_brief(full(weather="", waiting=[], lab=[], bills=[], alerts=[], ari=["whisper: the model isn't loading"],
                          work={"overdue": [], "due_today": [{"key": "A-1", "title": "Send the invoice"}],
                                "focus": []}), at8, "Sas", welcome=True)
    assert said == ("Welcome back, Sas. It's 8:05 am. Ari has something for you: whisper: the model isn't loading. "
                    "From your diary: 3:30 pm Dentist; Call Kasun. Your tasks: Send the invoice, due today.")
