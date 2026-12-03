# Argus Sentry, plan 1: plugin audit, the sentry's sensors, the risk engine

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Argus knows what every plugin reaches (and tries to), and what every port and connection on its
machines is, how exposed it is and how risky; Helios can read it all through the API.

**Architecture:** `ctx.http` already records `http.request` events per job; it gains the refused attempts and the
answer's status and size, and argusd sums them per plugin. A Rust service (`sentry/`) reads sockets, processes,
interfaces and the firewall and answers one local request ("report") over a named pipe / Unix socket; the Argus
worker on that machine asks every 60 s and posts the report to argusd, which keeps the latest per machine and
scores it with YAML rules.

**Tech stack:** Rust stable (GNU on Windows) with `netstat2`, `sysinfo`, `if-addrs`, `interprocess`, `serde`,
`serde_json`; Python 3.12 (argusd, worker, pytest); SQLite migration 0023.

**Spec:** `docs/superpowers/specs/2026-12-03-argus-sentry-design.md` (this plan: build steps 1 and 2). Plans 2-4:
findings and the Helios tab (after its preview), the fixer, LAN and known flaws.

## Global constraints

- The sentry opens no network port. Local channel only: `\\.\pipe\argus-sentry` (Windows), `/run/argus-sentry.sock`
  (Linux, 0660, group argus).
- Report format `sentry.report.v1` (below); argusd refuses other versions with a clear error.
- No fixes in this plan; the sentry has no write operation yet.
- Network details stay on Sas's machines; nothing here calls a model or the internet.
- Packages through `dev.ps1 apply` and `merge local`.

## The report (`sentry.report.v1`)

```json
{"v": "sentry.report.v1", "machine": "pc", "os": "windows", "at": 1796280000.0, "sentry": "0.1.0",
 "interfaces": [{"name": "Wi-Fi", "addrs": ["192.168.8.192"], "kind": "lan"}],
 "listening": [{"proto": "tcp", "addr": "0.0.0.0", "port": 3389, "pid": 5612, "program": "svchost",
                "path": "C:\\Windows\\System32\\svchost.exe", "user": "SYSTEM"}],
 "connections": [{"proto": "tcp", "local": "192.168.8.192:51234", "remote": "142.250.1.1:443", "pid": 51812,
                  "program": "python", "state": "established"}],
 "firewall": {"enabled": true, "profiles": {"private": true, "public": true}, "source": "netsh"},
 "errors": []}
```
`kind`: lan (RFC 1918), tailnet (100.64.0.0/10, fd7a:115c:a1e0::/48), virtual (Docker, WSL, Hyper-V adapters: docker*, br-*, veth*, vEthernet
or br-*), loopback, other.

## Review focus

1. A sensor fails (no rights, no `ufw`): the report still comes, with the error in `errors` and the rest filled.
2. The sentry isn't installed or not running: the worker posts nothing and logs once; Helios shows "not installed".
3. A plugin hammering a refused host: refused attempts counted, not one event each (the events table stays small).
4. IPv6 and dual-stack listeners (`::`, `[::]:22`): exposure judged like 0.0.0.0.
5. A report from an unknown machine name or a newer version: refused with a message, never stored half.

---

### Task 1: Plugin audit (refused attempts, status, size) and `/security/plugins`

**Files:** Modify `core/argus/worker/plugins.py` (Http), `core/argus/api/routes/` (new `security.py`), router
registration; Create `core/argus/security/__init__.py`, `core/argus/security/audit.py`; Test
`tests/test_security_audit.py`.

**Interfaces:**
- Produces: `audit.plugin_traffic(conn, since: float) -> list[dict]` with `{"plugin", "may": [hosts],
  "hosts": [{"host", "calls", "refused", "bytes", "last"}]}`; `GET /security/plugins?days=7`.

- [ ] Tests: `test_http_records_status_and_size` (a fake opener: the `http.request` trace has `status`, `bytes`);
  `test_refused_call_is_traced_once_per_host_per_job` (two refused calls to one host: one `http.refused` event
  with `count: 2`, the PermissionDenied still raised); `test_plugin_traffic_sums_per_plugin_and_host` (events for
  two jobs of one plugin: calls, refused and bytes summed, `may` from the manifest); `test_security_plugins_api`.
- [ ] Implement: trace `http.request` after the answer with `status`, `bytes`; refused calls traced as
  `http.refused` with a per-job counter (flushed with the job's other events, one per host).
- [ ] Run the tests, ruff; commit.

### Task 2: The Rust sentry: sensors and the local report

**Files:** Create `sentry/Cargo.toml` (workspace member `sentry`), `sentry/src/main.rs` (service/console entry),
`sentry/src/report.rs` (types, serde), `sentry/src/sensors/{mod,sockets,interfaces,firewall}.rs`,
`sentry/src/channel.rs`; tests in `sentry/tests/report.rs` and unit tests in each module.

**Interfaces:**
- Produces: binary `argus-sentry` with `argus-sentry report` (prints one report as JSON, for tests and the
  worker's fallback) and `argus-sentry serve` (answers `{"op":"report"}` lines on the local channel with one
  report line).

- [ ] Tests (cargo): `classify_interface` (192.168.x lan, 100.64.x tailnet, fd7a:115c:a1e0:: tailnet, 172.17.x
  docker, 127.x loopback); `report_serialises_v1` (round trip, `v` is `sentry.report.v1`); `failing_sensor_lands_
  in_errors` (a sensor returning Err leaves its part empty and adds `"firewall: <why>"` to `errors`);
  `parse_netsh_profiles` and `parse_ufw_status` (fixtures from this PC and Calypso).
- [ ] Implement sensors: sockets via `netstat2` + `sysinfo` (program name, path, user); interfaces via `if-addrs`;
  firewall via `netsh advfirewall show allprofiles state` (Windows) and `ufw status verbose` / `nft list ruleset`
  presence (Linux). `serve` via `interprocess` local sockets.
- [ ] `cargo test`, `cargo build --release`; run `argus-sentry report` on the PC: ports 3389 and 8610 present.
- [ ] Commit.

### Task 3: The worker relays reports; argusd keeps them

**Files:** Create `core/argus/worker/sentry_relay.py`; Modify the worker start-up (start the relay thread when
`sentry.enabled`, default true); Create migration `core/argus/db/migrations/0023_security.sql` (tables
`security_reports(machine TEXT PRIMARY KEY, at REAL, report TEXT)`), `core/argus/security/store.py`; route
`POST /security/reports` (worker token), `GET /security/machines`; Test `tests/test_security_reports.py`.

- [ ] Tests: `test_relay_posts_the_report` (a fake channel answering one report line: one POST with it);
  `test_relay_quiet_when_no_sentry` (no pipe: no POST, one log line); `test_reports_api_keeps_latest_per_machine`;
  `test_report_wrong_version_refused` (400, nothing stored).
- [ ] Implement; run the tests; commit.

### Task 4: The risk engine and the Argus self-check

**Files:** Create `core/argus/security/rules.yaml`, `core/argus/security/risk.py`, `core/argus/security/selfcheck.py`;
route `GET /security/findings`; Test `tests/test_security_risk.py`.

**Interfaces:** `risk.exposure(listener, interfaces) -> "local" | "tailnet" | "lan" | "all"`;
`risk.findings(report, rules, argus_ports) -> list[{"id", "machine", "severity", "title", "why", "evidence",
"fix_hint"}]`; `selfcheck.run(reports, config) -> list[{"check", "ok", "detail"}]`.

- [ ] Tests (fixtures from today's PC and Calypso reports): RDP 3389 on 0.0.0.0 with a public profile on -> high
  "Remote Desktop open to every network"; SMB 445 on all -> high; SSH 22 on Calypso all interfaces with ufw off ->
  medium; Life Hub 8081 / Tracker 8282 on all -> medium "open to the home network, not just Tailscale"; Ollama
  11434 on 127.0.0.1 -> no finding; Windows RPC 135/49664-49678 -> info only; a port only on the tailnet -> low;
  `::` treated like 0.0.0.0. Self-check: argusd 8600 bound to 127.0.0.1 -> ok; Send 8610 on all with a token ->
  ok with note; an Argus process listening on an unexpected port -> fail.
- [ ] Implement rules as YAML (match on port, program, exposure; severity; title; why; fix_hint); run; commit.

### Task 5: Package, install script, docs

- [ ] `scripts/sentry-install.ps1` (build release, install as a Windows service via `sc.exe create`, recovery
  restart) and `deploy/linux/sentry-install.sh` (cargo build, systemd unit with the hardening in the spec).
- [ ] The design doc into `docs/superpowers/specs/`, this plan into `docs/superpowers/plans/`; CI builds and tests
  `sentry/` (`cargo test`) on both runners.
- [ ] Full suite, `cargo test`; package; apply; merge local.
