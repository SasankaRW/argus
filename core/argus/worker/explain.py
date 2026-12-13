"""Plain words for a security finding, written on the PC by the local model (never Claude: network details stay on
your machines).

security.explain: one or two sentences on what the finding means and a suggested fix, kept on the finding through
argusd's built-in tool keep_finding_explanation. The severity is never touched: it comes from rules.yaml. If no local
model can answer, nothing is kept and Helios shows the rule's own text.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field

from ..models import EscalationExhausted
from .workflows import Context, PermanentError, workflow

EXPLAIN = """You explain one finding from a home network security check to its owner, who is not an expert.
You get the finding: its title, the rule's own explanation and fix, and the facts (port, program, who can reach it).
Write "explanation": one or two plain sentences on what this means for the owner and why it matters. Write "fix":
one or two plain sentences on what to do about it. Use only the facts you were given; never invent programs, addresses
or attacks. "Every network" means the networks this machine joins (home, work, a cafe), not the internet: never say
it can be reached from the internet. Do not change how serious it is. Answer with JSON only."""


class Explained(BaseModel):
    explanation: str = Field(description="one or two plain sentences: what it means and why it matters")
    fix: str = Field(description="one or two plain sentences: what to do about it")


def check(e: Explained, _inp) -> str | None:
    if not e.explanation.strip() or not e.fix.strip():
        return "write both the explanation and the fix"
    if len(e.explanation) > 400 or len(e.fix) > 400:
        return "too long: one or two short sentences each"
    return None


@workflow("security", "explain")
def explain(ctx: Context):
    key = str(ctx.input.get("key") or "")
    if not key or not ctx.input.get("title"):
        raise PermanentError("no finding to explain")
    tiers = ctx.local_tiers()
    if not tiers:  # never fall back to the whole chain: that could reach Claude
        return {"kept": False, "problem": "no local model on this worker"}
    facts = {k: ctx.input.get(k) for k in ("title", "why", "fix_hint", "evidence")}

    def write() -> dict:
        e = ctx.llm(EXPLAIN, json.dumps(facts, ensure_ascii=False), schema=Explained, check=check, tiers=tiers,
                    claude_last=False)
        return {"explanation": e.explanation.strip(), "fix": e.fix.strip()}

    try:
        got = ctx.step("explain", write)
    except EscalationExhausted as e:
        return {"kept": False, "problem": str(e)[:200]}
    ctx.step("keep", ctx.tool, "keep_finding_explanation", {"key": key, **got})
    return {"kept": True, "key": key}
