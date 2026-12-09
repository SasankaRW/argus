# Roadmap

Where Argus stands and what comes next. Checked on 2026-12-10 against `CHANGELOG.md`, `git log` on main (up to
#225, code version 0.10.1 plus Unreleased) and the plugins folder.

This page is the short version. Plans that are still being decided live in Claude Docs. The design records of
what was built are in [superpowers/specs/](superpowers/specs/). The old plans are in [archive/](archive/).

## Done

- **Core:** the job queue, workers, live events, approvals with phone buttons, models with escalation, backups and
  restore, and the move to Calypso (the laptop runs Argus; the PC is the GPU and desktop worker).
- **Helios:** the live map in four levels with line health, controls to stop, start, restart and pause plugins and
  workers, one shared kit on every page, Inbox, Settings, Models (add models and pick who does what), Transfers, a
  phone view and the phone app (a WebView of Helios).
- **Guidance loop:** samples, verdicts, nightly lessons with test scores, a Learning tab per playbook.
- **Ari:** chat and voice, one turn at a time, tools that fit messy asks, facts and diary notes in memory, mail that
  matters comes to the phone, forms filled from what it knows, its own browser with a cursor and a Take over frame,
  your Chrome on request, the first-login greeting, the Notion work log copied into the diary.
- **Argus Send:** files and links between the PC, the phone and Calypso, live progress on the island and in an
  Android notification, clipboard sync ([spec](superpowers/specs/2026-11-17-send-transfers-design.md)).
- **The island:** a small live pill at rest, running jobs and transfers, the morning brief, calendar events.
- **Apps and connectors:** Tracker and Life Hub from Ari, wishlist price and stock watches that update Life Hub,
  the money advisor (price watches, rates, the Sunday review), Google Calendar, the notes vault with a graph.
- **Operations:** named tokens you can revoke, what Calypso runs and how its last update went, time limits and
  rollback on updater steps.
- **Argus Sentry, first parts:** the sentry sees ports, connections and each plugin's traffic and scores risks
  (#219); the Security tab shows Argus's own checks, what to look at and every open port (#220, #221).
  Read-only so far.

## In progress: Argus Sentry

The design is [2026-12-03-argus-sentry-design.md](superpowers/specs/2026-12-03-argus-sentry-design.md), built in
four plans. Plan 1 is merged. Being built now:

- **Findings and alerts:** a new high risk reaches the phone at once; the rest waits in the Security tab.
- **The fixer:** each fix is proposed, approved by Sas in Helios or on the phone, applied, checked and undoable.
  Nothing is fixed without approval.
- **LAN and known-flaw feeds:** the devices on the home network and their open services, and known exploited flaws
  for the versions found.

## Next

- **Fix the failures from the optimization plan.** [optimization-plan.md](optimization-plan.md) is still open:
  retry when Life Hub or Tracker isn't answering (phase 1.1) and slower schedules for the ticket fixer and other
  scanners (phase 2) are not done yet.
- **Smarter Ari follow-ups** from [the research and changes](superpowers/specs/2026-12-03-smarter-ari-design.md).
  See its "Left for Sas" section for what waits on a decision.
- **Research ports:** the daily digest and the structural-break research agent as plugins. Their source is not in
  this repo, so it has to come over first (no plugin for them in `plugins/` yet).
- **Money, what is left:** the bill filer, bank SMS from the phone to a signed webhook, and a money panel in
  Helios (or a link to Life Hub's, which already shows it).
- **Ticket fixer, still to try:** cancel is not built, and the Argus-side screenshot fallback for non-Claude models
  is not built ([record](archive/ticket-fixer-plan.md)).

Later, when their absence is felt: the invoice builder once the Tracker records hours per client, Uptime Kuma or
LiteLLM, passkey login and an encrypted secrets file, plugin process isolation (from the archived
[development plan](archive/development-plan.md)'s Grow list).
