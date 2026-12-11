"""Ari's note on each day (what it did for you, what came up, what it remembered): for Life Hub's diary."""

from __future__ import annotations

import re
import time
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from ...ari import day_note
from ...tools import Tool
from ._deps import Deps

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _day(value: str) -> str:
    if not _DAY.match(value):
        raise HTTPException(status_code=422, detail="a day looks like 2026-12-11")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=422, detail="not a real day") from None
    return value


def build_router(deps: Deps) -> APIRouter:
    argus = deps.argus
    router = APIRouter()
    guarded = deps.guarded
    tools = deps.tools

    def private_tools() -> set[str]:
        return {t.name for t in tools.all().values() if t.private}

    # registered before the chat routes: "/ari/days" must not be read as a chat called "days"
    @router.get("/ari/days", dependencies=guarded)
    async def ari_days(start: str = Query(...), end: str = Query(...)) -> list[dict]:
        """The days from `start` to `end` (YYYY-MM-DD, both included, at most 62 days) that have a note,
        oldest first."""
        a, b = date.fromisoformat(_day(start)), date.fromisoformat(_day(end))
        if b < a or (b - a).days >= day_note.MAX_DAYS:
            raise HTTPException(status_code=422, detail=f"start must not be after end, and at most "
                                                        f"{day_note.MAX_DAYS} days apart")
        priv = private_tools()
        return await argus.store.read(lambda c: day_note.days(c, start, end, priv))

    @router.get("/ari/days/{day}", dependencies=guarded)
    async def ari_day(day: str) -> dict:
        """One day's note ({day, note: {did, talked_about, remembered, counts}, memories, updated_at}); a day with
        nothing in it has empty lists and updated_at null."""
        _day(day)
        priv = private_tools()
        return await argus.store.read(lambda c: day_note.build(c, day, priv))

    async def _note(x: dict[str, Any]) -> dict:
        day = str(x.get("day") or day_note.today(time.time()))
        _day(day)
        priv = private_tools()
        return await argus.store.read(lambda c: day_note.build(c, day, priv))

    tools.builtin["ari_day_note"] = Tool(
        "ari_day_note", "(Ari's day) the note Ari keeps on one day: what it did, what came up, what it remembered",
        {"day": {"type": "string", "description": "YYYY-MM-DD (today by default)"}}, [], fn=_note, for_ari=False,
        for_mcp=False)
    return router
