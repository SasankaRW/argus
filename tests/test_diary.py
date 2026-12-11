"""Diary: what you tell Ari about your day becomes that day's entry in Life Hub (written only from what you said,
your words kept), things you learned go on to the notes vault, and Life Hub's diary box is taken in."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from argus.config import load_config
from argus.context import Argus
from argus.worker import PermanentError, Worker
from fakes import FakeOllama, fake_claude
from test_worker import Server, client, wait_for

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("t_diary", ROOT / "plugins" / "diary" / "plugin.py")
dy = importlib.util.module_from_spec(spec)
sys.modules["t_diary"] = dy  # so pydantic can see the module's names
spec.loader.exec_module(dy)

MODEL = "qwen2.5-coder:7b"
SAID = ("my day was good, I fixed the login bug and went to the gym with Kasun. "
        "I learned that Postgres VACUUM frees space")


def test_which_day():
    now = dt.datetime(2026, 10, 21, 21, 30)  # a Wednesday evening
    assert dy.which_day("today", now) == dt.date(2026, 10, 21)
    assert dy.which_day("yesterday", now) == dt.date(2026, 10, 20)
    assert dy.which_day("sunday", now) == dt.date(2026, 10, 18) and dy.which_day("last wednesday", now) == \
        dt.date(2026, 10, 14)
    assert dy.which_day("today", dt.datetime(2026, 10, 22, 1, 15)) == dt.date(2026, 10, 21)  # after midnight
    assert dy.which_day("2026-10-01", now) == dt.date(2026, 10, 1)
    with pytest.raises(PermanentError):
        dy.which_day("2026-12-01", now)


def test_the_entry_may_only_use_what_was_said():
    check = dy.entry_check("10:00  went to the gym with Kasun at 6")
    ok = dy.Entry(title="Gym day", entry="I went to the gym with Kasun at 6.", people=["Kasun"])
    assert check(ok, None) is None
    assert "numbers" in check(ok.model_copy(update={"entry": "I ran 5 km at the gym."}), None)
    assert "mentioned" in check(ok.model_copy(update={"people": ["Nimal"]}), None)
    assert "empty" in check(dy.Entry(), None)


def test_times_written_differently_are_still_what_was_said():
    # typed "7 .30" and "11.30": the entry writes them as times, which is fine; a new number still isn't
    check = dy.entry_check("21:15  i woke up around like 7 .30 am. we checked out at around 11.30, home at 5 pm")
    e = dy.Entry(title="Second day of the trip", entry="I woke up at 7:30 am, checked out at 11.30 and was home by 5.")
    assert check(e, None) is None
    assert check(e.model_copy(update={"entry": "I woke up at 7.30 and checked out at 11:30."}), None) is None
    assert "numbers" in check(e.model_copy(update={"entry": "I woke up at 7:45."}), None)
    assert "numbers" in check(e.model_copy(update={"entry": "We drove 120 km."}), None)
    # parts of a time aren't numbers on their own, and the time it was said isn't something said
    assert "numbers" in check(e.model_copy(update={"entry": "We drove 15 km."}), None)
    assert "numbers" in check(e.model_copy(update={"entry": "We drove 30 km."}), None)
    assert "numbers" in check(e.model_copy(update={"entry": "I went to bed at 21:15."}), None)


def test_dates_said_as_a_list_are_still_what_was_said():
    # typed "on 19,20 December": the entry writes "the 19th and 20th", which is what was said (20 Nov 2026)
    check = dy.entry_check("20:24  Kalana invite me to go on a trip with them to gall on 19,20 December "
                           "i said i will come")
    e = dy.Entry(title="A trip in December", entry="Kalana invited me on a trip on the 19th and 20th of December.",
                 people=["Kalana"])
    assert check(e, None) is None
    assert "numbers" in check(e.model_copy(update={"entry": "A trip on the 21st of December."}), None)
    # a thousands comma is still one number: 4,495 doesn't make 495 something that was said
    price = dy.entry_check("10:00  the book is 4,495 rupees")
    assert "numbers" in price(dy.Entry(title="Book", entry="It was 495 rupees."), None)


def fake_lifehub():

    state = {"diary": {}, "items": [], "deleted": [], "posted": []}

    class H(BaseHTTPRequestHandler):
        def _send(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n)) if n else None

        def do_GET(self):
            if self.headers.get("X-API-Key") != "k3y":
                return self._send(401, {"detail": "no"})
            if self.path.startswith("/api/diary/"):
                d = state["diary"].get(self.path.rsplit("/", 1)[1])
                return self._send(200, d) if d else self._send(404, {"detail": "Not found"})
            if self.path == "/api/items?list=diary":
                return self._send(200, state["items"])
            self._send(404, {"detail": "Not found"})

        def do_PUT(self):
            state["diary"][self.path.rsplit("/", 1)[1]] = self._body()
            self._send(200, {"ok": True})

        def do_POST(self):
            state["posted"].append(self._body())
            self._send(200, {"id": 1})

        def do_DELETE(self):
            state["deleted"].append(self.path)
            self._send(200, {"ok": True})

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}", state


def setup(tmp_path, monkeypatch, base, config="model: local", extra=""):
    home = tmp_path / "home"
    (home / "Vault").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    (tmp_path / ".env").write_text("LIFEHUB_API_KEY=k3y\n", encoding="utf-8")
    (tmp_path / "argus.yaml").write_text(
        "logging:\n  file: null\njobs:\n  watchdog_interval_seconds: 0.1\nollama:\n  url: http://127.0.0.1:9\n"
        f"models:\n  tiers:\n    T1: {{provider: ollama, model: '{MODEL}'}}\n" + (extra or "  chain: [T1]\n") +
        f"plugins:\n  dirs: ['{(ROOT / 'plugins').as_posix()}']\n  live: [diary]\n"
        f"  config:\n    diary: {{lifehub_url: '{base}', {config}}}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return Argus(load_config(tmp_path / "argus.yaml")), home / "Vault"


def run(cl, w, workflow, **inp):
    job = cl.post("/jobs", {"plugin": "diary", "workflow": workflow, "input": inp})
    w.run_once(wait=1)
    return wait_for(lambda: (j := cl.get(f"/jobs/{job['id']}"))["state"] in ("succeeded", "dead", "waiting") and j)


ENTRY = {"title": "Login bug and the gym", "entry": "My day was good. I fixed the login bug and went to the gym with "
         "Kasun.", "highlights": ["fixed the login bug", "gym with Kasun"], "mood": "good", "people": ["Kasun"],
         "places": ["the gym"], "tags": ["work"], "learned": ["Postgres VACUUM frees space"]}


def test_telling_ari_about_the_day_writes_the_entry_locally(tmp_path, monkeypatch):
    base, lh = fake_lifehub()
    argus, vault = setup(tmp_path, monkeypatch, base, config="model: local, vault_copy: true")
    with FakeOllama({MODEL: [{**ENTRY, "entry": "I ran 12 km."}, ENTRY]}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "tell", text=SAID)
        assert r["state"] == "succeeded", r["error"]
        assert "Added to today's diary" in r["result"]["say"] and "Postgres" in r["result"]["say"]
        day = r["result"]["day"]
        e = lh["diary"][day]
        assert e["title"] == "Login bug and the gym" and e["mood"] == "good" and e["people"] == ["Kasun"]
        assert e["said"][0]["text"] == SAID  # your words, kept
        assert "12 km" not in e["entry"]  # the invented number was rejected, the next answer used
        assert lh["posted"] == [{"list": "learn", "name": "Postgres VACUUM frees space",
                                 "notes": "Postgres VACUUM frees space", "store": "diary"}]
        copy = vault / "Diary" / day[:4] / f"{day}.md"
        assert "# Login bug and the gym" in copy.read_text(encoding="utf-8") and SAID in copy.read_text("utf-8")

        r2 = run(cl, w, "tell", text="and in the evening I watched a film")  # more about the same day
        e2 = lh["diary"][day]
        assert [s["text"] for s in e2["said"]] == [SAID, "and in the evening I watched a film"]
        assert len(lh["posted"]) == 1  # the same thing learned isn't sent twice
        assert r2["state"] == "succeeded"

        r3 = run(cl, w, "read", day="today")
        assert r3["result"]["found"] and r3["result"]["title"] == "Login bug and the gym"


def test_claude_writes_it_by_default_and_life_hub_typing_is_taken(tmp_path, monkeypatch):
    base, lh = fake_lifehub()
    cmd = fake_claude(tmp_path, result=json.dumps({**ENTRY, "learned": []}))
    extra = "    T3: {provider: claude}\n  chain: [T1]\n" + f"claude:\n  command: {json.dumps(cmd)}\n"
    argus, _ = setup(tmp_path, monkeypatch, base, config="model: claude", extra=extra)
    lh["items"] = [{"id": 9, "uid": "u9", "list": "diary", "name": "gym with Kasun", "notes": SAID,
                    "created_at": "2026-10-19T14:00:00+00:00", "target_date": None, "deleted": False}]
    with FakeOllama({MODEL: [{}]}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "tidy")
        assert r["state"] == "succeeded", r["error"]
        assert r["result"]["taken"] == 1 and lh["deleted"] == ["/api/items/9"]
        (day,) = r["result"]["days"]
        assert lh["diary"][day]["title"] == "Login bug and the gym" and lh["diary"][day]["model"] == "T3"
        assert SAID in (tmp_path / "claude_stdin.txt").read_text(encoding="utf-8")
        assert not ol.requests  # Claude wrote it: nothing asked of the local models


def test_an_entry_you_edited_keeps_your_text_and_only_gets_the_new_part(tmp_path, monkeypatch):
    base, lh = fake_lifehub()
    argus, _vault = setup(tmp_path, monkeypatch, base)
    day = dy.which_day("today", dt.datetime.now()).isoformat()
    mine = "A slow morning. Fixed the login bug after lunch."
    lh["diary"][day] = {"day": day, "title": "Slow start", "entry": mine, "mood": "okay", "highlights": ["login bug"],
                        "people": [], "places": [], "tags": ["work"],
                        "said": [{"at": "13:00", "text": "fixed the bug"}], "edited_at": "2026-10-22T14:00:00Z"}
    rewritten = {**ENTRY, "title": "Films", "entry": "I watched a film in the evening.", "people": [], "places": [],
                 "learned": []}
    kept = {**rewritten, "entry": mine + "\n\nIn the evening I watched a film."}
    with FakeOllama({MODEL: [rewritten, kept]}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "tell", text="in the evening I watched a film")
        assert r["state"] == "succeeded", r["error"]
        e = lh["diary"][day]
        assert e["entry"].startswith(mine) and e["entry"].endswith("watched a film.")  # the rewrite was refused
        assert e["title"] == "Slow start" and e["highlights"][0] == "login bug"  # your title and list stay
        sent = json.loads(ol.requests[0]["messages"][1]["content"])
        assert sent["your_edited_entry"]["entry"] == mine


def test_rewrite_a_day_from_what_was_said(tmp_path, monkeypatch):
    """"Rewrite this day": the day is written again from everything said, nothing added (20 Nov was saved as typed)."""
    base, lh = fake_lifehub()
    argus, _vault = setup(tmp_path, monkeypatch, base)
    said = [{"at": "20:24", "text": "Kalana invite me to go on a trip with them to gall on 19,20 December"}]
    lh["diary"]["2026-11-20"] = {"day": "2026-11-20", "title": "Kalana invite me to go", "entry": said[0]["text"],
                                 "mood": "okay", "highlights": [], "people": [], "places": [], "tags": [], "said": said}
    good = {**ENTRY, "title": "A trip in December", "entry": "Kalana invited me on a trip on the 19th and 20th of "
            "December, and I said I'd come.", "people": ["Kalana"], "places": [], "learned": []}
    with FakeOllama({MODEL: [good]}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "rewrite", day="2026-11-20")
        assert r["state"] == "succeeded", r["error"]
        e = lh["diary"]["2026-11-20"]
        assert e["title"] == "A trip in December" and e["said"] == said  # rewritten, and nothing added to what was said
        assert r["result"]["say"].startswith("Rewrote")
        missing = run(cl, w, "rewrite", day="2026-11-01")
        assert missing["state"] == "dead" and "no diary entry" in missing["error"].lower()


def test_rewriting_a_day_you_edited_uses_your_edit_and_makes_it_ari_s_again(tmp_path, monkeypatch):
    # 20 Nov: saved as typed, then fixed by hand in Life Hub; "Rewrite this day" should still rewrite it
    base, lh = fake_lifehub()
    argus, _vault = setup(tmp_path, monkeypatch, base)
    said = [{"at": "20:21", "text": "implemented the neg deal improvement on country level"}]
    mine = "Implemented the neg deal improvement on country level. Trip to Galle with Kalana."
    lh["diary"]["2026-11-20"] = {"day": "2026-11-20", "title": "implemented the neg deal", "entry": mine,
                                 "mood": "okay", "highlights": [], "people": [], "places": [], "tags": [],
                                 "said": said, "edited_at": "2026-11-20T16:32:51Z"}
    good = {**ENTRY, "title": "Neg deal and a trip", "entry": "I implemented the neg deal improvement on country "
            "level, and Kalana and I are going to Galle.", "people": ["Kalana"], "places": ["Galle"], "learned": []}
    with FakeOllama({MODEL: [good]}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "rewrite", day="2026-11-20")
        assert r["state"] == "succeeded", r["error"]
        sent = json.loads(ol.requests[0]["messages"][1]["content"])
        assert "your_edited_entry" not in sent and mine in sent["said"]  # your edit is something you said now
        e = lh["diary"]["2026-11-20"]
        assert e["title"] == "Neg deal and a trip" and e["edited"] is False  # Ari's again
        assert e["said"][-1] == {"at": "edited", "text": mine}  # kept, so a later rewrite still has it


# ------------------------------------------------------------------ reminders for the morning brief

def seed_days(lh):
    today = dt.date.today()
    yday = (today - dt.timedelta(days=1)).isoformat()
    lh["diary"][yday] = {"day": yday, "title": "Slow day", "entry": "Quiet day. Dentist is tomorrow at 3:30.",
                         "said": [{"at": "20:00", "text": "dentist tomorrow at 3:30, and call Kasun"}]}
    lh["diary"][(today - dt.timedelta(days=20)).isoformat()] = {"entry": "too old to be read", "said": []}
    return today, yday


def claude_asked(tmp_path) -> bool:
    """Whether the fake Claude was given a prompt (its `auth status` check, with nothing on stdin, doesn't count)."""
    f = tmp_path / "claude_stdin.txt"
    return f.exists() and bool(f.read_text(encoding="utf-8").strip())


def claude_setup(tmp_path, monkeypatch, base):
    cmd = fake_claude(tmp_path, result=json.dumps({"reminders": [{"text": "Claude wrote this", "mentioned_on": "x"}]}))
    extra = "    T3: {provider: claude}\n  chain: [T1, T3]\n" + f"claude:\n  command: {json.dumps(cmd)}\n"
    return setup(tmp_path, monkeypatch, base, config="model: claude", extra=extra)  # even with the diary on Claude


def test_reminders_come_from_the_last_14_days_by_the_local_model_only(tmp_path, monkeypatch):
    base, lh = fake_lifehub()
    today, yday = seed_days(lh)
    argus, _ = claude_setup(tmp_path, monkeypatch, base)
    answer = {"reminders": [{"text": "Dentist", "time": "15:30", "mentioned_on": yday},
                            {"text": "Call Kasun", "time": None, "mentioned_on": yday},
                            {"text": "call kasun", "time": None, "mentioned_on": yday}]}
    invented = {"reminders": [{"text": "Dentist at 4:45", "time": "16:45", "mentioned_on": yday}]}
    with FakeOllama({MODEL: [invented, answer]}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "reminders")
        assert r["state"] == "succeeded", r["error"]
        assert r["result"]["for"] == today.isoformat() and r["result"]["days_read"] == 1
        assert r["result"]["reminders"] == [{"text": "Dentist", "time": "15:30", "mentioned_on": yday},
                                            {"text": "Call Kasun", "time": None, "mentioned_on": yday}]  # no repeat
        assert len(ol.requests) == 2  # the invented 4:45 was refused and asked again, on the local model
        sent = json.loads(ol.requests[0]["messages"][1]["content"])
        assert sent["today"]["date"] == today.isoformat() and [d["date"] for d in sent["diary"]] == [yday]
        assert "dentist tomorrow at 3:30" in sent["diary"][0]["said"]
        assert not claude_asked(tmp_path)  # Claude was never asked: the diary is private


def test_reminders_when_the_local_models_fail_still_never_ask_claude(tmp_path, monkeypatch):
    base, lh = fake_lifehub()
    seed_days(lh)
    argus, _ = claude_setup(tmp_path, monkeypatch, base)
    with FakeOllama({MODEL: ["not json at all"]}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "reminders")
        assert r["state"] == "succeeded", r["error"]
        assert r["result"]["reminders"] == [] and r["result"]["problem"]  # the brief just goes without the section
        assert not claude_asked(tmp_path)


def test_reminders_with_no_diary_entries_asks_no_model(tmp_path, monkeypatch):
    base, _lh = fake_lifehub()
    argus, _ = claude_setup(tmp_path, monkeypatch, base)
    with FakeOllama({MODEL: [{}]}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "reminders")
        assert r["result"] == {"for": dt.date.today().isoformat(), "days_read": 0, "reminders": []}
        assert not ol.requests and not claude_asked(tmp_path)


def test_the_reminders_check_and_the_schedule():
    ok = dy.Reminders(reminders=[dy.Reminder(text="Dentist at 3:30", time="15:30", mentioned_on="2026-11-18")])
    check = dy.reminders_check("dentist tomorrow at 3:30", {"2026-11-18"})
    assert check(ok, None) is None
    assert "numbers" in check(dy.Reminders(reminders=[dy.Reminder(text="Dentist at 4", mentioned_on="2026-11-18")]),
                              None)
    assert "HH:MM" in check(dy.Reminders(reminders=[dy.Reminder(text="x", time="3pm", mentioned_on="2026-11-18")]),
                            None)
    assert "mentioned_on" in check(dy.Reminders(reminders=[dy.Reminder(text="x", mentioned_on="2026-01-01")]), None)
    manifest = (ROOT / "plugins" / "diary" / "plugin.yaml").read_text(encoding="utf-8")
    assert 'workflow: reminders, cron: "0 4 * * *"' in manifest
    assert "workflows: [tell, read, rewrite, tidy, reminders, notes, ari_notes]" in manifest
    assert "{workflow: notes, cron: \"20 * * * *\"}" in manifest


# ------------------------------------------------------------------ notes for Ari's memory


def test_diary_notes_go_to_aris_memory_by_the_local_model_only(tmp_path, monkeypatch):
    base, lh = fake_lifehub()
    today, yday = seed_days(lh)
    lh["diary"][yday]["said"].append({"at": "20:05", "text": "the fridge at Abans was 189,000"})
    argus, _ = claude_setup(tmp_path, monkeypatch, base)
    when = (dt.date.fromisoformat(yday) + dt.timedelta(days=1)).isoformat()
    invented = {"notes": [{"text": "The fridge was 199,000", "kind": "price", "date": None}]}
    answer = {"notes": [{"text": "Dentist tomorrow at 3:30", "kind": "event", "date": when},
                        {"text": "The fridge at Abans was Rs 189,000", "kind": "price", "date": None}]}
    with FakeOllama({MODEL: [invented, answer]}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "notes")
        assert r["state"] == "succeeded", r["error"]
        assert r["result"]["days"] == 1 and len(r["result"]["kept"]) == 2
        assert len(ol.requests) == 2  # the invented 199,000 was refused and asked again
        facts = [m["fact"] for m in cl.get("/ari-memory")]
        d = dt.date.fromisoformat(yday)
        assert any(f.startswith(f"From my diary, {d.day} ") and "Dentist tomorrow at 3:30 (on " in f for f in facts)
        assert any("Abans was Rs 189,000" in f for f in facts)
        assert not claude_asked(tmp_path)
        # nothing changed: the next run reads no day and asks no model
        r2 = run(cl, w, "notes")
        assert r2["state"] == "succeeded" and r2["result"] == {"days": 0, "kept": []} and len(ol.requests) == 2


def test_memory_fact_says_where_and_when():
    wedding = dy.memory_fact("2026-12-01", {"text": "Kasun's wedding next Saturday", "date": "2026-12-05"})
    assert wedding == "From my diary, 1 Dec 2026: Kasun's wedding next Saturday (on Saturday 5 Dec 2026)"
    paid = dy.memory_fact("2026-12-01", {"text": "Paid 12,500 for the car service", "date": "2026-12-01"})
    assert paid == "From my diary, 1 Dec 2026: Paid 12,500 for the car service"


def test_notes_check_refuses_bad_dates_and_invented_numbers():
    check = dy.notes_check("the fridge was 189,000 on the 14th")
    assert check(dy.Notes(notes=[{"text": "Fridge 189,000", "kind": "price"}]), None) is None
    assert "weren't in the diary" in check(dy.Notes(notes=[{"text": "Fridge 199,000", "kind": "price"}]), None)
    assert "YYYY-MM-DD" in check(dy.Notes(notes=[{"text": "Fridge", "kind": "price", "date": "14th"}]), None)
