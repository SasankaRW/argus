# Changelog

All notable changes to Argus. Versions follow `MAJOR.MINOR.PATCH`. New entries go under **Unreleased**;
`dev.ps1 release` turns that section into the next version.

## Unreleased

- **Phone:** the "You're home" card now shows when you unlock the phone, even if Android still counts it as locked for a moment or Argus is briefly out of reach while the phone switches to Wi-Fi; before, one failed try meant no card. The app keeps a small log (at most 64 KB) of arrivals, the card and wakes in `Android/data/dev.argus.companion/files/argus-log.txt`. App 1.13.

- **Ari:** "start the clock on ACME-7" starts Tracker's timer on that issue.

- **Security:** findings now have a state (open, gone, dismissed), a plain explanation and a suggested fix written by the local model, and a new high or critical finding sends one phone message. You can dismiss a finding, and ask Ari whether your network is safe.

- **Security:** apps that open short-lived UDP ports (browsers, Discord, Spotify) are one finding per program instead of a new one per port, and only medium and worse findings get a written explanation. Before this, about 2,000 findings a day each started a model job on the PC's GPU.

- **Ari:** "start the clock on ACME-7", "start movie night", "what's on my phone screen" and "fill this in" go to the right place; harder asks in Ari's test set.

- **Checks:** The type check (mypy) is clean and now fails CI, `dev.ps1 lint` and `merge local` on any error; fixed the type errors in the model and API code without changing behaviour.

- **Power:** the heat guard, a safety net for the dust cover: after a wake the PC watches its CPU and GPU temperatures, and if they climb while it's idle the phone gets an urgent message and the PC shuts down 2 minutes later (touch it to cancel). `power.heat_guard`.

- **Ari:** a failed job is said in plain words ("Watchers failed. couldn't find a price on that page"), not with its id.

- **Send:** a share that the PC and Calypso finish delivering at the same moment is saved once, with one notification (before, a second copy or an empty "name (2)" file could be left behind). The phone needs the new app for its side.

- **Phone app:** it no longer crashes when the PC or Calypso drops a Send connection before the answer is written (about twice a day).

- **Laptop:** `deploy/linux/lifehub-link.sh` lets Life Hub reach Argus, so Refresh all prices and Find cheaper options work there.

- **Phone app:** it tells Argus its real version (it always said 1.3), so Helios shows which one is installed.

- **Ari:** waits when you pause mid-sentence (after "and", "remind me to", a comma) and is harder to interrupt by accident: talking over Ari needs half a second of clear speech.

- **Docs:** one home for each kind of document (the repo for how Argus works, Claude Docs for plans), finished plans moved to docs/archive/, a fresh roadmap and docs index, and the diagrams brought up to date (Calypso, the PC, the phone app as a WebView of Helios).

- **Power:** Argus wakes the PC only when you ask (Wake button or Ari); `power.auto_wake` turns the old behaviour back on.

- **Power:** "You're home. Wake the PC?" pops up on the phone's screen instead of going quietly into the notification list.

- **Phone app 1.12:** "You're home" is an animated card over the screen: slide to wake the PC and watch it come on (needs "display over other apps"; without it, or while the phone is locked, it stays a notification). An animated home screen widget: the PC, Wake and Ari, approve or skip what waits (Approve takes two taps), and the first four shortcuts of Ari's island; make it small and it shows only the PC.
- **Ari:** the welcome greeting plays every time you come back to the PC, at any hour, not once a day before 22:00.

- **Work log into the diary:** the sessions Claude Code logs in your Notion Work log go into Ari's diary every hour (each added to its day, which Ari writes again with your own words kept) and are marked Synced. Needs a Notion integration (`NOTION_TOKEN`) with the Work log shared to it.

- **Work log into the diary:** without a Notion token the hourly run says it isn't connected yet instead of failing every hour; pressing the button still shows what's missing.

- **Ari:** after a task on its Workstation (a website, Chrome, an app or a form) Ari says what it did and what it found, or how far it got and why it stopped, in a sentence or two; the fuller version is in the job's result.

- **Ari greets you at the first sit-down of the day:** the island shows the brief (any time from 05:00 to 22:00, not just mornings) and Ari says it aloud, or only the card in a call or a game. It now also has lab warnings, bills due in the next 3 days (amount said, nothing paid), watcher alerts since the last greeting and overdue Tracker issues, then "Today": your diary and Tracker's issues due today or in focus. "Ari, skip" stops it and closes the card. If you're not at the PC by 09:00 the phone gets a short note instead (`brief.greet_on_login`, `brief.fallback_time`).

- **Wishlist prices:** "Check my watches now" updates Life Hub's prices and checked times even when nothing changed, and two pages of the same shop on one wishlist item each get their own watch instead of replacing each other.

- **Wishlist prices:** two price checks at the same time no longer make one fail when both stop the same old watch.

- **Ari's Workstation:** each finished task is scored done, partly done or failed; ask Ari "how are your tasks going?" or open `/workstation/scores`.

- **Models in Helios:** add a model (already in Ollama, downloaded by name on the PC with progress, or Claude) and choose which models each kind of work uses, in order (Ari's chat, tools and vision, each plugin, everything else). Private work and pictures stay on your machines.

- **Security:** every open port, grouped by who can reach it; Security is in the phone's More list.

- **Security tab in Helios:** Argus's own checks, what to look at (serious first), each machine's ports with how exposed they are, and each plugin's connections. Fixes come next.

- **Ari:** plays, pauses, skips and queues Spotify through its web API (Premium; sign in once at `/spotify/connect`), and still clicks the app when that isn't set up.

- **Argus Sentry (part 1):** a small Rust program per machine reports ports, connections, networks and the firewall over a local channel (no network port); Argus keeps per-plugin network traffic and refused calls, scores the ports with YAML rules and checks that Argus itself isn't a risk (`/security/findings`). Read-only; the Security tab and fixes come next.

- **Helios:** builds are the same every time again (the font preloads are listed in a fixed order), so `merge local` no longer fails with "helios_dist wasn't rebuilt" at random.

- **Notes vault:** people, places, groups and things get their own small notes linked to the topics that mention them, so Obsidian's graph view shows what connects to what (coloured by kind); no separate canvas; area pages always list every topic.

- **Power:** when your phone joins the home Wi-Fi and the PC is off, it asks "You're home. Wake the PC?" with one Wake button; it never wakes the PC by itself.

- **Notes vault:** broad topics instead of one note per fact, no repeated sections, a busy note or an unanswered question never leaves a note stuck in the Inbox, related links only between close notes, and a vault map (Maps/Vault map.canvas) with each area in its own colour.

- **Ari watches your mail:** important new mail comes to your phone at once with what it says; dates in it go into your Google Calendar; promotions are skipped (local model only). **Diary notes:** events, dates and prices from your diary are kept in Ari's memory (Helios > Ari > Memory). **Forms:** Ari fills them from what it knows about you and asks for the rest.

- **Ari:** memory is sharper (a move replaces where you lived, copies don't pile up, "Friday" is kept with its date, vague facts are refused, facts said in the middle of a task are offered too) and Ari writes a note on each day (what it did, what came up, what it remembered), readable at `/ari/days` for Life Hub.

- **Ari shows its work:** a lilac "Ari" cursor in Ari's browser, and a frame with a Take over button round the app window Ari works in. **Ari in your Chrome:** say "in my Chrome" and Ari works in a new window of your own Chrome (turn on chrome://inspect/#remote-debugging; Chrome asks each time).

- **Ari's tabs:** the tabs in Ari's browser stay together in one purple "Ari" tab group (setting `group_tabs`, on by default).

- **Docs:** what Ari got wrong in real use, the research behind the fixes, before and after scores, and a comparison of the models on the PC (docs/superpowers/specs/2026-12-03-smarter-ari-design.md).

- **Helios:** `scripts/helios_shots.py` screenshots and checks every page on desktop and phone sizes (errors, blank pages, sideways scroll, broken images, fonts, remote requests) against a throwaway Argus with demo data, with a report and a contact sheet.

- **Ari understands everyday talk better:** one word no longer fills the tools Ari considers ("a new phone for 45k" reaches the money advisor, not 13 phone tools), "hear" and "afford" mean music and money, and "now for Tokyo" after a search searches again. Ari's test set gets 30 cases that sound like real speech.

- **Ari:** "turn it off" right after the torch (or Do Not Disturb) turns that off.

- **Health check:** warns when the embedding model (`nomic-embed-text`) isn't pulled. Without it, Ari picks tools and searches your notes by words only.

- **Helios:** pages load faster (the transfers page and the big map load when opened, the main fonts start early, about 16 kB of unused styles are gone), and the phone no longer asks for the Send agent on 127.0.0.1, which filled the console with errors.

- **Ari's memory:** Ari no longer keeps its own words as facts about you ("I can help you with..."), and a fuller wording of a fact replaces the older one instead of adding a near copy. Helios's memory list marks old ones that look wrong (`doubt`); nothing is deleted on its own.

- **Power:** the PC can wake the laptop (Calypso) when Argus doesn't answer: its boot-time supervisor sends Wake-on-LAN once after about 2 minutes and checks again 3 minutes later; also `dev.ps1 wake-calypso`. Needs the cable, `deploy/linux/laptop-wol-setup.sh` and the Dell BIOS setting; `power.laptop_macs`, `laptop_ip`, `wake_laptop_at_boot`.

- **Ari ignores the TV:** a follow-up heard without "Hey Ari" is checked first (what Ari just said, what was heard, how sure the recogniser was). A video, a broadcast, a call or someone else in the room gets no answer and leaves no trace in the chat; talking to Ari is answered as before. `ari_eval --for-me` scores it.

- **Helios on the phone:** every page opens with the same header, status dot and badge; one scroll on Runs (no list cut off inside a card); Power's setup text folded behind Explain and tighter cards; calm tonal tags and one-line empty states; 48 px buttons, inputs and filter chips, with the chosen chip kept in view.

- **Ari's ears, explained:** the listener's once-a-minute "microphone level" line now counts where sound went (frames, too old, speech, Ari's echo, the PC's own sound, turns started and ended, the playback guard's coupling), so a time Ari can't hear you shows which stage dropped it.
- **Clear the problem and dead counts:** in the console press `p` then `c` (or POST /problems/clear): the problems and the dead-jobs count start again from that moment. Nothing is deleted; jobs and their errors stay.
- **Console:** the logs panel opens on Argus's own log (argusd and the workers, with the model calls); `l` switches to Ari's requests, which the Ari panel above already shows.
- **Ari reads your mail:** "hello, can you check my emails" is a request, not small talk (check, read, mail, inbox, calendar and the like mark a request); when the model picks the mail tool itself, the mails are read out in code instead of a second model call that only promised to; an answer dropped because you went on talking leaves no "Sorry, I couldn't answer that" in the chat.
- **Ari, one turn at a time:** a pause under 1.2 s no longer ends what you say (the bits are joined into one question); words said while Ari is still thinking replace the question in flight (its job is cancelled and its answer never spoken) and are asked once, together, e.g. "Yeah. Read it"; the next question is sent only after the previous reply is saved, so Ari knows what it just said; and talking over Ari stops it and your words become the next turn. The "Oh, and about …" stitching of parallel answers is gone.
- **Live map:** Life Hub and Tracker get a box in the Apps column (only while their plugin is on and has an address). Argus asks each one's `/api/health` every 2 minutes; the box says "N back in stock" or "All synced" (Life Hub) and "N open issues" (Tracker). After 2 failed checks in a row its line turns red with a ✕ and "Life Hub isn't answering · since 14:20 · Argus keeps trying every 2 minutes" leads the Needs attention row.
- **Google Calendar:** reads every calendar you have ticked in Google Calendar (timetables, Formula 1, Classroom), not only your main one (`calendars: [all, …]`); the island asks for news every minute, so events show soon after Connect; the access key is no longer kept in the sync job's steps (Gmail's neither).
- **Google Calendar on the island:** the new `calendar` plugin (PC worker, every 15 min and a "Refresh now" button in Helios) reads your Google Calendar and the Sri Lanka holidays for the next 30 days, read-only with its own key (same Google Cloud client as Gmail), and keeps the last good answer for offline. The island's calendar page marks holidays (amber) and events (green) in the month and lists today's and the next ones; not connected, it shows nothing extra. Helios's plugin card has "Connect Google Calendar" and says why in plain words if Google refuses. New `GET /island/calendar`. Setup: docs/setup.md, "Google Calendar".
- **Watchers:** a wishlist restock or price drop also updates Life Hub at once (the advisor's price check runs right away instead of at its next 6-hourly run), for Life Hub's banner.
- **Ari speaks up:** important news (a wishlist restock, a failed job) is said straight away when you're at the PC, or kept for up to a day and said in one line when you're back ("While you were away: Dune book is back in stock"); on by default (`ari.speak_up`). Wishlist news also goes into an "Updates from Argus" chat, and the map's banner says your phone and Ari were told.
- **Island:** pages glide when you flip them and the page dot stretches into a pill; blocks rise in as a page appears; a compact start page (the time, date and weather beside game mode, power and Ari's orb; tiles for Argus, what waits for you and the next job with a closing ring; what's playing, only while it plays; Clipboard and Auto game switches; shortcuts as a row of icons); moving music bars, load bars that ease, a live CPU line, today pulsing on the calendar, and ripples where you press. Still under reduced motion.
- **Diary:** dates said as a list ("19,20 December") no longer make every rewrite fail and the day get saved as typed; a new "Rewrite this day" (Helios button for today, or ask Ari "rewrite my diary for the 20th") writes a day again from what you said.
- **Phone app 1.8:** a message Android would hide (its notification channel switched off) stays queued instead of counting as delivered, and Helios's Phone box turns amber with "Android is blocking Argus notifications". Install argus-packagesrgus-phone-app-1.8.apk.
- **Helios live map:** work travels the lines as small dots and the box it reaches flashes; the Argus box has a turning badge and a breathing ring; the map opens with boxes settling in and lines drawing themselves; news for you (a wishlist restock, an important message) runs home to the Phone box with a banner; a strip at the bottom right says what just happened. All of it stops under reduced motion and with the Flow switch off.
- **Watchers:** wishlist alerts are tagged `wishlist`, and `notify.queued` events carry the message's priority, tags and text.

- **Right-click send icons:** plain glyphs without a background, white on dark and dark on light, clearer at small sizes. Run scripts/send-menu-install.ps1 again.

- **Time check-in:** say "check in" and Ari reads Life Hub's time from Tracker, asks "Anything missing?" and posts your answer ("add 30 minutes to ACME", "skip today") once; every evening from 18:30 she asks once, aloud at the PC or as one phone message.

- **Work log:** the Notion integration's secret can go in argus.yaml as `notion: token:` (an empty value means not set); `NOTION_TOKEN` in .env or the environment still wins.

- **Send on the PC:** the logon task no longer exits at start; with no console the agent logs to agent.log in its data folder.

- **Tests:** waiting for a job in the tests allows 30 s instead of 10 s, so a busy PC no longer fails `merge local` with "condition not met in time".

- **Right-click send:** "Send to my phone" and "Send to Calypso" are separate entries in the Windows 11 menu with new icons, named after the device list. Devices can be renamed with `PATCH /send/devices/{id}`. Run `scripts\send-menu-install.ps1` again.

- **Money advisor:** Life Hub's Receipts card can send a receipt picture to the new `read_receipt` job, which the local vision model (V1, never Claude) copies out line by line; Life Hub works out every amount itself.

- **Argus Send (phone):** the Android app receives files into Download/Argus and sends from the share sheet ("Send to Calypso" / "Send to PC") over the LAN or Tailscale, with resume and a queue. App 1.3.

- **Watchers:** a new `peek` workflow reads a shop link once (name, price, currency, stock) without watching it, for Life Hub's "paste a link".

- **Send:** the agent polls Tailscale only when it is configured, and its tests are lighter.
- **Send:** the session key now matches the phone app's byte format.

- **Right-click send:** Windows 11 now has Send to my phone and Send to Calypso in the main right-click menu for files and folders. Run scripts\send-menu-install.ps1 as admin.

- **Argus Send (engine):** `argus send <device> <path...>` and `argus send-agent` send files between my devices over the LAN or Tailscale, with resume, checks, a disk queue and a holding area on Calypso. Off until `send:` is set in argus.yaml.

- **Phone map, sideways, zooms into the plugins:** tapping the Plugins box now zooms in to the plugin view like the desktop, with Back to map and All plugins on top. Upright, it still opens the Plugins page.

- **Phone map, sideways:** the Map tab turns the phone to landscape and shows the desktop map at phone size, with spaced boxes, the attention row on top and a drawer for a tapped box. Needs the rebuilt phone app for the landscape lock.

- **Phone:** other apps can queue a phone message with `POST /phone/messages` (title, text, priority, a page to open, a dedupe key); the same key queues once, at most 30 an hour per app, and no buttons.

## 0.10.1 (2026-11-15)

- **Live map:** drag to move the map and use the wheel, a pinch or the + / - / fit buttons to zoom, on the desktop and the phone. The phone's map now fills the screen: the attention cards are one strip that slides sideways, with Pause everything under it, instead of a stack that pushed the map off the screen.

- **Live map:** "Resume everything" only shows while something is paused.

## 0.10.0 (2026-11-15)

- **Live map:** the "Needs you" card (Approve, Not now, All) is back at the top left of the desktop map. Two workers on the same machine are one box. Hovering a box dims the unconnected ones less, and more smoothly. In the plugin view, many running plugins now spread over extra columns instead of overlapping. A page left open across an update reloads itself instead of showing "Failed to fetch dynamically imported module".

- **Live map:** select Plugins to zoom the camera into it: the box becomes the view, running plugins come out of the middle, inputs and outputs drift in, idle plugins are listed below; select a plugin to start, stop or restart it and read its log. Back, Escape or the browser's back reverse it at any moment.

- **Live map:** redrawn in five columns (Apps, Argus, Machines, Plugins, Models) with real line health (green and moving only with traffic in the last minute), a "Needs attention" row (Ring phone, Review, Open logs), and a side panel for every box with Stop / Start / Restart / Pause / Resume (hold to confirm), Pause everything and the box's recent log.

- **Controls (API):** stop, start and restart a plugin, pause, resume and restart a worker, pause or resume everything, and read a component's log with the events that explain it. The map shows what is paused. Argus itself cannot be controlled.

- **Live map:** select Plugins to zoom into what is running: inputs, the plugins with jobs, what they use, idle ones listed below. Back, Escape or the browser's back return.

- **Live map:** redrawn in four levels (Apps, Argus, Machines and work, Models) with line health, a status line ("Phone is offline" or "All fine") and hover-to-follow; the phone map scrolls with the same graph.

## 0.9.0 (2026-11-15)

- **Restore:** `argusd --restore latest` skips a backup that fails its check and uses the newest good one, saying so; the dry run shows the full folder the old database moves to. The Android companion app is now version 1.2.

- **Plugins declare what they need from Ari:** `capabilities: {asks_on_island, needs_child_session}` in plugin.yaml replaces the Workstation's name hard-coded in core. Nothing changes for you.

- **Helios tests:** Helios now has unit tests for its formatting, API client and Ari state logic, run in CI.

- **Fewer hidden faults:** the biggest background loops now name the errors they expect and log the unexpected ones instead of swallowing everything.

- **Tidier API code:** the HTTP API's routes now live in `core/argus/api/routes/`, one file per area. Nothing else changes.

- **Tidier code layout:** Ari, voice and device modules now live in `core/argus/ari/`, `voice/` and `devices/`; run them as `python -m argus.ari.ari_eval`, `argus.voice.voice_train` and so on. Nothing else changes.

- **Monthly use per plugin:** `GET /models/usage/monthly` gives model calls, hand-ups and job runs per plugin per month, kept for five years.

- **Helios:** the phone's bottom bar is the floating pill dock again.

- **New Helios icon:** the browser tab and the installed app use the Argus icon from the shared set.

- **Helios phone:** no doubled status-bar or gesture-bar gap, a clean scalloped status badge, and sentence-case event titles.

- **Helios:** phone and desktop are restyled in Material 3 Expressive: a Home and a separate Map on the phone, a map-first desktop with floating panels, Roboto Flex and live meters on the map boxes.

- **Helios desktop:** now in the Sonoma look like the phone view: Inter and Material icons, a calm summary home, a floating rail, and hold-to-confirm instead of dialogs.

- **Ari's island** has the Sonoma look: Inter, Material Symbols icons, the green/blue/amber/coral tones, and a new type box and question box.

- **Fix, the phone app's page sat under the status bar:** on Android 15 and later the app is drawn edge to edge, and Helios's top row (including its "phone view" button) was hidden under the status bar. The page now keeps clear of the status bar, the navigation bar, a camera cutout and the keyboard.

- **New app icon:** the Argus phone app uses the Sonoma icon (a blue ring around a dot), with a themed-icon layer.

- **Phone view in the Sonoma look:** Helios on the phone now uses the new design (Inter, tonal panels, a live clock home, hold-to-confirm for power actions), matching the other Sonoma apps; the desktop is unchanged.
- **Fix:** tapping Plugins on the phone's full-screen map no longer leaves the phone app stuck in the desktop layout.

- **Type check:** `python -m mypy` checks the models, database and API loosely; CI shows the error count (33 today) in its summary and doesn't fail on it yet.

- **Same packages everywhere:** `constraints.txt` pins every package for Windows and Linux; CI, the laptop's updater and install script and dev.ps1 install with it. `python scripts/lock.py` keeps it (`--upgrade`, `--check`), and a monthly `deps` workflow lists what's newer.

- **Coverage figure:** CI's Linux job shows test coverage in its summary (78% today), with the least covered files first. Report only; it never fails a build.

- **Fix, long release notes:** the release tool no longer crashes on Windows when the notes are long; it hands the commit and tag messages to Git through stdin instead of the command line.

- **Status page from the code:** `python scripts/status.py --write` writes docs/status.md (version, schema, plugins, tests, routes, lines, big files) from the code itself, and every release does it.

- **Switching a plugin off:** list a plugin under `plugins.off` in argus.yaml and Argus no longer loads it: its schedules don't run, Ari doesn't offer its tools, its buttons are gone and jobs for it are refused. Its code and data stay, and taking it out of the list brings it back.
- **Done means tried:** CONTRIBUTING.md now says a change is done once it is merged, live and tried on the real device, and that one new feature is in progress at a time.
- **Restoring a backup:** `argusd --restore latest` (or a file name) puts a nightly backup back, with argusd stopped. It shows the plan first and acts only with `--yes`; a backup that fails its check or comes from a newer Argus is refused, and the database it replaces is moved to `data/replaced/`, never deleted. docs/restore.md has the steps for the laptop, the PC and a lost disk.
- **Lint covers the plugins:** ruff now checks `plugins/` too, in CI and in `dev.ps1 lint`, `apply`, `merge local` and releases.

## 0.8.0 (2026-11-13)

- **Fix, the diary refused times written differently:** when you said "I woke up around 7 .30" and the entry wrote "7:30", the check that keeps the entry to what you said saw a new number and made Ari try again. Times written with a space, a dot or a colon now count as the same number, and the time each thing was said (the clock at the start of each line) no longer counts as something you said.
- **Docs, the roadmap says what is really left:** docs/roadmap.md now marks the guidance loop, the Tracker connector and the laptop move as done (they were), and lists what is open: the research ports (their source has to come over first), the bill filer, bank SMS and a money panel, and the later items from the development plan's Grow list.
- **Money advisor, more:** the `advisor` plugin now watches wishlist prices (each item with a link gets a Watchers price watch; the prices it sees go to Life Hub's price history), looks up Sri Lanka's FD, T-bill and inflation rates every Monday for Life Hub's idle-money check (every number must be in the search results), and sends a Sunday-evening money review to the phone after filing uncategorised spending by the rules you taught Life Hub.
- **Money advisor:** a new `advisor` plugin gives Life Hub's finance advisor its words and web: plain-language advice from the numbers Life Hub works out from Cashly (local models, or Claude with totals only, as picked in Life Hub; any amount not in Life Hub's numbers is refused), cheaper options for wishlist items (SearXNG through the web plugin; links and prices must come from the results), and last month's PDF report on the 1st with a phone message. Ari gets `money_advice` (Life Hub plugin): "can I afford a 45k phone?", "how much can I spend this weekend?", answered from the advisor's numbers, local models only.
- **Ari's island does more:** scroll on the opened island to flip pages: what's playing (cover, title, where it is in the song, back / play-pause / next, for Spotify, a browser tab or any player Windows knows; the media keys when it can't tell), the PC's load (CPU, memory, GPU and its memory and temperature, disk, network speed; bars turn amber past 75% and red past 90%), and this month with today's weather (`brief.weather`'s town, `GET /island/weather`). The lip shows an orange dot while an app uses the mic and a green one for the camera (Argus's own listener doesn't count); hover says which app, or the song that's playing. Ctrl+Alt+Space opens a box to type to Ari (what you copied is one click away), Ctrl+Alt+D hides the island and brings it back. Pages and the dots are widgets in Helios > Ari > island (on/off, order), and so are the two keys. Each page reads the PC only while it's open. New `popup` extras: psutil and the winrt media packages (Windows).
- **Helios redesign:** every page now shares one look: a cyan/violet accent (amber only for "needs you"), glass panels, a page header, and a status strip under the top bar (running, waiting, failed, workers, each with a live trend line) that stays put between pages. Runs is a table with state filters; Queue shows three lanes (running, waiting for you, up next); Logs fills the window; Share has a drop zone and a "send to" column; Power is one card per device. One details drawer for any selection, the events bar on every page (folded by default), Ctrl+K to jump anywhere, and a new cyan/violet icon. Pages load when first opened (first load 553 KB -> 512 KB), animations pause in a hidden tab, and a page that fails shows an error card instead of a blank screen. Phone view: new colours only for now.
- **Ari looks, acts and checks in apps:** on its first step in an app or a site the model writes a short plan, then follows it ("your_plan"). A click, key or choice that leaves the screen as it was now counts as a failed try (the model is told "changed: false, try another way"), and Ari asks you after 3 failed tries in a row (was 2), with up to 25 steps a task (was 15). "Done" must say what on the screen shows it ("seen": the song's name in the player); words that aren't on the screen are refused, so it keeps going instead of claiming success. Built-in notes for common apps go with each step, keys first (Spotify Ctrl+L to search, Chrome Ctrl+L, Notepad Ctrl+S, Explorer F2 to rename, Settings' search box, Calculator by keyboard, Gmail, WhatsApp). An app whose controls mostly have no names (Chromium apps) is looked at as a picture with numbered boxes; the Workstation's `always_look` does that every step.
- **Which vision model is best, on your own apps:** `python -m argus.vision_test shots/ --capture 20` collects a test set from the windows you switch through (up to 5 named controls each, exact boxes from UI Automation), and `--preset` races qwen2.5vl:7b against qwen3-vl:8b (any other, e.g. a GUI-Owl GGUF, with `--models`). It says which to make V1; models that answer in 0-1000 (Qwen3-VL, GUI-Owl) need the Workstation's `vision_coords: thousand`, which Ari now understands.
- **Fix, Ari heard you with the wrong model after a reboot:** at boot the PC can't reach Argus for a minute or two (Tailscale's names), so "Hey Ari" started without Helios's settings: the model trained on your voice wasn't used (small.en instead) and it had none of your names, for the whole day (it asked again only every 10 minutes and never changed the model). Now it asks every 30 s until Argus answers, then switches to the trained model in the background and has your names. The workers also wait for Argus at boot (trying every 15 s for up to 10 minutes) instead of exiting and being started again.
- **Ari's Workstation as its own Windows session (try it):** set `ari.workstation: child` and Ari works in a separate Windows session of your own user (a "child session", Windows 10/11 Pro), shown in an "Ari's Workstation" window: its own mouse, keyboard and windows, so it never moves your windows or pulls you over to another desktop, and it uses the real mouse whenever an app needs it (no asking, no going over and back). Set up once as administrator: `.\scripts\workstation-setup.ps1 install <laptop URL>` (turns child sessions on, installs comtypes, adds a Startup entry that runs only the Workstation's worker inside that session). The desk supervisor keeps the window open (`python -m argus.child_session host`); in the child session the supervisor runs only the worker `workstation-<pc>` (capabilities `workstation`, `childsession`), never "Hey Ari", the island or a second desktop worker. While it's online argusd sends the Workstation's jobs there; when it isn't, they go to your desktop worker's virtual desktop as before. "Move that window to me" / "take this" can't cross sessions and say so. The Workstation plugin now needs `workstation` (your desktop worker offers it) instead of `session`.
- **Ari picks tools by meaning:** with many tools (over 24), the ones offered to the local model are picked by meaning with the local embedding model (`nomic-embed-text`; tools are embedded once per worker, then only your message), mixed with shared words, so "rouse my machine" finds a wake tool that shares no words with it. The tools of the app in use (the thread's app, e.g. Spotify) are always offered. Without the embedding model it's words only, as before (it checks again after 10 minutes). `ari_eval` picks the same way.
- **Claude plans requests with several steps:** "find the invoice and open it, then turn the volume down" is planned by Claude first (text only: the request, where the chat stands and the tools' names and what they do; never pictures, the chat before, or a chat where something private came up), then the local model does the steps with the plan in front of it. Without Claude (away, over its daily budget) the local model works it out alone, as before. `ari.plan_with_claude` (default true).
- **Ari remembers over time:** the turns of a chat that fall out of what the model sees word for word (the last 8, from the last half hour) are folded into a short running summary by the local model in the background, so a long chat keeps its start for the rest of the day ("earlier_today"). A chat that has been quiet for 10 minutes is written up in 2-3 lines (what you asked, what worked, what didn't, what was left open); the one or two that match a new message are given to Ari ("past_chats"), so it can say "last time the search box never showed up", and "search my memory" finds them. Only the local model writes these; names nobody said are refused. Chats where the screen, the clipboard, mail or money came up are never summarized or kept. Helios > Ari lists the past chats, each with forget. New: `GET /ari-memory/episodes`, `DELETE /ari-memory/episodes/{id}`, jobs `ari.summarize` and `ari.episode` (migration 0018).
- **Ari follows three more follow-ups** (the second test run: 27 of 30 conversations, 65 of 68 steps): "open the October one" (or "the second one") after a search opens that file from what was found, "is it up?" after talking about the server checks the home lab, and "and the argus repo?" checks that repo.
- **Fix, the Wake button didn't wake the PC from a laptop on Wi-Fi:** the router doesn't pass the wake broadcast from Wi-Fi to its wired ports ("the PC didn't wake" every time). With `power.pc_ip` set, the packet also goes straight to the PC's card, which the router does pass. `deploy/linux/pc-wake-setup.sh` (once, as root) keeps the PC's card known to the laptop while the PC is off (a permanent neighbour entry, set again by a NetworkManager hook whenever the network comes up). The wake check (`GET /power`, the log line) says whether that's in place (`direct: kept`).
- **Ari follows short follow-ups:** the first run of the conversation tests (qwen3 8B: 18 of 30 conversations, 56 of 68 steps) showed the local model answering short follow-ups from memory instead of using a tool. These now go straight to the tool, from the thread (which now keeps the last tool that worked and its arguments): "and tomorrow?" / "what about Colombo?" after the weather, "and eggs" after adding milk, "make it 15" after a timer, "send the same to Nimali", "open it" after a file was found, "the first one" after a list of tickets, "what does Kaancha say" after your mails, and the words Ari asked for ("tell her I'm running late" after "What should I say to Kaancha?"). "What's on my reading list" and "what am I watching" need no model either. The playbook tells the model the same for the rest.
- **Fix, eyes clip maker:** a saved clip no longer ends in a failed job (`ctx.log` is a logger) that retried and asked Claude again; a key never "reuses" its own clip.
- **Ari keeps the thread:** each chat now has a small thread that Ari reads before every message: the topic, the app in use, the task in progress and what's still missing, the last song, file, person, page, search, mail or ticket mentioned, its open question and what it promised. It is updated after every answer from the tools that ran (and a few words from the model about the topic), lapses with the chat after half an hour, and keeps nothing a private tool found. So "open Spotify" → "play Famous" plays it on Spotify, "louder" turns it up, "the second one" after your mails is that mail, "open the October one" after a search opens that file (no longer an app called "October one"), and "and tomorrow?" after the weather is tomorrow's weather. The rule "each message is a new request" is replaced by "continue the thread when the message fits it; start fresh when it clearly doesn't; ask once for a missing detail".
- **Conversation tests:** `python -m argus.ari_eval --conversations` runs 30 scripted conversations (68 steps: what you say, the tool and arguments Ari should pick, what happened) against the local model; nothing runs for real. The score goes to Argus (`POST/GET /ari/conversations`) and shows in Helios > Ari > check ari ("keeping the thread"), with the misses. The plain test set now also counts the weather questions argusd answers itself.
- **Diary:** tell Ari how your day was (in the evening, or bit by bit) and it keeps a diary in Life Hub: each day's entry is written in your voice from everything you said that day (title, entry, highlights, mood, people, places), nothing added (numbers and names are checked against what you said), your words kept with it. Things you say you learned go on to your notes vault. You can also type into Life Hub's diary box (or quick add `diary: …`); Argus takes those every 10 minutes. New plugin `diary` (Ari tools `diary_add`, `diary_read`); `model: claude` (default) or `local`; `vault_copy` also keeps each day in the vault. Life Hub (separate app) shows it on its new Diary page.
- **Notes vault, easier:** what you tell Ari ("I learned that…") and what you learned in your diary is written up as a clean note (title, gist, bullets) with your words folded under it (`write_spoken`), then filed by itself, asking only when unsure (`filing: auto` is now the default). `model: claude` (default) or `local` picks who writes and files. Typed notes stay as you wrote them. Life Hub shows the vault (tree, search, notes with links) on its new Notes page.
- **Fix, hearing in a conversation:** what you said right after Ari spoke was thrown away as "the PC is playing sound": Ari's own voice counted as a video. Now only other sound (a video, music, a call) makes Ari strict. After Ari asks you something ("How was your day?"), your answer is taken however long it is (up to 45 s in one go, not 15). "Give me a moment", "one sec" or "hold on" keeps Ari listening (45 s) and joins what you say next to what came before, instead of answering half a sentence. When the quick check heard "Hey Ari" but the full listen wrote "Hey, Yachty", the misheard name is dropped instead of being sent as the request. On the GPU a request is written down with a beam of 5 (a bit more accurate).
- **Added, app steps you can follow:** every step of an app or browser task is kept with the job: what Ari did, on what, why (the model now says it in a few words), and whether the screen changed. A step that changed nothing is shown to the model ("try another way"), logged as one line (`app step 2: click Play (no change)`), sent live to Helios, listed in the job's Inspector ("What Ari did in the app") and summed up in Runs ("6 steps, 2 did nothing"). The job log line gets the same count.

- **Fix, game mode frees the whole GPU:** on the PC it did nothing at all since Argus moved to the laptop: the supervisor asked `127.0.0.1` for the game mode state instead of `ARGUS_URL`, got no answer and left everything running (it now uses `ARGUS_URL`, and says so in the log when Argus is out of reach). And even when it ran it only unloaded Ollama's models and stopped "Hey Ari" and the voice, so Ollama itself kept its few hundred MB and the GPU worker kept Whisper (loaded for phone voice requests) for good. Now game mode also stops Ollama (`ari.game_mode_stop_ollama`, on by default) and keeps it stopped while it lasts (the boot supervisor no longer restarts it), the worker restarts itself to give Whisper's memory back and hears on the CPU meanwhile (a supervisor child exiting with 75 is started again at once), and it says what else still uses the GPU (`/ari/game` `still`, `used_mb`, and the log). When game mode ends Ollama starts again.
- **Claude makes the eyes' clips:** the new `eyes` plugin (PC worker, every 5 min) gives each app you've used for 2 minutes its own clip. Claude first reuses a fitting clip (YouTube, GitHub and Gmail always get their own), otherwise writes a short calm story for the eyes in `data/eyes/studio`, looks at contact sheets and renders it, with only `python sheet.py` / `python render.py` allowed. Argus renders it again itself and checks it (clean loop, starts on and keeps coming back to the shared resting pose, eyes only, 20-90 s) before saving `clips/<key>.eyes`; a failed clip goes back to Claude once. `clips_per_day` (6), 15 min per clip. The plugin starts in dry-run: add `eyes` to `plugins.live`.
- **Eyes follow the app in front:** the cooler's eyes now pick a clip from the window in front (a Windows event, no polling): `clips/map.json`, then a clip named after the app (`code`, `spotify`) or the site (`youtube`, `github`, `gmail`, else `browser`), else a curious `new` clip for an app's first two minutes and `default` after. Taskbar, desktop, Alt+Tab, dialogs and the lock screen are ignored; an app must stay in front 10 s; `eyes.ignore` lists programs to skip. Only app keys and time in front are kept (`data/eyes/seen.json`), never window titles. `eyes check` shows the key in front.

**Fix, hearing:** Ari threw your English away. The language check (the tiny model) scored accented English 16–58 % "English", so 28 requests in a row were dropped as "another language". Now a better model tells the language (`ari.language_model: small`), and speech is ignored only when it is clearly another language (or, said without "Hey Ari" after an answer, when another language comes first). A misheard "Hey Ari" ("Hey, I did it") gets a second listen with the better model.

**Added, following what Ari does:** every request is one story: how it was heard (the language check, a second listen), what Ari did (the tools, the models that answered or were rejected), the answer, how long it took, and the result: ok, failed and why, stopped, or ignored and why. Helios > Ari has a **Timeline** (click a request for its full trace) and **Not working**: what went wrong lately, grouped by cause with counts, an example and a hint. `dev.ps1 trace` shows the same in a terminal (`trace last`, `trace <job>`). Job log lines now say what Ari heard and said, the tools and the first problem (a job that "succeeded" but couldn't do it is now a warning), and how long it took.

**Changed, the laptop console:** quieter (greys and one accent; red only for what failed) and easier to follow. The Logs pane shows each request as one line (`l` switches to the raw logs with the model calls in between, `f` failures only, `/` search, ↑↓ and Enter open a request's trace). The events pane is a timeline: a lane per machine with its jobs over the last hour (`+`/`-` zoom). The deck says what isn't working (`p` for the details). The Ari pane is a short strip, so the Logs pane gets most of the right side. No pane is left half empty: the deck adds Ari's last 24 hours as a chart (answered, failed, ignored, hour by hour), what runs now beside the models (calls, average time, rejections), and what isn't working beside what comes next; the timeline pane adds the jobs of the last 24 hours; the Logs pane puts the newest log lines under a short list of requests (log times are now local); the Ari pane shows the conversation before when the current one is short. `GET /timeline/activity` gives the hour-by-hour counts. A more modern look: each pane in a rounded frame with its name and keys, charts and gauges that shade from dark to bright teal, rounded labels, a spinner on running jobs, job bars with rounded ends in the timeline, and a coloured bar beside each request (tmux's own pane titles are off). The Ari pane is live: while you talk or Ari speaks, a waveform of the PC's microphone (Ari's own voice while it speaks), how English the last thing heard was and the mic level, and your words typing in as they're heard; while Ari works, the request as steps (heard → understood → each tool → speak) lighting up as they happen, and the model answering now with its reply arriving (model, step, time, tokens a second). In game mode the deck becomes a purple GAME MODE screen: the game, how long, VRAM freed and still in use, what's paused or unloaded, and what else still uses the GPU. New, in memory only: `POST /ari/live` (the PC's listener: levels a few times a second while something happens, once a second otherwise), `POST /models/live` (a worker: each Ollama answer as it arrives; worker calls now stream), `GET /live`.

- **Robot eyes on the cooler:** a new tiny player (`python -m argus.eyes run`, `eyes.enabled`) shows eyes clips on the DeepCool LM360 screen. Clips are stored ready to send, unchanged frames aren't re-sent, a switch waits for the shared neutral pose, the screen goes dark when you're away, and a missing cooler or DeepCool's app holding the screen just means a quiet retry. `pip install -e .[eyes]`; `scripts/lm360_test.py` tests the screen. It never stops in the middle of a frame (Ctrl+C, closing the window and the supervisor's stop file all end it between frames), because a half-sent frame left the screen black until a power cut; it still sends a frame every second during still holds, `eyes check` shows what the player sees and `eyes unstick` tries to bring a stuck screen back.
- **Notes vault:** an Obsidian vault synced over Tailscale with Syncthing. Notes from Obsidian, Ari, the share menu or Life Hub `learn:` are filed under the right topic and linked; notes marked `#enhance` are improved by Claude, keeping your own text.

**Added, game mode:** the island's new game key (and Helios > Power > Game mode, or "game mode on") gives the PC's GPU to a game: Ari goes off, the PC's local models are unloaded from Ollama and refused until it ends, Ari's voice and "Hey Ari" stop. Ari's text answers use Claude meanwhile; other model jobs wait. By itself (`ari.game_mode_auto`, the island's "auto" row or Settings): on after a game has been in front for 20 s, off 60 s after it closes, but never ends a game mode you turned on. Helios shows how much video memory it freed.

**Added, the model call log:** every model call (Ari, plugins, the workstation) is kept on Argus: which model, the playbook and messages as sent, the raw reply, accepted or rejected (and why) or the error, the time and tokens. Helios > Models > **Calls** lists them live with filters (model, who asked, rejected or failed, text) and shows what was sent and the reply side by side; each job's Inspector has its **Model calls** in order, so an escalation reads as a chain. Pictures are never kept. Kept 7 days and 200 MB at most (`models.call_log`, `call_log_days`, `call_log_mb`, `call_log_prompts`).

**Added, laptop power:** Helios > Power > The laptop: restart Argus, restart the laptop, shut it down (a minute ahead, with Cancel; shut down asks twice). Island shortcuts and Ari can restart Argus or the laptop. `deploy/linux/power-setup.sh` adds the polkit rule that allows only these (run once on the laptop; the installers do it).

**Fix, waking the PC:** the wake packet now goes out of each of the laptop's home-network cards to that network's broadcast, three times (it could leave by Tailscale or Docker). The Power page says whether the PC came online, and what to check if not. New `dev.ps1 wol-check` (and `wol-check fix`) checks the PC's network card and Fast Startup.

**Fix, hearing:** talk in another language (Sinhala with friends or on a video) no longer turns into a made-up English question. A small multilingual Whisper (`ari.language_model`, tiny) tells the language first; anything not in `ari.languages` (default English) is ignored, and words said without "Hey Ari" after an answer need to be clearly English. The log says "heard another language, not for Ari".

**Fix, Spotify:** when Ari had to ask you something while working in the Spotify app, the job crashed ("call ctx.approve() inside ctx.step"); the question now reaches you.

**Fix, Spotify:** "play X on Spotify" no longer stops at "Spotify is already open on your desktop": the open Spotify window comes over to Ari's Workstation and plays the song.

**Fix, phone app:** a blank screen now says why: it can't reach Argus at that address (and that the laptop is `calypso` now), the token was refused, or Helios isn't built there, with a Try again link. Rebuild the app in Android Studio to get it.

**Added:** Gmail for Ari (plugin `gmail`): "check my mails" says who wrote and about what; "read the second one" / "what does the mail from Kaancha say" reads one out. Read-only through Google's Gmail API, allowed once in your own Chrome (Sasanka profile); the key stays on the PC and mail never goes to Claude. Replaces reading Gmail in Ari's browser, which needed a second sign-in.

**Fix, Gmail:** clicking Allow now saves the key (it was lost: Google's answer comes after the job that asked has ended, and the job's connection no longer worked then). If saving fails, the reason is written to `data/plugins/gmail/allow-error.txt`.

**Fix, logs and apps:** a failed job's log line now carries its error (on Python 3.13 the adapter dropped it, so the Logs page said "job failed" and nothing else). Ari looks at an app's controls again when the first look is nearly empty (Spotify, Discord, Teams and VS Code build them on the first look) before falling back to the picture, and a Spotify app error is said instead of retried blind.

**Changed, Spotify:** "play <song> on Spotify" now plays in the Spotify app on Ari's Workstation (you're already signed in there; no sign-in in Ari's browser, which Spotify blocks). Ari's browser is the fallback when the app isn't installed, or set `spotify: web` in the workstation settings. Gmail says plainly when `GMAIL_CLIENT_SECRET` is the client ID instead of the secret.

**Fix, Spotify sign-in in Ari's browser:** the browser now runs with its sandbox on and without the automation flag, so Spotify no longer calls it "less secure" and its sign-in page can load the reCAPTCHA. Sign in there once with email and password or the email code (not Google); Ari says so when it asks.

**Fix, Ari's Workstation by voice:** moving windows is understood said loosely ("take the Chrome window to your workstation", "bring Claude here", "now move it to my desktop", "take this screen"); "open Chrome and check my emails" is a task in Ari's browser on the Workstation (Gmail), not Chrome on your desktop; "open X on your workstation" opens it there; Ari's own island is never taken; app nicknames ("VS Code") find their window.

**Ari's Workstation (P7):** Ari works on its own Windows virtual desktop ("Ari's Workstation"): searches and web tasks in its own browser profile, "play <song> on Spotify", tasks in desktop apps by control name (UI Automation, then window messages, then the vision tier with numbered boxes; local only, never saved), "fill this form" (never presses Submit), "move that window to me" / "take this". It asks on the island, in Helios and on the phone when it needs a detail, a choice or a yes for send/buy/delete/post, and hands you passwords and card numbers. Turn it on by adding `workstation` to `plugins.live`.

**Fix:** Ari no longer gets stuck on "open Spotify" and other PC tools: the logged-in worker on the PC now offers `desktop` + `session` (with `session` alone no worker could take them), a PC tool with no worker online fails at once with the reason, and a second supervisor in the same mode exits instead of starting duplicate workers. Ari tries all local models before Claude again.

**Fix, Ari cleanup:** Ari no longer talks unprompted: notices aren't said aloud unless `ari.speak_up: true`; Whisper reading its own name hints back on noise ("about Do Not, Disturb, PC…") is dropped and the "Hey Ari" check gets no hints; after an answer, speech without "Hey Ari" is ignored while the PC plays sound or when it's a long stream of words (10 s window, `ari.talk_idle_s`). One voice for real: the voice server takes it from one clip at start and ignores per-request clips. The old one-request listener (`ari.live: false`, `ari.follow_up`) is removed; old settings still load.

**Changed, console:** back to the classic console look (the live map is removed); its panes now really show the terminal's see-through background (tmux no longer paints its own over it).

**Added:** a live terminal console for the laptop (`argus-console`): logo with an eye that follows Ari, status, Ari's conversation, events and logs in one window, opened at Hyprland login by `deploy/linux/console-setup.sh`. The console window is see-through (65%; Ctrl+Shift+A then M/L to change it live).

**Changed:** Ari has one voice, the expressive one. Piper, the voice picker and the browser-voice fallback are removed; when the voice can't speak, Ari shows text. Old `ari.voice` / `ari.voice_engine` settings are ignored.

**Fix:** Ari no longer stays silent because some app holds the mic (only calling apps count; `ari.quiet_in_calls`, `ari.call_apps`); "Hey Adi/Addie" (Whisper's mishearings) wake Ari again; a voice hiccup is retried instead of switching to the second voice.

**Fix:** `dev.ps1 up` on the PC worker restarts the PC side instead of starting a second Argus (two voices, missed wake words); `dev.ps1 merge local` when GitHub can't run CI; CI runs 2 jobs per PR instead of 6.

**Change flow P6:** the laptop updates itself within ~5 minutes of a merge (`deploy/linux/auto-update.sh`, with rollback on any failed step); `apply` runs only the tests for the changed files (CI still runs everything; `ARGUS_ALL_TESTS=1` for all).

**Ari P5, adapts:** style by situation (small talk, task, bad news, busy); answers shown instead of spoken while you're in a call or a game; "keep it shorter" / "call me …" kept after your yes; `search_my_memory` tool over facts and past chats; Ari's tool picks join the learning loop and `ari_eval`.

**Learning P4, every task learns:** Undo, Wrong, files you move back or rename again, and "no, I meant" to Ari count as wrong answers without a click; changes left alone for a day count as a yes; confirmed answers become worked examples for similar inputs (experience memory, misleading ones dropped); `ctx.llm(subject=)`.

**Learning P3, proof it works:** each model answer shows the lessons it used; a per-week chart of how often the first model was right with lesson approvals marked; a "with / without lessons" test button; the nightly review tries up to 3 lesson sets and offers the best (`guidance.candidates`).

**Ari P2, hearing:** "Hey Ari" counts only at the start; Whisper's made-up words are dropped; the PC's own sound (videos, music, Ari) is ignored (`ari.playback_guard`); optional wake-word model (`ari.wake_model`, openWakeWord); Ari listens from the start while the bigger Whisper loads; a quiet mic is flagged in the health check.

**Ari P1:** late answers come after newer ones ("Oh, and about …"), fillers in Ari's own voice, livelier small talk, failed replies fail fast, Ollama kept up on the PC, and an off / on switch (island, Helios, "Ari, turn off").

**`dev.ps1 ship`:** apply, pr and merge one or more change packages in order, stopping at the first problem.

**Expressive voice everywhere again:** Argus on the laptop uses the PC's expressive voice for Helios and the phone (`ari.expressive_share`, Tailscale and the worker token only); the PC worker picks up the laptop's settings every 5 minutes; Ari no longer calls you "friend".

**Ari's voice on the PC follows Helios:** the listener uses the voice you pick (Piper, and the expressive voice's clip); `pc-worker.ps1 restart` also ends the processes a stopped task leaves behind.

**Split machines:** with Argus on the laptop, `models.needs: [gpu]` keeps Ari's replies on the PC's worker (the laptop wakes the PC, and Ari says so), `plugins.runs_on` pins a plugin to the machine its service runs on, `argusd --check` warns about both, and the PC's listener makes Ari's voice on the PC.

**Arch laptop install:** `deploy/linux/install-arch.sh` and `tracker-arch.sh` set up Argus and Tracker on an Arch laptop (Tailscale, Docker, firewall, services); `deploy/README.md` walks through the move from the PC.

- The ticket fixer takes before/after screenshots of a UI fix itself (new `screens` setting), attaches only useful files and replaces the previous attempt's, lets a UI fix without screenshots go to review with a note (`require_screenshots`), and has a Continue in terminal button that resumes Claude's session on the fix branch.
- The ticket fixer waits quietly at its daily limit (default 12) instead of flipping labels every two minutes, and the Fixes tab shows it.

- The ticket fixer takes before/after screenshots of a UI fix itself (new `screens` setting), attaches only useful files and replaces the previous attempt's, lets a UI fix without screenshots go to review with a note (`require_screenshots`), and has a Continue in terminal button that resumes Claude's session on the fix branch.

- The ticket fixer shows what Claude is doing live (its messages, commands and test results) in the Helios Fixes tab.

- **Helios Fixes tab:** see where each ticket is in the AI fix flow, plan it or run the fix with a chosen model, from the Ticket fixer page.

- **Ari can fix tickets:** "fix TRK-5", "run the fix for TRK-5", "how's the TRK-5 fix going?". Unanswered plan approvals no longer block the fixer, and failures show on the ticket.

- **Ticket fixer can fix:** an approved ticket is fixed on a new git branch in a worktree, with before/after tests, screenshots, logs and a report attached to the ticket and the ticket moved to review. It never pushes or merges.

- **Ticket fixer (plan phase):** label a Tracker ticket `ai-fix` (or tell Ari "fix ACME-12") and Claude reads the project's code read-only, attaches a fix plan to the ticket and asks you before any fix runs; choose the plan and fix models per request, ticket label or project. Turn on with `plugins.live: [fixer]` and map projects in its settings. See docs/ticket-fixer-plan.md.

- **Tracker from Ari:** show a ticket in detail, list projects, comment on and edit tickets (title, priority, due date, labels; asks first). "show ACME-12", "move ACME-12 to done" (asks first) and "what's urgent at work" skip the model step. Plan for the ticket fixer in docs/ticket-fixer-plan.md.
- **Change flow:** `dev.ps1 apply <package>` (new branch, changelog, Helios rebuild, tests, one clear commit), PR title and description from the commit (What / Why / How tested / Risk), squash-merge as `<title> (#N)`, `dev.ps1 rerun` for a flaky CI job, a commit-msg hook and a PR title check in CI. See CONTRIBUTING.md.

- Notifications page: an approval notification now has **review & decide** (the same card as the Inbox, with Approve / Reject and edits) while it is pending, and shows its outcome after.
- **Fix:** the phone app asked for any job and failed the ones that weren't phone jobs ("the phone only runs the phone plugin", seen as "Job failed: guidance.review"); it now only asks for phone-plugin jobs.

- **Export an Ari chat for debugging:** "copy report" (and "save report" on the PC) in the chat header gives one text file with the conversation, what Ari did for each answer (the model's steps, tools and what they returned, errors, how long), the events around that time, the log lines from the same minutes (warnings and errors from every log, everything from Ari's own), the model and Ari settings and the last health check. Secrets and one-time links are removed, and what private tools (screen, clipboard) returned is left out. `GET /ari/{chat}/export`.

- **Notifications page** in Helios and the phone app (More > notifications, the app's long-press shortcut, and what a notification opens when tapped): everything sent to the phone, newest first, with its text, whether the phone has collected it yet, whether the phone is connected, filters (important, waiting, delivered) and a "send test" button. `GET /phone/notifications`.

- **Notifications now go through the Argus phone app, not ntfy.** The app asks Argus for its messages (a long poll, `GET /phone/inbox?wait=25`), shows them and acknowledges them (`POST /phone/inbox/ack`); only then is a message "sent". The phone can be off or away from Tailscale: messages wait on the PC (`notify.keep_hours`, 48 h) and arrive when it is back. Nothing goes through ntfy or any outside service. Removed: the ntfy sender, the reply relay, `NTFY_*` in `.env`, `approvals.buttons`. An old `ntfy:` section in `argus.yaml` is still accepted and ignored. Approve / Reject buttons are relative links; the app puts its own Argus address in front.
- **Android app, notifications with the app closed:** an inbox loop in the foreground service, channels by priority (urgent rings on the alarm channel, "ring my phone" plays the loud alarm), Approve / Reject / Open buttons, a 15-minute keep-alive alarm, restart after reboot and app update, a network-back wake-up, a battery-exemption button and a "send me a test notification" button in setup.
- **Android app, phone control for Ari:** an Accessibility service (off until you turn it on) with new phone tools: `phone_volume`, `phone_media`, `phone_lock`, `phone_press` (back, home, recents, notifications, quick settings, screenshot), `phone_screen_text` (private), `phone_swipe`, and the risky ones Ari asks about first: `phone_tap_text`, `phone_tap`, `phone_type`. "Turn my phone volume down" now goes straight to `phone_volume`.
- Helios map: the phone app node replaces the ntfy node. `dev.ps1 notify` replaces `dev.ps1 ntfy` (the old name still works).

- The island has a Stop key (a small red square at the right) while Ari thinks, works or speaks: Ari goes quiet at once, the answer it was working on is dropped (its job is cancelled) and the island goes idle. `POST /ari/stop`; the PC's listener hears `ari.stop`.
- Check Ari (Helios > Settings > Ari, and every morning at `ari_health.at`, 09:00): looks at Ollama and the models (and whether the first one is fully on the GPU), SearXNG (answers, JSON on), the expressive voice (running, loaded, on the GPU), Whisper (GPU), the PC listener and worker, and asks the local model a few questions to see it still picks the right tool and how fast. Each problem says what to do. The phone hears only when something is wrong (one message a day). `POST /ari/health` runs it, `GET /ari/health` returns the last one.
- Fix: a mood the model made up ("[curious]", "[warm]") was read out loud ("curious ...") and shown on the island. Made-up moods now map to the nearest real one (curious → playful, warm → cheerful, thoughtful → calm, ...), and any other tag is dropped.
- Lighter when idle: the island and the "Hey Ari" listener wait for news from Argus (a long poll, `GET /events?wait=20`) instead of asking every second all day; a Talk press or a state change still lands at once.
- The voice detector (Silero) only runs when the room isn't silent: plainly quiet moments are skipped (the minute "microphone level" log line shows how much, `vad_skipped`).
- While you're away (no keyboard, mouse or question for `ari.rest_after_min`, 30 by default) Ari stops keeping its model warm, so Ollama lets it go; it is loaded again the moment you're back, before you speak. 0 keeps it always warm.
- The listener's clock ticks twice a second while nothing is going on (10 times a second in a conversation).
- Helios doesn't poll the status while its tab is hidden.
- Fix: the expressive voice loaded its model twice at start-up (the warm-up and the first sentence asked at the same moment): double the GPU memory and a slower first sentence. It loads once now.
- The voice server's log says what each sentence took ("said [calm] 52 chars in 310 ms").
- Ari's expressive voice is warmed up when Argus starts (one short word, so the model, the voice clip and the GPU are ready before your first question), instead of the first sentence paying for it.
- The first spoken piece is kept short (a long first sentence is cut at its first comma; "Hi." is the only thing joined to the next), so Ari starts talking sooner.
- logs/ari.log now has a "voice made" line per sentence (characters, milliseconds, and time since the reply started), to see where speaking time goes.
- Answers to tasks are spoken as they are written, like small talk already was: when the model answers (no tool, no web), each finished sentence goes out at once, with the mood chosen before the first word. An answer the checks would refuse is never said early. (The model now writes the tool and web fields and the mood before the reply.)
- "Hmm, let me check" comes after 0.8 s for tasks (was 1.2 s).
- "Type hello world" goes straight to asking "Shall I type "hello world" into the window in front?" (no model guess; nothing is typed until you say yes). "What type of…", "type of…" and similar are not typing requests.
- "Turn down my volume on my phone" now gets a plain answer (Ari can't change the phone's volume yet, and says what it can do) instead of picking a wrong phone tool.
- Ari tells "is the backup okay" (backup_status) from "is the laptop server up" (lab_status): the descriptions now say which is which.
- Every request to Ollama asks for the same context size (`ollama.num_ctx`, 8192 by default; more only for a prompt too long for it), and so does the listener's keep-warm. Before, a different size now and then made Ollama reload the model (2.5–5 s each time).
- Fix: when no tool matched a message ("is the laptop server up", "15 percent of 2400"), Ari offered the model all ~70 tools; that prompt was too long for the model's context, Ollama cut it, and the question itself was lost (it answered "web search" to anything). Now only the always-useful few are offered.
- Long prompts to Ollama get a context big enough to hold them (8k–32k tokens), instead of being quietly cut.
- Simple sums ("what's 15 percent of 2400", "1250 times 4", "10 divided by 4") are worked out in code: exact and instant.
- `lab_status` is found for "is the laptop server up".
- The island shows the words as you say them (the small model hears you about once a second while you talk in a conversation), then keeps what you said on show while Ari thinks. `ari.live_words: false` turns it off.
- `python -m argus.ari_eval` now also prints, per case, how many tools were offered and where the model's time went (prompt, output, load).
- The Ari pill is gone from Helios on the phone too (and its look setting); the island on the PC shows what Ari is doing.
- Ari talks sooner: small-talk replies stream from the model and each finished sentence is spoken while the rest is still being written; answers are picked up every 0.15 s instead of 0.5 s.
- The island shows Ari is still listening after an answer (a ring that runs down), and keeps the answer on show meanwhile.
- `python -m argus.ari_eval`: Ari's test set (40 everyday phrases, right tool or not, how fast; nothing runs for real).
- Fix: with many tools, Ari now matches them by what they do, not only by name.
- Ari keeps its humour and light teasing, without slang.
- Ari's tone can change mid-reply ("[excited] Your build passed! [serious] But the backup failed."): each phrase is spoken in its own mood by the expressive voice.
- Faster Ari: Whisper loads from the local cache (no call to huggingface.co), `pip install -e .[hearing]` brings the CUDA libraries so it runs on the GPU, the first model is kept warm (`ari.keep_warm`), small talk stays on that model, and volume, music and torch commands go straight to their tool with no model call.
- Ari's default personality is less slangy: warm, dry humour, no "bro".
- Settings > Ari: set what Ari calls you and Ari's personality (a big box showing the default witty friend) in Helios; the next reply uses them.
- Ari has a personality: a witty friend (casual, a bit cheeky, has opinions) in chat and in task replies, with no help-desk lines like "How can I assist you?". Change it with `ari.personality`; `ari.call_me` sets what it calls you.
- Ari no longer makes up answers: a web search must be about what you asked, and when a tool fails Ari says so instead of inventing a result.
- With many tools, Ari is offered the ones that fit your message (a phone request gets the phone's tools, and PC-only tools are refused for the phone).
- The map shows the phone once: the Argus app and the phone Tailscale sees are one box.
- Ari treats "I'm tired", "just wanna talk", "never mind, thank you" and "how's it doing" as talk, even mid-sentence, instead of reaching for a tool; and it no longer repeats the same reply (like an apology) message after message.
- Ari no longer plays a beeping tone while an answer is being worked out.
- Ari no longer offers to type into the window in front unless you ask to type or press keys; "Kaancha hi on WhatsApp" goes straight to a WhatsApp message.
- The voice-training page pauses Ari for one minute at a time while it is open and showing, so Ari can't get stuck "not listening" after you leave.
- The WhatsApp tool's description no longer carries a sample message that Ari could repeat as if you had said it.
- **Ari's expressive voice:** `ari.voice_engine: expressive` runs Chatterbox-Turbo on the PC's GPU (in its own
  Python environment; the supervisor starts it): replies carry a mood and real sounds ("[cheerful] Oh nice!
  [laugh]") that set how Ari sounds, sounding like the Piper voice (or `ari.voice_clip`), with Piper as the
  fallback. Ari talks more like a person in casual chat (fillers, the odd self-correction), and says a short
  "hmm, let me check" while a slower answer is on its way. The screen shows only the words.
- Fix: times said in words ("at five pm", "at eleven thirty tonight", "in twenty minutes") are understood: your trained Whisper writes numbers as words, and before this "at seven" was read as the default 8 am.
- Fix: voice training (and Whisper on the worker) find CUDA's cuBLAS / cuDNN in PyTorch's CUDA build on Windows, and fall back to the CPU instead of failing.
- **Pause listening:** a button in Helios (Ari chat and Ari settings) stops Ari listening everywhere, the PC's
  microphone and every Helios, until you resume (`POST /ari/listening`); the voice training page pauses it by
  itself while it's open, so Ari doesn't answer the sentences you read.
- **Train Ari on your voice:** Helios > Ari > *train on my voice* shows about 300 sentences to read (commands,
  chat, numbers, your names); `python -m argus.voice_train --apply` fine-tunes Whisper with LoRA on the PC's GPU,
  tests it on held-out sentences and switches Ari to it only when it makes fewer mistakes.
- **No leaking old chats:** Ari's model only sees the last half hour of a chat, a question older than 10 minutes
  lapses (a later "yes" isn't about it), the PC's listener starts a new chat after 30 quiet minutes, and Ari
  never re-offers an old action unless asked again.
- **One Ari at a time:** a second `ari-listen` quits instead of answering too; Helios doesn't listen for "Hey Ari"
  when the PC's listener runs, and only one Helios tab listens; only the screen you asked on speaks the answer.
- **Your words:** Whisper is told the names to expect (`ari.vocabulary` plus names Ari remembers) and mishearings
  are fixed (`ari.heard_as`; "open what's up" -> "open WhatsApp").
- **Casual talk:** small talk gets a friendly, playful answer with no tools; replies can't just promise ("I will
  open…") without doing it; links are dropped from spoken replies cleanly.
- **WhatsApp:** `whatsapp_message` opens WhatsApp with the message typed (asks first); qwen3 models answer without
  their slow thinking step.
- **"Open Brave"** and similar plain app requests open the app at once, without a model step.
- **Ari feels like one flow:** the screen and clipboard tools are only offered when you ask about them (a weather
  question no longer looks at your screen), and "what's on my screen?" / "what does this error say?" goes straight
  to the screen: no model step first, its answer is the reply. Such questions no longer hit Argus's own "errors"
  rule. While Ari works, the chat bubble says what it's doing ("looking at your screen…").
- **Weather in a second:** "how's the weather?", "will it rain tomorrow in Galle?" are answered at once from
  Open-Meteo (your town from `brief.weather`); the think loop has a `weather` tool too.
- Fix: the MCP endpoint reads the request before refusing a wrong token (Windows reset the connection instead of answering 401).
- **Talk with Ari like a conversation** (`ari.live`, on by default): after "Hey Ari" you just talk back and forth;
  talking over Ari pauses it at once, and it carries on if that was only "mm-hm" or its own echo; "thanks Ari"
  ends it, or `ari.talk_idle_s` of quiet. Knows when you've finished a sentence (Smart Turn v3.2, Silero VAD),
  speaks answers sentence by sentence, and pulses softly while thinking. `ari.live: false` keeps the classic mode.
- Ari, more natural: carry on without "Hey Ari" for a few seconds after an answer; say "stop" or "Hey Ari, …" to interrupt; it offers to remember lasting facts you mention (your yes keeps them); harder questions start on the bigger local model; important messages (overdue Tracker issues, price drops, failed backups, reminders) are said out loud at the PC while you're there, 08:00-22:00, at most one every 10 minutes.
- Everything search (new plugin `everything`): Ari finds any file on the PC instantly through Everything's es.exe; blocked folders never show.
- Helios build updated (the plugin page says "your phone" for phone plugins).
- Tracker and Life Hub for Ari (connector plugins `tracker`, `lifehub`): work summary, list/add/move issues, the timer; the shopping list and wishlist; this month's money (read only, private: never sent to Claude). Adding or moving issues asks first. `permissions.network` can name a setting ("config:url"), so a connector reaches exactly the address you set.
- Argus for Android (`android/`): Helios full screen plus phone tools for Ari (new plugin `phone`: battery and network, ring loudly, Do Not Disturb, torch, timer, open an app or a link). The phone connects to Argus as a worker with the capability `phone` (outgoing only, over Tailscale); a setup page for the address, token and phone permissions. Build once in Android Studio (android/README.md). Plugins can now say `runs_on: phone`.
- New Ari skills: read later (save a page from Ari or the phone's share menu: text + local summary in Documents/read-later, "what did I save about ..."), file tools (merge PDFs, pictures to PDF, pages out of a PDF, smaller copies of pictures; new files beside the originals, Ari asks first), weekly review (Sunday's summary has your week and suggests scheduling what you keep doing by hand; "how was my week?").
- Web for Ari (new plugin `web`): the local models search your own SearXNG (`deploy/searxng`, 127.0.0.1 only) and read pages, so current questions no longer need Claude (it stays the fallback). Outbound only; pages are public websites only (checked again after redirects and on the actual connection); web text is marked untrusted, and after it anything that does something asks you first.
- Island: shortcut chips have small line icons by what they do (a page, a routine, a plugin button, sleep, a website, the phone).
- Helios buttons reworked: one system everywhere. Main actions are dark keys with amber text and a hairline amber edge (no flat yellow slabs), "no"/secondary buttons are quiet outlines, the mic is a round key, your chat bubbles are a warm tint, Dry-run chips are neutral (Live stays green), one focus ring for the keyboard.
- Island, opened: more compact (336 px), the time smaller, Talk is a round green mic key next to a round "···", status rows sit in one quiet card ("idle" instead of "0 running · 0 queued"), shortcut chips are smaller with a hairline edge.
- Island: Ari's answer stays in the same slim pill it spoke from (no switch to a bigger, different-looking box); the shadow is a real soft blur that fades out, smaller, with no hard ends.
- CI: Pillow is a dev dependency (the screen plugin's tests use it).
- Plugins: schedules read in words ("every 3 hours", "weekdays at 09:00"; the cron line is on hover).
- Code review fixes: tools marked `private` (screen, clipboard) keep the chat local, so Claude never sees them, a web search gets only the question, and they aren't offered over MCP. Watchers also check the address they actually connect to, so DNS rebinding can't reach the LAN. The logon supervisor leaves package updates to the boot one. A watch added during a check is kept, and a page read without a price keeps the last price (no repeat alerts). The page reader is linear on broken HTML. The weather is kept for an hour. Replies keep snake_case names.
- Polish pass over every page: the Logs header's source switch no longer loses its border (a Plugins style leaked into it) and the log fills the page; Models shows network errors in plain words and keeps tile headers on one line; the home tile counts machines, not worker threads (a fast lane is its worker, in the queue and status too); the power box says "idle 5 min · sim"; the island's shortcut editor stacks name and action so nothing is cut off; the voice picker fits the phone; Runs shows a tool's own sentence and list counts instead of "…"; settings with text get a proper box; watchers takes shared links from the phone (a price in the note: "under 250,000") and prints Rs amounts cleanly.
- Helios > Settings > **Ari's tools**: a test button that runs each tool that only looks (PC status, apps, clipboard, notes, routines, the lab, repos, watches, file search; "deep" adds looking at the screen) once, as Ari would, and shows which work and why not. Nothing opens, types or changes. Text settings get a wider box.
- Watchers (new plugin `watchers`): "watch this page", "tell me when <product> on <page> is under 280,000"; checked every 3 hours, the phone hears when a page changes or a price drops or goes under yours (once). A product name narrows the watch to that part of the page. `permissions.network: ["*"]` now means public websites only: never this machine, the LAN or the tailnet, also after a redirect.
- Screen and clipboard (new plugin `screen`): "what's on my screen?" (the vision model V1 looks at a screen grab kept in memory, never saved; without V1 the text on screen goes to T1) and "summarise what I copied" (text or a copied picture). Local models only: nothing on the screen or clipboard goes to Claude.
- Morning brief upgrade: today's weather first (`brief.weather`, Open-Meteo, no key; also in Helios > Settings); say "good morning" (or "brief me", "what's my day look like?") and Ari says the brief: weather, what waits for you, what failed overnight, today's first schedule. Ari's own chats no longer count as overnight jobs.
- Laptop move prep: `pc-worker.ps1 check <laptop>` looks before the move (laptop answers, token accepted, the PC's Argus stopped, Ollama models, Fast Startup, the wired card's address); after the move a logon-time supervisor (`--desk-only`) keeps Ari's PC tools, "Hey Ari" and the island on the PC; the map shows the PC's session worker as the same PC.
- Ari is smarter: combines tools across notes, files, routines, the lab and repos in one answer; follow-ups ("open it", "again") see what its tools found last time; retries a search that found nothing; its last step always says what it got done; replies are cleaned to be read aloud (no markdown, links or lists).
- Ari's island is now **native Qt**: no browser engine inside, a few MB of memory, and nothing runs while it's idle. It's drawn by hand with smooth curves at every size (a soft tapered lip when idle) and a clean shadow that is no longer cut off.
- Island, when opened: compact and clean, with the time, **Talk** (the PC's "Hey Ari" listener starts listening now, or Helios's mic when no listener runs), status, inbox, the next job, and your shortcuts on one row. Clicking anywhere else folds it.
- "Hey Ari" and the island run on the PC with your desktop session, also after Argus moves to the laptop (they follow ARGUS_URL). New `POST /ari/wake` and `POST /ari/listener`.
- The browser-based popup page is removed from Helios; the `popup` extra is now PySide6-Essentials, which is much smaller.
- New Argus icon: the iris, a warm-to-blue gradient ring with a bright pupil (app icon, maskable icon, favicon, Helios header). It replaces the sun.
- The phone app: Helios installs as **Argus** (More > install-app). It has a new icon, long-press shortcuts (Talk to Ari with the mic on, Inbox, Share, Map), opens instantly from its own copy, and says "can't reach argus" when the PC or Tailscale is off. The share menu works as before.
- New Argus mark (app icon, maskable icon, favicon, Helios header): a glowing core with a fine corona and an orbit.
- Ari's island: text in Inter (variable weight, optical sizing), lighter and smoother on Windows than Geist at medium weight; a thin 40 px clock.
- Ari's island: the outline is now one smooth SVG shape (curved shoulders into the screen's edge, round bottom corners) moved by a real spring, so it stays smooth at every size, including the slim idle lip.
- Ari's island: clicking it opens your widgets instead of the last chat: the time and date, how Argus is doing, what waits in the inbox, the next scheduled thing, your shortcuts, and optionally Ari's last answer. Shortcuts can be Helios pages, plugin buttons, routines, power or ring-the-phone, or a website.
- Helios > Ari > **ari/island**: turn widgets on or off, reorder them, and add, edit, reorder or remove up to 8 shortcuts. `GET/PUT /island`, `POST /island/run`.
- Ari's island: narrower idle lip (104 px). Spring motion with a slight settle, content fading in with a soft blur, a subtle sheen and a glow in Ari's colour while active, smoother bars and spinner, and a shimmer on the text while thinking.
- Ari's **island** on the PC replaces the popup pill. It's a black shape grown out of the top edge of the screen, and its shoulders curve into the edge. It's always there, as a slim lip when idle and "ari" on hover. It widens while Ari listens, thinks, works or talks (bars, a spinner, and what Ari is on), shows the answer when done, and folds back. Click it for details: the last question and answer, what waits in the inbox, and open chat / new chat / inbox / Helios. Only the island takes clicks; the rest of the window lets them through. Title protocol: `ari:<mode>|<w>x<h>`, `ari:go|<hash>`.
- Guidance: **Run tests now** on a playbook (Plugins > Learning). Its tests are your Correct answers, else the ones the small model got right, and they're replayed on the first local tier with the lessons in use. It keeps a pass-rate history (table `eval_runs`, migration 0013), shows the tests, and lets you remove one. `GET/POST /guidance/{key}/evals`.
- Guidance: **Try with another model** under each model answer (job details). The same question goes to another tier, and both answers are shown side by side with whether they agree. `POST /samples/{id}/replay`.
- Guidance: the nightly review no longer offers lessons that pass fewer tests than the playbook does now ("didn't help"). Its test scores go into the history too.
- Inbox: a lesson's scores show as passed/total.
- Helios **Inbox** (`#inbox`, nav badge): approvals, lessons from the nightly review, and Ari's open questions in one list, newest first. Review, approve or answer each one right there. The "awaiting input" details links on the home tiles open it. `GET /inbox`.
- Helios **Settings** (`#settings`): Argus's own settings (quiet phone, brief and summary times, approval reminders, Claude's daily cap, nightly review, power mode and idle time, backups, Ari's pill) change right away and are kept over argus.yaml. "↺" goes back to the argus.yaml value, and a bad value is refused with the reason. `GET/PUT /argus-settings`.
- Helios **Models** (`#models`): each tier's state, calls per day over the week, Claude's daily cap and login, calls and hand-ups per plugin, and the models pulled in Ollama. `GET /models/usage`, `GET /models/ollama`.
- New plugin **routines**: named chains of Ari's tools ("work mode" = open VS Code and Chrome, volume 20). Ari tools run_routine, list_routines, save_routine and delete_routine (saving or deleting asks you first and shows the steps). Stops at the first step that fails and says which.
- New plugin **notes**: "note: ..." goes into ~/Documents/notes/YYYY-MM-DD.md, time-stamped, only ever added to. Ari tools add_note, find_notes, recent_notes.
- New plugin **homelab**: every hour, disk space, GPU temperature and memory, Ollama models, the newest Argus backup, and Tailscale devices. Problems go to the evening summary, once a day each. Ari tool lab_status.
- New plugin **devhelp**: your repos' branch, uncommitted files, commits not pushed, last commit and last CI run (gh), plus what you changed today. It only reads. Ari tools repo_status and what_changed_today.
- Core: `ctx.files.append_text` (add to the end of a file, never change what's there); built-in tool `backup_status`; `ToolFailed` is exported from argus.worker.
- Ari: your chats are kept and listed (Ari page: newest first, find, delete); open one to carry on, "‹ chats" goes back. Questions from other screens and "Hey Ari" continue the chat you had open. Settings, schedules and memory sit beside the list.
- Ari: messages no longer get squeezed (text spilled out of its bubble); "you" / "ari" labels, terminal-style bubbles, the chat fills the page.
- Ari: files are found by name however it's written (President.Curtis = president curtis = President_Curtis), and "search my files" also returns files whose name matches.
- API: `GET /ari-chats`, `DELETE /ari-chats/{conv}`.
- Helios (PC): every page gets the terminal-widgets look (rounded windows with "● ~/name" titles, mono type, soft glows, stat tiles); the header shows `sas@argus:~/page$`; the inspector opens only when you pick something, so pages use the full width.
- Helios: the home "tail" tile is now a live log view (~/logs); the "saved" tile and stat are gone; the tile strip under the map fills the width; map "new" badges only for parts added in the last day.
- Map: one box for the PC: the worker's fast lane and "pc" in power events are drawn as the PC's worker.
- Fix: the header's ask box no longer picks up the phone prompt's style (the stray amber capsule).
- Helios (PC): two home layouts, switched top right and remembered per browser: "desk" (the live map as the main focus with terminal tiles under it: Ari prompt, awaiting input, jobs, saved, PC, tail) and "command" (the map fills the screen, cards in the corners, one command bar: ask Ari or type /queue, /plugins…; Ctrl+K or / to jump to it). The map zooms in further to fill its space.
- Ari: the listener names the microphone it uses in logs\ari.log.
- Ari: "Hey Ari" on the PC no longer freezes while starting: once Whisper can't use the GPU, every model goes straight to the CPU (a second GPU try hung), and the GPU check gives up after 30 s.
- Ari: pick Ari's voice (11 English Piper voices, downloaded the first time) and speed in Helios (Ari page); kept by Argus so "Hey Ari" on the PC uses it too. `GET /ari-voice/voices`, `PUT /ari-voice/voice`.
- Ari: recordings from the browser decode with newer PyAV (fixes `open() got an unexpected keyword argument 'metadata_errors'`).
- Ari: the PC listener logs its microphone, the loudest level each minute, and what it heard without the wake phrase (to find why "Hey Ari" misses).
- Ari never waits in the queue: each worker runs a fast lane (a second loop, `worker-<name>-now`) that takes only interactive jobs (Ari's thinking and the tools it uses, Ask Argus), so they start at once even while the main lane runs a long job. Interactive jobs also skip the one-GPU-job-at-a-time rule. `argus-worker --no-fast-lane` turns it off.
- `trigger.duplicate` events are gone: a file the folder watcher already reported (after a restart, or renamed by a plugin such as screenshot-renamer) is recognised quietly by its content, and its new path is remembered.
- Phone: rebuilt from scratch as "terminal widgets". A `sas@argus:~$` header with an ONLINE badge, soft green and amber glows, and tiles that are small terminal windows: `~/ari` (Ari's last reply, an `› ask ari…` prompt and a mic button that opens Ari listening), `! awaiting input` (approve or reject right there, details in a bottom sheet), `~/jobs` today, `~/saved`, `~/running`, `~/pc` and a live `~/tail -f`. A floating pill tab bar (home, ari, plug, map, more), job details in a bottom sheet, plugins as a list with `cd ..` back, More as a directory listing.
- The full dashboard on a phone has a "phone view" button to get back.
- The folder watcher no longer floods the event log with `trigger.duplicate` when it re-reports the same files after a restart (a copy of a file somewhere else still shows).
- Fix: Ari's replies never arrived (and so were never spoken) on a database that applied migration 0011 before `ari_turns.used` was added to it ("no such column: used"). Argus now adds such late columns when it opens the database.
- Fix: "Hey Ari" failed on every clip when Whisper loaded on the GPU but CUDA's cuBLAS was missing ("cublas64_12.dll is not found"). Whisper now proves the GPU works on a moment of silence when it loads, and uses the CPU otherwise.
- Ari's popup sits a little lower so its glow isn't cut off at the top of the screen.
- The detailed architecture diagram redrawn as a clean C4-style container view: light theme, four clearly separated zones (clients, argusd, PC worker host, external services), argusd split into client API / services / worker API / engine / storage, straight edge-to-edge connections with 11 numbered flows and a legend.
- docs/diagrams/architecture-detailed.svg: the detailed architecture diagram (clients, every part of argusd by layer, the PC worker, plugins, models, Ari on the PC, external services, twelve numbered flows), linked from docs/architecture.md with a table of the flows.
- docs/architecture.md: the project explained. The big picture with a diagram, the life of one job, where things live, and each part of the core in its own expandable section (argusd, the store, jobs, events, workers, plugins, models, approvals, scheduler, Ari, guidance, Helios, MCP, security).
- Ari pill: solid background, and a wider, softer glow around the edge (both looks).
- Ari pill, smooth redesign in two separate looks (pick one on the Ari page; Argus's default is `ari.pill: pulse`): a smooth black capsule whose edge is lit by a soft blurred light instead of a hard line. **Pulse**: the light breathes with the voice while Ari listens or speaks, slowly while it thinks. **Comet**: a soft light travels round the edge, faster while Ari works. Soft orb with sound bars or dots, blur-in text, and the capsule sizes itself to its content and glides between sizes. `/ari-voice` now also says the default look (`pill`); the PC popup follows it.
- Ari pill, premium redesign (pulse + comet): a black glass capsule with two lights on its edge. A ring that pulses with the voice while Ari listens or speaks, and a comet that runs round the edge while Ari thinks or works (faster while working), with a soft glow beneath in the state's colour. A glossy orb shows sound bars or a spinning arc. The pill sizes itself to its content and glides between sizes; long answers take two lines. Works at any size (the lights follow the capsule's shape).
- The PC popup no longer keeps showing "speaking" when the answer arrives from another screen.
- Ari pill: a glowing capsule at the top of Helios while Ari listens, thinks, works (shows the tool: "searching your files", "searching the web") or talks, then shows the answer for a moment and folds away. Terminal colours, turning gradient edge, sound bars, a braille spinner; tap it to open Ari, × stops the voice. It follows Ari from any screen through the new `ari.state` event (`POST /ari/state`; Argus reports thinking and the answer itself; `ari_listen` reports listening and speaking).
- Ari's popup over the whole PC screen: `python -m argus.ari_popup` (`pip install -e .[popup]`, PySide6; `ari.popup: true` makes `dev.ps1 up` start it). A see-through always-on-top window at the top middle of the screen showing the same pill over any app, never taking the keyboard; it hides while Ari is idle. Helios in a browser on that PC then leaves the pill to it (`/ari-voice` says `popup_here`).
- Phone: a "Live map" button opens the map as its own full-screen page, turned sideways so the left-to-right map uses the phone's long side (turn the phone to read it); tap a box for its details, × or Esc closes. On Android it also goes full screen and holds landscape. The full dashboard on a narrow screen gets a "full screen" button on the map.
- Map lines are now drawn from the boxes' known handle spots instead of screen measurements (needed for the turned map; long lines follow the layout's routes).
- Live map: shows the main parts only. All plugins are one "Plugins" box (count, and what runs or waits); clicking it opens the Plugins page. Lines and message dots to any plugin go to that box.
- Helios redesign: a modern terminal look. Status line on top (health, uptime, Claude calls, clock) with an `› ask argus…` prompt; an icon rail that expands to labels (remembered); the live map fills the page with the job counts and legend floating over it and the inspector sliding in from the right; events are a `tail -f` pane docked at the bottom that folds to one line; job counts are one mono strip on Queue, Runs and Power.
- Smooth motion: pages and panels rise in, the inspector slides in, the events pane opens, buttons press, changed numbers flash, busy boxes glow; all off when the system asks for reduced motion.
- Phone: the "Talk to Ari" button text was invisible (dark on dark); fixed.
- **Guidance loop:** every model answer a plugin gets is kept (playbook, input, answer, tier, escalated). In a job's page you mark answers Correct (they become that playbook's tests) or Wrong (with what it should have been). Nightly at `guidance.at` (03:30), or "Review mistakes now", Claude turns new mistakes into short lessons; the tests are replayed on the local tier with and without them; you approve on the phone or in Helios, and approved lessons are added to that playbook for that plugin from the next job on. Migration 0012; `/guidance`, `/samples/{id}/verdict`, `/lessons/{id}/decide`.
- **Helios Plugins page:** every plugin in one clean list (grouped: Files, PC control, Other; live or dry-run at a glance, search), and one page per plugin with its own controls: Dry-run/Live switch, its buttons, and tabs for Overview (when it runs, what Ari can ask it, what it may touch), Settings (a form from its plugin.yaml, saved in Argus, reset per field), Runs and Learning (answers, lessons, tests). Changes from Helios are kept across restarts (`PUT /plugins/{id}/settings`). The unfinished "soon" menu entries are gone.
- **New plugin pc-keys:** Ari types text into the window in front (Unicode, any language) or presses a shortcut ("ctrl+s", "alt+tab", "f5"); always asks first, and refuses anything that looks like a password, PIN or key.
- **Ari shows what it used:** under each answer in Helios, the tools it used (and web search), a failed one in red.
- **Ari remembers what you tell it:** "remember that my car service is due in December", "note my laptop's IP is …". Every question Ari thinks about gets the matching facts first (`you_remember`), and it has tools to remember, recall and forget. The Ari page lists "What I remember" with Forget buttons; `GET /ari-memory`, `DELETE /ari-memory/{id}`. Migration 0011. Only what you ask it to keep.
- **New plugins pc-windows and pc-system** (Ari's tools, your Windows session): switch to a window, show the desktop, lock the PC, take a screenshot (Pictures/Screenshots, then named by screenshot-renamer); how the PC is doing (CPU, memory, disks, GPU use and temperature via nvidia-smi, the busiest programs), read the clipboard, copy text to it (asks first). psutil added to `.[plugins]`.
- **New plugin knowledge ("My files", for Ari):** a local index of your documents, notes and projects (text, Markdown, code, Word, PDF; Documents, Desktop, Notes, G:\Projects), and file names only for Downloads, Pictures, Videos, Music. Nightly at 2:15 or "Index my files now"; only changed files are read again; skips node_modules, .git, venvs and build folders. Search by words (SQLite FTS5) and by meaning (vectors from `nomic-embed-text` via Ollama, when pulled), combined. Ari's tools `search_my_files` and `find_file`. The index stays on the PC (data/plugins/knowledge).
- For plugins: `ctx.data_dir` (a private folder on the worker's machine), `ctx.embed(texts)` (local embedding model), `ctx.files.walk(..., skip_dirs=)`. Extras `.[plugins]` now include pypdf and numpy.
- **Ari thinks with tools** (job `ari.think`): anything the instant rules can't answer goes to the local models, which pick tools one step at a time (up to 6) and then answer. Your own things first (Argus's data, plugins' tools), general knowledge from the model, current things (`need_web`) from Claude with web search only (`--allowedTools WebSearch,WebFetch`). Tools that change things ("asks first": run a button, close an app) wait for your yes.
- **Tools framework:** plugins declare tools in plugin.yaml (`ari: tools:`); built-in tools for Argus's data and the phone (shared with the MCP server). `GET /tools`; `ctx.tool(name, args)` for workflows (a plugin tool runs as a child job; the caller waits and is resumed when it ends).
- **New plugins pc-apps and pc-media** (need the `session` capability: your logged-in Windows session): open apps by name (Start menu and Store apps, loose matching), files, folders and websites; close apps (asks first); volume level/up/down/mute; play/pause, next, previous. `dev.ps1 up`'s worker has `session`; `pc-worker.ps1 install` adds an "Argus desktop" task at logon for after the move.
- **"Hey Ari" on the PC, no browser** (`ari.listen: true`, extras `.[listen]`): `python -m argus.ari_listen` (started by `dev.ps1 up`, log `logs\ari.log`) listens on the microphone, cuts speech out of the room's background, checks short clips for the wake phrase with a small Whisper model on the GPU (`ari.listen_wake_model`, tiny.en; also "Hey Harry", "OK Ari"), takes the command in the same breath or after a chime, sends it to Ari (same conversation as Helios) and speaks the answer with the Piper voice. After "Shall I?" a plain yes/no is enough. Nothing leaves the PC; what the mic hears while Ari speaks is ignored.
- **Argus as an MCP server** (`POST /mcp`, Streamable HTTP with JSON answers, the Helios token): Claude Code can see Argus's status, jobs and their steps, logs, waiting approvals, schedules and time saved, list and run plugin buttons, and ask Argus. It can't approve, power the PC or touch files. `.\scripts\dev.ps1 mcp` adds it to the claude CLI. Checked with Claude Code itself.
- **Quiet by default** (`ntfy.quiet`, on): a plugin's ordinary messages (`ctx.notify` with priority min/low/default) no longer buzz the phone; they come together in the evening summary ("Also: …"). Approvals, failures, reminders, warnings and high/urgent messages still come at once. Migration 0010.
- **Find my phone:** "where's my phone?" to Ari or Ask Argus says where Tailscale sees it (online at home on the same Wi-Fi, online away, or offline and when last seen) and offers to ring it: three urgent notifications 20 s apart. Helios > Power > Your phone; `GET /phone`, `POST /phone/ring`.
- **Claude usage meter and login check:** Helios's top bar shows Claude calls used today of the daily cap (and how many are left when few are). Every half hour each worker runs `claude auth status` (free, no call) and tells argusd; a failed call that asks for a login counts too. When Claude is logged out, the phone hears it once (with what to do) and Helios shows "Claude logged out". `POST /workers/{id}/claude`; `GET /models` has `claude.logged_in`.
- **Time saved:** plugins estimate what each job saved you (`ctx.saved(seconds)`; downloads-organizer ~20 s per file, screenshot-renamer ~30 s per name, duplicate-finder a minute plus ~10 s per file). Helios shows this week's total as a "Saved you" tile and a card on the phone; `GET /time-saved?days=7`. Counted once per job even when retried. Migration 0009.
- **Evening summary** at `summary.at` (20:00, a quiet notification): today's jobs by plugin, the time they saved, what failed or waits; on Sundays the week's total. `POST /summary` sends one now.
- **New plugin: duplicate-finder.** Finds files with identical content (same size, first 64 KB, then full SHA-256; names don't matter) in the folders you pick (Downloads and Pictures by default, compared together), keeps the best copy (outside Downloads, plain name, shallowest, oldest) and, after one batch approval, sends the extras to the Recycle Bin, checking each again right before. Sunday 4 am or "Find duplicates". Dry-run until listed in `plugins.live`.
- `ctx.files.walk(folder)` (every file below a folder) and `ctx.files.sha256(path, limit=)` (read in pieces) for plugins.
- Tests: the approve-from-the-phone timing check allows 6 s on shared CI runners (1 s locally).
- Fixed (Windows): stopping argusd could fail with "file in use" when the running-marker was being refreshed at the same moment.
- Tests: the nightly backup and the morning brief no longer start on their own during tests (they depend on the clock and made CI fail after 02:30 UTC).
- **Fix: Ari's mic and "Hey Ari".** The mic button and the "Hey Ari" listener no longer fight over the microphone (the listener steps aside while you use the mic). When hearing fails, Ari now says why (microphone blocked, no microphone, the browser's speech service unreachable, nothing heard) instead of doing nothing, and "Hey Ari" turns itself off with the reason after repeated failures. The wake phrase is found anywhere in what was heard and in its usual mis-hearings ("Hey Harry", "OK Ari", "Hey, Ari."). With `ari.hearing: whisper`, "Hey Ari" also runs on Whisper on the PC (private, any browser, no Google).
- **Morning brief:** at `brief.at` (07:00) the phone gets one message: overnight results and failures, what waits for you, today's schedules, the backup, the PC, Docker, yesterday's Claude calls. `POST /brief` sends one now.
- **"Argus is back" after a power cut or crash:** argusd keeps a marker while it runs; if the last run ended abruptly, the phone hears when it stopped, which jobs resume from their last finished step and which missed schedules run now. A stop by `dev.ps1 down`, the supervisor or systemd is not reported.
- **PC health (WSL and Docker):** `health.enabled` makes the PC's worker check WSL distributions and Docker containers every `health.every_minutes` (never waking the PC for it) and tell the phone only when something changes: a container in `health.containers` stopped or is missing, one reports unhealthy, Docker stopped answering, and when it is fine again.
- **Ari's natural voice and hearing (optional):** `ari.voice` names a Piper voice: Ari speaks with it (`POST /ari-voice/say`, where argusd runs) instead of the browser's voice. `ari.hearing: whisper`: the mic button records until you stop talking and Whisper on the PC writes it down (GPU when CUDA is there, else CPU; the browser hears you while the PC is off). Extras `.[voice]` and `.[hearing]`; setup in docs/setup.md > Ari.
- **Ari:** talk to Argus in Helios (new Ari page; "Talk to Ari" on the phone), by typing or speaking. Ari answers aloud if you like, keeps the conversation (a model sees the last turns), and asks before doing anything: say or tap Yes. "Hey Ari" wake phrase while Helios is open.
- **Schedules by voice:** "sort downloads every morning at 7", "every weekday at 9 …", "remind me to call mum tomorrow at 5 pm" (phone reminder), "in 20 minutes …", "shut down the PC at 11 pm": Ari repeats what it understood and makes the schedule after your yes. Your schedules are listed on the Ari page (pause, delete); `PATCH`/`DELETE /schedules/{id}` for yours; schedules from argus.yaml and plugins are untouched. Migration 0008.
- **Claude for every plugin when the local models can't:** when every local tier fails, `ctx.llm` gives Claude one try with the same input, the pictures and the rejected answers, within the plugin's daily Claude calls (`claude.plugin_calls_per_day`, 10, unless its plugin.yaml sets `claude_calls_per_day`; 0 = never). Claude now sees pictures too (the CLI's stream-json input). New `ctx.ask_me` for the last resort: you fill in the answer in Helios or on the phone, with a picture to decide by.
- **screenshot-renamer:** vision, then the text on screen, then Claude looking at the picture; if nobody can name it, Helios and the phone show the screenshot and ask you ("Name this screenshot"; Reject leaves it). **downloads-organizer:** Claude before the by-type fallback.
- **Review fixes (safety):** automatic shutdown now reads who is signed in with `quser` (works for the boot-time worker) and never shuts down when it can't tell; Cancel also drops a queued automatic shutdown; power buttons answer "the PC is off" instead of queueing (a queued shutdown no longer wakes the PC, and a power job older than 5 minutes for an offline PC is dropped).
- **Review fixes (data):** a failed backup is reported once per night instead of every few seconds, and a half-written backup is never counted; parallel uploads to one share no longer corrupt it (same-name files, names differing only in case, Windows device names); shared HTML/SVG downloads instead of opening in Helios; Undo and Wrong on the same change can't both run.
- **Review fixes (plugins):** a file's own name is taken literally (a `$HOME` in a download's name no longer breaks it); "never overwrite" is now atomic and each alternative name is checked against the allowed folders; a change is recorded after it happened, and kept and sent later if argusd was restarting; the dry-run Tidy preview only shows a folder removed when every file in it would move; files shared from the phone are saved one step each (a retry doesn't save one twice).
- **Review fixes (processes):** the supervisor no longer leaks log handles or exits when a package update fails; the worker keeps running when argusd refuses a claim or a start.
- **Laptop deploy kit:** `deploy/linux/install.sh` (Ubuntu: argus user, /opt/argus, venv, services at boot, firewall: only Tailscale and SSH, automatic updates, tailscale serve), systemd units, `argus-update.sh` (backup, pull, check, restart, roll back if unhealthy), a laptop config template, and `scripts/pc-worker.ps1` (the PC as the GPU worker and Ollama at boot, before login). Guide: `deploy/README.md`.
- **Supervisor:** `dev.ps1 up` now runs argusd and the worker under `argus.supervisor`, which restarts them if they stop and after new code is pulled (once no job runs; updates packages when pyproject changes).
- **Nightly backups:** at `backup.at` (02:30), checked by restoring each one, newest `backup.keep` kept; the PC worker copies each to `backup.copy_to`; a failed backup notifies the phone. `GET/POST /backups`.
- **Real automatic power** (`power.mode: real`, on the laptop): Wake-on-LAN when PC work waits; after `idle_minutes` a phone warning, then shutdown after `warn_minutes` unless cancelled. Only for a PC that Argus woke (unless `shutdown_manual_sessions`), and the PC skips it while someone uses the keyboard or mouse.
- Fixed a rare crash at shutdown (seen as a segfault in CI): the database now waits for reads in progress before closing its connections, and refuses new ones.
- **Ask Argus:** a box at the top of Helios (Ctrl+K) and on the phone, with a microphone button where the browser supports it. Common asks ("sort downloads", "what's running?", "anything waiting for me?", "shut down the PC", "open logs") are answered at once by rules; the rest go to T1/T2 as a job that answers from a snapshot of Argus. It suggests at most one action, which runs only when you tap Do it. `POST /ask`, `POST /ask/do`.
- **PC power buttons:** Helios > Power and a "PC power" card on the phone: Sleep, Restart, Shut down (after `power.shutdown_delay_seconds`, with Cancel) run on the PC's worker ahead of other jobs; Wake sends Wake-on-LAN from argusd (`power.pc_mac`). Shows whether the PC is on and what auto power would do. `GET /power`, `POST /power/{wake|sleep|restart|shutdown|cancel}`.
- Helios shows the server's reason when an action is refused.
- **Helios Queue page:** what runs now (worker, step, time), what waits for you, and what runs next in order, each with the reason it waits (after the running job of the same plugin, GPU busy, night window opens at, no worker online, retry in); Cancel on each queued job. `GET /queue`.
- **Simple phone view:** on a phone Helios opens to one clean screen: status, a big "Send something to Argus" button, approvals that need you, Now, Up next and Just finished. Tap any job for details; "Open the full dashboard" switches to the full view (remembered).
- downloads-organizer: videos always go to Downloads\Videos and audio to Downloads\Audio, decided by file type in code (rules `by_extension:`), no model; Tidy folders also moves such files out of the wrong folders. Optional `destinations:` keeps a category outside Downloads.
- **screenshot-renamer names the window in front, not the background:** the vision model goes first (it sees which window the screenshot is about), with the text near the middle as a hint. Every word of a name must be on screen in the front window or be a plain describing word (folder, error, login page); made-up words or words from other windows are sent back, and if nothing passes the name stays as it is.
- **downloads-organizer: one folder per kind.** Media is now Audio; "Tidy folders" folds Pictures into Images, Media and Music into Audio, Miscellaneous into Misc (each move can be undone).
- **Rules in Helios:** plugins with a rules file (downloads-organizer) get an "Edit sorting rules" button: a YAML editor with Save, Reset to default, and the examples learned from Wrong folder. Edits apply from the next job, no restart; rules that make no sense stop the job with a message that says what to fix.
- **Share to Argus:** Helios installs on the phone (Add to Home screen) and appears in its share menu. Share a photo, PDF, link or text, pick where it goes, Send. Also on the new Share page in Helios (Add files).
- downloads-organizer takes shares ("Save to PC"): files are saved to Downloads and sorted at once; links become .url shortcuts, text a .txt.
- Plugins declare `share:` targets; jobs read shared files with `ctx.shared(name)`. API: `GET /share/targets`, `POST /shares`, `PUT /shares/{id}/files`, `POST /shares/{id}/send`; shares are kept 7 days (`share.keep_days`, `share.max_mb`).
- **`dev.ps1 up` without extra windows:** Ollama, argusd and the worker run in the background and "up" prints one tidy summary. `dev.ps1 status` shows what runs; `dev.ps1 logs` follows every log in one coloured terminal. If something fails to start, its last log lines are shown right away.
- **Helios Logs page:** argusd, worker and Ollama logs in one live view, with source tabs, Warnings / Errors filters, search and pause (`GET /logs`, `GET /logs/{name}`).
- The worker can write a rotated log file (`--log-file`); a process running in the background logs only to its file.
- **screenshot-renamer plugin:** new screenshots get names like "2026-09-28 cashly login bug.png". Text on screen (Tesseract) goes to T1; otherwise the vision model V1 (qwen2.5vl:7b) looks at the picture. Names are checked in code; only default names are touched; Undo in Helios.
- Models: `ctx.llm(..., images=[...])` sends pictures to a vision tier; tiers outside the chain (like V1) can be listed in a manifest.
- New `plugins` extra (send2trash, Pillow, pytesseract), installed by dev.ps1.
- **Fix, `merge local` failing with "Access is denied" on every test:** `dev.ps1 test` and `merge local` now give pytest a fresh scratch folder of their own each run (`%TEMP%\argus-pytest-*`, old ones cleared after a day), instead of `%TEMP%\pytest-of-<you>`, which a run as another account can leave locked.
- **Diary: your edits stay:** you can now change a day's entry in Life Hub (title, text, mood, highlights, people, places, tags) and move it to another day. When you tell Ari more about that day later, it keeps your title and text word for word and only adds the new part (an answer that rewrites your text is refused); your lists stay too.
- **Fix, Ari's Workstation window opened and closed at once:** the Remote Desktop control in a Tk window refused to connect ("the parameter is incorrect"), so the window closed and was opened again every few seconds. The window is now a small Windows program, `ArgusWorkstation.exe`, built by `workstation-setup.ps1 install` from `scripts/workstation/ArgusWorkstation.cs` with the .NET Framework's own compiler. Install also allows Remote Desktop connections (a child session is one to the PC itself; the firewall's rules are left as they are) and keeps the session drawn while its window is minimized. It connects again by itself when the session drops; its log is `logs/workstation-window.log`. `workstation-setup.ps1 status` says whether Remote Desktop is allowed and the window is built.
- **Fix, the Workstation window locked your Windows account:** while your PC was locked, Windows couldn't sign Ari's session in, and the window tried again every 5 to 60 seconds; each failed try counts as a wrong password, so after 10 Windows locked your account ("The referenced account is currently locked out"). Now it never tries while your session is locked (Windows' session state and its lock and unlock events), waits 2 minutes after a failed try, and makes at most 3 failed tries an hour, counted across restarts (`%LOCALAPPDATA%\Argus\workstation-tries.txt`); then it waits, saying why in its title, until you unlock the PC or click "Connect now" (each allows one more try). "Connected" only means the connection: one that drops within 2 minutes is a failed sign-in (the log showed it connecting and dropping every 30 s), one that was up longer is tried again after 30 s. The window no longer asks for, keeps or types a password.
- **`/version` says which commit runs:** `{version, schema_version, commit}`, so `G:\Projects\ship.ps1 argus` (after `dev.ps1 pr` and `merge local`) can wait until the laptop's auto-update runs the merged commit.
- **Fix, the PC's backup copy failed now and then:** the ~50 MB download from the laptop was sometimes cut off partway ("IncompleteRead") and the job started again from scratch. Downloads from Argus now carry on from where they stopped (a Range request; from the start if the server can't), up to 4 tries. And game mode no longer warns "can't reach Argus" every time the PC starts: it says so only when Argus has been out of reach for 3 minutes (Tailscale takes a minute or two to come up).
- **Claude's session limit: one error, not one every 10 minutes:** when Claude answers "You've hit your session limit · resets 2:30am (Asia/Colombo)" (or "usage limit reached"), its tier now rests until that time (plus a minute; an hour when no time is given), so the scheduled vault and diary jobs stop calling it and filling Helios > Models > Calls with errors. After the reset a trial call opens it again, as with any tier that failed. Their work isn't lost meanwhile: it waits for the next run.


## 0.7.0 (2026-09-29)

- **Helios Runs page:** every job, newest first, filtered by plugin and state, with a one-line summary; click one for its details.
- **Undo and Wrong buttons:** a job's Changes list shows each file it moved. Undo puts one back; Wrong folder moves it to the folder you pick and keeps that as an example the models see next time (downloads-organizer).
- `GET /jobs?plugin=&before=`; `GET /jobs/{id}/changes`, `POST /jobs/{id}/changes/{event}/undo` and `/wrong`.
- A plugin switched to live (or with new settings) takes effect on the next job, even if the worker registered before argusd restarted.
- downloads-organizer: a dry-run result now says "would_move" and "nothing was moved" instead of "moved".
- Plugin trace events no longer draw stray "file" and "plugin" boxes on the map (old ones are removed).
- **First plugin: downloads-organizer.** Sorts new files in Downloads into category folders: siblings stay
  together, a matching existing folder wins without a model, T1 picks the category (T2 when T1's answer isn't a
  real category), extension fallback last. Starts from the folder watch, a nightly sweep, or its Sort now button.
  Dry-run until listed under `plugins.live`. Rules in `plugins/downloads-organizer/rules.yaml`.
- Helios: a plugin's box shows dry-run or live, what starts it, and its buttons.
- Folder triggers accept `~` in paths.
- **Plugins as folders (C10):** a plugin is `plugins/<id>/plugin.yaml` + `plugin.py`. argusd checks manifests
  (bad ones are listed under `GET /plugins`, never fatal), wires their triggers (schedules, folder watches,
  webhooks, Run now) and applies a per-plugin Claude cap. Workers load the plugins they can run (`--cap desktop
  --cap gpu`, or `ARGUS_WORKER_CAPS`); each job's `ctx` only reaches the manifest's folders, hosts, secrets and
  model tiers (`PermissionDenied` otherwise). New plugins run in dry-run until listed under `plugins.live`; every
  file change is an event; moves never overwrite; deletes go to the Recycle Bin.
- **Power manager (simulated):** logs `power.would_wake` when GPU/desktop work waits with no PC worker, and
  `power.would_shutdown` after `power.idle_minutes` (20) without PC work. Its state shows on the Helios map.
- Fixed a rare hang on shutdown in the event stream and outbox (Python 3.11 `wait_for` cancel race).
- **Map lines are curves again,** routed around the boxes (ELK splines) instead of right angles.
- **Review fixes (29 Sep):**
  - Security: `.env` saved with a BOM (Notepad) no longer turns auth off; an empty `ARGUS_WORKER_TOKEN` counts as
    unset, and argusd refuses to listen beyond localhost without one; secrets are hidden from config printouts;
    tokens in URLs are masked in logs; `/lite` escapes event text; the phone page only links to http(s) and sends a
    strict Content-Security-Policy; approval links must be http(s).
  - Jobs: a worker is never starved by a pile of jobs it cannot run (no top-200 cut; plugin filter in SQL);
    waiting for an approval no longer uses up a retry attempt; Re-run with an active duplicate answers 409 instead
    of 500; cancelling or dead-lettering a job closes its pending approvals; idle long-polls only read.
  - Durability: SQLite commits with `synchronous=FULL` (the laptop has no battery); writes queued during shutdown
    fail cleanly instead of hanging.
  - Models: Claude gets its playbook through stdin, never the Windows command line; a Claude timeout ends the whole
    process tree (claude.cmd -> node) so a worker can't hang; every call needs its own permit (retries count
    against the Claude cap); a half-open breaker lets exactly one trial call through.
  - Worker: an argusd outage while reporting no longer stops the worker.
  - Approvals: edited fields keep their type and an edited amount must be valid (formatted in code); a late
    answer counts as expired and sticks; ntfy mode can carry a write-only token (`NTFY_REPLY_WRITE_TOKEN`).
  - Helios: a changed token shows the login instead of "Connecting" forever; line counts are no longer counted
    twice after a refresh; the map re-renders only while something glows (idle costs nothing); on a phone one
    finger scrolls the page and taps don't drag boxes; the inspector scrolls into view on narrow screens; line
    history looks further back; dev-server proxy covers /models, /approvals, /outbox.
  - Tooling: `up`/`down` check pid and start time (Windows reuses pids) and record each start at once; `merge`
    refuses when local commits aren't on GitHub and waits for checks to appear; CI fails when `helios_dist` is
    stale; `release` prints recovery steps if the push fails; README and CONTRIBUTING match the workflow.
  - Indexes on events by component and jobs by date (migration 0005); `/status` cached for 2 s.
  - 188 tests.
- **Plugin Guide 0.5:** the plugin plan in five waves (24 plugins).

Core step C9: scheduler, triggers and dispatcher.

- **Schedules:** cron jobs under `schedules:` in argus.yaml (`0 7 * * *`, `@daily`; local time). After downtime a
  schedule runs once, not once per missed slot; a run still queued is merged with the next. Helios' Scheduler box
  lists them with the next run and a Run now button (`GET /schedules`, `POST /schedules/{id}/run`).
- **Windows:** `windows: {night: "01:00-06:00"}`; a job or schedule with `window: night` only starts inside it.
- **Folder triggers:** `triggers.folders` names a folder on a worker's machine; that worker watches it and reports
  each file once it has stopped changing (`settle_seconds`), skipping temporary downloads. Files are remembered by
  content, so copies, re-downloads and restarts never process a file twice; when the plugin's queue is full the
  watcher holds the rest back and offers them later (`POST /triggers/file`).
- **Webhooks:** `POST /hooks/<name>`, signed with the hook's secret from .env: a timestamped HMAC (replays refused)
  or GitHub's `X-Hub-Signature-256`. Retried deliveries are merged.
- **Dispatcher:** priorities (interactive 90, resumed after approval 80, scheduled 50, batch 20); one job per plugin
  at a time by default (`jobs.plugin_concurrency`, per-plugin `jobs.concurrency`); one GPU job at a time, and GPU
  jobs for the model already loaded go first, so Ollama swaps models rarely (`model` on a job or schedule).
- Database migration 0006. Core Design 0.8. 201 tests, including the gate: 100 mixed jobs with at most 2 model
  swaps, and a flood of 500 files merged and limited.
- **Devices in their own column:** the PC's worker, the phone and apps always sit in the first column of the
  Helios map under a plain "Devices" heading; the rest is laid out by traffic as before, models last. Lines follow
  ELK's routes around the boxes instead of cutting across them, and the map is
  more compact. A box you drag gets a plain curve until Auto layout.
- **Phone on the map:** a Phone box shows online / offline (green / red) and since when, like the PC's worker.
- **Approval notifications say "Approve / Reject need Tailscale"** when the buttons go over Tailscale.
- **Phone buttons go over Tailscale, and Argus catches up when the phone reconnects:** Approve / Reject go
  straight to Argus at `approvals.public_url`, so knowing the ntfy topic is not enough to approve anything. Set
  `approvals.phone` to the phone's Tailscale name and Argus checks `tailscale status` every 30 s; when the phone
  comes back online and something is still waiting, it sends one message (the card again with fresh buttons,
  or "N approvals waiting"), at most once per 15 minutes. `/health` shows it under `phone`.
- **Optional ntfy mode** (`approvals.buttons: ntfy`, for your own ntfy server behind a login): the buttons post
  to a private reply topic on the ntfy server so they work anywhere; Argus keeps one streaming connection to it,
  decides with the signed one-time token and replies "Approved: ..." (or "Already approved: ...").

## 0.6.0 (2026-09-28)

Core step C8: approvals, the outbox and ntfy.

- **`ctx.approve()` for plugins:** a step asks you and the job waits without holding a worker. When you answer,
  the job goes back to the queue ahead of scheduled work, the step runs again and `ctx.approve` returns your
  `Decision` (truthy when approved; `.fields` has the values as approved, edits included). Three card types:
  `entry` (editable fields), `batch` (items; Argus adds up the count and total in code) and `draft`. Asking twice
  from a retried step returns the same approval, never a second one.
- **Approve from the phone:** the ntfy message has Approve / Reject / Open buttons carrying a signed one-time
  token (`approvals.public_url` must be the address your phone reaches Argus on). Open shows a small page with
  the card. A used or forged link does nothing.
- **Reminder and expiry:** one reminder after 24 hours; after 7 days the approval counts as "no" and the job
  carries on.
- **Outbox:** messages are written in the same transaction as the change that causes them and sent by a
  background task, with retries and backoff while ntfy is down. Nothing is lost when argusd restarts, and a
  message is never queued twice.
- **ntfy:** approvals, dead jobs and `ctx.notify()` reach your phone. Set `NTFY_TOPIC` in `.env`.
- **Helios:** Approvals and ntfy boxes on the map; Approve / Reject (with edits) in the job and Approvals panels;
  an Approvals filter in the event list; plugin boxes show waiting jobs.
- **API:** `POST /jobs/{id}/approvals`, `POST /jobs/{id}/notify`, `GET /approvals`, `POST /approvals/{id}/decide`,
  `GET /a/{id}` (phone page), `GET /outbox`, `POST /outbox/test`. Database migration 0004.
- **dev.ps1:** `ntfy` (test message), `approval` (a pretend bill that waits for you), `approve` / `approve no`.
- **Docs:** Core Design 0.7, Plugin Guide 0.4.
- 173 tests (16 new, including the gate: phone Approve to finished job in under 1 s, and no duplicate
  notification after a worker or argusd crash).

## 0.5.2 (2026-09-28)

- **One command to start everything:** `dev.ps1 up` (or double-click `scripts\up.cmd`) starts Ollama, argusd
  and a worker if they are not running, waits until each is ready, and opens Helios. `dev.ps1 down` (or
  `scripts\down.cmd`) stops what `up` started; `down all` stops Ollama too.

## 0.5.1 (2026-09-28)

- **Helios updates show up on reload:** `index.html` is now served with `Cache-Control: no-cache` (hashed assets
  stay cached), so a browser no longer keeps showing an old Helios after an upgrade.
- **Model check ignores case:** `dev.ps1 models` finds `Qwen2.5:latest` when the config says `qwen2.5:latest`,
  as Ollama does.

## 0.5.0 (2026-09-28)

Core step C7: models, tiers and escalation.

- **`ctx.llm()` for plugins:** ask the cheapest model tier that can do the job. Every answer is checked in
  code (JSON parsed and validated against a Pydantic schema, then the plugin's own check). A rejected answer
  is retried once with the reason, then escalated T1 -> T2 -> T3, and the next tier is told what the smaller
  model said and why it was rejected. `ctx.claude()` asks Claude directly. The step records which tier
  answered, and a checkpointed step never asks again after a crash.
- **Ollama provider:** `/api/chat` with structured JSON output, temperature 0, `keep_alive` so the model stays
  loaded, and a hard timeout (a hung model never hangs a worker).
- **Claude provider:** the `claude` CLI in print mode with every tool removed (`--disallowedTools "*"`,
  one turn, no saved session): text in, text out. Daily cap (default 30 calls) enforced across all workers.
- **Circuit breakers** per tier, kept in argusd: 3 failed calls in a row pause a model for 60 s, then one
  trial call; jobs move on to the next tier instead of piling up. Wrong answers don't count as failures.
- **Helios:** the model tiers are boxes stacked in one column (T1, T2, T3) showing ready / paused and call
  counts; escalations draw an amber line from tier to tier; a paused model turns red; replies travel back
  along the request's line. Click a model for its state, calls, last error and Claude budget. New Models
  filter in the events list.
- **Tools:** `dev.ps1 models` checks Ollama, pulled models and Claude (with a real test call);
  `dev.ps1 classify` runs a demo model job with T1 rejected on purpose, to watch an escalation.
- **API:** `GET /models`, `POST /models/{tier}/permit`, `POST /models/{tier}/report`, `POST /jobs/{id}/events`
  (a worker's trace events); worker registration now hands out the model configuration. Migration 0003.
- **Config:** new `models` and `claude` sections, and `ollama.timeout_seconds` / `ollama.keep_alive`.
- **Tests:** 157, with a fake Ollama (garbage, hang, errors, missing model) and a fake `claude`.

- **Version control:** GitHub connection (`dev.ps1 github`), branch and pull request workflow
  (`branch`, `pr`, `merge`, `sync`), one-command releases (`dev.ps1 release patch|minor|major`), a
  pre-push hook that protects `main`, consistent line endings, and the design docs exported into `docs/`.

## 0.4.0 (2026-09-28)

Core step C6: Helios v0, the live map.

- **Helios** at http://127.0.0.1:8600 (`/` now opens it; the small page moved to `/lite`). Built with
  React, React Flow and ELK in the Helios mockup style (dark, Geist, amber accent). Argus serves the built
  copy, so no Node.js is needed to use it.
- **Live map:** every component is a box, every pair that has talked is a line. A dot travels along a line
  for each message (red for failures), lines get thicker with traffic, boxes light up while busy, new boxes
  fade in with a "new" badge. Workers show online/offline; plugins show running and queued jobs. The map
  lays itself out left to right and keeps everything in view as it grows; drag boxes to arrange them
  (remembered in the browser), Auto layout resets.
- **Inspector:** click a box (details, lines, recent activity), a line (message count, recent messages) or
  any event (the job: state, attempts, steps with errors, result, input, events).
- **Status tiles:** running, waiting, succeeded, dead, workers. **Events panel** with filters (jobs, steps,
  workers, map, problems). Works on a phone.
- **Token:** Helios asks for `ARGUS_WORKER_TOKEN` once (if set) and keeps it in the browser; password login
  comes in C11.
- **API:** `/events` gains `component=` (sent or received by) and `newest=true`; the WebSocket accepts
  `component=` too.
- **Dev:** `helios/` source, `dev.ps1 helios` to rebuild, CI type-checks and builds it.
- **Tests:** 135.

## 0.3.0 (2026-09-28)

Core step C5: live events and the growing map.

- **Live event stream:** WebSocket `/ws/events` pushes every change (jobs, steps, workers, components) as
  it happens, typically within 0.1 s. Filters by kind (`kinds=job.,worker.`) or job. Reconnect with
  `since=<seq>` and missed events are replayed from the database, so a viewer never loses one. A viewer
  that falls too far behind is disconnected (and simply reconnects), so it can never slow Argus down.
- **The map grows by itself:** new `edges` table (migration 0002). The first time two components talk, an
  `edge.added` event appears; plugins get a box the first time a job is queued for them. `GET /map` returns
  boxes, lines, job counts per plugin and the `seq` to stream from.
- **More events:** `worker.online` / `worker.offline`, `component.added`, `edge.added`.
- **New endpoints:** `/events` (paged history), `/map`, `/registry`, public `/status`.
- **Live home page:** status cards and a live event feed. With a token set, open `/?token=<token>`.
- **`argus-events`** (`dev.ps1 events`): watch events live in a terminal, with colours, filters and
  auto-reconnect.
- **Retention:** events older than `events.retention_days` (default 90) are deleted in small chunks; the
  map's edges are kept.
- **Stability:** event IDs stay in order even if the clock steps back; Argus stops at once even with viewers
  connected (a closed viewer used to linger for up to 20 s and delay shutdown); a hung test now fails after
  120 s instead of hanging the run.
- **Dev:** `dev.ps1` reinstalls dependencies automatically when they change (this version adds
  `websockets`).
- **Tests:** 133.

## 0.2.0 (2026-09-28)

Core step C4: workers.

- **Worker protocol (HTTP):** register, long-poll claim (only jobs whose plugin the worker has), start,
  heartbeat, step reports, succeed, fail, wait; plus submit, list, counts, events, cancel, rerun and resume
  for apps and Helios. Errors are plain: 404 unknown job, 409 lease lost, 429 queue full.
- **Token auth:** set `ARGUS_WORKER_TOKEN` in `.env` and every `/jobs` and `/workers` call needs
  `Authorization: Bearer <token>`. `/`, `/health` and `/version` stay public.
- **`argus-worker`:** pulls jobs and runs plugin workflows. Steps are checkpoints (`ctx.step`), so a job
  retried after a crash skips finished steps; `ctx.idempotency_key` for side effects; `ctx.wait()` parks a
  job; `PermanentError` sends it straight to dead. Heartbeats in the background, stops a job the moment its
  lease is lost, rides out Argus restarts (retries for ~30 s). Ctrl+C exits at once when idle, or after the
  current job.
- **Built-in demo plugin** (`demo.echo`, `demo.sleep`, `demo.fail`) to try it without writing code.
- **Registry:** workers and the core show up as components (the boxes Helios will draw); silent workers are
  marked offline by the watchdog. The home page lists connected workers.
- **Fix:** a write whose caller gave up (a cancelled request) could crash the database writer thread. Such
  writes are now skipped and the writer can no longer die from one bad batch.
- **Tests:** 118. New: the full API contract, auth, end-to-end jobs through a real server, wait and resume,
  and killing a worker mid-step so another worker finishes the job without redoing the finished step.

## 0.1.1 (2026-09-28)

- Home page at `/`: status, database, watchdog, job counts and links (it returned "Not Found" before).
- Logs no longer include uvicorn's `color_message` field with terminal colour codes.

## 0.1.0 (2026-09-28)

First code: the core foundation (Argus Core Design steps C1-C3).

- **C1 skeleton:** `argusd` daemon with `--check`; `argus.yaml` + `.env` config validated at startup with clear
  error messages (exit code 2); JSON-lines logs to stdout and a rotating file; `/health` and `/version`.
  Starts in about 0.5 s.
- **C2 store:** SQLite in WAL mode with one writer thread and group commit (each write in its own savepoint,
  so one failing write never undoes others); numbered migrations; the ten core tables; refuses a newer
  database.
- **C3 jobs:** the job state machine (queued, leased, running, waiting, retry, succeeded, dead, cancelled)
  with every transition checked and logged as an event in the same transaction; capability-based claiming
  with priorities; leases and heartbeats; retries with backoff and dead-letter; step checkpoints; dedupe
  keys; per-plugin queue limits; watchdog that requeues jobs from dead workers.
- **Tests:** 104 tests, including every allowed and forbidden state transition, 1,000 concurrent writes, and
  killing the process mid-write with no half-written jobs.
