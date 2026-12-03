# Argus Sentry: network and port security (design)

Date: 3 Dec 2026. Status: for Sas's approval.

## Intent

Sas wants to see every network connection each Argus plugin makes, every open port on Argus's machines (this PC
and Calypso) and on the home network, and to have Argus watch them all the time: judge the risks, prove that Argus
itself is not a threat to the PC or the network, catch other threats, and fix what it finds **after Sas approves
each fix**. It lives in Helios as its own app with its own tab. It must be flexible, reliable and able to grow, and
use current methods.

## What exists today (measured 3 Dec 2026)

- Plugins declare the hosts they may reach (`permissions.network`); `ctx.http` blocks anything else
  (`core/argus/worker/plugins.py`). Nothing records what they actually reached. Ari's browser (Playwright), Ollama
  and helper programs don't go through `ctx.http`.
- Helios shows apps on the live map from `core/argus/apphealth.py` (Life Hub, Tracker). Approvals, phone messages,
  jobs, schedules and the plugin system are all in place.
- **This PC (Windows 11):** about 70 listening ports, most on 127.0.0.1. Open on every network: Remote Desktop
  3389, SMB 445/139, Argus Send 8610 (pythonw) and 8611 (python), Mouse Without Borders 15100-15101, Spotify
  57621, Windows RPC and dynamic ports (135, 49664-49678). Tailscale on 443 (tailnet only).
- **Calypso (Arch Linux):** SSH 22, Life Hub 8081, Tracker 8282 and Send 8610 on all interfaces; argusd 8600 on
  127.0.0.1 (reached through Tailscale serve); Syncthing 22000 and Spotify on all interfaces; Docker bridges. ufw
  is installed but not enabled.

## Goals

1. **See:** per machine, every listening port and live connection with its program, user, interface and exposure
   (only this machine / home network / tailnet / everywhere), and the firewall rules that apply.
2. **Per plugin:** what each plugin may reach (manifest), what it actually reached (with counts, bytes, last time),
   and anything it tried that it may not; the same for the programs Argus starts (Ari's browser, Ollama, helpers).
3. **The network:** the devices on the home network (router, phones, TV, others) and their open services.
4. **Judge:** a risk score and a plain explanation for every finding, using exposure, the kind of service, known
   exploited flaws for its version, and change from the known-good state.
5. **Argus is not a threat:** a standing "Argus self-check" (Argus's own ports bound as narrowly as they can be,
   every Argus outbound connection explained by a manifest, no Argus process listening where it shouldn't, tokens
   required) shown first in the tab.
6. **Fix after approval:** each fix proposed with what it changes, approved by Sas in Helios or on the phone,
   applied, checked, and undoable.
7. **Alert:** a new high risk reaches the phone at once; the rest waits in the tab.

## Non-goals

- Not an antivirus or malware scanner, not deep packet inspection, not an intrusion-prevention system that blocks
  traffic on its own.
- Never scans networks other than the home LAN and the tailnet, and never anything on the internet.
- No fix without Sas's approval, ever (no "auto-fix" setting in the first version).

## Anti-goals (would make it a failure even if it works)

- Argus or the sentry becomes the weakest point: an exposed port, a privileged service that can be told to do
  anything, or a way for a plugin to gain admin rights.
- A fix that cuts Sas off: blocking Tailscale, SSH to Calypso, the Argus port, or Remote Desktop he uses, without a
  clear warning and a way back.
- Noise: dozens of alerts for normal Windows ports. A finding nobody can act on is shown as information, not as a
  risk.
- Slowing the PC or the laptop.

## Approaches considered

- **A. Python collectors inside Argus.** No new language; but the privileged part would be Python inside Argus,
  which gives Argus admin rights.
- **B. osquery + nmap driven by Argus.** Strong visibility; two third-party installs to keep updated, and fixes still
  need a privileged component.
- **C. A full SIEM (Wazuh, Zeek).** Too heavy for Calypso and for a home lab.
- **Chosen (Sas, 3 Dec 2026): a small Rust program, `argus-sentry`, on each machine for everything that touches
  the system (seeing and fixing), and Argus (Python) for judging, explaining, approving and showing.** Sas asked
  for Rust; the deciding reason is privilege separation: the admin rights live in a small, memory-safe program that
  can only do an allowlisted set of things, never in Argus. osquery can be added later as another source, behind
  the same report format.

## Design

### Parts

```
 each machine                                   argusd (Calypso)                        Helios
 +-------------------------+   reports (JSON)   +-----------------------------+         +------------------+
 | argus-sentry (Rust,     | -----------------> | security store (SQLite)     |  API    | Security tab     |
 |  service, admin/root)   |                    | risk engine + rules (Python)| ------> | app on the map   |
 |  sensors | fixer        | <----------------- | approvals, phone alerts     |         | approvals        |
 +-------------------------+  signed fix orders +-----------------------------+         +------------------+
          ^  local only                                ^
          |                                            |  plugin audit (ctx.http, per plugin)
   Argus worker (Python) relays over its existing authenticated connection
```

### argus-sentry (Rust)

- **One binary per platform** (Windows x86_64, Linux x86_64), built in `sentry/` in the Argus repo (Cargo
  workspace). Runs as a service: a Windows service as LocalSystem; a systemd unit on Calypso as root with
  `CapabilityBoundingSet` limited to what it uses (CAP_NET_ADMIN for the firewall, CAP_NET_RAW for ARP, the read
  capabilities for /proc), `ProtectSystem=strict`, `NoNewPrivileges`.
- **No network listener at all.** It talks only to the local Argus worker through a local channel (a named pipe on
  Windows with an ACL for the worker's user; a Unix socket with 0660 and the argus group on Linux). The worker
  relays reports to argusd over its existing authenticated connection and passes fix orders back.
- **Sensors** (each a module with the same `Sensor` trait, so new ones can be added):
  - `sockets`: listening and established TCP/UDP with owning PID, program path, user, local and remote address
    (Windows: GetExtendedTcpTable/GetExtendedUdpTable; Linux: netlink sock_diag), every 30 s, reporting changes.
  - `processes`: the process tree (to tie Ari's browser, Ollama and helpers to the Argus worker that started them),
    program version (Windows file version; pacman on Arch).
  - `firewall`: Windows Defender Firewall profiles and rules (COM INetFwPolicy2) and network profile per
    interface (Public/Private/Domain); nftables ruleset and ufw state on Linux. Every 5 min and on change.
  - `interfaces`: addresses per interface and which network each is (home LAN, tailnet, Docker, VPN).
  - `lan` (Calypso only by default): devices on the home LAN from the ARP/neighbour table, mDNS/SSDP names, and a
    gentle TCP connect check of a fixed list of common ports (about 30: 21, 22, 23, 53, 80, 139, 443, 445, 554,
    1883, 3389, 5000, 5900, 8080, 8443, ...), at most a few connections per second, every 6 hours and on demand.
    Only the home subnet and tailnet peers; never other ranges.
- **Report format:** versioned JSON (`sentry.report.v1`): machine, time, sensor, full snapshot or a diff since the
  last one. The same format is what an osquery source would produce later.
- **Fixer:** applies only these fix kinds, each with a dry-run preview and an undo record:
  1. block an inbound port on chosen network profiles (Windows Firewall rule named `Argus: ...`; nftables rule in
     an `argus` table);
  2. restrict a port to the tailnet or one address;
  3. stop and disable a service (Windows service / systemd unit) from an allowlist of service names;
  4. switch a network's Windows profile from Public to Private or back;
  5. turn the host firewall on with default rules that keep SSH, Tailscale and Argus reachable (Calypso: ufw/nft).
  A fix order is accepted only when signed by argusd (Ed25519; argusd's public key installed with the sentry),
  carries the approval id, and is less than 10 minutes old. Orders that would block Tailscale, the Argus port,
  SSH on Calypso, or Remote Desktop while it is in use are refused unless the order says the user saw that
  warning. Every fix is checked after it is applied (the port is really closed) and rolled back on failure.
- **Reliability:** the service restarts itself (Windows service recovery, systemd Restart=always); reports are
  buffered on disk while argusd is away; a heartbeat lets Helios show a sentry that stopped reporting.

### Argus (Python)

- **Plugin audit:** `ctx.http` logs every call per plugin (host, method, status, bytes, time, allowed or refused)
  into a small ring buffer that the worker sends with its heartbeat; argusd keeps per-plugin, per-host totals.
  Programs Argus starts are tied to their plugin through the sentry's process tree.
- **Security store:** new tables (migration): machines, ports, connections (summarised per program and
  destination), devices, findings, fixes. Raw snapshots kept 7 days, findings and fixes kept for good.
- **Risk engine:** rules in a YAML file (`core/argus/security/rules.yaml`), each matching a port, program or
  pattern and giving a severity and an explanation, so the rules can grow without code changes. Inputs:
  - exposure (bind address x interface x firewall profile: reachable from where);
  - service kind (remote access, file sharing, databases, admin pages, unknown);
  - known flaws: program and version looked up in OSV.dev and the CISA Known Exploited Vulnerabilities list
    (downloaded daily on Calypso; lookups local);
  - change: a new listening port, a new outbound destination for a program (learned baseline per program over
    7 days), a new device on the LAN, a firewall turned off;
  - beaconing: regular connections from one program to one destination at a steady interval (a common sign of
    malware calling home) flagged for a look.
  The local model writes the plain explanation and the suggested fix for each finding (local only: network details
  stay on Sas's machines); the severity always comes from the rules, never the model.
- **Argus self-check:** a fixed set of checks about Argus's own ports, tokens and outbound connections, shown at
  the top of the tab with a pass/fail each.
- **Approvals and alerts:** a fix is an approval with the preview ("Block port 3389 on public networks on the PC.
  Remote Desktop will still work at home."); a new high or critical finding is a phone message.
- **Ari tools:** "is my network safe?", "what's open on the PC?", "what does the tracker plugin connect to?".

### Helios

- A new **Security** tab and a **Security** app on the live map (status ring: green, amber, red).
- Tab sections: the Argus self-check, findings by severity (each with its explanation, the evidence and a Fix
  button that asks for approval), Machines (ports with exposure badges), Plugins (may reach / did reach / tried),
  Network (devices and their open services), Fixes (applied, with Undo).
- Material 3 Expressive; a preview is shown to Sas and approved before the tab is built.

### Scaling

- More machines: install the sentry there; it reports in the same format. More sensors and rules: added without
  changing the others. osquery: a second source producing `sentry.report.v1`.

## Constraints

- No new port anywhere. All sentry traffic is local; all Argus traffic uses the existing authenticated channel.
- Network details and explanations stay on Sas's machines (local models only).
- Installing the services needs Sas: an admin PowerShell on the PC and sudo on Calypso (one command each).
- Rust toolchain on the PC: stable, GNU target (installed 3 Dec 2026 at Sas's request).

## Build order (each a package, each usable on its own)

1. Plugin audit in `ctx.http` + a read-only Security tab listing per-plugin connections (Python, Helios).
2. `argus-sentry` sensors (sockets, processes, interfaces, firewall) + reports + the security store + the risk
   engine and the Argus self-check (Rust, Python).
3. Findings with explanations, phone alerts, the Security app on the map.
4. The fixer: signed orders, approvals, preview, verify, undo.
5. LAN discovery and known-flaw lookups (OSV, CISA KEV), learned baselines and beaconing.

## Calls made after the builder check (Claude's, for Sas to check)

1. **Trust boundary for fixes is the signature, not the pipe.** Any program running as Sas could open the pipe on
   the PC, so the sentry treats the channel as untrusted. A fix order is accepted only when argusd's Ed25519
   signature covers the machine id, fix kind, exact parameters, approval id, a random nonce and the time; the
   sentry keeps used nonces (on disk, 1 day) so an order can't be replayed. argusd's private key lives on Calypso
   in argusd's data folder, readable by the argus service user only; the sentry ships with the public key. The pipe
   still only admits the worker's user. Reports from the sensors are read-only and hold nothing secret.
2. **Lock-out guard:** "Remote Desktop in use" means an active RDP session (WTSEnumerateSessions) or an established
   connection on its port. Tailscale, the Argus port, SSH on Calypso and Remote Desktop are protected by port and
   program together.
3. **Both machines relay through the Argus worker already on them** (the PC worker; `argus-worker` on Calypso, the
   same code). The sentry is built from source on each machine and installed by a script (admin PowerShell / sudo);
   no code signing in the first version (it's a personal build; Defender may ask once).
4. **Programs Argus starts:** the worker tells the sentry the PIDs it starts, with their plugin. Ari's browser has
   `"*"` (any public website) in its manifest, so only connections to this machine, the LAN or the tailnet that its
   manifest doesn't allow become findings.
5. **Undo is a fix too:** it needs approval. Undo records are kept on disk across reboots. If a fix fails its check
   and the rollback also fails, it is a critical finding sent to the phone at once.
6. **Router:** the LAN sensor asks the router over UPnP/IGD (read-only) for its port forwards. "Reachable from the
   internet" is only claimed when a forward (or UPnP mapping) exists; otherwise exposure stops at "home network".
7. **LAN checks run from Calypso only.** The PC (192.168.8.192) and Calypso (192.168.8.178) share the home subnet.
   Tailnet peers (Sas's own devices) get the same gentle check.
8. **Privacy:** destination hostnames are kept as per-program summaries for 30 days; phone messages say what and how
   serious, not the details (those are in Helios).
9. **Rust target:** GNU on Windows (the `windows` crate supports it), as installed.

## Left to the builder

- Crate choices (for example `windows` for the Win32 and COM calls, `netlink-packet-sock-diag`, `nftables` JSON via
  the `nft` CLI, `serde`, `tokio` or a simple thread loop), the exact table schema, the local channel's framing.
