"""The daily time check-in with Life Hub: the time_checkin tool (read and say, answer posted once, skip, out of
reach) and the evening nudge (once a day, spoken at the PC or one phone message), against a fake Life Hub."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from argus.ari import checkin as ck
from argus.config import load_config
from argus.context import Argus
from conftest import run

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("t_lifehub", ROOT / "plugins" / "lifehub" / "plugin.py")
lh = importlib.util.module_from_spec(spec)
sys.modules["t_lifehub"] = lh
spec.loader.exec_module(lh)

FACTS = "Today you logged 2h 45m on Acme web (2h 45m in all). The timer is running on ACME-7 (47m so far)."


class FakeLifeHub:
    """Stands in for ctx.http: the check-in card, and a POST that remembers what it got."""

    def __init__(self, card=None, down=False):
        self.card = {"day": "2026-12-12", "time": "18:30", "done": False, "skipped": False, "connected": True,
                     "today": {"projects": [{"name": "Acme web"}]}, "moved": [], "timer": None, "facts": FACTS,
                     **(card or {})}
        self.down = down
        self.posts: list[dict] = []
        self.reply = {"ok": True, "facts": "Today you logged 3h 15m on Acme web (3h 15m in all).", "failed": []}

    def request(self, method, url, json_body=None, headers=None):
        if self.down:
            raise OSError("refused")
        assert headers["X-API-Key"] == "k" and url.startswith("http://lh/api/time/checkin")
        if method == "POST":
            self.posts.append(json_body)
            return 200, json.dumps(self.reply)
        return 200, json.dumps(self.card)


def ctx(hub, **inp):
    cfg = {"url": "http://lh", **inp.pop("config", {})}
    return SimpleNamespace(config=cfg, secrets={"LIFEHUB_API_KEY": "k"}, http=hub, input=inp, dry_run=False,
                           job_id="01JZABCDEFGHJKMNPQRSTVWXYZ", step=lambda name, fn, *a, **k: fn(*a, **k))


def test_check_in_says_lifehubs_facts_and_asks_one_question():
    out = lh.checkin(ctx(FakeLifeHub()))
    assert out["say"] == FACTS and out["ask"] == "Anything missing?" and not out["done"]


def test_an_answer_is_posted_once_with_the_corrections_and_a_short_request_id():
    hub = FakeLifeHub()
    out = lh.checkin(ctx(hub, answer="add 30 minutes to ACME", corrections="add 30 min to ACME"))
    assert len(hub.posts) == 1
    p = hub.posts[0]
    assert p["said"] == "add 30 minutes to ACME" and p["corrections"] == ["add 30 min to ACME"] and not p["skipped"]
    assert 0 < len(p["request_id"]) <= 30
    assert out["say"] == hub.reply["facts"]
    again = ctx(hub, answer="add 30 minutes to ACME")  # a retry of the same job sends the same request id
    lh.checkin(again)
    assert hub.posts[1]["request_id"] == p["request_id"]
    assert hub.posts[1]["corrections"] == ["add 30 minutes to ACME"]  # no list given: the words, Life Hub reads them


def test_that_is_all_adds_nothing_and_failures_are_said_word_for_word():
    hub = FakeLifeHub()
    lh.checkin(ctx(hub, answer="that's all"))
    assert hub.posts[0]["corrections"] == []
    hub.reply = {"ok": True, "facts": "Today you logged 2h.",
                 "failed": [{"error": "I don't know a project called Zed."}]}
    out = lh.checkin(ctx(hub, answer="add an hour to Zed", corrections="add 1h to Zed"))
    assert out["say"] == "Today you logged 2h. I don't know a project called Zed."


def test_skip_posts_a_skip():
    hub = FakeLifeHub()
    out = lh.checkin(ctx(hub, answer="skip today"))
    assert hub.posts[0]["skipped"] is True and hub.posts[0]["corrections"] == []
    assert out["skipped"]
    lh.checkin(ctx(hub, skip=True))
    assert hub.posts[1]["skipped"] is True


def test_when_tracker_is_out_of_reach_it_says_so_plainly():
    assert lh.checkin(ctx(FakeLifeHub(down=True)))["say"] == "Tracker is out of reach."
    assert lh.checkin(ctx(FakeLifeHub({"connected": False})))["say"] == "Tracker is out of reach."
    hub = FakeLifeHub(down=True)
    out = lh.checkin(ctx(hub, answer="add 30 min to ACME"))
    assert out["say"].startswith("Tracker is out of reach.") and not hub.posts


def test_an_already_done_check_in_is_said_and_not_asked_again():
    out = lh.checkin(ctx(FakeLifeHub({"done": True})))
    assert out["done"] and "already done" in out["say"] and "ask" not in out


def at(h, m=0):
    return datetime(2026, 12, 12, h, m)


def test_the_nudge_is_due_after_the_time_unless_done_skipped_or_nothing_happened():
    card = FakeLifeHub().card
    assert not lh.nudge_due(card, "", at(18, 29)) and lh.nudge_due(card, "", at(18, 30))
    assert lh.nudge_due(card, "19:00", at(19, 0)) and not lh.nudge_due(card, "19:00", at(18, 45))
    assert not lh.nudge_due({**card, "done": True}, "", at(20))
    assert not lh.nudge_due({**card, "skipped": True}, "", at(20))
    empty = {**card, "today": {"projects": []}, "moved": []}
    assert not lh.nudge_due(empty, "", at(20))  # nothing logged, nothing moved: quiet
    assert lh.nudge_due({**empty, "timer": {"ticket": "ACME-7"}}, "", at(20))
    assert lh.nudge_due({k: v for k, v in empty.items() if k != "moved"}, "", at(20))  # Life Hub didn't say: ask


def test_the_nudge_workflow_is_quiet_when_life_hub_is_out_of_reach_or_off():
    assert lh.checkin_nudge(ctx(FakeLifeHub(down=True))) == {"due": False, "why": "out of reach"}
    assert lh.checkin_nudge(ctx(FakeLifeHub(), config={"nudge": False}))["due"] is False
    out = lh.checkin_nudge(ctx(FakeLifeHub(), config={"checkin_time": "00:00", "public_url": "https://lh.example/"}))
    assert out["due"] and out["facts"] == FACTS and out["click"] == "https://lh.example/#/work"


def test_at_the_pc_needs_the_listener_input_no_call_and_not_paused():
    assert ck.at_pc(10, None, 30, True, True)
    assert not ck.at_pc(100, None, 30, True, True)  # listener gone
    assert not ck.at_pc(10, None, 400, True, True)  # away from the keyboard
    assert not ck.at_pc(10, "Zoom", 30, True, True)  # in a call
    assert not ck.at_pc(10, None, 30, False, True)  # paused
    assert not ck.at_pc(10, None, 30, True, False)  # speaking up is off


def make(tmp_path: Path, here: bool) -> Argus:
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\n", encoding="utf-8")
    a = Argus(load_config(tmp_path / "argus.yaml")).open()
    a.listener_here = lambda: here
    return a


def nudge_result(a: Argus, now: float, **extra) -> None:
    res = {"due": True, "day": datetime.fromtimestamp(now).strftime("%Y-%m-%d"), "facts": FACTS,
           "click": "https://lh.example/#/work", **extra}
    jid, _ = run(a.jobs.enqueue("lifehub", "checkin_nudge"))
    run(a.store.write(lambda c: c.execute("UPDATE jobs SET state='succeeded', result=?, finished_at=? WHERE id=?",
                                          (json.dumps(res), now - 60, jid))))


def events(a: Argus, kind: str) -> list[dict]:
    return run(a.store.read(lambda c: [json.loads(r[0]) for r in c.execute(
        "SELECT data FROM events WHERE kind = ?", (kind,))]))


def phone(a: Argus) -> list[dict]:
    return run(a.store.read(lambda c: [json.loads(r[0]) for r in c.execute(
        "SELECT payload FROM outbox WHERE dedupe_key LIKE 'checkin:%'")]))


def test_at_the_pc_the_check_in_is_spoken_once_and_no_phone_message(tmp_path):
    now = datetime(2026, 12, 12, 18, 40).timestamp()
    a = make(tmp_path, here=True)
    nudge_result(a, now)
    assert run(a.checkin_tick(now)) == {"asked": True, "spoken": True}
    assert events(a, "ari.say") == [{"text": FACTS + " Anything missing?"}] and phone(a) == []
    assert run(a.checkin_tick(now + 600)) == {"asked": False, "why": "asked today"}  # once a day
    assert len(events(a, "ari.say")) == 1
    a.store.close()


def test_away_from_the_pc_it_is_one_phone_message_with_a_link(tmp_path):
    now = datetime(2026, 12, 12, 18, 40).timestamp()
    a = make(tmp_path, here=False)
    nudge_result(a, now)
    assert run(a.checkin_tick(now)) == {"asked": True, "spoken": False}
    (m,) = phone(a)
    assert m["message"] == f"Time check-in: {FACTS} Reply in Life Hub or tell Ari."
    assert m["click"] == "https://lh.example/#/work" and events(a, "ari.say") == []
    assert run(a.checkin_tick(now + 600))["asked"] is False and len(phone(a)) == 1
    a.store.close()


def test_nothing_is_asked_when_not_due_stale_or_for_another_day(tmp_path):
    now = datetime(2026, 12, 12, 18, 40).timestamp()
    a = make(tmp_path, here=True)
    nudge_result(a, now, due=False)
    assert run(a.checkin_tick(now))["asked"] is False
    assert run(a.checkin_tick(now + 3600))["asked"] is False  # that look is an hour old
    nudge_result(a, now, day="2026-12-11")
    assert run(a.checkin_tick(now))["asked"] is False
    assert events(a, "checkin.asked") == []
    a.store.close()
