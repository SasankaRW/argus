"""The notes vault kept organised: no repeats, a busy note never loses a capture, an unanswered question still gets
the note filed (and listed to check), the filer sees every topic, and the maps and canvas follow the notes."""

from __future__ import annotations

import json
from pathlib import Path

from argus.worker import Worker
from fakes import FakeOllama
from test_vault import MODEL, age, run, setup, vt
from test_worker import Server, client, wait_for

QUOTED = "Scans are done.\n\n> [!quote]- What I said\n> medical center does scans only on Tuesdays and Thursdays\n"


def test_the_same_words_are_spotted_in_a_note():
    note = "# Medical Visits\n\n## 2026-11-27\n\nThe medical center does scans only on Tuesdays and Thursdays.\n"
    assert vt.said_core(QUOTED) == "medical center does scans only on tuesdays and thursdays"
    assert vt.already_there(note, QUOTED)
    assert not vt.already_there(note, "Scans need a referral letter from the doctor.")
    assert not vt.already_there(note, "ok")  # too short to say


def topic(vault: Path, area: str, title: str, body: str, summary: str = "", related: tuple = ()) -> Path:
    p = vault / "Topics" / area / f"{title}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    meta = f"---\narea: {area}\nsummary: {summary}\ncreated: 2026-11-0{len(title) % 9 + 1}\n---\n" if summary else ""
    rel = ("\n## Related\n\n" + "".join(f"- [[{r}]]\n" for r in related)) if related else ""
    p.write_text(f"{meta}# {title}\n\n{body}\n{rel}", encoding="utf-8")
    age(p)
    return p


def test_maps_and_canvas_follow_the_notes(tmp_path, monkeypatch):
    argus, vault = setup(tmp_path, monkeypatch)
    topic(vault, "Health", "Medical Visits", "Scans on Tuesdays.", "Scan days and clinic visits", ("Diet",))
    topic(vault, "Health", "Diet", "Koththu mee makes me hungry.", "What I eat and avoid", ("Medical Visits",))
    topic(vault, "Work", "Trading Gateway", "msgtyp 1579 for basket orders.", "Gateway messages and config")
    with FakeOllama({MODEL: []}) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        r = run(cl, w, "tidy")  # no canvas yet: tidy draws it
        assert r["state"] == "succeeded", r["error"]
    page = (vault / "Maps" / "Health map.md").read_text(encoding="utf-8")
    assert "- [[Medical Visits]] – Scan days and clinic visits" in page and "- [[Diet]] – What I eat and avoid" in page
    canvas = json.loads((vault / "Maps" / "Vault map.canvas").read_text(encoding="utf-8"))
    groups = {n["label"]: n for n in canvas["nodes"] if n["type"] == "group"}
    assert set(groups) == {"Health", "Work"} and groups["Health"]["color"] != groups["Work"]["color"]
    files = {n["file"]: n for n in canvas["nodes"] if n["type"] == "file"}
    assert {"Home.md", "Topics/Health/Diet.md", "Topics/Work/Trading Gateway.md", "Maps/Health map.md"} <= set(files)
    by_id = {n["id"]: n for n in canvas["nodes"]}
    links = {frozenset((by_id[e["fromNode"]].get("file"), by_id[e["toNode"]].get("file"))) for e in canvas["edges"]}
    assert frozenset(("Topics/Health/Diet.md", "Topics/Health/Medical Visits.md")) in links  # once, not twice
    assert sum(1 for e in canvas["edges"] if "home" in e["fromNode"]) == 2  # Home to each area's map
    g = groups["Health"]
    for t in ("Topics/Health/Diet.md", "Topics/Health/Medical Visits.md"):  # the topics sit inside their group
        n = files[t]
        assert g["x"] <= n["x"] and n["x"] + n["width"] <= g["x"] + g["width"]
        assert g["y"] <= n["y"] and n["y"] + n["height"] <= g["y"] + g["height"]


def test_a_repeat_is_not_added_and_a_busy_note_is_filed_later(tmp_path, monkeypatch):
    replies = {MODEL: [{"action": "add", "note": "Medical Visits", "confidence": 0.9, "summary": "x"}] * 3}
    argus, vault = setup(tmp_path, monkeypatch)
    note = topic(vault, "Health", "Medical Visits",
                 "## 2026-11-27\n\nThe medical center does scans only on Tuesdays and Thursdays.", "Scan days")
    with FakeOllama(replies) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        cap = vault / "00 Inbox" / "again.md"
        cap.write_text("---\nsource: diary\n---\n" + QUOTED, encoding="utf-8")
        r = run(cl, w, "file", path=str(cap))
        assert r["state"] == "succeeded" and "already in Medical Visits" in r["result"]["why"], r
        assert not cap.exists() and (vault / "00 Inbox" / "_done" / "again.md").exists()
        assert note.read_text(encoding="utf-8").count("Tuesdays and Thursdays") == 1

        note.touch()  # you are editing it right now
        cap2 = vault / "00 Inbox" / "new fact.md"
        cap2.write_text("Bring the referral letter to the scan.", encoding="utf-8")
        r = run(cl, w, "file", path=str(cap2))
        assert r["state"] == "succeeded" and r["result"]["later"] == "new fact.md", r  # not dead, not lost
        assert cap2.exists()
        age(note)
        age(cap2)
        t = run(cl, w, "tidy")  # the leftover sweep files it now
        assert t["state"] == "succeeded", t["error"]
        assert "Bring the referral letter" in note.read_text(encoding="utf-8") and not cap2.exists()


def test_an_unanswered_question_files_at_the_best_guess_and_lists_it(tmp_path, monkeypatch):
    replies = {MODEL: [{"action": "new", "area": "Health", "title": "Medical Visits", "confidence": 0.2,
                        "summary": "Scan days"}]}
    # questions expire after about two seconds here (an hour or more for real)
    argus, vault = setup(tmp_path, monkeypatch, extra="  chain: [T1]\napprovals:\n  expire_hours: 0.0006\n")
    with FakeOllama(replies) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        cap = vault / "00 Inbox" / "scan.md"
        cap.write_text("Scans only on Tuesdays and Thursdays.", encoding="utf-8")
        r = run(cl, w, "file", path=str(cap))
        assert r["state"] == "waiting"  # not sure: it asks
        a = wait_for(lambda: cl.get("/approvals?state=pending"))[0]
        wait_for(lambda: cl.get(f"/approvals/{a['id']}")["state"] == "expired", timeout=15)  # nobody answered
        w.run_once(wait=2)
        done = wait_for(lambda: (j := cl.get(f"/jobs/{r['id']}"))["state"] in ("succeeded", "dead") and j, timeout=15)
        assert done["state"] == "succeeded", done["error"]
        assert (vault / "Topics" / "Health" / "Medical Visits.md").exists() and not cap.exists()
        check = (vault / "Maps" / "To check.md").read_text(encoding="utf-8")
        assert "went to [[Medical Visits]]" in check


def test_the_filer_sees_every_topic_and_may_pick_one_beyond_the_closest(tmp_path, monkeypatch):
    replies = {MODEL: [{"action": "add", "note": "Food and Restaurants", "confidence": 0.9, "summary": "x"}]}
    argus, vault = setup(tmp_path, monkeypatch)
    for i in range(8):  # more topics than the closest six
        topic(vault, "Work", f"System {i}", f"Notes about system {i} and its gateway config.", f"System {i}")
    food = topic(vault, "Personal Life", "Food and Restaurants", "Land of the Kings: get the half and half.",
                 "Places to eat and what to order")
    with FakeOllama(replies) as ol, Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop"], ollama_url=ol.url, watch_folders=False)
        w.register()
        cap = vault / "00 Inbox" / "noodles.md"
        cap.write_text("Gateway config system notes: koththu mee left me hungry, skip it.", encoding="utf-8")
        r = run(cl, w, "file", path=str(cap))
        assert r["state"] == "succeeded" and r["result"]["title"] == "Food and Restaurants", r
        sent = json.loads(ol.requests[0]["messages"][1]["content"])
        assert len(sent["topics"]) == 9 and {"title": "Food and Restaurants", "area": "Personal Life",
                                              "about": "Places to eat and what to order"} in sent["topics"]
        assert "koththu mee" in food.read_text(encoding="utf-8")
