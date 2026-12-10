"""Argus Sentry step 5: CISA KEV download, OSV lookups, the exploited-flaw boost. Fixtures only, never the network."""

from __future__ import annotations

import json
import sqlite3
import urllib.parse
from pathlib import Path

import pytest

from argus.security import flaws, risk
from test_security_reports import REPORT, argus_app
from test_worker import Server, client

MIGRATIONS = Path(__file__).resolve().parents[1] / "core" / "argus" / "db" / "migrations"
NOW = 1_800_000_000.0

CATALOG = {"title": "CISA KEV", "catalogVersion": "2026.12.01", "vulnerabilities": [
    {"cveID": "CVE-2024-6387", "vendorProject": "OpenBSD", "product": "OpenSSH", "dateAdded": "2024-07-01",
     "shortDescription": "x" * 500},
    {"cveID": "CVE-2021-44228", "vendorProject": "Apache", "product": "Log4j2", "dateAdded": "2021-12-10"},
    {"cveID": "CVE-2023-1", "vendorProject": "Microsoft", "product": "Windows SMB", "dateAdded": "2023-01-01"}]}


class FakeNet:
    """A stand-in for fetch_json that records calls and serves fixtures."""

    def __init__(self, osv=None):
        self.calls = []
        self.osv = osv or {}

    def __call__(self, method, url, body=None):
        self.calls.append((method, url, body))
        if url == flaws.KEV_URL:
            return CATALOG
        if url == flaws.OSV_QUERY:
            return {"vulns": [{"id": i} for i in self.osv.get(body["package"]["name"], [])]}
        if url.startswith(flaws.OSV_VULN):
            vid = urllib.parse.unquote(url[len(flaws.OSV_VULN):])
            return {"id": vid, "aliases": ["CVE-2024-6387"] if vid == "GHSA-x" else [], "summary": "bad"}
        raise AssertionError(url)


def test_kev_download_is_slimmed_and_cached_for_a_day(tmp_path):
    net = FakeNet()
    kev = flaws.refresh_kev(tmp_path, net, now=NOW)
    assert len(kev["entries"]) == 3 and "shortDescription" not in kev["entries"][0]
    assert (tmp_path / "security" / "kev.json").is_file()
    flaws.refresh_kev(tmp_path, net, now=NOW + 3600)  # fresh: no second download
    assert len(net.calls) == 1
    flaws.refresh_kev(tmp_path, net, now=NOW + 21 * 3600)
    assert len(net.calls) == 2


def test_failed_download_keeps_the_saved_copy(tmp_path):
    flaws.refresh_kev(tmp_path, FakeNet(), now=NOW)

    def down(*a):
        raise OSError("no connection")

    with pytest.raises(OSError):
        flaws.refresh_kev(tmp_path, down, now=NOW + 86400)
    assert flaws.load_kev(flaws.kev_path(tmp_path))["entries"]


def test_only_cisa_and_osv_may_be_reached():
    for url in ("https://example.com/x", "http://api.osv.dev/v1/query", "https://api.osv.dev.evil.com/",
                "https://192.168.8.1/", "file:///etc/passwd"):
        with pytest.raises(flaws.Refused):
            flaws.fetch_json("GET", url)
    assert flaws.ALLOWED_HOSTS == {"www.cisa.gov", "api.osv.dev"}


def test_kev_name_match():
    kev = flaws.slim_kev(CATALOG)
    assert flaws.kev_for_program("sshd", kev) == ["CVE-2024-6387"]
    assert flaws.kev_for_program("OpenSSH.exe", kev) == ["CVE-2024-6387"]
    assert flaws.kev_for_program("log4j2", kev) == ["CVE-2021-44228"]
    wide = {"entries": [{"cveID": "CVE-1", "vendorProject": "Microsoft", "product": "Common Log File System",
                         "dateAdded": ""}, {"cveID": "CVE-2", "vendorProject": "Microsoft", "product": "System",
                                            "dateAdded": ""}, {"cveID": "CVE-3", "vendorProject": "Google",
                                                               "product": "Chrome", "dateAdded": ""},
                        {"cveID": "CVE-4", "vendorProject": "Microsoft", "product": "LSASS", "dateAdded": ""}]}
    for generic in ("System", "chrome", "node", "java"):
        assert flaws.kev_for_program(generic, wide) == []
    assert flaws.kev_for_program("file", wide) == [] and flaws.kev_for_program("log", wide) == []
    assert flaws.kev_for_program("sh", kev) == [] and flaws.kev_for_program("svchost", kev) == []
    assert flaws.kev_for_program("sshd", None) == []


def test_boost_raises_port_findings_by_name_only():
    kev = flaws.slim_kev(CATALOG)
    rep = {"interfaces": [], "firewall": {"enabled": True}, "listening": [
        {"proto": "tcp", "addr": "0.0.0.0", "port": 22, "program": "sshd"},
        {"proto": "tcp", "addr": "0.0.0.0", "port": 8081, "program": "python"}]}
    found = {f["evidence"]["port"]: f for f in flaws.boost(risk.findings(rep, "laptop"), kev)}
    assert found[22]["severity"] == "high" and found[22]["evidence"]["severity_before"] == "medium"
    assert found[22]["evidence"]["kev"] == ["CVE-2024-6387"] and "check" in found[22]["why"]
    assert found[8081]["severity"] == "medium" and "kev" not in found[8081]["evidence"]
    assert flaws.step_up("info", 1, "medium") == "medium" and flaws.step_up("critical", 1, "high") == "critical"
    assert flaws.step_up("high", 1, "medium") == "critical"  # the helper can; boost() caps at high


def test_boost_never_touches_info_and_never_reaches_critical():
    kev = flaws.slim_kev(CATALOG)
    base = {"machine": "m", "title": "t", "why": "w", "fix_hint": "f"}
    high = {**base, "id": "1", "rule": "x", "severity": "high",
            "evidence": {"port": 22, "program": "sshd"}}
    info = {**base, "id": "2", "rule": "y", "severity": "info", "evidence": {"port": 22, "program": "sshd"}}
    out = {f["id"]: f["severity"] for f in flaws.boost([high, info], kev)}
    assert out == {"1": "high", "2": "info"}


PKGS = {"laptop": {"programs": [
    {"name": "requests", "version": "2.0.0", "ecosystem": "PyPI"},
    {"name": "openssh", "version": "9.7p1", "ecosystem": "Arch Linux"},   # not an OSV ecosystem
    {"name": "Spotify", "version": "1.2", "ecosystem": ""},
    {"name": "requests", "version": "2.0.0", "ecosystem": "PyPI"}]}}


def test_osv_only_asked_about_supported_ecosystems_and_cached_a_day():
    pkgs = flaws.packages(PKGS)
    assert pkgs == [{"name": "requests", "version": "2.0.0", "ecosystem": "PyPI"}]
    net = FakeNet(osv={"requests": ["GHSA-x", "PYSEC-1"]})
    fresh = flaws.lookup_osv(pkgs, {}, net, NOW)
    key = "PyPI|requests|2.0.0"
    assert [v["id"] for v in fresh[key][1]] == ["GHSA-x", "PYSEC-1"] and fresh[key][1][0]["cves"] == ["CVE-2024-6387"]
    assert [c[0] for c in net.calls] == ["POST", "GET", "GET"]
    assert net.calls[0][2] == {"version": "2.0.0", "package": {"name": "requests", "ecosystem": "PyPI"}}
    again = FakeNet()
    assert flaws.lookup_osv(pkgs, fresh, again, NOW + 3600) == {} and again.calls == []
    assert flaws.lookup_osv(pkgs, fresh, again, NOW + 25 * 3600) != {}


def test_osv_failure_skips_the_package():
    def down(*a):
        raise OSError("offline")

    assert flaws.lookup_osv(flaws.packages(PKGS), {}, down, NOW) == {}


def test_findings_from_cache_known_flaw_and_known_exploited():
    kev = flaws.slim_kev(CATALOG)
    key = "PyPI|requests|2.0.0"
    plain = {key: (NOW, [{"id": "PYSEC-1", "summary": "", "cves": ["CVE-2020-1"]}])}
    f = flaws.findings(PKGS, plain, kev, NOW)
    assert len(f) == 1 and f[0]["rule"] == "known-flaw" and f[0]["severity"] == "medium"
    hot = {key: (NOW, [{"id": "GHSA-x", "summary": "", "cves": ["CVE-2024-6387"]}])}
    f = flaws.findings(PKGS, hot, kev, NOW)
    assert f[0]["rule"] == "known-exploited" and f[0]["severity"] == "high" and "CVE-2024-6387" in f[0]["title"]
    assert flaws.findings(PKGS, hot, kev, NOW + 4 * 86400) == []  # a stale answer is not shown
    assert flaws.findings(PKGS, {key: (NOW, [])}, kev, NOW) == []


def test_cache_roundtrip_in_the_database():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript((MIGRATIONS / "0025_security_watch.sql").read_text(encoding="utf-8"))
    flaws.save_cache(c, {"k": (NOW, [{"id": "A", "summary": "", "cves": []}])}, NOW)
    assert flaws.load_cache(c) == {"k": (NOW, [{"id": "A", "summary": "", "cves": []}])}


def test_findings_route_merges_everything(tmp_path, monkeypatch):
    argus = argus_app(tmp_path, monkeypatch)
    kev_file = flaws.kev_path(argus.cfg.db_path.parent)
    kev_file.parent.mkdir(parents=True, exist_ok=True)
    kev_file.write_text(json.dumps({**flaws.slim_kev(CATALOG), "fetched": NOW}), encoding="utf-8")
    rep = {**REPORT, "listening": [{"proto": "tcp", "addr": "0.0.0.0", "port": 22, "pid": 1, "program": "sshd",
                                    "path": "", "user": ""}],
           "devices": [{"ip": "192.168.8.30", "mac": "", "name": "", "via": "arp", "open_ports": [23]}]}
    with Server(argus.open()) as srv:
        cl = client(srv.url)
        cl.post("/security/reports", {"worker": "laptop", "report": rep})
        found = {f["rule"]: f for f in cl.get("/security/findings")["findings"]}
    assert found["ssh"]["severity"] == "high" and found["ssh"]["evidence"]["kev"] == ["CVE-2024-6387"]
    assert "device-telnet-ftp" in found


def test_daily_job_uses_fixtures_and_saves(tmp_path, monkeypatch):
    import asyncio

    argus = argus_app(tmp_path, monkeypatch).open()
    net = FakeNet(osv={"requests": ["GHSA-x"]})
    monkeypatch.setattr(flaws, "fetch_json", net)

    async def go():
        await argus.store.write(lambda c: __import__("argus.security.store", fromlist=["x"]).save(
            c, "laptop", {**REPORT, "programs": PKGS["laptop"]["programs"]}))
        return await argus.flaws_refresh()

    out = asyncio.run(go())
    assert out == {"kev": 3, "looked_up": 1}
    assert all(c[1].split("/")[2] in flaws.ALLOWED_HOSTS for c in net.calls)
