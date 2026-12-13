"""Argus Sentry: what each plugin reaches (and tries to), the machines' ports and the findings."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ...config import PRIORITY_BATCH
from ...security import audit, findings, flaws, risk, selfcheck, store, watch
from ...tools import Tool
from ...worker.runner import network_hosts
from ._deps import Deps

log = logging.getLogger("argus.security")

# where Argus's own programs live on its machines (the self-check tells Argus from other Python apps by this)
ARGUS_HOMES = (str(Path(__file__).resolve().parents[4]), "/opt/argus", "C:/ProgramData/Argus")


class ReportIn(BaseModel):
    worker: str
    report: dict


def build_router(deps: Deps) -> APIRouter:
    argus = deps.argus
    router = APIRouter()
    guarded = deps.guarded

    @router.get("/security/plugins", dependencies=guarded)
    async def security_plugins(days: int = Query(7, ge=1, le=90)) -> dict:
        """Per plugin: the hosts its manifest allows, and each host it reached or tried in the last `days`."""
        return {"days": days, "plugins": await plugin_summary(days)}

    @router.post("/security/reports", dependencies=guarded)
    async def security_report(body: ReportIn) -> dict:
        """A worker relays its machine's argus-sentry report (the sentry itself has no network port)."""
        worker = body.worker.strip()
        if not worker or len(worker) > 64:
            raise HTTPException(status_code=400, detail="which worker?")
        try:
            report = store.check(body.report)
        except store.BadReport as e:
            raise HTTPException(status_code=400, detail=str(e)) from None

        def keep(c) -> None:
            now = time.time()
            store.save(c, worker, report, now)
            watch.observe(c, worker, report, now)  # baselines and connection starts
            kev = flaws.load_kev(flaws.kev_path(argus.cfg.db_path.parent))
            extra = (watch.report_findings(c, worker, report, now)
                     + flaws.findings({worker: report}, flaws.load_cache(c), kev, now))
            findings.sync_report(c, worker, report, now, link=argus.cfg.approvals.public_url or "",
                                 enqueue=lambda f: explain_later(c, now, f), extra=extra, kev=kev)

        await argus.store.write(keep)
        return {"ok": True}

    def explain_later(conn, now: float, f: dict) -> None:
        """A job for the local model to explain a new finding. If it can't be queued, the rule's text is shown."""
        try:
            argus.jobs.enqueue_in(
                conn, now, "security", "explain",
                {k: f.get(k) for k in ("key", "title", "why", "fix_hint", "evidence")},
                needs=list(argus.cfg.models.needs), priority=PRIORITY_BATCH, dedupe_key=f"security-explain:{f['key']}",
                max_attempts=1, source="security")
        except Exception as e:  # noqa: BLE001 - the explanation is a nicety: the finding and its alert stand
            log.warning("finding explanation not queued", extra={"error": str(e)[:200]})

    async def plugin_summary(days: int) -> list[dict]:
        since = time.time() - days * 86400
        rows = await argus.store.read(lambda c: audit.rows_since(c, since))
        host = getattr(argus, "plugin_host", None)
        allowed = {pid: network_hosts(list(p.manifest.permissions.network or []), dict(p.config or {}))
                   for pid, p in (getattr(host, "plugins", None) or {}).items()}
        return audit.summarise(rows, allowed)

    @router.get("/security/findings", dependencies=guarded)
    async def security_findings(state: str = Query("open", pattern="^(open|gone|dismissed|all)$")) -> dict:
        """The Argus self-check first, then the findings (open ones unless `state` says otherwise), most serious
        first. Each has its state, when it was first and last seen, and a plain explanation and fix."""
        reports = await argus.store.read(lambda c: store.latest(c))
        plugins = await plugin_summary(7)
        states = findings.STATES if state == "all" else (state,)
        return {"selfcheck": selfcheck.run(reports, argus.cfg.server.port, plugins, homes=ARGUS_HOMES),
                "findings": await argus.store.read(lambda c: findings.listing(c, states)),
                "machines": await argus.store.read(lambda c: store.machines(c))}

    @router.post("/security/findings/{key}/dismiss", dependencies=guarded)
    async def security_dismiss(key: str) -> dict:
        """Hide a finding you have looked at. It stays dismissed even if it is seen again."""
        def fn(c) -> bool | None:
            if not findings.exists(c, key):
                return None
            findings.dismiss(c, key, time.time())
            return True

        if await argus.store.write(fn) is None:
            raise HTTPException(status_code=404, detail="no such finding")
        return {"ok": True}

    async def _keep_explanation(x: dict) -> dict:
        ok = await argus.store.write(lambda c: findings.keep_explanation(
            c, str(x["key"]), str(x["explanation"]), str(x["fix"]), time.time()))
        return {"kept": ok}

    async def _is_network_safe(_x: dict) -> dict:
        reports = await argus.store.read(lambda c: store.latest(c))
        checks = selfcheck.run(reports, argus.cfg.server.port, await plugin_summary(7), homes=ARGUS_HOMES)
        return findings.verdict(reports, checks, await argus.store.read(lambda c: findings.listing(c)))

    deps.tools.builtin["keep_finding_explanation"] = Tool(
        "keep_finding_explanation", "(Argus Sentry) keep the plain explanation of a security finding",
        {"key": {"type": "string"}, "explanation": {"type": "string"}, "fix": {"type": "string"}},
        ["key", "explanation", "fix"], fn=_keep_explanation, for_ari=False, for_mcp=False)
    deps.tools.builtin["is_my_network_safe"] = Tool(
        "is_my_network_safe", "Say whether the home network and Argus's machines look safe: the Argus self-check and "
        "how many serious security findings are open (counts only).", {}, [], fn=_is_network_safe, private=True)

    @router.get("/security/ports", dependencies=guarded)
    async def security_ports(machine: str) -> dict:
        """One machine's listening ports with their widest exposure (all, lan, tailnet, virtual, local)."""
        reports = await argus.store.read(lambda c: store.latest(c))
        if machine not in reports:
            raise HTTPException(status_code=404, detail=f"no sentry report from {machine}")
        r = reports[machine]
        return {"machine": machine, "ports": risk.ports(r), "firewall": r.get("firewall") or {},
                "connections": len(r.get("connections") or [])}

    @router.get("/security/machines", dependencies=guarded)
    async def security_machines() -> dict:
        """Each machine's sentry: when it last reported (silent after 5 minutes), counts, firewall, errors."""
        return {"machines": await argus.store.read(lambda c: store.machines(c))}

    return router
