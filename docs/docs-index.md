# Argus docs index

Updated 2026-12-10. Argus code is version 0.10.1 (file `VERSION`), with newer changes listed under Unreleased in
[../CHANGELOG.md](../CHANGELOG.md).

## Where each kind of document lives

- **This repo's `docs/`:** how Argus works today (architecture, setup, plugin guide, protocols, restore, controls,
  status). It changes in the same pull request as the code.
- **Claude Docs (Sas's Claude project):** plans, designs still being decided, and night reports.
- **`docs/superpowers/specs/`:** design records of what was built. Kept, not updated.
- **`docs/archive/`:** old plans that are finished or replaced. Kept, not updated.

## Versioning rules

Every Argus document and diagram carries a version number.

**Documents** use `MAJOR.MINOR`:

- **Minor** (0.4 to 0.5): a section added or changed, a decision recorded, a diagram updated.
- **Major** (0.9 to 1.0): the document is approved as the basis for building, or a change reverses an earlier
  decision.

Most pages here (architecture, setup, controls, restore, status) change with the code and are not numbered; their
history is `git log docs/`. A page that carries a version keeps its own history table at the end.

**Diagrams** have an ID (`D1`, `D2`, ...) that never changes, and a version (`v1`, `v2`, ...) that goes up whenever
the picture changes. The ID and version appear in the diagram's caption, for example "D9 v2 · core process
architecture".

## Documents

| Document | Status | Covers |
| --- | --- | --- |
| [README.md](README.md) | current | the rule for where each kind of document lives |
| [roadmap.md](roadmap.md) | current, 2026-12-10 | done, in progress (Argus Sentry), next |
| [architecture.md](architecture.md) | current | the big picture, then every part of the core; diagrams D8, D9, D10 |
| [setup.md](setup.md) | current | set up Argus on a PC, models, Claude, `.env`, phone, plugins |
| [plugin-guide.md](plugin-guide.md) | current, 0.6 | how to write and add plugins (plugin API 1.0); diagram D6 |
| [send-protocol.md](send-protocol.md) | current | the Argus Send wire format; test vectors in `send-test-vectors.json` |
| [restore.md](restore.md) | current | putting a backup back |
| [controls.md](controls.md) | current | stop, start, restart or pause a plugin or worker; component logs |
| [status.md](status.md) | generated | counts of plugins, tests, routes, lines; made by `scripts/status.py`, not edited by hand |
| [optimization-plan.md](optimization-plan.md) | open plan | fixes from the 2026-11-01 look at the live system; phase 0 done, phases 1.1 and 2 not done |
| [../deploy/README.md](../deploy/README.md) | current | moving Argus to Calypso |
| [../android/README.md](../android/README.md) | current | the Android app (a WebView of Helios, plus Send) |

Other folders: `previews/` holds screenshots and pages made for design previews (the Helios live map, Send,
island, clipboard switch). `diagrams/` holds `architecture-detailed.svg`.

## Design records (superpowers/specs)

What was built, and why. Not updated after the work shipped.

| Record | Subject |
| --- | --- |
| [2026-11-17 send transfers](superpowers/specs/2026-11-17-send-transfers-design.md) | live transfers on the island, Helios and Android |
| [2026-11-18 clipboard sync](superpowers/specs/2026-11-18-clipboard-sync-design.md) | clipboard and link sync |
| [2026-11-18 four fixes](superpowers/specs/2026-11-18-four-fixes-design.md) | four fixes found while shipping Send |
| [2026-11-19 island morning brief](superpowers/specs/2026-11-19-island-morning-brief-design.md) | the brief on the island |
| [2026-11-19 live activities](superpowers/specs/2026-11-19-live-activities-design.md) | running jobs and timers as live pills |
| [2026-11-20 live map and stock alerts](superpowers/specs/2026-11-20-live-map-and-stock-alerts-design.md) | a livelier map, stock alerts, apps on the map |
| [2026-12-03 Argus Sentry](superpowers/specs/2026-12-03-argus-sentry-design.md) | network and port security; plan 1 and the Security tab are built, the rest is in progress |
| [2026-12-03 smarter Ari](superpowers/specs/2026-12-03-smarter-ari-design.md) | what was measured and changed for Ari |

The matching build plans are in `superpowers/plans/`. Mockup pages sit beside their specs as `.html` files.

## Archive

Finished or replaced plans, moved here on 2026-12-10. They are records and are not updated.

| Document | Last version | Why archived |
| --- | --- | --- |
| [archive/orchestrator-plan.md](archive/orchestrator-plan.md) | 0.8 | the long-term picture from before the build; see architecture.md |
| [archive/development-plan.md](archive/development-plan.md) | 1.2 | milestones M0 to M3 and the move to Calypso are done; open items moved to the roadmap |
| [archive/core-design.md](archive/core-design.md) | 0.8 | built; the core is described in architecture.md |
| [archive/ticket-fixer-plan.md](archive/ticket-fixer-plan.md) | 0.7 | the ticket fixer is built |

## Diagrams

Diagrams are Mermaid blocks in the page that uses them, except D8, which is an SVG file. A diagram that was drawn in
Claude Docs and is not in this repo is marked "Claude Docs only".

| ID | Diagram | Version | Lives in | Status |
| --- | --- | --- | --- | --- |
| D1 | Early architecture (laptop, desktop, tools) | v2 | archive/orchestrator-plan.md | archived, Claude Docs only; replaced by D8 |
| D2 | Guidance loop (playbook, escalation, review) | v1 | archive/orchestrator-plan.md | archived, Claude Docs only |
| D3 | Build phases (original 4 phases) | v2 | archive/orchestrator-plan.md | archived, Claude Docs only; was already replaced by D7 |
| D4 | PC power cycle (wake, work, shut down) | v1 | archive/orchestrator-plan.md | archived, Claude Docs only |
| D5 | Helios layout sketch | v1 | archive/orchestrator-plan.md | archived, Claude Docs only; Helios itself is the design now |
| D6 | How a plugin connects | v2 | plugin-guide.md | current, Mermaid |
| D7 | Roadmap (milestones) | v4 | archive/development-plan.md | archived, Claude Docs only; roadmap.md replaces it |
| D8 | System architecture | v3 | architecture.md, `diagrams/architecture-detailed.svg` | current, SVG, shows Calypso |
| D9 | Core process architecture | v2 | architecture.md | current, Mermaid, shows Calypso and the PC |
| D10 | Job state machine | v2 | architecture.md | current, Mermaid |

History: D6 v2 (2026-12-10) redrawn as Mermaid. D8 v3 (2026-12-10) names Calypso, the PC and the worker hosts; v2 was the
widened file box. D9 v2 (2026-12-10) is the big-picture drawing in architecture.md, with Calypso and the PC. D10 v2
(2026-12-10) is the state diagram in architecture.md, with the leased, retry and cancelled states. D7: v1 7 milestones
over 10 weeks, v2 build on the PC and deploy later, v3 lean first then grow, v4 M1 extended to 3 weeks.

## Versions of Argus itself

| Thing | Version scheme | Where it shows |
| --- | --- | --- |
| Argus core | `MAJOR.MINOR.PATCH` (patch = fix, minor = new feature, major = breaking change) | Helios footer, `/health`, map tooltip |
| Plugin API | `MAJOR.MINOR` (in the plugin guide) | each plugin's `argus_api` range |
| Each plugin | its own `version` in `plugin.yaml` | Helios plugin details |
| Helios | follows the core version | footer |
| Database schema | migration number | `/health` |

Releases and updates are in [../CONTRIBUTING.md](../CONTRIBUTING.md) and [../deploy/README.md](../deploy/README.md).

## Change log

| Date | Change |
| --- | --- |
| 2026-12-10 | One home per kind of document; four finished plans archived; roadmap and this index refreshed; D6 redrawn; D8, D9, D10 updated and given captions; the old per-document change log dropped (each document has its own history, code changes are in CHANGELOG.md) |
