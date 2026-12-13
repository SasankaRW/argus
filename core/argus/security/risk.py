"""Findings from a machine's report: how exposed each listening port is, and what rules.yaml says about it.

The severity always comes from the rules (never a model). A port bound to 127.0.0.1 / ::1 is never a finding. IPv4
and IPv6 listeners on the same port are one finding. Apps open short-lived UDP ports all day (browsers, calls,
music), so a rule with `group: program` makes one finding per program for UDP, not one per port.
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

RULES = Path(__file__).with_name("rules.yaml")
ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
WIDE = {"0.0.0.0", "::", "*", "[::]"}
WHERE = {"all": "every network", "lan": "the home network", "tailnet": "your tailnet", "virtual": "virtual networks"}


@lru_cache(maxsize=4)
def load_rules(path: str = str(RULES)) -> list[dict]:
    return list((yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}).get("rules") or [])


def exposure(listener: dict, interfaces: list[dict]) -> str:
    """local, virtual, tailnet, lan or all: who can reach a listening port by its bind address."""
    addr = str(listener.get("addr") or "").strip("[]")
    if addr in WIDE or addr == "":
        return "all"
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return "all"
    if ip.is_loopback:
        return "local"
    for i in interfaces:
        if addr in (i.get("addrs") or []):
            kind = i.get("kind")
            return {"lan": "lan", "tailnet": "tailnet", "virtual": "virtual", "loopback": "local"}.get(kind, "all")
    if ip in ipaddress.ip_network("100.64.0.0/10") or (ip.version == 6 and str(ip).startswith("fd7a:115c:a1e0")):
        return "tailnet"
    return "lan" if ip.is_private else "all"


def _ports(spec: list) -> list[tuple[int, int]]:
    out = []
    for p in spec:
        if isinstance(p, int):
            out.append((p, p))
        else:
            a, _, b = str(p).partition("-")
            out.append((int(a), int(b or a)))
    return out


def matches(rule: dict, port: int, proto: str, program: str, where: str) -> bool:
    m = rule.get("match") or {}
    if "ports" in m and not any(a <= port <= b for a, b in _ports(m["ports"])):
        return False
    if "proto" in m and m["proto"] != proto:
        return False
    if "program" in m and str(m["program"]).lower() not in program.lower():
        return False
    return not ("exposure" in m and where not in m["exposure"])


def findings(report: dict, machine: str, rules: list[dict] | None = None) -> list[dict]:
    """One finding per (port, protocol, widest exposure), or per program for UDP under a `group: program` rule; most
    serious first."""
    rules = load_rules() if rules is None else rules
    interfaces = report.get("interfaces") or []
    widest: dict[tuple[int, str], dict] = {}
    rank = {"all": 0, "lan": 1, "tailnet": 2, "virtual": 3, "local": 4}
    for lst in report.get("listening") or []:
        where = exposure(lst, interfaces)
        key = (int(lst.get("port") or 0), str(lst.get("proto") or "tcp"))
        have = widest.get(key)
        if have is None or rank[where] < rank[have["where"]]:
            widest[key] = {"where": where, "l": lst}
    out: list[dict] = []
    grouped: dict[str, dict] = {}
    for (port, proto), w in sorted(widest.items()):
        if w["where"] == "local":
            continue
        program = str(w["l"].get("program") or "an app")
        rule = next((r for r in rules if matches(r, port, proto, program, w["where"])), None)
        if rule is None:
            continue
        fill = {"where": WHERE.get(w["where"], w["where"]), "port": port, "program": program}
        by_program = proto == "udp" and rule.get("group") == "program"
        key = f"{machine}:{rule['id']}:{proto}:{program.lower() if by_program else port}"
        if by_program and key in grouped:
            grouped[key]["evidence"]["ports"].append(port)
            continue
        title = rule.get("group_title") if by_program else None
        f = {"id": f"{machine}:{proto}:{port}", "key": key, "rule": rule["id"], "machine": machine,
             "severity": rule["severity"], "title": str(title or rule["title"]).format(**fill),
             "why": str(rule.get("why") or "").strip(), "fix_hint": str(rule.get("fix") or "").strip(),
             "evidence": {"port": port, "proto": proto, "addr": w["l"].get("addr"), "program": program,
                          "path": w["l"].get("path"), "user": w["l"].get("user"), "exposure": w["where"]}}
        if by_program:
            f["evidence"]["ports"] = [port]
            grouped[key] = f
        out.append(f)
    fw = report.get("firewall") or {}
    if fw.get("enabled") is False:
        off = [p for p, on in (fw.get("profiles") or {}).items() if not on] or [fw.get("source") or "firewall"]
        out.append({"id": f"{machine}:firewall", "key": f"{machine}:firewall-off", "rule": "firewall-off",
                    "machine": machine, "severity": "high",
                    "title": f"The firewall is off ({', '.join(off)})",
                    "why": "With the firewall off, every listening port above is reachable from the networks it "
                           "listens on.",
                    "fix_hint": "Turn the firewall on (keeping SSH, Tailscale and Argus reachable).",
                    "evidence": {"firewall": fw}})
    out.sort(key=lambda f: (ORDER.get(f["severity"], 9), f["machine"], f["evidence"].get("port") or 0))
    return out


NAMES = {22: "SSH", 53: "DNS", 80: "Web", 135: "Windows RPC", 139: "File sharing", 443: "Web (TLS)",
         445: "File sharing", 3389: "Remote Desktop", 5353: "mDNS", 8081: "Life Hub", 8282: "Tracker",
         8384: "Syncthing (web)", 8600: "Argus", 8610: "Argus Send", 8611: "Argus Send", 8888: "SearXNG",
         11434: "Ollama", 22000: "Syncthing"}


def ports(report: dict) -> list[dict]:
    """A machine's listening ports, one row per (port, protocol) with its widest exposure, widest first."""
    rank = {"all": 0, "lan": 1, "tailnet": 2, "virtual": 3, "local": 4}
    rows: dict[tuple[int, str], dict] = {}
    for lst in report.get("listening") or []:
        where = exposure(lst, report.get("interfaces") or [])
        key = (int(lst.get("port") or 0), str(lst.get("proto") or "tcp"))
        have = rows.get(key)
        if have is None or rank[where] < rank[have["exposure"]]:
            rows[key] = {"port": key[0], "proto": key[1], "exposure": where,
                         "program": str(lst.get("program") or ""), "name": NAMES.get(key[0], "")}
    return sorted(rows.values(), key=lambda r: (rank[r["exposure"]], r["proto"] != "tcp", r["port"]))


def all_findings(reports: dict[str, dict[str, Any]]) -> list[dict]:
    out = []
    for machine, r in reports.items():
        out += findings(r, machine)
    out.sort(key=lambda f: (ORDER.get(f["severity"], 9), f["machine"], f["evidence"].get("port") or 0))
    return out
