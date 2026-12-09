"""The tier router: ask the cheapest model that can do the job, check the answer in code, escalate if not.

    answer = router.ask(
        playbook="Classify the file into one of the allowed categories.",
        input={"filename": "lecture_07.pdf"},
        schema=Category,                         # a Pydantic model: the answer must parse into it
        check=lambda out, inp: None if out.category in ALLOWED else f"{out.category!r} is not allowed",
    )
    answer.value     # a Category instance
    answer.tier      # "T1", or "T2" if T1 kept failing

For each tier in the chain (default T1 -> T2 -> T3):
  1. Ask the board for a permit (circuit breaker closed? Claude budget left?). No permit: skip the tier.
  2. Call the model. A timeout or error is reported to the board (breaker) and moves on to the next tier.
  3. Parse the reply as JSON, validate it against the schema, run the check. All good: done.
     Otherwise try again on the same tier, telling the model what was wrong (`attempts_per_tier` times).
  4. Still failing: escalate. The next tier sees the input plus what the lower tier answered and why it
     was rejected, so it gets advice for free.

Every request, reply, failed check and escalation is sent as an event, so Helios draws plugin -> T1,
T1 -> T2 and so on, and the job's history shows the whole conversation.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from .providers import ModelError, ModelTimeout, Reply


class EscalationExhausted(Exception):
    """Every tier in the chain failed or was unavailable. Retrying the job later may succeed."""

    def __init__(self, message: str, trail: list[dict[str, Any]]):
        super().__init__(message)
        self.trail = trail


class Provider(Protocol):
    kind: str

    def chat(self, system: str, messages: list[dict[str, str]], schema: dict | None = None) -> Reply: ...


class Board(Protocol):
    """What the router needs from argusd (or a fake in tests)."""

    def permit(self, tier: str) -> dict[str, Any]: ...

    def report(self, tier: str, ok: bool, latency_ms: float | None, error: str | None) -> None: ...

    def event(self, kind: str, src: str | None, dst: str | None, data: dict[str, Any]) -> None: ...

    # optional: `call(record)` keeps each model call (prompt, reply, verdict) for Helios > Models > Calls


@dataclass
class Answer:
    value: Any
    tier: str
    attempts: int
    latency_ms: float
    trail: list[dict[str, Any]] = field(default_factory=list)


Check = Callable[[Any, Any], "str | None"]

_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S)


def parse_json(text: str) -> Any:
    """Parse a model's JSON reply, forgiving code fences and chatter around one JSON object."""
    t = text.strip()
    m = _FENCE.match(t)
    if m:
        t = m.group(1)
    try:
        return json.loads(t)
    except ValueError:
        start, end = t.find("{"), t.rfind("}")
        if start != -1 and end > start:
            return json.loads(t[start:end + 1])
        raise


CALL_TEXT_MAX = 60_000  # characters of a prompt or reply kept in the call log


def _sent(messages: list[dict[str, Any]]) -> str:
    """The messages as sent, for the call log: text only (pictures are counted, never kept)."""
    out = [{"role": m.get("role"), "content": str(m.get("content") or "")[:CALL_TEXT_MAX]} for m in messages]
    return json.dumps(out, ensure_ascii=False)


def _tokens(meta: dict[str, Any]) -> tuple[int | None, int | None]:
    """(in, out) from a reply's details: Ollama's counts, or Claude's usage."""
    usage = meta.get("usage")
    u: dict[str, Any] = usage if isinstance(usage, dict) else {}
    tin = meta.get("prompt_eval_count", u.get("input_tokens"))
    tout = meta.get("eval_count", u.get("output_tokens"))
    return (int(tin) if isinstance(tin, (int, float)) else None, int(tout) if isinstance(tout, (int, float)) else None)


def _clip(v: Any, n: int = 400) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"


class Router:
    def __init__(self, providers: dict[str, Provider], board: Board, *, chain: list[str],
                 attempts_per_tier: int = 2, source: str = "worker", clock: Callable[[], float] = time.perf_counter):
        self.providers = providers
        self.board = board
        self.chain = list(chain)
        self.attempts = attempts_per_tier
        self.source = source  # the component asking (the plugin), for the map
        self.clock = clock
        self.current_tier: str | None = None  # the tier being tried right now (checks may look at it)

    def _record(self, tier: str, provider: Any, attempt: int, system: str, messages: list[dict[str, Any]],
                verdict: str, *, reply: Reply | None = None, reason: str | None = None,
                latency_ms: float | None = None) -> None:
        """One call for the call log (best effort: a log that fails never fails the answer)."""
        keep = getattr(self.board, "call", None)
        if keep is None:
            return
        tin, tout = _tokens(reply.meta) if reply is not None else (None, None)
        try:
            keep({"tier": tier, "provider": getattr(provider, "kind", ""), "model": getattr(provider, "model", None),
                  "attempt": attempt, "verdict": verdict, "reason": (reason or "")[:2000] or None,
                  "latency_ms": round(latency_ms if latency_ms is not None else (reply.latency_ms if reply else 0)),
                  "tokens_in": tin, "tokens_out": tout,
                  "images": sum(len(m.get("images") or []) for m in messages),
                  "system": system[:CALL_TEXT_MAX], "prompt": _sent(messages),
                  "reply": (reply.text[:CALL_TEXT_MAX] if reply is not None else None)})
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _live(live: Any, record: dict) -> None:
        if live is None:
            return
        try:
            live(record)
        except Exception:  # noqa: BLE001 - only a view
            pass

    def _streamer(self, live: Any, info: dict, on_text: Any) -> Any:
        """The text as it arrives: to the caller's on_text (Ari speaking early) and to the live view."""
        t0 = self.clock()

        def got(text: str) -> None:
            if on_text is not None:
                on_text(text)
            self._live(live, {"state": "text", **info, "text": text[-600:], "ms": round((self.clock() - t0) * 1000)})

        return got

    def ask(self, playbook: str, input: Any, *, schema: type[BaseModel] | None = None, check: Check | None = None,
            chain: list[str] | None = None, attempts: int | None = None, images: list[str] | None = None,
            advice: str | None = None, web: bool = False, on_text: Any = None, temperature: float = 0.0) -> Answer:
        """`on_text(text_so_far)`: the first try of the first tier streams its answer there (Ollama only), so the
        start of a reply can be used before it is done; later tries don't (their text would contradict it).
        `images`: base64-encoded pictures for a vision model (sent with the first message).
        `advice`: what went wrong before (another chain already tried), handed to the first tier."""
        tiers = chain or self.chain
        tries = attempts or self.attempts
        if isinstance(schema, dict):  # a plain JSON schema (replaying a stored playbook): answers are parsed JSON
            json_schema = schema
        else:
            json_schema = schema.model_json_schema() if schema is not None else None
        system = playbook.strip()
        if json_schema is not None:
            system += "\n\nReply with only a JSON object that matches the given schema. No extra text."
        task = input if isinstance(input, str) else json.dumps(input, ensure_ascii=False, indent=2, default=str)
        trail: list[dict[str, Any]] = []
        # advice: what the previous tier got wrong, handed up the chain
        prev: str | None = None

        for tier in tiers:
            comp = tier.lower()
            provider = self.providers.get(tier)
            if provider is None:
                trail.append({"tier": tier, "skipped": "not available on this worker"})
                continue
            if prev is not None:
                self.board.event("model.escalated", prev.lower(), comp,
                                 {"from_tier": prev, "to_tier": tier, "reason": _clip(advice or "", 200)})
            self.current_tier = tier
            messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
            if images:
                messages[0]["images"] = list(images)
            if advice:
                messages[0]["content"] += f"\n\nA smaller model tried this first and failed:\n{advice}"
            for attempt in range(1, tries + 1):
                # a permit per call: the breaker may have opened meanwhile, and each Claude call costs budget
                permit = self.board.permit(tier)
                if not permit.get("allowed"):
                    trail.append({"tier": tier, "attempt": attempt, "skipped": permit.get("reason")})
                    self.board.event("model.skipped", self.source, comp,
                                     {"tier": tier, "reason": permit.get("reason")})
                    break
                self.board.event("model.request", self.source, comp, {"tier": tier, "attempt": attempt})
                t0 = self.clock()
                live = getattr(self.board, "live", None)  # the console's "model, live" (best effort)
                info = {"tier": tier, "model": getattr(provider, "model", None), "attempt": attempt,
                        "prompt_chars": len(system) + sum(len(str(m.get("content") or "")) for m in messages)}
                self._live(live, {"state": "start", **info})
                try:
                    extra: dict[str, Any] = {"web": True} if web and getattr(provider, "kind", "") == "claude" else {}
                    first = on_text is not None and tier == tiers[0] and attempt == 1
                    if getattr(provider, "kind", "") == "ollama" and (first or live is not None):
                        extra["on_text"] = self._streamer(live, info, on_text if first else None)
                    if temperature and getattr(provider, "kind", "") == "ollama":
                        extra["temperature"] = temperature
                    reply = provider.chat(system, messages, json_schema, **extra)
                except ModelError as e:
                    ms = (self.clock() - t0) * 1000
                    self.board.report(tier, False, ms, str(e))
                    kind = "model.timeout" if isinstance(e, ModelTimeout) else "model.error"
                    self.board.event(kind, comp, self.source, {"tier": tier, "error": _clip(str(e), 200)})
                    self._record(tier, provider, attempt, system, messages, "error", reason=str(e), latency_ms=ms)
                    self._live(live, {"state": "end", **info, "verdict": "error", "why": _clip(str(e), 160),
                                      "ms": round(ms)})
                    trail.append({"tier": tier, "attempt": attempt, "error": str(e)})
                    break  # an unreachable model won't improve on a retry; move up the chain
                self.board.report(tier, True, reply.latency_ms, None)
                value, problem = self._judge(reply.text, input, schema, check)
                self._record(tier, provider, attempt, system, messages, "ok" if problem is None else "rejected",
                             reply=reply, reason=problem)
                tin, tout = _tokens(reply.meta)
                self._live(live, {"state": "end", **info, "verdict": "ok" if problem is None else "rejected",
                                  "why": _clip(problem, 160) if problem else None, "ms": round(reply.latency_ms),
                                  "text": reply.text[-600:], "tokens_in": tin, "tokens_out": tout})
                if problem is None:
                    self.board.event("model.reply", comp, self.source,
                                     {"tier": tier, "attempt": attempt, "ok": True,
                                      "latency_ms": round(reply.latency_ms)})
                    trail.append({"tier": tier, "attempt": attempt, "ok": True})
                    return Answer(value, tier, len(trail), reply.latency_ms, trail)
                self.board.event("check.failed", comp, self.source,
                                 {"tier": tier, "attempt": attempt, "reason": _clip(problem, 200)})
                trail.append({"tier": tier, "attempt": attempt, "rejected": problem, "reply": _clip(reply.text)})
                advice = f"Its answer: {_clip(reply.text)}\nWhy it was rejected: {problem}"
                messages = [*messages, {"role": "assistant", "content": reply.text},
                            {"role": "user", "content": f"That answer was rejected: {problem}\nTry again."}]
            prev = tier

        raise EscalationExhausted(f"no tier could answer ({', '.join(tiers)})", trail)

    @staticmethod
    def _judge(text: str, input: Any, schema: type[BaseModel] | None, check: Check | None) -> tuple[Any, str | None]:
        value: Any = text
        if isinstance(schema, dict):
            try:
                value = parse_json(text)
            except ValueError as e:
                return None, f"not valid JSON ({e})"
        elif schema is not None:
            try:
                value = schema.model_validate(parse_json(text))
            except ValueError as e:  # json errors and ValidationError both subclass ValueError
                first = e.errors()[0] if isinstance(e, ValidationError) else None
                why = (f"{'.'.join(map(str, first['loc']))}: {first['msg']}" if first
                       else f"not valid JSON ({e})")
                return None, f"answer does not match the schema: {why}"
        if check is not None:
            try:
                problem = check(value, input)
            except Exception as e:  # a crashing check is a failed check, not a crashed worker
                problem = f"check crashed: {type(e).__name__}: {e}"
            if problem:
                return None, str(problem)
        return value, None
