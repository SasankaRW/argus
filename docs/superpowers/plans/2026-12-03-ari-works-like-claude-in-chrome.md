# Ari works like Claude in Chrome: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ari works in any window with its own mouse, shows where it is pointing, keeps the tabs and windows it uses
together, and can work in Sas's own Chrome when asked.

**Architecture:** Builds on Ari's Workstation (`plugins/workstation`, `core/argus/worker/browser.py`,
`core/argus/worker/uia.py`, `core/argus/child_session.py`). The separate mouse is the existing child session (a second
Windows session of Sas's account), switched on. Tab groups come from a small MV3 extension that Ari's browser loads
through the DevTools pipe (`Extensions.loadUnpacked`). The cursor and frames are drawn by Argus (in the page for the
browser, a click-through overlay on Windows); real input still goes through Playwright, UI Automation or the child
session.

**Tech stack:** Python 3.12, Playwright (sync, persistent context, `channel="chrome"`), Chrome MV3 extension
(`tabs`, `tabGroups`), Win32 via ctypes, pytest.

**Spec:** the research in this conversation (3 Dec 2026), summarised under "Findings" below. No separate design doc:
parts 3 and 4 get a preview and a short design before they are built (Sas's rule for UI changes).

## Findings this plan rests on

- Ari's Workstation already has: its own virtual desktop, its own Chrome profile driven in the page (never Sas's
  mouse), UI Automation for apps, vision as the fallback, give/take of windows, approvals before sending or buying.
- The child session (`ari.workstation: child`) is built (#107, #108, #110) but off: `argus.yaml` has
  `workstation: desktop`, and child sessions aren't enabled on the PC (no `fAllowChildSessions`).
- Chrome 137+ ignores `--load-extension` in branded builds. `Extensions.loadUnpacked` over `--remote-debugging-pipe`
  with `--enable-unsafe-extension-debugging` works: spike on 3 Dec 2026, Chrome 158, Playwright persistent context,
  all tabs grouped as "Ari", purple. Playwright passes `--disable-extensions` by default, which must be dropped.
- Tab groups can't be created over CDP; extensions can (`chrome.tabs.group`, `chrome.tabGroups.update`). Tab groups
  need a real window (headless has no tab strip).
- Sas's own Chrome: since Chrome 144, `chrome://inspect/#remote-debugging` lets an agent attach to the running browser,
  and Chrome asks permission each time.

## Global constraints

- Argus copy rules: sentence case, plain words, no uppercase eyebrows.
- Material 3 Expressive for any new UI (`~/.claude/design/material3/SPEC.md`); a preview approved by Sas before any
  UI is built.
- No port is opened for Ari's browser: the pipe only.
- Guard rails stay in code: `never_touch` windows, approvals before sending, buying, paying, deleting, posting;
  passwords and card numbers are never typed by Ari.
- Packages go in through `dev.ps1 apply`, then `merge local`.

## Review focus

1. The extension folder is missing or unreadable: Ari's browser still starts, ungrouped, with one warning in the log.
2. Edge (`browser: edge`): the same load must work, or be skipped with a log line, never crash.
3. A tab Sas pins or drags out of the group in Ari's window: Ari doesn't fight it (pinned tabs are skipped; a dragged-out
   tab isn't regrouped until it loads a new page).
4. Ari's browser restarts (`alive()` false): the extension is loaded again on the new launch.
5. Chrome refuses `Extensions.loadUnpacked` (an older Chrome, policy): logged once, not retried on every job.

---

### Task 1: Ari's tabs in one "Ari" group

**Files:**
- Create: `core/argus/worker/ari_tabs/manifest.json`, `core/argus/worker/ari_tabs/sw.js`
- Modify: `core/argus/worker/browser.py` (`AriBrowser.__init__`, new `launch_options`, new `load_tab_group`)
- Modify: `pyproject.toml` (package data `worker/ari_tabs/*`)
- Modify: `plugins/workstation/plugin.yaml` (config `group_tabs`, bool, default true, label "Keep Ari's tabs in an
  \"Ari\" tab group"), `plugins/workstation/plugin.py` (`browser_for` passes it)
- Test: `tests/test_workstation_browser.py`

**Interfaces:**
- Produces: `TABS_EXTENSION: Path` (the folder); `launch_options(group_tabs: bool) -> dict` (the keyword arguments
  for `launch_persistent_context` other than profile and channel); `load_tab_group(ctx) -> str | None` (the extension
  id, or None after logging why); `AriBrowser.get(profile, channel, place=None, group_tabs=True)`.

- [ ] **Step 1: Failing tests**
  - `test_launch_options_allow_the_tab_extension`: `launch_options(True)["ignore_default_args"]` contains
    `"--enable-automation"` and `"--disable-extensions"`; `"--enable-unsafe-extension-debugging"` in `args`;
    `chromium_sandbox is True`; `no_viewport is True`; no `--remote-debugging-port` in `args`.
  - `test_launch_options_without_groups_keep_extensions_off`: `launch_options(False)` has neither the unsafe flag nor
    `--disable-extensions` in `ignore_default_args`.
  - `test_tab_extension_is_shipped`: `TABS_EXTENSION / "manifest.json"` loads as JSON with `manifest_version == 3`,
    permissions exactly `["tabs", "tabGroups"]`, and `sw.js` exists.
  - `test_load_tab_group_logs_and_returns_none_when_refused`: a fake ctx whose
    `browser.new_browser_cdp_session().send` raises `Exception("not allowed")` gives None and one warning
    (caplog, logger `argus.browser`).
  - `test_load_tab_group_returns_the_id`: the fake returns `{"id": "abc"}` and gets called with
    `("Extensions.loadUnpacked", {"path": str(TABS_EXTENSION)})`; result `"abc"`.
- [ ] **Step 2:** `pytest tests/test_workstation_browser.py -k "tab or launch" -q` fails (names not defined).
- [ ] **Step 3:** Implement. `sw.js` groups every unpinned, ungrouped tab of a normal window into that window's group
  titled "Ari" (made purple if new) on `tabs.onCreated` and on `tabs.onUpdated` with `status == "complete"`, skipping
  tabs whose `groupId` isn't `TAB_GROUP_ID_NONE` (so a tab Sas moved to another group stays there).
  `AriBrowser.__init__` uses `launch_options(group_tabs)` and calls `load_tab_group(self.ctx)` after launch.
- [ ] **Step 4:** the tests pass; `ruff check core tests plugins` clean.
- [ ] **Step 5:** Real check (manual, off-screen window, throwaway profile): the spike script with `launch_options(True)`
  shows every tab in group "Ari", purple.
- [ ] **Step 6:** Package `argus-ari-tab-group.tgz` (branch `feat/ari-tab-group`), apply, merge local.

### Task 2: Ari's own mouse (the child session, switched on)

No code. Sas's steps, with Claude checking after each:
- [ ] In an administrator PowerShell: `G:\Projects\argus\.venv\Scripts\python.exe -m argus.child_session enable`.
- [ ] `python -m argus.child_session status` says enabled.
- [ ] `argus.yaml`: `ari.workstation: child`; restart the desk supervisor (`scripts\pc-worker.ps1 restart`).
- [ ] The "Ari's Workstation" window appears, signs in, and its worker shows in Helios (capabilities `workstation`,
  `childsession`).
- [ ] Try: "Hey Ari, play some lo-fi on Spotify" and an app task; Sas keeps using the mouse meanwhile.
- Known limits (Windows'): one child session; startup apps start in there too; the clipboard is shared.

### Task 3: Ari's cursor you can see (preview first)

- [ ] Preview (HTML board in the scratchpad, Material 3 Expressive): Ari's cursor in a web page (a soft purple pointer
  with a small "Ari" label, a ripple on click, gliding between points) and the frame round a Windows window Ari is
  using. Sas approves or changes it.
- [ ] Then a plan section for: an init script in Ari's browser that draws the cursor and a `window.__ariPoint(x, y,
  click)` hook called by `AriBrowser.act` before each click or type; and a click-through, topmost layered window on
  Windows (`WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`) that draws the same cursor and
  the frame where UI Automation acts, hidden under reduced motion settings for the animations.

### Task 4: Ari's windows kept together (preview with task 3)

- [ ] Windows Ari opened or took are listed (Helios Workstation card, island when asked "what are you doing"), with a
  hand-over button each; the frame from task 3 marks them on Sas's desktop. Design and plan after the task 3 preview.

### Task 5: Ari in Sas's own Chrome (design first)

- [ ] Short design: only when Sas asks ("in my Chrome"); attach through Chrome's own remote-debugging switch
  (Chrome asks each time); Ari works in a new tab put in an "Ari" group; the same guard rails; detaches when done.
  Sas approves before it is built.
