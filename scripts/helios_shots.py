"""Screenshot and check every Helios page, on a desktop and a phone screen.

    python scripts/helios_shots.py [--out DIR] [--only page] [--base-url URL --token T]

By default it starts a throwaway argusd from this checkout (a temp folder, a fresh database, no model, no phone,
nothing real), fills it with believable demo data, visits every page at 1440x900 and 412x915 (phone: mobile
browser, touch), saves OUT/<size>/<page>.png, writes OUT/report.md and OUT/index.html (a contact sheet) and stops
the server again, even on errors. The exit code is 1 when any check failed.

With --base-url it looks at a running Argus instead. That is read-only: every request that is not a GET is
blocked in the browser, so no button can change anything.

Checks per page and size: no console errors or uncaught errors, not blank, no sideways scroll on the phone, no
broken images, the bundled fonts loaded, and nothing fetched from outside the server (no font or icon CDNs).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "core"
APP_TSX = ROOT / "helios" / "src" / "App.tsx"

SIZES: dict[str, dict[str, Any]] = {
    "desktop": {"width": 1440, "height": 900},
    "phone": {"width": 412, "height": 915},
}
PHONE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/126.0.0.0 Mobile Safari/537.36")
MAIN = "main .page, .pmain2, .phone2.pm-on, .login"  # the part of the screen that holds the page itself
MIN_TEXT = 20  # fewer characters than this in the main area counts as blank
NEEDED_FONTS = ("Roboto Flex", "Material Symbols Rounded")  # bundled in helios/src/fonts; must have loaded
DEMO_PLUGIN = "downloads-organizer"  # a real plugin folder with rules, for the plugin and rules sub-views
DEMO_CHAT = "chat-demo"


@dataclass(frozen=True)
class Page:
    name: str  # file name of the shot
    hash: str  # the route after # ("" is the map, Helios's home)
    sizes: tuple[str, ...] = ("desktop", "phone")


# Every route Helios defines (App.tsx `parse`), once. tests/test_helios_shots.py fails when a route has no page here.
PAGES: tuple[Page, ...] = (
    Page("map", ""),
    Page("livemap", "livemap", ("phone",)),  # the phone's Map screen; the desktop's map is "map"
    Page("more", "more", ("phone",)),  # the phone's list of everything else
    Page("inbox", "inbox"),
    Page("notifications", "notifications"),
    Page("ari", "ari"),
    Page("ari-chat", f"ari/{DEMO_CHAT}"),
    Page("plugins", "plugins"),
    Page("plugin", f"plugins/{DEMO_PLUGIN}"),
    Page("rules", f"rules/{DEMO_PLUGIN}", ("desktop",)),  # the phone has no rules page
    Page("queue", "queue"),
    Page("runs", "runs"),
    Page("share", "share"),
    Page("transfers", "transfers"),
    Page("security", "security"),
    Page("power", "power"),
    Page("models", "models"),
    Page("logs", "logs"),
    Page("settings", "settings"),
    Page("voice", "voice"),
)


# ------------------------------------------------------------------ the route table, from the source

def app_routes(source: str) -> tuple[set[str], set[str]]:
    """The routes Helios knows, read from App.tsx's `parse`: (plain routes, routes with a / after a prefix)."""
    m = re.search(r"const parse = .*", source)
    if not m:
        raise ValueError("no route table (parse) in App.tsx")
    line = m.group(0)
    names = re.search(r"\[((?:\s*\"[a-z0-9]+\"\s*,?)+)\]", line)
    if not names:
        raise ValueError("no route list in App.tsx's parse")
    plain = set(re.findall(r"\"([a-z0-9]+)\"", names.group(1)))
    prefixes = set(re.findall(r"startsWith\(\"([a-z0-9]+)/\"\)", line))
    return plain, prefixes


def uncovered(pages: tuple[Page, ...], plain: set[str], prefixes: set[str]) -> list[str]:
    """Routes with no page to shoot (a new page was added to Helios and not here), and pages with no route."""
    hashes = [p.hash for p in pages]
    out = [f"route {r!r} has no page" for r in sorted(plain) if r not in hashes]
    out += [f"routes {r}/... have no page" for r in sorted(prefixes) if not any(h.startswith(f"{r}/") for h in hashes)]
    for p in pages:
        root = p.hash.split("/")[0]
        if p.hash and p.hash not in plain and not (("/" in p.hash) and root in prefixes):
            out.append(f"page {p.name!r} goes to #{p.hash}, which is not a route")
    return out


# ------------------------------------------------------------------ the rules for one page

FONT_CDN = re.compile(r"fonts\.(googleapis|gstatic)|cdnjs|jsdelivr|unpkg|fontawesome|use\.typekit|bootstrapcdn", re.I)


def judge(m: dict[str, Any], size: str) -> list[str]:
    """What is wrong with one page at one size, from what the browser measured. Empty means fine."""
    out: list[str] = []
    if not m.get("main_found", True):
        out.append("the page never showed its main area")
    for e in m.get("console_errors", []):
        out.append(f"console error: {e}")
    for e in m.get("page_errors", []):
        out.append(f"uncaught error: {e}")
    if m.get("main_found", True) and m.get("text_len", 0) < MIN_TEXT:
        out.append(f"blank: {m.get('text_len', 0)} characters of text in the main area")
    if size == "phone" and m.get("scroll_w", 0) > m.get("client_w", 0) + 1:
        out.append(f"sideways scroll: content is {m['scroll_w']}px wide on a {m['client_w']}px screen"
                   + (f" ({m['wide_by']})" if m.get("wide_by") else ""))
    for src in m.get("broken_images", []):
        out.append(f"broken image: {src}")
    for url in m.get("remote_requests", []):
        out.append(("remote font or icon request: " if FONT_CDN.search(url) else "request outside this server: ") + url)
    fonts = m.get("fonts", {})
    for fam in NEEDED_FONTS:
        if "loaded" not in fonts.get(fam, []):
            out.append(f"font {fam} was not loaded from the bundle ({', '.join(fonts.get(fam, [])) or 'not used'})")
    return out


def remote(url: str, origin: str) -> bool:
    """A request to somewhere other than the server being looked at (data:, blob: and about: are local)."""
    if url.startswith(("data:", "blob:", "about:")):
        return False
    return urlparse(url).netloc != urlparse(origin).netloc  # http and ws of one server are one place


# ------------------------------------------------------------------ the report and the contact sheet

def report_md(results: list[dict[str, Any]], notes: list[str] | None = None) -> str:
    """OUT/report.md: one row per page and size."""
    bad = sum(1 for r in results if not r["ok"])
    lines = ["# Helios page check", "",
             f"{len(results)} shots, {len(results) - bad} fine, {bad} with problems.", ""]
    for n in notes or []:
        lines.append(f"- {n}")
    if notes:
        lines.append("")
    lines += ["| Page | Size | OK | Problems |", "| --- | --- | --- | --- |"]
    for r in results:
        probs = "; ".join(p.replace("|", "\\|") for p in r["problems"]) or ""
        lines.append(f"| {r['page']} | {r['size']} | {'yes' if r['ok'] else 'no'} | {probs} |")
    return "\n".join(lines) + "\n"


SHEET_CSS = """
body { margin: 0; padding: 24px; background: #0b0b0e; color: #e2e2e9; font: 15px/1.45 system-ui, sans-serif; }
h1 { font-size: 24px; font-weight: 500; margin: 0 0 4px; }
h2 { font-size: 18px; font-weight: 500; margin: 32px 0 12px; }
p.sum { color: #9c9ea9; margin: 0 0 8px; }
.row { display: flex; flex-wrap: wrap; gap: 16px; align-items: flex-start; }
figure { margin: 0; padding: 12px; background: #141416; border-radius: 20px; }
figure.bad { background: #3a1d1b; }
figure img { display: block; border-radius: 12px; max-width: 100%; height: auto; }
figure.desktop { width: 560px; } figure.phone { width: 220px; }
figcaption { margin-top: 8px; font-size: 13px; }
.ok { color: #7fd99a; } .no { color: #ffb4ab; }
ul { margin: 6px 0 0; padding-left: 18px; color: #ffb4ab; font-size: 13px; }
"""


def contact_sheet(results: list[dict[str, Any]]) -> str:
    """OUT/index.html: every screenshot, each page's desktop and phone side by side, problems under each."""
    bad = sum(1 for r in results if not r["ok"])
    pages: dict[str, list[dict[str, Any]]] = {}
    for r in results:
        pages.setdefault(r["page"], []).append(r)
    out = ["<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Helios page check</title>",
           f"<style>{SHEET_CSS}</style></head><body><h1>Helios page check</h1>",
           f"<p class=\"sum\">{len(results)} shots, {bad} with problems.</p>"]
    for name, rs in pages.items():
        out.append(f"<h2>{html.escape(name)}</h2><div class=\"row\">")
        for r in rs:
            probs = "".join(f"<li>{html.escape(p)}</li>" for p in r["problems"])
            shot = html.escape(r["shot"])
            out.append(
                f"<figure class=\"{r['size']}{'' if r['ok'] else ' bad'}\">"
                f"<a href=\"{shot}\"><img src=\"{shot}\" alt=\"{html.escape(name)}, {r['size']}\" loading=\"lazy\"></a>"
                f"<figcaption>{r['size']}: <span class=\"{'ok' if r['ok'] else 'no'}\">"
                f"{'fine' if r['ok'] else 'problems'}</span>"
                f"{'<ul>' + probs + '</ul>' if probs else ''}</figcaption></figure>")
        out.append("</div>")
    out.append("</body></html>")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ the throwaway argusd

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def demo_yaml(port: int) -> str:
    """argus.yaml for the throwaway server: nothing that talks to the world or runs on the clock."""
    return (
        "instance:\n  name: helios-shots\n  host: pc\n"
        f"server:\n  host: 127.0.0.1\n  port: {port}\n"
        "database:\n  path: data/argus.db\n"
        "logging:\n  file: null\n"
        f"plugins:\n  dirs: [\"{(ROOT / 'plugins').as_posix()}\"]\n  live: []\n"
        "brief: {enabled: false, greet_on_login: false}\n"
        "summary: {enabled: false}\nbackup: {enabled: false}\nguidance: {enabled: false}\n"
        "ari_health: {enabled: false}\neyes: {enabled: false}\n"
    )


def serve(config: str) -> int:
    """`--serve CONFIG` (the throwaway server itself): argusd without the clock-driven extras."""
    import uvicorn

    import argus.context
    from argus.api import create_app
    from argus.config import load_config
    from argus.context import Argus

    async def nothing(self):
        return None

    argus.context.brief_due = lambda *a, **k: None  # type: ignore[attr-defined]
    Argus.backup_tick = nothing  # type: ignore[method-assign,assignment]
    cfg = load_config(config)
    a = Argus(cfg).open()
    uvicorn.Server(uvicorn.Config(create_app(a), host="127.0.0.1", port=cfg.server.port, log_config=None,
                                  access_log=False, ws="websockets-sansio")).run()
    return 0


def kill_tree(proc: subprocess.Popen) -> None:
    """Stop the server and anything it started."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()


class Throwaway:
    """A temp folder and an argusd on a free local port; always stopped by `stop` (or the with block)."""

    def __init__(self) -> None:
        self.dir = tempfile.TemporaryDirectory(prefix="helios-shots-")
        self.path = Path(self.dir.name)
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.proc: subprocess.Popen | None = None
        self.config = self.path / "argus.yaml"

    def prepare(self) -> None:
        (self.path / "data").mkdir()
        self.config.write_text(demo_yaml(self.port), encoding="utf-8")
        seed_database(self.config)

    def start(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(CORE), "ARGUS_NO_OVERLAY": "1", "PYTHONIOENCODING": "utf-8"}
        env.pop("ARGUS_WORKER_TOKEN", None)
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve", str(self.config)],
                                     cwd=self.path, env=env, creationflags=flags,
                                     stdout=subprocess.DEVNULL, stderr=(self.path / "server.err").open("wb"))
        end = time.monotonic() + 60
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                why = (self.path / "server.err").read_text(errors="replace")[-800:]
                raise RuntimeError("the throwaway argusd stopped: " + why)
            try:
                with urllib.request.urlopen(f"{self.url}/health", timeout=2) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                time.sleep(0.3)
        raise RuntimeError("the throwaway argusd did not answer in 60 seconds")

    def stop(self) -> None:
        if self.proc is not None:
            kill_tree(self.proc)
        try:
            self.dir.cleanup()
        except OSError:
            pass  # a file still held by the dying process; it is in the temp folder anyway

    def __enter__(self) -> Throwaway:
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()


# ------------------------------------------------------------------ demo data

SECURITY_REPORT = {
    "v": "sentry.report.v1", "machine": "SasPC", "os": "windows", "at": time.time(), "sentry": "0.1.0",
    "interfaces": [{"name": "Ethernet", "addrs": ["192.168.8.192"], "kind": "lan"}],
    "listening": [{"proto": "tcp", "addr": "0.0.0.0", "port": 3389, "pid": 1, "program": "svchost",
                   "path": "", "user": "SYSTEM"},
                  {"proto": "tcp", "addr": "127.0.0.1", "port": 8600, "pid": 4, "program": "python",
                   "path": "", "user": "Sas"}],
    "connections": [], "firewall": {"enabled": True, "profiles": {"public": True}, "source": "netsh"},
    "errors": [],
}

FACTS = ["My sister's birthday is on 14 March", "The router is in the hall cupboard",
         "I prefer tea in the afternoon", "Calypso is the laptop that runs Argus"]
CHAT = [("you", "What is on my plate today?"),
        ("ari", "You have two bills waiting for you in the Inbox and one plugin that needs a look."),
        ("you", "Remember that the router is in the hall cupboard."),
        ("ari", "Kept. The router is in the hall cupboard.")]


def seed_database(config: Path) -> None:
    """Before the server starts: what Ari remembers and one conversation, through Argus's own code."""
    sys.path.insert(0, str(CORE))
    from argus.ari import ari as ari_mod
    from argus.config import load_config
    from argus.context import Argus

    a = Argus(load_config(config)).open()
    try:
        def put(c):
            for f in FACTS:
                ari_mod.remember(c, f)
            for role, text in CHAT:
                ari_mod.add_turn(c, DEMO_CHAT, role, text)

        a.store.write_sync(put)
    finally:
        a.store.close()


def seed_jobs(url: str) -> list[str]:
    """After the server is up: workers, jobs (done, failed, retrying, waiting for you, queued) and a security report.
    Each step is separate; what could not be made is returned as notes instead of stopping the run."""
    sys.path.insert(0, str(CORE))
    import argus.worker.demo  # noqa: F401 - registers the demo workflows
    from argus.worker import ArgusClient, Worker

    notes: list[str] = []
    cl = ArgusClient(url, None, retry_delays=(0.2, 0.5))

    def step(what: str, fn) -> None:
        try:
            fn()
        except Exception as e:  # a demo that can't be made is a note, never a failed run
            notes.append(f"demo data skipped ({what}): {e}")

    w = Worker(cl, "pc-worker", host="pc", watch_folders=False)
    step("workers", lambda: (w.register(), cl.post("/workers/register", {"id": "calypso", "host": "calypso",
                                                                         "capabilities": [], "version": "dev"})))

    def job(workflow: str, inp: dict) -> None:
        cl.post("/jobs", {"plugin": "demo", "workflow": workflow, "input": inp})

    def run_all() -> None:
        job("echo", {"text": "good morning from the demo plugin"})
        job("echo", {"text": "a second small job"})
        job("sleep", {"seconds": 0.1, "steps": 3})
        job("fail", {"permanent": True})
        job("fail", {})
        job("approval", {"vendor": "CEB", "amount": "4,250.00", "due": "2026-12-20"})
        job("approval", {"vendor": "Dialog", "amount": "1,890.50", "due": "2026-12-24"})
        job("batch", {"count": 4})
        for _ in range(12):
            if not w.run_once(wait=0.5):
                break

    step("jobs", run_all)
    step("queued jobs", lambda: [job("sleep", {"seconds": 5, "steps": 3}) for _ in range(3)])
    step("security report", lambda: cl.post("/security/reports", {"worker": "pc", "report": SECURITY_REPORT}))
    return notes


# ------------------------------------------------------------------ the browser run

MEASURE_JS = """
async (sel) => {
  try { await document.fonts.ready; } catch (e) {}
  const main = document.querySelector(sel);
  const fonts = {};
  document.fonts.forEach((f) => {
    const k = f.family.replace(/["']/g, '');
    (fonts[k] = fonts[k] || []).push(f.status);
  });
  const de = document.documentElement;
  let scroll_w = Math.max(de.scrollWidth, document.body.scrollWidth), wide_by = '';
  if (main && main.scrollWidth > scroll_w) scroll_w = main.scrollWidth;
  if (scroll_w > de.clientWidth + 1) {
    let w = 0;
    for (const el of document.querySelectorAll('body *')) {
      const r = el.getBoundingClientRect();
      if (r.right > w + 0.5 && r.width > 0 && getComputedStyle(el).position !== 'fixed') {
        w = r.right;
        const c = typeof el.className === 'string' ? el.className.trim().split(/\\s+/)[0] : '';
        wide_by = el.tagName.toLowerCase() + (c ? '.' + c : '');
      }
    }
  }
  const imgs = [...document.images].filter((i) => i.complete && i.naturalWidth === 0 && i.currentSrc)
    .map((i) => i.currentSrc.slice(0, 120));
  return { main_found: !!main, text_len: main ? (main.innerText || '').replace(/\\s+/g, ' ').trim().length : 0,
           scroll_w, client_w: de.clientWidth, wide_by, broken_images: imgs, fonts };
}
"""


def installed_chromium() -> list[Path]:
    """Full Chromium builds already in Playwright's folder, newest first."""
    base = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or Path(os.environ.get("LOCALAPPDATA", "~")).expanduser()
                / "ms-playwright")
    exe = "chrome.exe" if os.name == "nt" else "chrome"
    found = [p for d in base.glob("chromium-*") for p in d.glob(f"chrome-*/{exe}")]
    return sorted(found, key=lambda p: int(re.search(r"chromium-(\d+)", str(p)).group(1)), reverse=True)  # type: ignore[union-attr]


def launch_chromium(pw: Any) -> Any:
    """Playwright's own Chromium, or else the newest one already installed (this installs nothing)."""
    try:
        return pw.chromium.launch()
    except Exception as first:
        for exe in installed_chromium():
            try:
                return pw.chromium.launch(executable_path=str(exe))
            except Exception:
                continue
        raise first


def only_get(route: Any) -> None:
    """Looking at a real Argus: a request that is not a read never leaves the browser."""
    if route.request.method in ("GET", "HEAD", "OPTIONS"):
        route.continue_()
    else:
        route.abort()


def shoot(base: str, out: Path, pages: tuple[Page, ...], token: str | None, read_only: bool) -> list[dict[str, Any]]:
    from playwright.sync_api import sync_playwright

    origin = base.rstrip("/")
    results: list[dict[str, Any]] = []
    with sync_playwright() as pw:
        browser = launch_chromium(pw)
        try:
            for size, dims in SIZES.items():
                opts: dict[str, Any] = {"viewport": dims, "device_scale_factor": 1}
                if size == "phone":
                    opts.update(is_mobile=True, has_touch=True, user_agent=PHONE_UA)
                ctx = browser.new_context(**opts)
                if token:
                    ctx.add_init_script(
                        f"try {{ localStorage.setItem('helios.token', {json.dumps(token)}); }} catch (e) {{}}")
                if read_only:  # looking at a real Argus: nothing but GET gets through
                    ctx.route("**/*", only_get)
                (out / size).mkdir(parents=True, exist_ok=True)
                for p in pages:
                    if size not in p.sizes:
                        continue
                    results.append(one(ctx, origin, out, size, p))
                ctx.close()
        finally:
            browser.close()
    return results


def one(ctx: Any, origin: str, out: Path, size: str, p: Page) -> dict[str, Any]:
    page = ctx.new_page()
    console: list[str] = []
    errors: list[str] = []
    outside: list[str] = []

    def on_console(m: Any) -> None:
        if m.type == "error":
            url = (m.location or {}).get("url", "")
            console.append(m.text[:200] + (f" ({url[:120]})" if url else ""))

    page.on("console", on_console)
    page.on("pageerror", lambda e: errors.append(str(e)[:300]))
    page.on("request", lambda r: outside.append(r.url[:200]) if remote(r.url, origin) else None)
    metrics: dict[str, Any] = {}
    try:
        page.goto(f"{origin}/helios/" + (f"#{p.hash}" if p.hash else ""), wait_until="load", timeout=30000)
        try:
            page.wait_for_selector(MAIN, timeout=15000)
        except Exception:
            pass
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass  # live pages keep polling; a short fixed settle below covers that
        try:
            page.wait_for_selector(".skel", state="detached", timeout=8000)
        except Exception:
            pass
        page.wait_for_timeout(1200)  # count-ups and the first live data
        metrics = page.evaluate(MEASURE_JS, MAIN)
    except Exception as e:
        errors.append(f"could not load the page: {str(e)[:200]}")
        metrics = {"main_found": False}
    shot = f"{size}/{p.name}.png"
    try:
        page.screenshot(path=str(out / shot))
    except Exception as e:
        errors.append(f"no screenshot: {str(e)[:150]}")
    page.close()
    metrics.update(console_errors=sorted(set(console)), page_errors=errors, remote_requests=sorted(set(outside)))
    problems = judge(metrics, size)
    return {"page": p.name, "size": size, "ok": not problems, "problems": problems, "shot": shot}


# ------------------------------------------------------------------ main

def pick(only: str | None) -> tuple[Page, ...]:
    if not only:
        return PAGES
    chosen = tuple(p for p in PAGES if p.name == only)
    if not chosen:
        raise SystemExit(f"no page {only!r}; pages are: {', '.join(p.name for p in PAGES)}")
    return chosen


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Screenshot and check every Helios page.")
    ap.add_argument("--out", help="folder for the shots and the report (default: a new folder in the temp folder)")
    ap.add_argument("--only", help="one page by name (see PAGES)")
    ap.add_argument("--base-url", help="look at a running Argus instead of a throwaway one (read-only)")
    ap.add_argument("--token", help="with --base-url: the Argus token, when it has one")
    ap.add_argument("--serve", metavar="CONFIG", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.serve:
        return serve(args.serve)
    pages = pick(args.only)
    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="helios-shots-out-"))
    out.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []
    if args.base_url:
        results = shoot(args.base_url, out, pages, args.token, read_only=True)
        notes.append(f"Looked at {args.base_url} (read-only: nothing but GET was allowed).")
    else:
        srv = Throwaway()
        try:
            srv.prepare()
            srv.start()
            notes += seed_jobs(srv.url)
            notes.append("A throwaway argusd with demo data, stopped afterwards.")
            results = shoot(srv.url, out, pages, None, read_only=False)
        finally:
            srv.stop()
    (out / "report.md").write_text(report_md(results, notes), encoding="utf-8")
    (out / "index.html").write_text(contact_sheet(results), encoding="utf-8")
    bad = [r for r in results if not r["ok"]]
    print(f"{len(results)} shots in {out}: {len(results) - len(bad)} fine, {len(bad)} with problems")
    for r in bad:
        print(f"  {r['page']} ({r['size']}): " + "; ".join(r["problems"]))
    print(f"report: {out / 'report.md'}\ncontact sheet: {out / 'index.html'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
