"""Known flaws: the CISA "Known Exploited Vulnerabilities" list and OSV.dev, looked up for what the sentries report.

Two calls leave the machine, once a day, from argusd (not from a plugin, so no plugin manifest is involved; this
module keeps its own list of the only two hosts it may reach, see ALLOWED_HOSTS):

  * download the CISA KEV catalog (www.cisa.gov) into Argus's data folder (`<database folder>/security/kev.json`);
  * ask OSV.dev (api.osv.dev) about each program and version a report lists under `programs`
    ({"name", "version", "ecosystem"}), for ecosystems OSV supports. Answers are cached for a day.

Everything else is local. Honest limits:
  * OSV does not know Arch Linux packages (or Windows programs), so those are never sent to it. A program is only
    looked up when the report names an ecosystem OSV supports (PyPI, npm, Debian, ...).
  * The sentries do not report program versions yet, so until they do the OSV part has nothing to ask about. The
    KEV list still helps: a listening program whose name matches a KEV product gets a severity boost, but since the
    version is unknown the finding says so and asks you to check it.
  * Nothing here scans anything; it only reads reports.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .risk import ORDER
from .watch import kinds, settings

KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
OSV_QUERY = "https://api.osv.dev/v1/query"
OSV_VULN = "https://api.osv.dev/v1/vulns/"
ALLOWED_HOSTS = frozenset({"www.cisa.gov", "api.osv.dev"})
KEV_MAX_AGE = 20 * 3600  # a daily job; refresh when older than this
CACHE_FOR = 24 * 3600
SHOW_CACHED_FOR = 3 * 86400  # findings from a lookup stay visible this long if the next day's lookup fails
MAX_DETAIL_LOOKUPS = 10  # OSV vulnerabilities fetched in full per package (for their CVE numbers)
MAX_BYTES = 20 * 1024 * 1024

# Ecosystems OSV.dev supports that sentries might name. Arch Linux and Windows are not among them.
OSV_ECOSYSTEMS = frozenset({"PyPI", "npm", "crates.io", "Go", "Maven", "NuGet", "RubyGems", "Packagist", "Hex",
                            "Pub", "Debian", "Alpine", "Ubuntu", "Rocky Linux", "AlmaLinux"})

SEVERITY_LADDER = ["info", "low", "medium", "high", "critical"]

# program name -> the KEV product word it is known as
ALIASES = {"sshd": "openssh", "smbd": "samba", "nmbd": "samba", "httpd": "http server", "apache2": "http server",
           "mysqld": "mysql", "postgres": "postgresql", "redis-server": "redis", "dockerd": "docker",
           "mosquitto": "mosquitto"}


class Refused(Exception):
    """A request to a host that is not on ALLOWED_HOSTS."""


Fetch = Callable[[str, str, Any], Any]  # (method, url, json body or None) -> parsed JSON


def fetch_json(method: str, url: str, body: Any = None, timeout: float = 30) -> Any:
    """One HTTPS request to an allowed host. Anything else is refused before a connection is made."""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
        raise Refused(f"{url} is not one of the hosts Argus Sentry may reach ({', '.join(sorted(ALLOWED_HOSTS))})")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,  # noqa: S310 - https and allowlisted above
                                 headers={"User-Agent": "argus-sentry", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        raw = r.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("the answer was too large")
    return json.loads(raw)


# ------------------------------------------------------------------ CISA KEV

def kev_path(data_dir: Path) -> Path:
    return data_dir / "security" / "kev.json"


def slim_kev(catalog: dict) -> dict:
    vulns = catalog.get("vulnerabilities")
    if not isinstance(vulns, list):
        raise ValueError("the KEV catalog has no vulnerabilities list")
    keep = ("cveID", "vendorProject", "product", "dateAdded")
    return {"catalogVersion": catalog.get("catalogVersion"), "entries": [
        {k: str(v.get(k) or "") for k in keep} for v in vulns if isinstance(v, dict) and v.get("cveID")]}


def refresh_kev(data_dir: Path, fetch: Fetch | None = None, now: float | None = None, force: bool = False) -> dict:
    """Download the KEV catalog unless the saved copy is fresh. Returns the saved {fetched, catalogVersion, entries}."""
    now = time.time() if now is None else now
    fetch = fetch or fetch_json  # looked up now, not when the function was defined
    path = kev_path(data_dir)
    have = load_kev(path)
    if have and not force and now - have["fetched"] < KEV_MAX_AGE:
        return have
    data = {**slim_kev(fetch("GET", KEV_URL, None)), "fetched": now}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return data


_kev_cache: dict[str, tuple[float, dict]] = {}


def load_kev(path: Path) -> dict | None:
    """The saved catalog, or None. Re-read only when the file changed."""
    try:
        mtime = path.stat().st_mtime
        hit = _kev_cache.get(str(path))
        if hit and hit[0] == mtime:
            return hit[1]
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data.get("entries"), list):
            return None
        _kev_cache[str(path)] = (mtime, data)
        return data
    except (OSError, ValueError):
        return None


def _norm(name: str) -> str:
    n = re.sub(r"\.exe$", "", name.strip().lower())
    return ALIASES.get(n, n)


# Names too general to mean one product: "System" is Windows itself, and the rest are runtimes or browsers whose
# KEV entries are about a particular version of a much bigger program.
GENERIC = frozenset({"system", "chrome", "node", "java", "python", "firefox", "edge", "windows"})


def kev_for_program(program: str, kev: dict | None) -> list[str]:
    """CVE numbers of KEV entries whose product is exactly this program's name (after the aliases above). By name
    only: the version is not considered, so this is a prompt to check. Matching a word inside a longer product name
    was tried and gave false matches (Windows "System", "lsass"), so it is not done. Generic names match nothing."""
    name = _norm(program)
    if len(name) < 4 or name in GENERIC or not kev:
        return []
    return sorted({e["cveID"] for e in kev["entries"] if e["product"].lower() == name})


def step_up(severity: str, steps: int, floor: str) -> str:
    """One step more serious (info, low, medium, high, critical), but at least `floor`; never lowers."""
    i = SEVERITY_LADDER.index(severity) if severity in SEVERITY_LADDER else 0
    j = max(min(i + steps, len(SEVERITY_LADDER) - 1), SEVERITY_LADDER.index(floor))
    return SEVERITY_LADDER[max(i, j)]


BOOST_CEILING = "high"  # a name-only match never makes a finding critical


def boost(findings: list[dict], kev: dict | None) -> list[dict]:
    """Raise the severity of port findings whose program's name is on the KEV list (by name only: the version is
    unknown), per `known_exploited_boost` / `known_exploited_floor` in rules.yaml. Returns the same list, re-sorted."""
    if not kev:
        return findings
    cfg = settings()
    steps = int(cfg.get("known_exploited_boost", 1))
    floor = str(cfg.get("known_exploited_floor", "medium"))
    note = str((kinds().get("product-on-exploited-list") or {}).get("why") or "").strip()
    for f in findings:
        program = (f.get("evidence") or {}).get("program")
        if not program or "port" not in (f.get("evidence") or {}):
            continue
        cves = kev_for_program(str(program), kev)
        if not cves:
            continue
        before = f["severity"]
        if before == "info":
            continue  # "expected, nothing to do" stays that way
        ceiling = SEVERITY_LADDER.index(BOOST_CEILING)
        stepped = SEVERITY_LADDER.index(step_up(before, steps, floor))
        f["severity"] = SEVERITY_LADDER[max(SEVERITY_LADDER.index(before), min(stepped, ceiling))]
        f["evidence"] = {**f["evidence"], "kev": cves[:5], "kev_by": "name", "severity_before": before}
        f["why"] = (f["why"] + " " + note).strip()
    findings.sort(key=lambda f: (ORDER.get(f["severity"], 9), f["machine"], f["evidence"].get("port") or 0))
    return findings


# ------------------------------------------------------------------ OSV.dev

def packages(reports: dict[str, dict]) -> list[dict]:
    """The distinct {name, version, ecosystem} OSV can be asked about, from every report's `programs` list."""
    seen: dict[tuple[str, str, str], dict] = {}
    for r in reports.values():
        for p in r.get("programs") or []:
            name, version, eco = (str(p.get(k) or "").strip() for k in ("name", "version", "ecosystem"))
            if name and version and eco in OSV_ECOSYSTEMS:
                seen[(eco, name, version)] = {"name": name, "version": version, "ecosystem": eco}
    return list(seen.values())


def cache_key(p: dict) -> str:
    return f"{p['ecosystem']}|{p['name']}|{p['version']}"


def lookup_osv(pkgs: list[dict], cached: dict[str, tuple[float, list[dict]]], fetch: Fetch | None = None,
               now: float | None = None) -> dict[str, tuple[float, list[dict]]]:
    """Ask OSV about each package not answered in the last day. Returns the new answers: key -> (time, vulns), each
    vuln {id, summary, cves}. A package that fails is skipped (tried again tomorrow)."""
    now = time.time() if now is None else now
    fetch = fetch or fetch_json
    fresh: dict[str, tuple[float, list[dict]]] = {}
    for p in pkgs:
        key = cache_key(p)
        if key in cached and now - cached[key][0] < CACHE_FOR:
            continue
        try:
            found = fetch("POST", OSV_QUERY, {"version": p["version"],
                                              "package": {"name": p["name"], "ecosystem": p["ecosystem"]}})
            vulns = []
            for v in (found.get("vulns") or [])[:MAX_DETAIL_LOOKUPS]:
                detail = fetch("GET", OSV_VULN + urllib.parse.quote(str(v["id"]), safe=""), None)
                ids = [str(detail.get("id") or v["id"]), *(str(a) for a in detail.get("aliases") or [])]
                vulns.append({"id": ids[0], "summary": str(detail.get("summary") or "")[:200],
                              "cves": sorted({i for i in ids if i.startswith("CVE-")})})
            fresh[key] = (now, vulns)
        except (OSError, ValueError, KeyError, Refused):
            continue
    return fresh


def load_cache(conn: sqlite3.Connection) -> dict[str, tuple[float, list[dict]]]:
    return {r["key"]: (r["at"], json.loads(r["result"])) for r in conn.execute(
        "SELECT key, at, result FROM security_osv_cache")}


def save_cache(conn: sqlite3.Connection, fresh: dict[str, tuple[float, list[dict]]], now: float) -> None:
    conn.executemany("INSERT INTO security_osv_cache (key, at, result) VALUES (?, ?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET at = excluded.at, result = excluded.result",
                     [(k, at, json.dumps(v)) for k, (at, v) in fresh.items()])
    conn.execute("DELETE FROM security_osv_cache WHERE at < ?", (now - 7 * 86400,))


def findings(reports: dict[str, dict], cache: dict[str, tuple[float, list[dict]]], kev: dict | None,
             now: float) -> list[dict]:
    """known-flaw findings from cached OSV answers; known-exploited when one of the flaws' CVE numbers is on the
    KEV list too (that match is by version, so it is firm)."""
    rules = kinds()
    kev_cves = {e["cveID"] for e in (kev or {}).get("entries", [])}
    out = []
    for machine, r in sorted(reports.items()):
        done: set[str] = set()
        for p in r.get("programs") or []:
            name, version, eco = (str(p.get(k) or "").strip() for k in ("name", "version", "ecosystem"))
            key = f"{eco}|{name}|{version}"
            hit = cache.get(key)
            if key in done or not hit or not hit[1] or now - hit[0] > SHOW_CACHED_FOR:
                continue
            done.add(key)
            vulns = hit[1]
            all_cves = sorted({c for v in vulns for c in v["cves"]})
            exploited = sorted(set(all_cves) & kev_cves)
            rule_id = "known-exploited" if exploited and "known-exploited" in rules else "known-flaw"
            k = rules.get(rule_id)
            if not k:
                continue
            shown = exploited or all_cves or [v["id"] for v in vulns]
            title = str(k["title"]).format(program=name, version=version, cves=", ".join(shown[:3]))
            fid = f"{machine}:{rule_id}:{name}"
            out.append({"id": fid, "key": fid, "rule": rule_id, "machine": machine,
                        "severity": k["severity"], "title": title, "why": str(k.get("why") or "").strip(),
                        "fix_hint": str(k.get("fix") or "").strip(),
                        "evidence": {"program": name, "version": version, "ecosystem": eco, "vulns": vulns[:10],
                                     "exploited": exploited}})
    return out
