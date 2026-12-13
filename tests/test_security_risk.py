"""Argus Sentry, plan 1 task 4: findings from the rules, and the Argus self-check. The reports are shaped like the
PC's and Calypso's on 3 Dec 2026."""

from __future__ import annotations

import time

from argus.security import risk, selfcheck


def L(port, addr="0.0.0.0", program="svchost", proto="tcp"):
    return {"proto": proto, "addr": addr, "port": port, "pid": 1, "program": program, "path": "", "user": ""}


IFACES_PC = [{"name": "Ethernet", "addrs": ["192.168.8.192"], "kind": "lan"},
             {"name": "Tailscale", "addrs": ["100.68.77.95", "fd7a:115c:a1e0::7e3a:4d60"], "kind": "tailnet"},
             {"name": "Loopback", "addrs": ["127.0.0.1", "::1"], "kind": "loopback"}]
PC = {"interfaces": IFACES_PC, "firewall": {"enabled": True, "profiles": {"public": True}, "source": "netsh"},
      "listening": [L(3389), L(3389, "::"), L(445, "::", "System"), L(139, "192.168.8.192", "System"),
                    L(8610, program="pythonw"), L(8611, program="python"), L(11434, "127.0.0.1", "ollama"),
                    L(135), L(49664, program="lsass"), L(443, "100.68.77.95", "tailscaled"),
                    L(5353, "::", "chrome", "udp"), L(57621, program="Spotify")]}
IFACES_LAPTOP = [{"name": "wlp0s20f3", "addrs": ["192.168.8.178"], "kind": "lan"},
                 {"name": "tailscale0", "addrs": ["100.98.211.7"], "kind": "tailnet"}]
LAPTOP = {"interfaces": IFACES_LAPTOP, "firewall": {"enabled": False, "profiles": {"ufw": False}, "source": "ufw"},
          "listening": [L(22, program="sshd"), L(22, "::", "sshd"), L(8081, program="python"),
                        L(8282, "::", "node"), L(8600, "127.0.0.1", "python"), L(8610, program="python")]}


def by_port(found):
    return {(f["machine"], f["evidence"].get("port")): f for f in found}


def test_exposure_by_bind_address():
    assert risk.exposure(L(1, "0.0.0.0"), IFACES_PC) == "all" and risk.exposure(L(1, "::"), IFACES_PC) == "all"
    assert risk.exposure(L(1, "127.0.0.1"), IFACES_PC) == "local" and risk.exposure(L(1, "::1"), IFACES_PC) == "local"
    assert risk.exposure(L(1, "192.168.8.192"), IFACES_PC) == "lan"
    assert risk.exposure(L(1, "100.68.77.95"), IFACES_PC) == "tailnet"
    assert risk.exposure(L(1, "fd7a:115c:a1e0::7e3a:4d60"), IFACES_PC) == "tailnet"


def test_pc_findings():
    f = by_port(risk.findings(PC, "pc"))
    assert f[("pc", 3389)]["severity"] == "high"
    assert f[("pc", 3389)]["title"] == "Remote Desktop is open to every network"
    assert sum(1 for k in f if k == ("pc", 3389)) == 1  # IPv4 and IPv6: one finding
    assert f[("pc", 445)]["severity"] == "high"
    assert f[("pc", 139)]["title"] == "Windows file sharing is open to the home network"
    assert f[("pc", 8610)]["severity"] == "info"  # Argus Send: intended
    assert ("pc", 11434) not in f  # Ollama only on the PC
    assert f[("pc", 135)]["severity"] == "info" and f[("pc", 49664)]["severity"] == "info"
    assert f[("pc", 443)]["rule"] == "tailnet-only" and f[("pc", 443)]["severity"] == "info"
    assert f[("pc", 5353)]["severity"] == "info"
    assert f[("pc", 57621)]["rule"] == "unknown-tcp" and "Spotify" in f[("pc", 57621)]["title"]
    order = [x["severity"] for x in risk.findings(PC, "pc")]
    assert order == sorted(order, key=lambda s: risk.ORDER[s])


def test_laptop_findings_and_the_firewall_off():
    found = risk.findings(LAPTOP, "laptop")
    f = by_port(found)
    assert f[("laptop", 22)]["severity"] == "medium" and f[("laptop", 22)]["rule"] == "ssh"
    assert f[("laptop", 8081)]["rule"] == "argus-apps" and "through Tailscale" in f[("laptop", 8081)]["why"]
    assert f[("laptop", 8282)]["severity"] == "medium"
    assert ("laptop", 8600) not in f
    off = next(x for x in found if x["rule"] == "firewall-off")
    assert off["severity"] == "high" and "ufw" in off["title"]


def test_a_rule_file_can_add_rules_without_code(tmp_path):
    rules = [{"id": "plex", "match": {"ports": [32400], "proto": "tcp", "exposure": ["all", "lan"]},
              "severity": "medium", "title": "Plex on {where}", "why": "x", "fix": "y"}]
    f = risk.findings({"interfaces": [], "listening": [L(32400, program="Plex")], "firewall": {}}, "pc", rules)
    assert f[0]["title"] == "Plex on every network"


def test_selfcheck():
    now = time.time()
    homes = ("G:/Projects/argus", "/opt/argus")
    reports = {"pc": {**PC, "received": now}, "laptop": {**LAPTOP, "received": now}}
    checks = {c["check"]: c for c in selfcheck.run(reports, 8600, [{"plugin": "weather", "refused": 0}], now, homes)}
    assert checks["Argus listens only on its own machine"]["ok"] is True
    assert checks["No Argus program listens where it shouldn't"]["ok"] is True  # Life Hub's python isn't Argus
    assert checks["Plugins only reach what their manifests allow"]["ok"] is True
    assert checks["Every machine's sentry is reporting"]["ok"] is True

    stray = {**L(9999, program="python"), "path": "/opt/argus/.venv/bin/python"}
    odd = {"laptop": {**LAPTOP, "listening": [stray], "received": now}}
    checks = {c["check"]: c for c in selfcheck.run(odd, 8600, [], now, homes)}
    assert checks["No Argus program listens where it shouldn't"]["ok"] is False
    assert "9999" in checks["No Argus program listens where it shouldn't"]["detail"]
    windows = {**L(7777, program="python"), "path": r"G:\Projects\argus\.venv\Scripts\python.exe"}
    assert selfcheck.argus_program(windows, homes) and not selfcheck.argus_program(L(8081, program="python"), homes)

    wide = {"laptop": {**LAPTOP, "listening": [L(8600, program="python")], "received": now - 600}}
    checks = {c["check"]: c for c in selfcheck.run(wide, 8600, [{"plugin": "web", "refused": 3}], now, homes)}
    assert checks["Argus listens only on its own machine"]["ok"] is False
    assert checks["Plugins only reach what their manifests allow"]["detail"] == "refused calls: web (3)"
    assert checks["Every machine's sentry is reporting"]["detail"] == "silent: laptop"
    empty = {c["check"]: c for c in selfcheck.run({}, 8600, [], now)}
    assert empty["Every machine's sentry is reporting"]["ok"] is None


def test_ports_one_row_per_port_widest_first():
    rows = risk.ports(PC)
    assert rows[0]["exposure"] == "all" and rows[-1]["exposure"] == "local"
    rdp = [r for r in rows if r["port"] == 3389]
    assert len(rdp) == 1 and rdp[0]["name"] == "Remote Desktop" and rdp[0]["exposure"] == "all"
    assert next(r for r in rows if r["port"] == 11434) == {"port": 11434, "proto": "tcp", "exposure": "local",
                                                          "program": "ollama", "name": "Ollama"}


def test_short_lived_udp_ports_are_one_finding_per_program():
    def rep(*ports):
        return {"interfaces": IFACES_PC, "firewall": {"enabled": True},
                "listening": [L(p, program="Discord", proto="udp") for p in ports]
                + [L(p + 1, "100.68.77.95", "Spotify", "udp") for p in ports]}

    a, b = risk.findings(rep(60805, 51000), "pc"), risk.findings(rep(62001), "pc")
    assert [f["key"] for f in a] == ["pc:unknown-udp:udp:discord", "pc:tailnet-only:udp:spotify"]
    assert [f["key"] for f in a] == [f["key"] for f in b]  # new ports, same findings
    assert a[0]["title"] == "Discord uses UDP on every network" and a[0]["evidence"]["ports"] == [51000, 60805]
    assert a[1]["title"] == "Spotify uses UDP on your tailnet"


def test_tcp_ports_are_still_one_finding_each():
    rep = {"interfaces": IFACES_PC, "firewall": {"enabled": True},
           "listening": [L(8000, program="app"), L(8001, program="app"), L(8002, "100.68.77.95", "app")]}
    assert sorted(f["key"] for f in risk.findings(rep, "pc")) == [
        "pc:tailnet-only:tcp:8002", "pc:unknown-tcp:tcp:8000", "pc:unknown-tcp:tcp:8001"]
