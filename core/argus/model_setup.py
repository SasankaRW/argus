"""Models from Helios: models added on top of argus.yaml's tiers, and which models each kind of work uses.

argus.yaml stays the base. What Helios changes is kept in the settings table (key "model_setup"):

    {"tiers":  {"T4": {"provider": "ollama", "model": "gemma4:12b", "group": "pc"}},   # models added in Helios
     "assign": {"ari.tools": ["T1", "T3"], "gmail": ["T4", "T1"]}}                     # kinds of work -> models

A kind of work with no entry keeps today's order. Added models join `cfg.models.tiers` in place, so the model
board, the map and the workers (at their next re-register, within 5 minutes) see them like argus.yaml's own.

Privacy: every list must hold at least one local model, and Ari's vision only local ones (pictures never leave
your machines). A job whose models come from here never reaches Claude by a path that keeps it local today
(`local_tiers()`, `claude_last=False`); that part is enforced in the worker (workflows.Context.llm).
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from typing import Any

from pydantic import ValidationError

from .config import ModelsConfig, TierConfig

KEY = "model_setup"
DEFAULT = "default"
MAX_ORDER = 8
OLLAMA_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/]*(:[A-Za-z0-9._\-]+)?$")

# Ari's kinds of work: (key, label, what it is)
ARI_WORK: list[tuple[str, str, str]] = [
    ("ari.chat", "Ari's chat", "Small talk and quick answers"),
    ("ari.tools", "Ari's tools", "Doing things: apps, files, your phone, searches"),
    ("ari.vision", "Ari's vision", "Reading the screen"),
]


class SetupError(Exception):
    pass


# -------------------------------------------------------------- storage

def load(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (KEY,)).fetchone()
    try:
        data = json.loads(row[0]) if row and row[0] else {}
    except ValueError:
        data = {}
    return {"tiers": dict(data.get("tiers") or {}), "assign": dict(data.get("assign") or {})}


def save(conn: sqlite3.Connection, data: dict[str, Any]) -> None:
    now = time.time()
    conn.execute("INSERT INTO settings (key, value, created_at, updated_at) VALUES (?, ?, ?, ?)"
                 " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                 (KEY, json.dumps(data), now, now))


# -------------------------------------------------------------- models

def is_claude(cfg: Any, tier: str) -> bool:
    t = cfg.models.tiers.get(tier)
    return t is not None and t.provider == "claude"


def is_vision(tier: str) -> bool:
    """Vision models are named V1, V2...: they read pictures."""
    return tier.startswith("V")


def apply_tiers(cfg: Any, base: set[str], added: dict[str, Any]) -> list[str]:
    """Put the added models into the running config (argus.yaml's own names win). Returns any skipped, with why."""
    skipped = []
    for name, t in added.items():
        if name in base:
            skipped.append(f"{name}: argus.yaml has a model with this name")
            continue
        try:
            cfg.models.tiers[name] = TierConfig.model_validate(t)
        except ValidationError as e:
            skipped.append(f"{name}: {e.errors()[0].get('msg')}")
    return skipped


def _next_name(cfg: Any, prefix: str) -> str:
    n = 1
    while f"{prefix}{n}" in cfg.models.tiers:
        n += 1
    return f"{prefix}{n}"


def add_tier(cfg: Any, provider: str, model: str | None, label: str | None = None,
             vision: bool = False) -> tuple[str, dict[str, Any]]:
    """Check a new model and give it a name (T4, or V2 for one that reads pictures). Returns (name, its config).
    Nothing changes here; the caller saves it and applies it."""
    model = (model or "").strip() or None
    label = (label or "").strip()[:60] or None
    if provider not in ("ollama", "claude"):
        raise SetupError("a model runs in Ollama or is Claude")
    if provider == "ollama":
        if not model or len(model) > 100 or not OLLAMA_NAME.match(model):
            raise SetupError("type the Ollama name, like gemma4:12b")
    elif vision:
        raise SetupError("pictures stay on your machines: Claude can't be a vision model here")
    elif model and not re.fullmatch(r"[A-Za-z0-9._\-\[\]]{1,60}", model):
        raise SetupError("a Claude model is a short name, like sonnet or opus")
    for name, t in cfg.models.tiers.items():
        if t.provider == provider and (t.model or None) == model:
            raise SetupError(f"already there, as {name}")
    group = next((t.group for t in cfg.models.tiers.values() if t.provider == provider and t.group),
                 "pc" if provider == "ollama" else "cloud")
    name = _next_name(cfg, "V" if vision else "T")
    tier = TierConfig(provider=provider, model=model, label=label, group=group)
    try:
        ModelsConfig.model_validate({**cfg.models.model_dump(), "tiers": {
            **{k: v.model_dump() for k, v in cfg.models.tiers.items()}, name: tier.model_dump()}})
    except ValidationError as e:
        raise SetupError(e.errors()[0].get("msg", "not a valid model")) from None
    return name, tier.model_dump(exclude_none=True)


def check_remove(cfg: Any, base: set[str], data: dict[str, Any], name: str) -> None:
    if name in base:
        raise SetupError(f"{name} comes from argus.yaml; change it there")
    if name not in data["tiers"]:
        raise SetupError(f"no model {name} was added in Helios")
    if name in cfg.models.chain:
        raise SetupError(f"{name} is in models.chain in argus.yaml")
    using = [w for w, order in data["assign"].items() if name in order]
    if using:
        raise SetupError(f"{name} still does work ({', '.join(using)}): take it off there first")


# -------------------------------------------------------------- kinds of work

def _local(cfg: Any, tiers: list[str]) -> list[str]:
    return [t for t in tiers if t in cfg.models.tiers and not is_claude(cfg, t)]


def plugin_default(cfg: Any, starts_at: list[str]) -> list[str]:
    """A plugin's order today: the global chain from the lowest tier its manifest lists, then the others it names
    (as the worker works it out)."""
    chain = list(cfg.models.chain)
    starts = [chain.index(t) for t in starts_at if t in chain]
    outside = [t for t in starts_at if t not in chain and t in cfg.models.tiers]
    return (chain[min(starts):] if starts else []) + outside


def work_rows(cfg: Any, plugins: list[dict[str, Any]], assign: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Every kind of work with its models: `order` (None: today's), `default` (today's order), `kind`."""
    chain = list(cfg.models.chain)
    vision = [t for t in cfg.models.tiers if is_vision(t) and not is_claude(cfg, t)]
    rows = [{"work": DEFAULT, "label": "Everything else", "kind": "default",
             "about": "Plugins without their own models", "default": chain}]
    for key, label, about in ARI_WORK:
        default = vision[:1] if key == "ari.vision" else _local(cfg, chain)
        rows.append({"work": key, "label": label, "kind": "ari", "about": about, "default": default,
                     "local_only": key == "ari.vision"})
    for p in sorted(plugins, key=lambda p: (p.get("name") or p["id"]).lower()):
        models = (p.get("permissions") or {}).get("models") or []
        if not models:  # no model work at all (calendar, everything...)
            continue
        rows.append({"work": p["id"], "label": p.get("name") or p["id"], "kind": "plugin",
                     "about": p.get("description") or "", "default": plugin_default(cfg, models)})
    for r in rows:
        r["order"] = assign.get(r["work"])
        r.setdefault("local_only", False)
    return rows


def check_order(cfg: Any, work: str, order: Any, known: set[str]) -> list[str] | None:
    """The order as kept, or SetupError with why. None: back to today's order."""
    if work not in known:
        raise SetupError(f"{work} isn't a kind of work Argus knows")
    if order is None:
        return None
    if not isinstance(order, list) or not order or not all(isinstance(t, str) for t in order):
        raise SetupError("pick at least one model")
    if len(set(order)) != len(order):
        raise SetupError("a model is listed twice")
    if len(order) > MAX_ORDER:
        raise SetupError(f"at most {MAX_ORDER} models")
    unknown = [t for t in order if t not in cfg.models.tiers]
    if unknown:
        raise SetupError(f"no such model: {', '.join(unknown)}")
    if not _local(cfg, order):
        raise SetupError("keep at least one local model: private work (mail, private chats) never goes to Claude")
    if work == "ari.vision" and any(is_claude(cfg, t) for t in order):
        raise SetupError("pictures stay on your machines: vision takes local models only")
    return list(order)


def for_jobs(cfg: Any, assign: dict[str, list[str]]) -> dict[str, list[str]]:
    """The assignments sent with each job, without models that no longer exist."""
    out = {}
    for work, order in assign.items():
        kept = [t for t in order if t in cfg.models.tiers]
        if kept:
            out[work] = kept
    return out
