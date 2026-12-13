"""Work log: Claude Code's Session entries in Notion go into the diary once, and are marked Synced."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from argus.worker import PermanentError, ToolFailed, workflows

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("t_worklog", ROOT / "plugins" / "worklog" / "plugin.py")
wl = importlib.util.module_from_spec(spec)
_saved = dict(workflows.REGISTRY.items)
workflows.REGISTRY.items.clear()
try:
    spec.loader.exec_module(wl)
finally:
    workflows.REGISTRY.items.clear()
    workflows.REGISTRY.items.update(_saved)

DB = "43005562dec6819bab7be02c0df8637f"


def test_the_database_from_its_link_or_id():
    assert wl.database_id(f"https://www.notion.so/me/Work-log-{DB}?v=abc") == DB
    assert wl.database_id("43005562-dec6-819b-ab7b-e02c0df8637f") == DB
    with pytest.raises(PermanentError):
        wl.database_id("")


def test_what_goes_to_the_diary():
    blocks = [{"type": "bulleted_list_item", "bulleted_list_item": {"rich_text": [{"plain_text": "Fixed the "},
                                                                                   {"plain_text": "login bug."}]}},
              {"type": "paragraph", "paragraph": {"rich_text": []}},
              {"type": "divider", "divider": {}},
              {"type": "to_do", "to_do": {"rich_text": [{"plain_text": "Deploy tomorrow"}]}}]
    lines = wl.block_lines(blocks)
    assert lines == ["Fixed the login bug.", "Deploy tomorrow"]
    assert wl.diary_words("OMS release prep", lines) == (
        "At work (from my Claude Code work log): OMS release prep. Fixed the login bug. Deploy tomorrow.")
    assert len(wl.diary_words("x", ["y" * 5000])) == wl.MAX_TEXT


def page(pid, title, day):
    return {"id": pid, "created_time": "2026-12-01T10:00:00.000Z",
            "properties": {"Name": {"title": [{"plain_text": title}]}, "Date": {"date": {"start": day}}}}


class Store(dict):
    def set(self, k, v):
        self[k] = v


class Ctx:
    def __init__(self, dry_run=False, refuse=()):
        self.dry_run, self.refuse = dry_run, set(refuse)
        self.config, self.input, self.secrets = {"database": DB}, {}, {}
        self.store = Store()
        self.tools: list = []

    def step(self, _name, fn, *a):
        return fn(*a)

    def tool(self, name, args=None):
        if args["day"] in self.refuse:
            raise ToolFailed("that day hasn't happened yet")
        self.tools.append((name, args))
        return {"saved": args["day"]}


def fake_notion(pages, patched, fail_patch=False):
    def notion(ctx, method, path, body=None):
        if method == "POST" and path == f"/databases/{DB}/query":
            assert body["filter"]["and"][0] == {"property": "Diary", "status": {"equals": "New"}}
            assert body["filter"]["and"][1] == {"property": "Kind", "select": {"equals": "Session"}}
            return {"results": [p for p in pages if p["id"] not in patched], "has_more": False}
        if method == "GET" and path.startswith("/blocks/"):
            return {"results": [{"type": "bulleted_list_item",
                                 "bulleted_list_item": {"rich_text": [{"plain_text": f"work in {path[8:10]}"}]}}]}
        if method == "PATCH":
            if fail_patch:
                raise OSError("Notion isn't answering")
            assert body == {"properties": {"Diary": {"status": {"name": "Synced"}}}}
            patched.add(path.removeprefix("/pages/"))
            return {}
        raise AssertionError((method, path))
    return notion


def test_new_sessions_go_into_their_day_and_are_marked_synced(monkeypatch):
    patched: set = set()
    pages = [page("p1", "Notion setup", "2026-12-08"), page("p2", "OMS fix", "2026-12-09")]
    monkeypatch.setattr(wl, "notion", fake_notion(pages, patched))
    ctx = Ctx()
    out = wl.sync(ctx)
    head = "At work (from my Claude Code work log): "
    assert ctx.tools == [("diary_add", {"text": head + "Notion setup. work in p1.", "day": "2026-12-08"}),
                         ("diary_add", {"text": head + "OMS fix. work in p2.", "day": "2026-12-09"})]
    assert patched == {"p1", "p2"} and out["say"] == "Added 2 work log entries to your diary."
    again = wl.sync(ctx)  # nothing New any more
    assert again["say"] == "Nothing new in your work log." and len(ctx.tools) == 2


def test_an_entry_is_never_added_twice_when_marking_it_fails(monkeypatch):
    patched: set = set()
    pages = [page("p1", "Notion setup", "2026-12-08")]
    monkeypatch.setattr(wl, "notion", fake_notion(pages, patched, fail_patch=True))
    ctx = Ctx()
    with pytest.raises(OSError):
        wl.sync(ctx)  # added, but Notion went away before it was marked: the job is tried again
    assert len(ctx.tools) == 1 and ctx.store["added"] == ["p1"]
    monkeypatch.setattr(wl, "notion", fake_notion(pages, patched))
    wl.sync(ctx)
    assert len(ctx.tools) == 1 and patched == {"p1"}  # only marked this time


def test_a_day_the_diary_refuses_stays_new(monkeypatch):
    patched: set = set()
    monkeypatch.setattr(wl, "notion", fake_notion([page("p1", "Later", "2026-12-31")], patched))
    out = wl.sync(Ctx(refuse={"2026-12-31"}))
    assert out["failed"][0]["day"] == "2026-12-31" and patched == set()
    assert out["say"] == "Added 0 work log entries to your diary. 1 couldn't go in."


def test_dry_run_only_says_what_it_would_add(monkeypatch):
    patched: set = set()
    monkeypatch.setattr(wl, "notion", fake_notion([page("p1", "Notion setup", "2026-12-08")], patched))
    ctx = Ctx(dry_run=True)
    out = wl.sync(ctx)
    assert ctx.tools == [] and patched == set() and out["added"][0]["would_add"].startswith("At work")


def test_without_a_token_the_hourly_run_says_so_but_the_button_fails():
    ctx = Ctx()
    ctx.input = {"_schedule": "worklog.sync.0"}
    out = wl.sync(ctx)
    assert out["set_up"] is False and "argus.yaml" in out["say"] and ctx.tools == []
    ctx.input = {}
    with pytest.raises(PermanentError, match="NOTION_TOKEN"):
        wl.sync(ctx)
