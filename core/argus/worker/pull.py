"""Download a model into Ollama (Helios > Models > Add a model > Download one), with progress for Helios."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

from .workflows import Context, PermanentError, workflow

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/]*(:[A-Za-z0-9._\-]+)?$")
EVERY_PCT = 2  # a progress event at most every 2%...
EVERY_S = 3.0  # ...or 3 seconds


def ollama_url(ctx: Context) -> str:
    """The Ollama this worker's models use (the PC's own, 127.0.0.1, unless the config says otherwise)."""
    for p in (getattr(ctx._router, "providers", None) or {}).values():
        if getattr(p, "kind", "") == "ollama" and getattr(p, "url", None):
            return p.url
    return "http://127.0.0.1:11434"


def read_pull(lines, report) -> dict:
    """Ollama's streamed pull: JSON lines with status, total and completed per layer. Reports the biggest layer's
    progress (the weights); an error line fails the download."""
    total = done = 0
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        if msg.get("error"):
            raise PermanentError(f"Ollama: {msg['error']}")
        t, c = msg.get("total") or 0, msg.get("completed") or 0
        if t >= total and t:
            total, done = t, c
        report(str(msg.get("status") or ""), done, total)
        if msg.get("status") == "success":
            return {"total": total}
    raise RuntimeError("the download stopped before it finished")  # retried: Ollama resumes where it was


@workflow("models", "pull")
def pull(ctx: Context):
    name = str(ctx.input.get("name") or "").strip()
    if not NAME.match(name) or len(name) > 100:
        raise PermanentError(f"not an Ollama model name: {name!r}")
    last = {"pct": -100.0, "at": 0.0}

    def report(status: str, done: int, total: int) -> None:
        pct = round(done / total * 100, 1) if total else 0.0
        now = time.monotonic()
        if status != "success" and pct - last["pct"] < EVERY_PCT and now - last["at"] < EVERY_S:
            return
        last.update(pct=pct, at=now)
        ctx.progress("model.pull", {"name": name, "status": status, "done": done, "total": total, "pct": pct})

    def run() -> dict:
        req = urllib.request.Request(ollama_url(ctx).rstrip("/") + "/api/pull",
                                     data=json.dumps({"model": name, "stream": True}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                got = read_pull((line.decode("utf-8", "replace") for line in r), report)
        except urllib.error.HTTPError as e:
            raise PermanentError(f"Ollama: {e.read().decode('utf-8', 'replace')[:300]}") from None
        return {"name": name, "size": got["total"]}

    return ctx.step("pull", run)
