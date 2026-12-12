# Setting up Argus on the PC

Everything in order, once. Commands are for PowerShell. Steps marked *optional* can be skipped and done later.

## 1. Install the tools

```powershell
winget install Git.Git GitHub.cli Python.Python.3.12 Ollama.Ollama
winget install OpenJS.NodeJS.LTS            # needed for the Claude CLI (and to rebuild Helios)
winget install tailscale.tailscale          # phone approvals and reaching Argus from anywhere
winget install UB-Mannheim.TesseractOCR     # optional: lets screenshot-renamer read text (faster than vision)
```

Close and reopen PowerShell afterwards so the new commands are found.

## 2. Get the code

```powershell
cd G:\Projects
gh auth login                               # once, so dev.ps1 can open PRs and releases
gh repo clone SasankaRW/argus
cd argus
.\scripts\dev.ps1 setup                     # .venv, Argus + tools + plugin extras, argus.yaml from the example
```

## 3. Pull the models

```powershell
ollama pull qwen2.5-coder:7b                # T1: first try for text jobs
ollama pull qwen2.5-coder:14b               # T2: when T1's answer fails the checks
ollama pull qwen2.5vl:7b                    # V1: vision (screenshot-renamer)
ollama pull nomic-embed-text                # search your files by meaning (Ari, "My files")
```

They fit the 12 GB GPU one at a time; Ollama swaps them as needed.

## 4. Claude (T3)

```powershell
npm install -g @anthropic-ai/claude-code
claude                                      # log in once with your subscription, then exit
```

Argus runs it with every tool switched off and a daily cap (`claude.calls_per_day` in argus.yaml).

## 5. Secrets: `.env`

Copy `.env.example` to `.env` (never committed) and fill in:

| Name | What |
| --- | --- |
| `ARGUS_WORKER_TOKEN` | a long random token; Helios asks for it once. Make one: `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ARGUS_ADMIN_PASSWORD` | change from `change-me` |

## 6. Settings: `argus.yaml`

The example has comments on every line. The parts to check:

```yaml
models:
  tiers:
    T1: {provider: ollama, model: "qwen2.5-coder:7b", group: pc}
    T2: {provider: ollama, model: "qwen2.5-coder:14b", group: pc}
    T3: {provider: claude, group: cloud}
    V1: {provider: ollama, model: "qwen2.5vl:7b", group: pc}   # vision: not in the chain, asked for directly
  chain: [T1, T2, T3]

approvals:
  public_url: https://<pc-name>.<tailnet>.ts.net   # from step 7
  phone: <phone's Tailscale name>                  # e.g. pixel-8a

plugins:
  live: [downloads-organizer]   # plugins allowed to change files; the others run in dry-run
```

## 7. Phone (Tailscale + the Argus app) *optional*

1. Sign in to Tailscale on the PC and the phone (same account).
2. Let the phone reach Helios over Tailscale: `tailscale serve --bg 8600`. It prints the https address; put it in
   `approvals.public_url`.
3. Install the Argus phone app (`android/README.md`), open it and enter the Argus address and `ARGUS_WORKER_TOKEN`.
   It collects your notifications itself (approvals, failures, reminders, summaries) and keeps doing so with the app
   closed; messages wait up to `notify.keep_hours` while the phone is off or away from Tailscale. Nothing goes
   through ntfy or any other outside service.
4. Put Argus on the phone as an app: open the https address from step 2 + `/helios/` in Chrome, sign in with the
   token, then **More > install-app** (or Chrome's menu > **Install app**). You get:
   - an **Argus** icon that opens full screen, even when the PC is off (it then says it can't reach Argus);
   - **long-press shortcuts** on the icon: Talk to Ari (opens the current chat with the mic on), Inbox, Share, Map;
   - Argus in the phone's **share menu**: share a photo, PDF or link to it, pick where it goes, Send.
5. Test: `.\scripts\dev.ps1 notify` (a notification) and `.\scripts\dev.ps1 approval` (Approve / Reject on the phone).

**Messages from other apps** (for example Life Hub reminders): `POST /phone/messages` with the same token queues a
phone message. `title` (up to 120), `text` (up to 1000) and `dedupe_key` (1 to 120 characters) are required;
`priority` (`min`, `low`, `default`, `high`, `urgent`), `click` (a path on Argus or an https address) and `source`
(a short label such as `lifehub`) are optional. The same `dedupe_key` from the same `source` queues once, so a reminder
job can run again safely; the answer says `{"queued": true}` the first time and `false` after. At most 30 an hour per
`source` (then 429). There are no buttons or actions on purpose: a button can make the phone call a URL.

```
curl -X POST http://localhost:8600/phone/messages -H "Authorization: Bearer $ARGUS_WORKER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Warranty ends soon","text":"The fridge warranty ends on 3 Jan.","dedupe_key":"warranty:fridge:2027-01-03","source":"lifehub"}'
```

## 8. Start it

```powershell
.\scripts\dev.ps1 up        # Ollama, argusd and the PC worker; opens Helios at http://127.0.0.1:8600
.\scripts\dev.ps1 down      # stop ("down all" also stops Ollama)
```

Or double-click `scripts\up.cmd`. Everything runs in the background (no extra windows); one summary is printed.
After changing argus.yaml or .env, run `down` then `up`.

| Command | What |
| --- | --- |
| `.\scripts\dev.ps1 status` | what is running |
| `.\scripts\dev.ps1 logs` | every log in this terminal, coloured (`logs worker` for one) |
| Helios > **Logs** | the same, with filters and search |

Logs live in `logs\` (argus.log, worker.log, ollama.log; a `-crash.log` appears only if a process died on start).

## 9. Check it works

```powershell
.\scripts\dev.ps1 models    # every tier answers (V1 too), Claude found
.\scripts\dev.ps1 demo      # a small job: shows on the Helios map
.\scripts\dev.ps1 classify  # a model job with an escalation T1 -> T2
```

### Look at every Helios page

```powershell
python scripts\helios_shots.py --out shots     # a throwaway Argus with demo data, then Helios in a browser
python scripts\helios_shots.py --only inbox    # one page
python scripts\helios_shots.py --base-url http://127.0.0.1:8600 --token <token>   # the running Argus, read-only
```

It visits every Helios page at desktop (1440x900) and phone (412x915, touch) sizes and saves `shots\desktop\<page>.png` and
`shots\phone\<page>.png`, plus `report.md` (one row per page and size) and `index.html` (every shot on one page, the
problems under each). A page fails on a console or uncaught error, a blank main area, sideways scroll on the phone, a
broken image, a bundled font that did not load, or any request outside Argus (font and icon CDNs). The exit code is 1 when
any page failed. The throwaway server uses a temp folder, a new database, no phone and no model, and is always stopped
at the end. With `--base-url` every request that is not a GET is blocked, so no button can change anything. It uses
Playwright's Chromium (or the newest one already installed); it installs nothing. Add new Helios routes to `PAGES` in
the script: `tests/test_helios_shots.py` fails when a route has no page.

## 10. Turn on the plugins

Each plugin starts in dry-run: it shows what it would do (Runs page in Helios) and changes nothing.

| Plugin | Needs | Try it |
| --- | --- | --- |
| downloads-organizer | T1, T2 | "Sort Downloads now" on its box |
| screenshot-renamer | T1, V1 (Tesseract optional) | take a screenshot, or "Name screenshots now" |
| advisor (`read_receipt`) | V1 (pasted text: T1) | nothing to click: Life Hub's Receipts card sends a receipt picture and the local vision model copies it out; never Claude, nothing kept |
| duplicate-finder | nothing (no model) | "Find duplicates": one approval, then the extra copies go to the Recycle Bin |

When the dry-run results look right, add the plugin to `plugins.live` and restart. Anything it moves or renames
can be put back with **Undo** on the job's Changes (downloads-organizer also has **Wrong folder**).

If you used the old standalone Downloads script, remove its scheduled task first:
`C:\Users\Sas\projects\downloads-organizer\uninstall-schedule.bat`.

## Spotify

By default Ari plays Spotify by clicking its app. With Spotify's web API she plays, pauses, skips and queues
directly: faster, and it keeps working when Spotify changes its window. It needs **Spotify Premium** (Spotify only
lets apps control playback on Premium) and a one-off sign-in. Argus uses PKCE, so there is no client secret.

1. At developer.spotify.com/dashboard, create an app (any name; "Web API" when it asks which API).
2. In the app's settings add a **Redirect URI**: `<Argus address>/spotify/callback`. Spotify allows plain `http`
   only for a loopback address, so use `http://127.0.0.1:8600/spotify/callback` when you open Argus on the PC itself,
   and an `https` address when you reach it as Calypso (for example your `approvals.public_url`, from
   `tailscale serve`). It must match what Argus sends, letter for letter: open `/spotify/status` to see it, or set
   `spotify.redirect_uri` to fix it.
3. Copy the app's client id into `argus.yaml` (`spotify: client_id: ...`) and restart Argus. It is not a secret,
   but keep it out of Git.
4. Open `<Argus address>/spotify/connect` once (add `?token=<your token>` if Argus has one), press Agree. The tokens
   are kept in `spotify.json` next to the database and refresh by themselves.

After that, "play Famous by Kanye on Spotify", "pause", "next", "add Famous to the queue" and "what's playing" go
through the API. Pause, next and previous use it only while Spotify is the thing playing, so YouTube and the like
still follow the media keys. If the API can't help (not signed in, Spotify isn't open on the PC, no connection),
Ari falls back to the app exactly as before; Premium and "too many requests" answers are said as they are. Set
`spotify.device` to part of the PC's name in Spotify if you have more than one computer signed in.

## Moving to the laptop

See `deploy/README.md`: install script, services, moving the database, the PC as the GPU worker, backups,
and real automatic power.

## Ask Argus

The box at the top of Helios (Ctrl+K) and on the phone (with a microphone button): plain words like "sort
downloads", "what's running?", "anything waiting for me?", "shut down the PC". Common asks are answered at once;
anything else goes to T1 (T2 if needed), which answers from Argus's current state. A suggested action only runs
when you tap **Do it**.

## Ari

Helios > **Ari** (and **Talk to Ari** on the phone): talk to Argus by typing or with the microphone. Ari answers
(aloud if **Speak replies** is on), remembers the conversation, and asks before doing anything: say or tap **Yes**.

- "What's running?", "anything waiting for me?", "sort my downloads", "shut down the PC".
- A time makes a schedule, after your yes: "sort downloads every morning at 7", "every weekday at 9 name
  screenshots", "remind me to call mum tomorrow at 5 pm" (a phone notification), "in 20 minutes remind me to check
  the oven", "shut down the PC at 11 pm". They are listed under **Your schedules** (pause or delete there).
- **"Hey Ari"**: tick it and, while Helios is open (on the PC, for example), say "Hey Ari, …". After Ari asks
  "Shall I?", just say yes or no. The browser listens for the wake phrase (Chrome or Edge; allow the microphone).

*Optional:* private hearing (Ari's voice is set up under *Ari's voice* further down).

```powershell
pip install -e .[hearing]                         # faster-whisper
```

```yaml
ari:
  hearing: whisper                                # the mic button records; Whisper on the PC writes it down
  whisper_model: small.en
```

**"Hey Ari" on the PC without a browser** (your microphone, nothing leaves the PC):

```powershell
pip install -e .[listen]
```

```yaml
ari:
  listen: true            # dev.ps1 up starts it (logs\ari.log); or run: python -m argus.ari.ari_listen
```

Say "Hey Ari, what's running?" or "Hey Ari" (a chime), then what you want. When Ari asks "Shall I?", just say yes
or no. A small Whisper model (`ari.listen_wake_model`, tiny.en) listens for the wake phrase on the GPU; the command
uses `ari.whisper_model`. Pick another microphone with `python -m argus.ari.ari_listen --device <n>` (`python -m
sounddevice` lists them).

**Fewer false starts.** "Hey Ari" only counts at the start of what you say, so a video or someone mentioning
"Ari" mid-sentence doesn't wake it. Ari also listens to what the PC itself plays (`ari.playback_guard`, on by
default, needs `pip install -e .[listen]` for the `soundcard` package), so videos, music and its own voice coming
back through the mic are ignored. While the PC is playing something, only a clear "Hey Ari" or "OK Ari" wakes it.
The health check warns when the mic hears almost nothing (muted, too quiet, or the wrong default mic).

**A wake-word model (optional, the most reliable).** Make a "Hey Ari" model once with openWakeWord's automatic
training notebook (it generates thousands of synthetic "Hey Ari" clips; about an hour on a free GPU): set
the target phrase to `hey ari`, download `hey_ari.onnx` into `data/models/`, then:

```powershell
pip install -e .[wake]
```

```yaml
ari:
  wake_model: data/models/hey_ari.onnx   # Whisper then only writes down what follows "Hey Ari"
  wake_threshold: 0.5                    # higher: fewer false starts, lower: wakes more easily
```

Whisper uses the GPU when CUDA 12 and cuDNN 9 are found, else the CPU (fine for short commands). While the PC is
off, the browser hears you.

**Ari's popup over the whole screen** (like Siri: a glowing pill at the top of the screen while Ari listens,
thinks, works or talks, over any app; tap it to open Ari in Helios):

```powershell
pip install -e .[popup]
```

```yaml
ari:
  popup: true             # dev.ps1 up starts it; or run: python -m argus.ari.ari_popup
```

It follows Ari everywhere: "Hey Ari" on the PC, a question typed in Helios on the phone, the tool Ari is using, the
answer. It never takes the keyboard. While it runs, Helios in a browser on the PC leaves the pill to it. Helios on
other screens (the phone) shows the same pill at the top of the page.

## What Argus tells you by itself

- **Morning brief** (`brief.at`, 07:00): overnight results, failures, what waits for you, today's schedules, the
  backup, the PC and Docker, yesterday's Claude calls. `POST /brief` sends one now to try it. With
  `brief.weather: Colombo` (or Helios > Settings) today's forecast comes first (Open-Meteo: free, no key; only the
  town and its coordinates leave the machine). Say **"good morning"** to Ari (or "brief me", "what's my day look
  like?") and Ari says it: the weather, what waits for you, what failed overnight, the first thing on today's
  schedule.
- **Evening summary** (`summary.at`, 20:00, a quiet notification): today's jobs, about how much time they saved
  you, what failed or waits; on Sundays the week's total too. `POST /summary` sends one now.
- **Time saved**: each plugin estimates the minutes a job saved you (moving a file ~20 s, naming a screenshot
  ~30 s, ...). Helios shows this week's total ("Saved you") and the phone view a card.
- **After a power cut or crash**: "Argus is back": when it stopped, which jobs pick up from their last finished
  step, which missed schedules run now. (Not after `dev.ps1 down` or an update: only when it didn't stop cleanly.)
- **PC health** (`health.enabled: true`, `health.containers: [eclaire-app, eclaire-db]`): the PC's worker looks at
  WSL and Docker every 30 minutes while the PC is on (it never wakes the PC for it) and tells the phone when a
  container stops, reports unhealthy, or Docker stops answering, and again when it's fine.

## Ari: questions and things on the PC

Ari answers anything now, and can use tools: Argus's own data (what ran, schedules, time saved, where your phone
is) and whatever plugins offer (`ari: tools:` in their plugin.yaml). Your own things come first; general knowledge
it answers itself; current things (news, weather, scores) go to Claude with web search (read only), within the
daily cap.

- **My files** (`knowledge`): "what did I write about the laptop server?", "find my invoice from October". It
  indexes Documents, Desktop, Notes and G:\Projects (contents: text, Markdown, code, Word, PDF) every night at 2:15
  (or "Index my files now"), and Downloads, Pictures, Videos, Music by file name only; the index stays on the PC.
  For search by meaning too: `ollama pull nomic-embed-text` (without it, search is by words). Folders: Helios >
  My files settings (`folders`, `names_only`). It only reads, so it works in dry-run.
- **PC apps** (`pc-apps`): "open Spotify", "open my CV in Documents", "open youtube.com", "close Chrome" (asks first).
- **PC media** (`pc-media`): "volume 30", "turn it down", "mute", "next song", "pause".
- **PC windows** (`pc-windows`): "switch to VS Code", "show the desktop", "lock the PC", "take a screenshot".
- **Ari's Workstation** (`workstation`): Ari's own Windows virtual desktop, made and named on first use. "Google
  cheap flights" opens the results there (in Ari's own browser profile, not yours); "open Calculator on your
  workstation"; "move that window to me" brings Ari's window to the desktop you're on; "take this" moves yours to
  Ari's. Win+Ctrl+Right to look. Never touches the windows in its `never_touch` setting (DirectFN, password
  managers). Needs `pyvda` and `playwright` (in `.[plugins]`; Playwright uses your installed Chrome or Edge).
  - **Tasks on websites** ("find the opening hours on the Keells site", "fill the contact form on example.com"):
    Ari's browser, driven inside the page (never your mouse or keyboard), one step at a time by the local model. It
    asks before sending, buying, deleting or posting; asks you for details it doesn't know; hands you the window for
    passwords and card numbers. What worked is kept as a recipe and replayed next time.
  - **"Play <song> on Spotify":** Spotify's web player in Ari's browser. Sign in once in that window when Ari hands
    it to you.
  - **Tasks in desktop apps** ("in Calculator, work out …"): the app on the Workstation, its buttons and fields
    used by name through UI Automation (no mouse, no focus). A control with no UI Automation action is clicked
    with window messages. An app that lists almost no controls is looked at: its picture, with a numbered box on
    each control it knows, goes to the vision tier (V1, local only; never saved, never to Claude), which picks a
    box, or a point when there's no box.
  - **What Ari says when a task ends** (a website, your Chrome, an app, "fill this form"): it is written in code
    from the task's steps, not by a model. One or two short sentences: what it did in a few plain words ("I opened
    shop.example, searched and sorted the results"), then what it found, or how far it got and why it stopped, or
    that it handed the window over and why. It never repeats what was typed, ids or web addresses with a query
    ("filled in the form"). The fuller version (up to six actions and the whole answer) is in the job's result
    as `text`.
  - **When Ari needs you** (a detail, a choice, a yes for Buy, a hint when stuck): it says so out loud and shows
    a box under the island with a text field, the choices as buttons, or Yes / No (also in Helios and on the
    phone). The task waits on that step and carries on when you answer. Stuck twice on the same step, it shows
    you its picture of the window and asks for a hint; the hint is kept for that app or site, and the picture is
    deleted when the task ends.
  - **The real mouse** is the last resort, for apps that ignore Ari's own clicks: Ari switches to its
    workstation, clicks once and comes back. It does this on its own only after you haven't touched the PC for 5
    seconds; otherwise it asks first.
  - **Scores:** every finished task (websites, apps, forms, search, Spotify, open an app; not moving or listing
    windows) is scored done, partly done (handed to you, step limit reached, stopped after real progress) or failed
    (the job failed, you said no, nothing worked). Each task is kept as a `workstation.scored` event (what was asked, the score, the steps and
    the problem, in short; events are kept 90 days) and the score is added to the job's result. `GET /workstation/scores?days=7` (1 to 90) lists the
    newest 50 with counts per score and per workflow; ask Ari "how are your tasks going?" for "this week: 12 done,
    3 partly, 1 failed".
  - **Which vision model?** `python -m argus.vision_test <folder>` compares models on your own screenshots
    (`cases.yaml`: picture, goal, the right box). For UI-TARS-1.5-7B add `@thousand` to its name. Put the winner in
    `models.tiers.V1`.
  - **"Fill this form":** the window you're looking at (a web page or an app). Ari only types into fields and picks
    options, asks for what it doesn't know (tick "remember" for details like your email), and never presses Submit
    or Send: you check it and press it. Passwords, card, passport and account numbers are yours to type.
- **Gmail** (`gmail`): "check my mails" (or "any new emails?", "open Chrome and check my emails") says how many
  unread mails you have, who from and about what; "read the second one" or "what does the mail from Kaancha say"
  reads one out; a plain "yes" after the list reads the newest. Read-only through Google's Gmail API: Argus can't
  send or delete, reading doesn't mark mail as read, and your mail never goes to Claude. Set it up once:
  1. console.cloud.google.com: a new project (e.g. "Argus"); APIs & Services > Library > **Gmail API** > Enable.
  2. Google Auth Platform: Branding (app name "Argus", your email), Audience: External, add your Gmail as a test
     user, then **Publish app** (in "Testing" Google asks you to allow it again every 7 days; published, it shows
     "Google hasn't verified this app": Advanced > continue, it's your own).
  3. Clients > Create client > **Desktop app**. Put its ID and secret in the PC's `.env`:
     `GMAIL_CLIENT_ID=...` and `GMAIL_CLIENT_SECRET=...`, then `.\scripts\pc-worker.ps1 restart`.
  4. Add `gmail` to `plugins.live` on the laptop, and say "check my mails". The first time Ari opens Google's page
     in your own Chrome (the profile in the plugin's `chrome_profile`, Sasanka by default): click Allow, then ask
     again. The key is kept in `data/plugins/gmail/token.json` on the PC (never in Git).
- **Google Calendar** (`calendar`): your Google Calendar events and the Sri Lanka holidays on the island's calendar
  page (holidays amber, events green in the month, today's and the next ones listed under it). Read-only
  (`calendar.readonly`), its own key, the same Google Cloud client as Gmail. Every 15 minutes it reads today and the
  next 30 days and keeps the last good answer, so the island works offline; not connected, the island shows
  nothing extra. Calendars are the plugin's `calendars` setting (default `primary` and
  `en.lk#holiday@group.v.calendar.google.com`). Set it up once:
  1. In the same Google Cloud project as Gmail: APIs & Services > Library > **Google Calendar API** > Enable.
  2. Google Auth Platform > Data access > Add or remove scopes: add
     `https://www.googleapis.com/auth/calendar.readonly` (Gmail's scope stays). Save. (Needed if your consent screen
     lists scopes; skip it if the Allow page already shows Calendar.)
  3. Gmail's `GMAIL_CLIENT_ID` / `GMAIL_CLIENT_SECRET` are already in the PC's `.env`; if not, do Gmail's step 3 first,
     then `.\scripts\pc-worker.ps1 restart` so the PC worker loads the new plugin.
  4. Add `calendar` to `plugins.live` on the laptop. In Helios > Plugins > Google Calendar press **Connect Google
     Calendar**: Google's page opens in your Chrome (the `chrome_profile` setting): click Allow. Then press
     **Refresh now** (or wait up to 15 minutes). The card says "Connected", or why not in plain words (API not
     enabled, OK taken back). The key is kept in `data/plugins/calendar/token.json` on the PC (never in Git).
- **PC keyboard** (`pc-keys`): "type 'see you at 6' ", "press ctrl+s" in the window in front (always asks
  first; never types passwords).
- **PC status** (`pc-system`): "how's the PC doing?", "what's using my GPU?", "how much space is left on G?",
  "what's on my clipboard?", "copy that to the clipboard" (asks first).
- **Screen and clipboard** (`screen`): "what's on my screen?", "what does this error say?", "summarise what I
  copied", "any action items in what I copied?". The screen is grabbed in memory (never saved) and looked at by
  the vision model (`V1`, e.g. `qwen2.5vl:7b`; without it, the text on screen via Tesseract goes to T1). Local
  models only: nothing on your screen or clipboard goes to Claude.
- **Web for Ari** (`web`): the local models look things up themselves ("what's the weather in Kandy?", "latest
  Python release?"): `web_search` on your own SearXNG, then `read_page`. Claude with web search stays the
  fallback. Set it up once: `cd deploy\searxng`, put a random `secret_key` in settings.yml, `docker compose up -d`
  (it listens on 127.0.0.1:8888 only). Outbound only; pages are public websites only (never the PC, LAN or
  tailnet); what a page says is untrusted, so after reading the web, anything that does something asks you first.
- **Everything search** (`everything`): "find my CV", "PDFs I changed today" (`ext:pdf dm:today`), "files over
  1 GB". Uses Everything (voidtools) on the PC: install it, keep it running, and put its command line `es.exe`
  (voidtools.com/downloads) in the Everything folder. Names only; folders in `paths.blocked` never show up.
- **Ari only speaks when you've spoken to it.** Important messages (a price under yours, an overdue issue, a
  failed backup, an approval) go to the island and the phone. `ari.speak_up` (on by default; `false` to keep quiet) also says them out loud at the
  PC: at once while you're using it, else in one line when you're back, between `ari.speak_hours` (08:00-22:00).
- **Talking with Ari**: after "Hey Ari" you can carry on for 10 s after each answer without saying it again
  (`ari.talk_idle_s`); talk over Ari to interrupt (it pauses at once; if it was only "mm-hm" or its own voice
  coming back, it carries on); "thanks Ari" or "that's all" ends it. While the PC is playing sound (a video,
  music, a call) or when it hears a long stream of words, "Hey Ari" is needed again, so the voices in a video
  aren't taken as questions (Ari's own voice doesn't count as the PC playing). After Ari asks "Shall I?", a plain
  yes or no always counts; after any other question ("How was your day?"), your answer counts however long it is.
  "Give me a moment" or "one sec" keeps Ari listening for the rest (45 s). Ari knows when you've
  finished a sentence rather than just paused, and waits longer when your last words sound unfinished ("and",
  "remind me to", "can you", a comma: `ari.wait_at_pauses` times the usual silence, never more than `ari.wait_max_s`;
  uses the live words). It only counts as interrupting when you talk over Ari for `ari.barge_in_ms` (500) in a
  row, so coughs, clicks and a quick "mm" or "yeah" don't stop it (Smart Turn, an 8 MB model taken once from PyPI and checked; Silero
  VAD from faster-whisper). Answers are spoken a sentence at a time, with a soft pulse while Ari thinks.
  Headphones make interrupting easiest; with speakers, Ari learns how loud its own echo is.
- **Your words** (`ari.vocabulary`, `ari.heard_as`): Whisper is given the names to expect (yours, the people and
  places Ari remembers, apps like WhatsApp) as hotwords when it writes down a request, and common mishearings are
  put right ("open what's up" -> WhatsApp). The "Hey Ari" check gets no names, and when Whisper only reads the names
  back on noise ("about Do Not, Disturb, PC, Zoom"), it is thrown away.
  Add your own: `vocabulary: [Kaancha, Nimali]`, `heard_as: {kancha: Kaancha}`.
- **Ari's test set**: `python -m argus.ari.ari_eval` (with Argus running) says 40 everyday things to Ari's first
  decision and checks it picks the right tool, with how long the model took; nothing is done for real. Each run is
  kept in `data/ari-eval/` and compared with the last one. Your own cases: `--cases my-cases.yaml`
  (`- {say: "open brave", expect: open_app}`; several allowed: `expect: "weather|web_search"`).
  `--conversations` runs 30 scripted conversations instead ("open Spotify" → "play Famous" → "louder"): each step
  must pick the right tool and arguments in the light of the turns before it. The score shows in Helios > Ari >
  check ari; the conversations are in `core/argus/ari/ari_conversations.py`.
- **Ari's Workstation in its own session** (Windows 10/11 Pro): as administrator
  `.\scripts\workstation-setup.ps1 install https://<laptop>.<tailnet>.ts.net`, then `ari: {workstation: child}` in
  argus.yaml and `.\scripts\pc-worker.ps1 restart`. An "Ari's Workstation" window holds Ari's own Windows session
  (`python -m argus.child_session status` says if it's on); Ari's app and browser tasks run in there and never touch
  your windows. Install also allows Remote Desktop to the PC itself and builds the window
  (`data\workstation\ArgusWorkstation.exe`). Windows signs Ari's session in with your own sign-in (no password or PIN
  is kept); a failed sign-in counts as a wrong password, so the window never tries while your PC is locked and makes
  at most 3 failed tries an hour, then waits for "Connect now" (log: `logs/workstation-window.log`). Limits (Windows'):
  one child session at a time, your startup apps start in it too, some apps refuse to run twice, the clipboard is
  shared. `workstation-setup.ps1 remove` and `workstation: desktop` go back.
- **Ari's eyes in apps (the vision model, V1)**: find the best one on your own apps:
  `python -m argus.vision_test shots/ --capture 20` (switch between your apps while it collects), then
  `ollama pull qwen3-vl:8b` and `python -m argus.vision_test shots/ --preset`. It prints which to put in
  `models.tiers.V1`; for Qwen3-VL or GUI-Owl also set the Workstation plugin's `vision_coords: thousand`.
- **How Ari picks tools**: with many tools it offers the model the ones that fit the message by meaning (the
  local embedding model: `ollama pull nomic-embed-text`; without it, by shared words), plus those of the app in use.
  A request with several steps ("find the invoice and open it, then turn the volume down") is planned by Claude
  first, from the text only (the request, where the chat stands and the tools' names; never pictures or private
  chats), and the local model does the steps. `ari.plan_with_claude: false` leaves it to the local model.
- **Ari's personality**: a witty friend by default (funny, teases you a bit, has opinions, no slang, no help-desk lines like
  "How can I assist you?"), in small talk and in task replies. Change it in a few sentences of your own, and tell it
  what to call you:

  ```yaml
  ari:
    personality: "A calm, dry-witted butler who is quietly amused by everything."
    call_me: Sas
  ```
- **Ari's voice** (the only one): Chatterbox-Turbo (Resemble AI, MIT) on the GPU
  laughs, sighs and changes its tone with the mood of each reply ("[cheerful] Oh nice! [laugh]"; on screen you
  only see the words). It lives in its own Python environment, since it pins its own PyTorch:

  ```powershell
  python -m venv .venv-voice
  .venv-voice\Scripts\pip install chatterbox-tts
  .venv-voice\Scripts\pip install --force-reinstall torch torchaudio --index-url https://download.pytorch.org/whl/cu128
  ```

  The supervisor starts it when `.venv-voice` exists (logs\ari-voice.out). On the laptop, point `ari.expressive_url`
  at the PC. If the voice can't speak (the PC is off, it is still loading), Ari shows the words and stays
  silent; nothing else speaks. Old `ari.voice` / `ari.voice_engine` settings are ignored.

  The voice server owns the voice: it takes it from `data/voices/ari-clip.wav` on the PC when it starts (or from
  `ari.voice_clip`), and everything Ari says, on the PC, in Helios and on the phone, is said in it. Without a clip
  it is Chatterbox's own voice. A new clip file is picked up on the next sentence; `GET :8611/health` says which
  voice is in use. `expressive_model: standard` is slower but has stronger moods. Every clip
  Chatterbox makes carries Resemble's inaudible watermark. While an answer takes a moment, Ari says a short
  "hmm, let me check" instead of staying silent.
- **Train Ari on your voice** (Helios > Ari > *train on my voice*): read sentences aloud (about 300, 20 minutes;
  your names from `ari.vocabulary` and from what Ari remembers are in many of them). Then, on the PC:

  ```powershell
  pip install torch --index-url https://download.pytorch.org/whl/cu128   # PyTorch for the RTX 50 series
  pip install -e .[train]
  python -m argus.voice.voice_train --apply
  ```

  It fine-tunes Whisper (`ari.whisper_model`, small.en) with LoRA on the GPU (Ollama's models are unloaded
  first), tests it on sentences it didn't learn from, and keeps it only if it makes fewer mistakes than before:
  `data/models/whisper-mine`, which `--apply` makes Ari use (Helios > Settings > Ari's Whisper model; restart
  ari-listen for the microphone). Record more and run it again any time; the recordings stay in
  `data/voice-train`. With Argus on the laptop: `python -m argus.voice.voice_train --from http://laptop:8600`.
- **Just talking**: "how are you?", "I'm bored", "tell me a joke": Ari chats back like a friend, no tools.
- **WhatsApp** (`pc-apps`): "text Kaancha hi on WhatsApp" opens WhatsApp with the message typed (after your yes);
  you press Enter. Tell Ari their number once ("remember Kaancha's WhatsApp is +94...") to go straight to the chat.
- **One Ari at a time**: only one "Hey Ari" listens (the PC's listener, else one Helios tab), and only the screen
  you asked on reads the answer out.
- **Remembering**: when you mention a lasting fact (a person, a place, a preference), Ari asks "Want me to
  remember that?"; yes keeps it (never passwords, money or health).
- **Tracker** (`tracker`) and **Life Hub** (`lifehub`): "what's urgent at work?", "add an issue: ACME bug P1
  checkout broken @fri" (asks first), "show ACME-12", "move ACME-12 to done" (asks first), "comment on ACME-12:
  fixed on staging" and "make ACME-12 P0, due Friday" (ask first), "what projects do I have?", "start the timer
  on ACME-12"; "add milk to the
  shopping list", "what's on my wishlist?", "how's my money this month?" (read only, never sent to Claude). Put
  Tracker's and Life Hub's `API_KEY` in Argus's .env as `TRACKER_API_KEY` / `LIFEHUB_API_KEY`, and their
  addresses in each plugin's settings (default http://127.0.0.1:8080 and :8081; after the move to the laptop the `tracker` plugin uses http://127.0.0.1:8282 and the fixer, which runs on the PC, the laptop's Tailscale address https://<laptop>.<tailnet>.ts.net:8443; see deploy/README.md).
  **Time check-in** (`lifehub`): "check in", "log my time" or "how much did I work today?" reads Life Hub's check-in
  (the hours from Tracker, added up by Life Hub) and says its one sentence of facts, then asks "Anything missing?".
  Answer "add 30 minutes to ACME", "that's all" or "skip today"; Ari sends your words to Life Hub (once, even if it
  retries), which reads the amounts and adds them to Tracker, and says back its new total and, word for word, anything
  it couldn't read. Numbers are always Life Hub's; Ari never works them out. If Life Hub or Tracker can't be reached
  Ari says "Tracker is out of reach." Every evening from the check-in time (the lifehub plugin's `checkin_time`
  setting, like 18:30; empty uses the time Life Hub shows; `nudge` off stops it) Ari asks once: aloud when you are at
  the PC (her listener runs, input in the last 5 minutes, not in a call, not paused, inside speak hours), otherwise one
  phone message "Time check-in: ... Reply in Life Hub or tell Ari." that opens Life Hub's Work page when the plugin's
  `public_url` is set. Nothing is asked once the check-in is done or skipped, on a day with no time logged and nothing
  moved, or while Life Hub or Tracker is out of reach.
- **Ticket fixer** (`fixer`): label a Tracker ticket `ai-fix` (or tell Ari "fix ACME-12", "plan ACME-12 with
  opus and fix with sonnet"; Ari asks first, then queues it at once) and within two minutes Claude reads the
  project's code, read-only, in the folder you mapped. The plan is attached to the ticket as `KEY-fix-plan.md`
  with a summary comment, and then the phone and Helios ask "Run the fix for KEY with <model>?". You can also
  say "run the fix for ACME-12" to Ari (asks first) or add the label `fix-approved` yourself; "how's the ACME-12
  fix going?" and "what's being fixed?" answer from Tracker's labels. Approving marks the ticket `fix-approved`;
  within two minutes the fix starts on
  a **new branch in a separate git worktree** (`fix/key-title`, from `main`), so your own checkout is never
  touched. Claude edits there, saves proof (before/after screenshots, logs, `proof.md`), and Argus runs the
  project's test command before and after, checks the proof, makes one commit and attaches everything to the
  ticket (`KEY-fix-report.md`, `KEY-fix.diff`, `KEY-tests.log`, `KEY-session.log`, the screenshots) and moves it
  to **review**. It never pushes or merges: look at the branch (`git diff main...fix/key-title`), then your usual
  pr / merge. If the tests fail, proof is missing or a forbidden file (.env, keys, CI workflows) was touched, the
  ticket gets a comment saying what, the label `fix-failed`, and the branch is kept; remove `fix-failed` and add
  `fix-approved` to try again. Set it up in the plugin's settings: the Tracker address, and one line per
  project, `KEY | folder | test command | plan model | fix model` (the last three are optional), e.g.
  `TRK | G:\Projects\tracker | cd web && npm ci && npm run build`. The test command runs in a fresh worktree, so it
  must install what it needs. The folder must be the top folder of a git repository. Only folders listed there
  are ever used. Claude may run only the commands in `fix_allow` (npm run/test/ci, npx playwright/vitest, node,
  pytest, read-only git by default; add yours, such as `docker compose *`); `git commit`, `push`, web access and
  `.env` files are always refused. Helios: Plugins > Ticket fixer > Fixes lists the tickets and has the
  Plan / Run the fix buttons and model dropdowns, and a Live log below it: what Claude says, each command it
  runs and its output, and the test results, as they happen (earlier runs stay there too). At most `fixes_per_day` (12) plans and fixes start per day; past that the ticket waits (one comment, no label
  changes) and Helios says so. Time limits: `plan_minutes` (10), `fix_minutes` (30), `test_minutes` (10).
  It needs the `claude` command (Claude Code, logged in) on the PC, and `TRACKER_API_KEY` in .env. Models can
  also be set per ticket with the labels `plan:opus` and `fix:sonnet`; a `ui` label asks Claude for before/after
  screenshots (the setting `require_screenshots` makes them mandatory; off by default, a fix without them goes to
  review with a note). Argus can take them itself: add a `screens` line such as `TRK | web/dist | /` (the folder the build
  fills, and the pages). When the ticket needs screenshots, Argus keeps the app the test command built before
  Claude edits and the one built after, serves each from 127.0.0.1 (the Tracker behind it is read only, with the
  key added by Argus) and photographs it with Edge or Chrome (`browser_command` to choose) at desktop and phone
  size. They are attached as KEY-before-home-desktop.png and so on, and Claude is told not to bother. No browser
  or no build is a note on the ticket, not a failure.
  Only useful files go on the ticket: the report, proof.md, the screenshots, the diff, the test log after the
  fix and the logs Claude saved as evidence. Claude's session trace and the test log from before stay on the PC
  (the report says how the tests did before and after). A new attempt replaces what the last one attached, and
  Tracker shows each file's time, newest first. **Continue in terminal** (Fixes tab, for a fix that is done or
  failed) recreates the fix's folder on its branch and opens a terminal on the PC running
  `claude --resume <session>`, so you carry on with Claude's own session; the command is also shown if no
  terminal can be opened. Turn the plugin live with `plugins.live: [fixer]`.
- **Read later** (in `web`): "save this for later" or the phone's share menu: the page's text and a short local
  summary go to Documents/read-later (searchable); "what did I save about Kandy?".
- **File tools** (`file-tools`): "merge these PDFs", "make a PDF of these photos", "pages 2-5 of the contract",
  "make smaller copies of these pictures". New files go next to the originals; nothing is changed; Ari asks first.
- **Weekly review**: on Sundays the evening summary has your week, and Ari suggests scheduling what you keep doing
  by hand ("You ran Sort Downloads 4 times, mostly on Mondays around 9 am. Say ..."); "how was my week?" anytime.
- **Watchers** (`watchers`): "watch this page", "tell me when the RTX 5080 on <page> is under 280,000", "what am I
  watching?", "stop watching the RTX". Checked every 3 hours (or **Check my watches now**); the phone hears when a
  page changes or a price drops or goes under yours, with the page as the link. Name a product ("part") to watch
  only that bit of the page. Public websites only (never the PC, the LAN or the tailnet); it only reads pages. Life Hub's "paste a link" asks the `peek` workflow (not an Ari tool) to read one shop link
  once (name, price, currency, in stock, shop); it watches and saves nothing.

They run in your logged-in Windows session (the worker `dev.ps1 up` starts has it; after the move to the laptop,
`pc-worker.ps1 install` adds an "Argus desktop" task at logon). Like every plugin they start in dry-run: add them
to `plugins.live` (`live: [downloads-organizer, pc-apps, pc-media, pc-windows, pc-system, pc-keys]`). Anything that closes, types or changes files
asks you first.

## Argus in Claude (MCP)

`.\scripts\dev.ps1 mcp` adds Argus to Claude Code as an MCP server (`http://127.0.0.1:8600/mcp`, with your
token). Then ask Claude Code things like "what did Argus do today?", "why did the last screenshot job fail?" or
"sort my downloads". Tools: `argus_status`, `list_jobs`, `get_job`, `read_log`, `list_approvals`,
`list_schedules`, `time_saved`, `list_buttons`, `run_button`, `ask_argus`. Claude can't approve anything, power
the PC or touch files: approvals stay yours.

## Find my phone

Ask Ari "where's my phone?" (or Helios > Power > Your phone): where Tailscale sees it (online at home on the same
Wi-Fi, online away, or offline and when it was last online), then **Ring my phone** sends three urgent
notifications 20 s apart. The app plays them on the alarm channel, so they are loud even on silent (allow
"Do Not Disturb access" for the Argus app, once, if you want them to get through Do Not Disturb). Needs `approvals.phone` (the phone's Tailscale name).

## PC power buttons

Helios > **Power** (and the **PC power** card on the phone): **Sleep**, **Restart**, **Shut down** (waits
`power.shutdown_delay_seconds`, 60 s, with a **Cancel** button) and **Wake**. They run on the PC's worker, ahead of
any other job (a job already running finishes first). **Wake** sends Wake-on-LAN from the machine running argusd:
set `power.pc_mac` (from `ipconfig /all`, the wired card) and turn on Wake-on-LAN in the BIOS and the network
card. It is useful once argusd runs on the laptop; while argusd runs on the PC, shutting the PC down stops Argus too.

**Asking when you get home.** When the phone joins a Wi-Fi network, the app tells Argus only its own address there
(not the network's name, no location permission), after a 20 second wait. If that address is inside one of the
laptop's own home networks (or one listed in `power.home_networks`, CIDRs like `192.168.8.0/24`), the PC is off,
`power.pc_mac` is set and you weren't asked in the last `power.arrive_prompt_cooldown_minutes` (120), the phone shows
"You're home. Wake the PC?" with one **Wake** button. Argus never wakes the PC by itself on arrival: only that button
(`POST /power/wake`) sends the packet. `power.arrive_prompt: false` turns the question off. `POST /phone/arrived`
answers `{"prompted": false, "why": ...}` (not home, pc on, recently, off, no wake) when it stays quiet.

**Wake doesn't work?** The packet goes out of each of the laptop's home-network cards to that network's broadcast
(and to `power.wol_broadcast`), three times. The Power page then says whether the PC came online within about two
minutes. If not, run `.\scripts\dev.ps1 wol-check` on the PC: it shows the MAC for `power.pc_mac` and whether the
network card may wake the PC and Fast Startup is off (`wol-check fix` turns those on, as administrator). In the
BIOS: Power On By PCI-E (Wake on LAN) on, ErP off. Wi-Fi can't be woken: the PC needs a cable.

**The laptop is on Wi-Fi?** Many home routers don't pass a broadcast from Wi-Fi to their wired ports, so the PC never
sees it ("the PC didn't wake" every time, while the PC is fine). Set `power.pc_ip` to the PC's address (keep it fixed
in the router: a DHCP reservation) and run `sudo bash /opt/argus/deploy/linux/pc-wake-setup.sh` once on the laptop.
The packet then also goes straight to the PC's card, which routers do pass; the setup keeps the PC's card known to
the laptop while the PC is off (a permanent neighbour entry, set again whenever the laptop's network comes up). The
wake check (`GET /power`, and the "wake-on-lan sent" log line) says `direct: kept` when that's in place. A cable
from the laptop to the router works too.

**Waking Calypso from the PC.** The reverse of the Wake button, for when the laptop was shut down and Argus (so Helios
and Ari) is off with it. It needs no Argus: the PC's boot-time supervisor (the one started with `--no-argusd`, Argus
being on the laptop) checks that Argus answers at `ARGUS_URL` within about 2 minutes of starting. If not, it sends the
wake once (logged in `logs/supervisor.log`) and looks again 3 minutes later. By hand: `.\scripts\dev.ps1 wake-calypso`
(or double-click `scripts\wake-calypso.ps1`, or `python -m argus.devices.wake_laptop --mac 34:73:5A:C1:29:3B`).
In the PC's `argus.yaml`:

```yaml
power:
  laptop_macs: ["34:73:5A:C1:29:3B", "70:9C:D1:F4:0A:42"]   # wired card, Wi-Fi card (empty: off)
  laptop_ip: 192.168.8.50          # optional: also send straight to it
  wake_laptop_at_boot: true        # the default; false: only the manual command
```

It only works once three things are in place on the laptop side (the packet can't do anything without them):
1. **A cable.** The laptop's network cable is plugged into the router. Over Wi-Fi the laptop can't be woken from
   power-off (Wi-Fi wake only works from sleep, and Calypso never sleeps).
2. **The setup script, once, as root:** `sudo bash /opt/argus/deploy/linux/laptop-wol-setup.sh` turns on Wake-on-LAN on
   the wired card for good (a systemd `.link` file, the NetworkManager setting and the device's wakeup flag; no ethtool
   needed). `... laptop-wol-setup.sh --check` only shows the current state; `... off` undoes it.
3. **The Dell BIOS** (F2 at start): Power Management > Wake on LAN/WLAN > **LAN only** (or LAN or WLAN), and Deep Sleep
   Control off.

**The heat guard (a safety net for the dust cover).** For 45 minutes after the PC boots or wakes from sleep, its
supervisor watches the CPU and GPU temperatures. If they climb while the PC is idle (low load, nobody at the keyboard),
the phone gets an urgent message and the PC shuts down 2 minutes later (then Windows' own 60 s notice; `shutdown /a`
stops that). Tap **Keep it on** in the message, or touch the mouse or keyboard, to cancel it; once someone uses the PC,
the guard stands down until the next wake. The boot-time supervisor can't see your keyboard (it runs outside your
Windows session), so the supervisor in your session writes how long you've been idle to `logs/desk-input.json` every
5 s; when you aren't signed in, nobody counts as being at the PC. Too hot means over `cpu_limit_c` (85) or `gpu_limit_c` (80) on two idle readings in a row, or a climb of
`climb_c` (15 °C) within `climb_minutes` (10) to at least 60 °C. It works without Calypso: the shutdown still
happens, only the phone message is lost. Settings are under `power.heat_guard` (`mode: on`, `watch` for the message
only, or `off`). The GPU temperature comes from nvidia-smi. Windows has no CPU temperature for programs on most
desktops: run [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) at sign-in (as
administrator) and the guard reads its CPU sensor too; without it the guard goes by the GPU alone.

## Laptop power buttons

Helios > Power > **The laptop**: **Restart Argus**, **Restart** and **Shut down** (both a minute ahead, with
**Cancel**; shut down asks twice, since only the laptop's power button brings it back). Island shortcuts and Ari
("restart the laptop") can restart Argus or the laptop, never shut it down. They need a polkit rule that allows
only these to the argus user (argusd can't use sudo); the installers add it, or run once:
`sudo bash /opt/argus/deploy/linux/power-setup.sh`.

## Game mode

The island's game key (a game pad), Helios > Power > Game mode, or "Ari, game mode on": Ari goes off, the PC's
local models are unloaded and refused, Ari's voice and "Hey Ari" stop, Ollama itself is stopped
(`ari.game_mode_stop_ollama`, on by default; it keeps a few hundred MB even with no model), and a worker that had
loaded Whisper on the GPU restarts to give it all back and hears on the CPU until game mode ends. So the game gets
the whole GPU; Helios says how much was freed and what else still uses it (`/ari/game` `still`). While it lasts, an
Ollama that starts again is stopped again; when it ends, Ollama starts again (its task, or `ollama serve`). Ari's text answers (Helios, the phone) use Claude meanwhile. **By itself** (on by default; the
island's "Game mode · auto" row or Settings > Ari): on after a game has been in front for `ari.game_on_after_s`
(20 s), off `ari.game_off_after_s` (60 s) after it closes; game mode you turned on stays on until you turn it off.

## Problems

| Symptom | Fix |
| --- | --- |
| Helios shows the login again | the token in `.env` changed: enter the new one |
| `models` says a tier is not pulled | `ollama pull <model>` from step 3 |
| `models` says Claude not found | step 4, then reopen PowerShell |
| Phone buttons don't work | the phone must be on Tailscale; check `approvals.public_url` |
| A plugin changes nothing | it is in dry-run: add it to `plugins.live`, then `down` / `up` |
| screenshot-renamer always uses V1 | Tesseract not installed (fine, just slower) |
