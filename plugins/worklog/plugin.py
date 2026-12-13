"""Work log: the sessions Claude Code logs in Notion go into your diary.

Claude Code adds an entry to the Notion "Work log" database at the end of each working session (Kind = Session,
Diary = New). Every hour this looks for those, adds each to its day in the diary (the diary plugin's `tell`, so Ari
writes the day again from everything said that day, your own words kept) and marks it Synced in Notion. Code notes
(Kind = Code note) and entries marked Skip stay in Notion.

Notion is reached with an internal integration (NOTION_TOKEN in Argus's .env, or notion.token in argus.yaml) that
the Work log database is shared with; nothing else in Notion can be read. An entry already added is remembered, so a
failed "mark Synced" never adds it to the diary twice.
"""

from __future__ import annotations

import json
import re
from typing import Any

from argus.worker import Context, PermanentError, ToolFailed, workflow

PLUGIN = "worklog"
API = "https://api.notion.com/v1"
VERSION = "2022-06-28"
MAX_TEXT = 3000  # what goes to the diary for one session


def database_id(value: str) -> str:
    """The database's id from its link or id ("https://www.notion.so/x/43005562dec6...?v=..." or with dashes)."""
    m = re.search(r"([0-9a-fA-F]{32})", str(value or "").replace("-", ""))
    if not m:
        raise PermanentError("set the Work log database (its Notion link or id) in the plugin's settings")
    return m.group(1).lower()


def notion(ctx: Context, method: str, path: str, body: Any = None) -> Any:
    token = ctx.secrets.get("NOTION_TOKEN")
    if not token:
        raise PermanentError("put your Notion integration's secret in argus.yaml (notion: token:) "
                             "or in Argus's .env as NOTION_TOKEN")
    try:
        status, raw = ctx.http.request(method, API + path, json_body=body, headers={
            "Authorization": f"Bearer {token}", "Notion-Version": VERSION, "Accept": "application/json"})
    except OSError:
        raise OSError("Notion isn't answering") from None  # a network blip: the job is tried again later
    if status == 401:
        raise PermanentError("Notion refused NOTION_TOKEN: copy the integration's secret again")
    if status == 404:
        raise PermanentError("Notion can't see the Work log: share the database with your Argus integration")
    if status >= 400:
        try:
            detail = json.loads(raw).get("message")
        except (ValueError, AttributeError):
            detail = None
        raise PermanentError(f"Notion: {detail or f'HTTP {status}'}")
    return json.loads(raw) if raw else None


def plain(rich: list | None) -> str:
    return "".join(str(r.get("plain_text") or "") for r in rich or [] if isinstance(r, dict)).strip()


def entry_of(page: dict) -> dict:
    """{id, title, day} from a Work log page."""
    props = page.get("properties") or {}
    title = plain((props.get("Name") or {}).get("title"))
    date = ((props.get("Date") or {}).get("date") or {}).get("start") or page.get("created_time") or ""
    return {"id": page["id"], "title": title, "day": str(date)[:10]}


def block_lines(blocks: list[dict]) -> list[str]:
    """The text of a page's blocks: paragraphs, bullets, numbered items, to-dos, headings and quotes."""
    out = []
    for b in blocks:
        kind = b.get("type")
        text = plain(((b.get(kind) or {}) if isinstance(kind, str) else {}).get("rich_text"))
        if text:
            out.append(text)
    return out


def diary_words(title: str, lines: list[str]) -> str:
    """What goes to the diary for one session, as one paragraph: "At work (from my Claude Code work log): …"."""
    parts = [title.rstrip(".")] if title else []
    parts += [" ".join(x.split()).rstrip(".") for x in lines]
    text = "At work (from my Claude Code work log): " + ". ".join(p for p in parts if p) + "."
    return text[:MAX_TEXT]


def new_sessions(ctx: Context, db: str) -> list[dict]:
    """Every Session entry still marked New, oldest day first."""
    body: dict[str, Any] = {"filter": {"and": [{"property": "Diary", "status": {"equals": "New"}},
                                               {"property": "Kind", "select": {"equals": "Session"}}]},
                            "sorts": [{"property": "Date", "direction": "ascending"}], "page_size": 100}
    out: list[dict] = []
    for _ in range(10):  # 1000 entries at most in one run
        r = notion(ctx, "POST", f"/databases/{db}/query", body) or {}
        out += [entry_of(p) for p in r.get("results") or [] if isinstance(p, dict) and p.get("id")]
        if not r.get("has_more"):
            break
        body["start_cursor"] = r.get("next_cursor")
    return out


@workflow(PLUGIN, "sync")
def sync(ctx: Context):
    if "_schedule" in ctx.input and not ctx.secrets.get("NOTION_TOKEN"):  # not set up: say so, don't fail every hour
        return {"added": [], "failed": [], "set_up": False,
                "say": "The work log isn't connected yet: put your Notion integration's secret in argus.yaml "
                       "(notion: token:)."}
    db = database_id(str(ctx.config.get("database") or ""))
    todo = ctx.step("find", lambda: new_sessions(ctx, db))
    done = set(ctx.store.get("added") or []) if ctx.store else set()
    added, failed = [], []
    for e in todo:
        if not e["day"]:
            continue
        pid = e["id"]
        if pid not in done:
            lines = ctx.step(f"read {pid}", lambda pid=pid: block_lines(
                (notion(ctx, "GET", f"/blocks/{pid}/children?page_size=100") or {}).get("results") or []))
            text = diary_words(e["title"], lines)
            if ctx.dry_run:
                added.append({"day": e["day"], "title": e["title"], "would_add": text})
                continue
            try:
                ctx.step(f"diary {pid}", lambda text=text, day=e["day"]: ctx.tool("diary_add", {"text": text,
                                                                                               "day": day}))
            except ToolFailed as err:  # a day the diary refuses (in the future, say): left New, said in the result
                failed.append({"day": e["day"], "title": e["title"], "why": str(err)[:200]})
                continue
            done.add(pid)
            ctx.store.set("added", sorted(done)[-2000:])
        ctx.step(f"synced {pid}", lambda pid=pid: notion(ctx, "PATCH", f"/pages/{pid}",
                                                         {"properties": {"Diary": {"status": {"name": "Synced"}}}}))
        added.append({"day": e["day"], "title": e["title"]})
    n = len(added)
    say = ("Nothing new in your work log." if not n and not failed else
           f"Added {n} work log entr{'y' if n == 1 else 'ies'} to your diary."
           + (f" {len(failed)} couldn't go in." if failed else ""))
    return {"added": added, "failed": failed, "say": say}
