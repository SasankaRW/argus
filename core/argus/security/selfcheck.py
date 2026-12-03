"""Is Argus itself a risk? A fixed set of checks over the sentry reports and the plugin audit, shown first in the
Security tab. Each is {"check", "ok", "detail"}; ok None means it couldn't be checked yet."""

from __future__ import annotations

import time

from .risk import exposure
from .store import STALE_AFTER

EXPECTED_WIDE = {8610, 8611}  # Argus Send (devices at home), meant to be reachable


def argus_program(listener: dict, homes: tuple[str, ...]) -> bool:
    """A program of Argus's own: its path is under Argus's install (the repo, /opt/argus) or it's the sentry.
    Other Python apps (Life Hub, Tracker) are not Argus; the port rules report them."""
    path = str(listener.get("path") or "").replace("\\", "/").lower()
    if str(listener.get("program") or "").lower() == "argus-sentry":
        return True
    return bool(path) and any(path.startswith(h.replace("\\", "/").lower().rstrip("/") + "/") for h in homes)


def run(reports: dict[str, dict], argus_port: int, plugins: list[dict], now: float | None = None,
        homes: tuple[str, ...] = ()) -> list[dict]:
    now = time.time() if now is None else now
    out: list[dict] = []
    # 1. argusd only on its own machine (Helios and the phone reach it through Tailscale)
    seen = [(m, lst, exposure(lst, r.get("interfaces") or [])) for m, r in reports.items()
            for lst in r.get("listening") or [] if lst.get("port") == argus_port and lst.get("proto") == "tcp"]
    if not seen:
        out.append({"check": "Argus listens only on its own machine", "ok": None,
                    "detail": f"no sentry report shows port {argus_port} yet"})
    else:
        wide = [f"{m} ({lst.get('addr')})" for m, lst, w in seen if w != "local"]
        out.append({"check": "Argus listens only on its own machine", "ok": not wide,
                    "detail": f"port {argus_port} on 127.0.0.1" if not wide else
                    f"port {argus_port} is reachable from the network on {', '.join(wide)}"})
    # 2. no Argus process listening where it shouldn't
    odd = []
    for m, r in reports.items():
        for lst in r.get("listening") or []:
            prog = str(lst.get("program") or "").lower()
            if not argus_program(lst, homes) or lst.get("proto") != "tcp":
                continue
            where = exposure(lst, r.get("interfaces") or [])
            if where in ("all", "lan") and lst.get("port") not in EXPECTED_WIDE and lst.get("port") != argus_port:
                odd.append(f"{m}: {prog} on {lst.get('addr')}:{lst.get('port')}")
    out.append({"check": "No Argus program listens where it shouldn't", "ok": not odd,
                "detail": "only Argus Send (8610, 8611) is open to the home network" if not odd else
                "; ".join(odd[:6])})
    # 3. plugins stay within their manifests
    refused = [f"{p['plugin']} ({p['refused']})" for p in plugins if p.get("refused")]
    out.append({"check": "Plugins only reach what their manifests allow", "ok": not refused,
                "detail": "no refused calls in the last 7 days" if not refused else
                "refused calls: " + ", ".join(refused[:6])})
    # 4. every machine's sentry is reporting
    silent = [m for m, r in reports.items() if now - float(r.get("received") or 0) > STALE_AFTER]
    out.append({"check": "Every machine's sentry is reporting", "ok": (not silent) if reports else None,
                "detail": "no sentry installed yet" if not reports else
                ("all reporting" if not silent else "silent: " + ", ".join(silent))})
    return out
