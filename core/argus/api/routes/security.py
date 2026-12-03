"""Argus Sentry: what each plugin reaches (and tries to), the machines' ports and the findings."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ...security import audit, risk, selfcheck, store
from ...worker.runner import network_hosts
from ._deps import Deps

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
        await argus.store.write(lambda c: store.save(c, worker, report))
        return {"ok": True}

    async def plugin_summary(days: int) -> list[dict]:
        since = time.time() - days * 86400
        rows = await argus.store.read(lambda c: audit.rows_since(c, since))
        host = getattr(argus, "plugin_host", None)
        allowed = {pid: network_hosts(list(p.manifest.permissions.network or []), dict(p.config or {}))
                   for pid, p in (getattr(host, "plugins", None) or {}).items()}
        return audit.summarise(rows, allowed)

    @router.get("/security/findings", dependencies=guarded)
    async def security_findings() -> dict:
        """The Argus self-check first, then every finding on every machine, most serious first."""
        reports = await argus.store.read(lambda c: store.latest(c))
        plugins = await plugin_summary(7)
        return {"selfcheck": selfcheck.run(reports, argus.cfg.server.port, plugins, homes=ARGUS_HOMES),
                "findings": risk.all_findings(reports),
                "machines": await argus.store.read(lambda c: store.machines(c))}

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
