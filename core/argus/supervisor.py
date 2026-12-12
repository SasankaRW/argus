"""Keeps argusd and the PC worker running, and restarts them on new code (`dev.ps1 up` starts this).

    python -m argus.supervisor [--interval 60] [--no-worker]

- Starts argusd, then the worker (caps desktop, gpu), in the background; their output goes to logs/.
- A process that exits is started again (waiting longer each time it keeps failing).
- Every `--interval` seconds it checks the checked-out commit (`git rev-parse HEAD`). When it changed (a merged pull
  request was pulled), it waits until no job is running (at most 30 minutes), updates the Python packages if
  pyproject.toml changed, and restarts both. Its own log is logs/supervisor.log (Helios > Logs).
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import logging
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from .config import ConfigError, parse_env_file
from .exitcodes import EXIT_RESTART
from .logs import setup_logging

log = logging.getLogger("argus.supervisor")

# load_config raises ConfigError for anything wrong with the file (unreadable YAML, bad values, missing secrets);
# OSError and ValueError are the file read itself.
_CONFIG_ERRORS = (ConfigError, OSError, ValueError)
# A call to our own Argus / Ollama: the connection, a body that isn't JSON, a response cut short.
_HTTP_ERRORS = (OSError, ValueError, http.client.HTTPException)
ROOT = Path.cwd()
WIN = os.name == "nt"


def head() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=20).stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def head_subject() -> str | None:
    """The first line of the commit message at HEAD (what /deploy shows next to the running commit)."""
    try:
        return subprocess.run(["git", "log", "-1", "--format=%s"], cwd=ROOT, capture_output=True, text=True,
                              timeout=20).stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def deps_hash() -> str:
    p = ROOT / "pyproject.toml"
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""


def marker_path() -> Path:
    """argusd's "running" marker: removed after a stop we asked for, so it isn't taken for a power cut."""
    try:
        from .config import load_config

        return load_config(ROOT / "argus.yaml").db_path.parent / "argus.running"
    except _CONFIG_ERRORS:
        return ROOT / "data" / "argus.running"


def ari_on(what: str) -> bool:
    """ari.listen / ari.popup in argus.yaml."""
    try:
        from .config import load_config

        return bool(getattr(load_config(ROOT / "argus.yaml").ari, what))
    except _CONFIG_ERRORS:
        return False


def load_ari():
    from .config import load_config

    return load_config(ROOT / "argus.yaml").ari


def expressive_on() -> bool:
    """Ari's voice: its Python environment exists."""
    try:
        a = load_ari()
        return (ROOT / a.expressive_python).exists()
    except _CONFIG_ERRORS:
        return False


def port_of(url: str) -> int:
    from urllib.parse import urlparse

    return urlparse(url).port or 8611


def listen_on() -> bool:
    return ari_on("listen")


def workstation_where() -> str:
    """ari.workstation in argus.yaml: "desktop" (a virtual desktop) or "child" (Ari's own Windows session)."""
    try:
        from .config import load_config

        return str(load_config(ROOT / "argus.yaml").ari.workstation)
    except _CONFIG_ERRORS:
        return "desktop"


EYES_STOP = "logs/eyes.stop"  # the eyes end between frames when this appears (Child.stop)


def eyes_on() -> bool:
    """eyes.enabled in argus.yaml: the robot eyes on the cooler's screen."""
    try:
        from .config import load_config

        return bool(load_config(ROOT / "argus.yaml").eyes.enabled)
    except _CONFIG_ERRORS:
        return False




class Child:
    def __init__(self, name: str, args: list[str], marker: Path | None = None, stop_file: Path | None = None):
        self.name, self.args, self.marker = name, args, marker
        self.stop_file = stop_file  # asks it to end by itself first (the eyes: never cut a frame in half)
        self.proc: subprocess.Popen | None = None
        self.fails = 0
        self.next_start = 0.0
        self.held = False  # game mode: stopped on purpose, not started again until it ends

    def start(self) -> None:
        logs = ROOT / "logs"
        logs.mkdir(exist_ok=True)
        out = open(logs / f"{self.name}.out", "w")  # noqa: SIM115 - handed to the child
        err = open(logs / f"{self.name}-crash.log", "w")  # noqa: SIM115
        flags = subprocess.CREATE_NO_WINDOW if WIN else 0  # type: ignore[attr-defined]
        try:
            # "exe:<path>" first: another Python (the expressive voice's own environment)
            argv = ([str(ROOT / self.args[0][4:]), *self.args[1:]] if self.args and self.args[0].startswith("exe:")
                    else [sys.executable, *self.args])
            self.proc = subprocess.Popen(argv, cwd=ROOT, stdout=out, stderr=err, creationflags=flags,
                                         env={**os.environ, "ARGUS_SUPERVISED": "1"})  # a worker may restart itself
        finally:  # the child has its own handles now
            out.close()
            err.close()
        self.started = time.monotonic()
        log.info("started", extra={"proc": self.name, "pid": self.proc.pid})

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self, timeout: float = 15) -> None:
        if not self.alive():
            return
        assert self.proc is not None
        if self.stop_file is not None:
            try:
                self.stop_file.parent.mkdir(parents=True, exist_ok=True)
                self.stop_file.touch()
                self.proc.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                pass
            self.stop_file.unlink(missing_ok=True)
        if not self.alive():  # it ended by itself
            if self.marker is not None:
                self.marker.unlink(missing_ok=True)
            log.info("stopped", extra={"proc": self.name})
            return
        if WIN:  # the whole tree (a claude.cmd -> node child, for example)
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
        else:
            self.proc.terminate()
        try:
            self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        if self.marker is not None:  # we stopped it on purpose (Windows can only kill it outright)
            self.marker.unlink(missing_ok=True)
        log.info("stopped", extra={"proc": self.name})

    def check(self) -> None:
        """Start again if it exited: 5 s, then longer while it keeps failing fast (at most 5 minutes)."""
        if self.held:
            return
        if self.alive() or time.monotonic() < self.next_start:
            return
        if self.proc is not None:
            code = self.proc.returncode
            if code == EXIT_RESTART:  # it asked for a fresh start (a worker giving the GPU back for game mode)
                log.info("restarting at once, as it asked", extra={"proc": self.name})
                self.fails, self.next_start, self.proc = 0, 0.0, None
                self.start()
                return
            quick = time.monotonic() - self.started < 60
            self.fails = self.fails + 1 if quick else 0
            wait = min(300, 5 * 2 ** min(self.fails, 6))
            log.warning("exited; starting again", extra={"proc": self.name, "code": code, "in_seconds": wait})
            self.next_start = time.monotonic() + wait
            self.proc = None
            return
        self.start()


class OllamaKeeper:
    """The PC's supervisor keeps Ollama answering: Ari's local models live there, and without it every reply
    falls back to Claude (slow). Started with `ollama serve` only after two missed checks, at most every 5 min,
    and only for an Ollama on this machine."""

    def __init__(self, url: str, start: Any = None, up: Any = None, clock: Any = time.monotonic,
                 paused: Any = None):
        self.url, self.clock = url.rstrip("/"), clock
        self.start = start or self._start
        self.up = up or self._up
        self.paused = paused or (lambda: False)  # game mode: Ollama is stopped on purpose, leave it
        self.misses, self.started_at = 0, -1e9

    def local(self) -> bool:
        import urllib.parse

        return (urllib.parse.urlsplit(self.url).hostname or "") in ("127.0.0.1", "localhost", "::1")

    def _up(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/api/tags", timeout=3) as r:  # noqa: S310 - our own Ollama
                return r.status == 200
        except _HTTP_ERRORS:  # not answering
            return False

    def _start(self) -> bool:
        import shutil

        exe = shutil.which("ollama")
        if not exe:
            log.warning("Ollama isn't answering and isn't installed here (winget install Ollama.Ollama)")
            return False
        out = open(ROOT / "logs" / "ollama.out", "ab")  # noqa: SIM115 - handed to the child
        flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS) if WIN else 0  # type: ignore[attr-defined]
        subprocess.Popen([exe, "serve"], stdout=out, stderr=subprocess.STDOUT, creationflags=flags)  # noqa: S603
        return True

    def check(self) -> None:
        if not self.local():
            return
        if self.paused():
            self.misses = 0
            return
        if self.up():
            self.misses = 0
            return
        self.misses += 1
        if self.misses >= 2 and self.clock() - self.started_at > 300:
            self.started_at = self.clock()
            if self.start():
                log.warning("Ollama wasn't answering: started it", extra={"url": self.url})


def busy(url: str, token: str | None) -> bool:
    """True while a job is running (so a restart waits). Unknown counts as not busy."""
    req = urllib.request.Request(url + "/queue")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return bool(json.loads(r.read())["running"])
    except (*_HTTP_ERRORS, KeyError, TypeError):
        return False


def api_call(url: str, token: str | None, path: str, body: dict | None = None) -> dict | None:
    """argusd, from the supervisor: GET (no body) or POST. None when it can't be reached."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url.rstrip("/") + path, data=data, method="POST" if data else "GET",
                                 headers={"Content-Type": "application/json"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310 - our own Argus
            return json.loads(r.read() or b"{}")
    except _HTTP_ERRORS:  # restarting or out of reach
        return None


def game_watch(url: str, token: str | None, children: list[Child]) -> Any:
    """Game mode on the PC you sit at (game.py): only where "Hey Ari" or Ari's voice run."""
    if not any(c.name in ("ari-listen", "ari-voice") for c in children):
        return None
    from . import busy as busy_mod
    from .game import GameWatch, gpu_users, ollama_start, ollama_stop, ollama_unload

    try:
        from .config import load_config

        cfg = load_config(ROOT / "argus.yaml")
        ollama, a = os.environ.get("ARGUS_OLLAMA_URL") or cfg.ollama.url, cfg.ari
    except (*_CONFIG_ERRORS, AttributeError) as e:
        log.info("no game mode here", extra={"error": str(e)[:120]})
        return None
    return GameWatch(lambda: api_call(url, token, "/ari/game"), lambda b: api_call(url, token, "/ari/game", b),
                     children, look=lambda: busy_mod.now(tuple(a.call_apps or ())),
                     unload=lambda: ollama_unload(ollama), on_after=a.game_on_after_s, off_after=a.game_off_after_s,
                     stop_ollama=ollama_stop if a.game_mode_stop_ollama else None,
                     start_ollama=(lambda: ollama_start(ollama)) if a.game_mode_stop_ollama else None,
                     users=gpu_users)


LOCK_PORTS = {"main": 8617, "desk": 8618, "child": 8616}  # one supervisor per mode on a machine


def heat_guard(url: str, token: str | None, cfg: Any) -> Any:
    """The PC's heat guard (power.heat_guard; on with its defaults when there is no argus.yaml here)."""
    from .devices import heat_guard as hg

    settings = hg.GuardSettings.from_config(getattr(getattr(cfg, "power", None), "heat_guard", None))
    if settings.mode == "off":
        return None
    log.info("heat guard on", extra={"mode": settings.mode, "watch_minutes": settings.watch_minutes})
    return hg.HeatGuard(settings, hg.SystemSensors(DESK_INPUT), lambda body: api_call(url, token, "/power/heat", body),
                        hg.shut_down_now, boot_time=hg.boot_time(),
                        kept=lambda: bool((api_call(url, token, "/power/heat") or {}).get("keep")))


def laptop_waker(url: str, cfg: Any) -> Any:
    """The PC's boot-time wake for the laptop (power.wake_laptop_at_boot): only when Argus is somewhere else (this
    supervisor has no argusd of its own) and argus.yaml names the laptop's cards; nothing without a config."""
    from .devices import wake_laptop as wl

    pw = getattr(cfg, "power", None)
    macs = list(getattr(pw, "laptop_macs", None) or [])
    if not pw or not macs or not getattr(pw, "wake_laptop_at_boot", False):
        return None
    log.info("will wake the laptop if Argus doesn't answer", extra={"macs": macs})
    return wl.LaptopWaker(lambda: api_call(url, None, "/version") is not None,
                          lambda: wl.wake_laptop(macs, pw.laptop_ip, pw.wol_port, pw.wol_broadcast))


DESK_INPUT = ROOT / "logs" / "desk-input.json"  # the desk supervisor's "idle for N s", for the heat guard


def desk_input_tick() -> None:
    """In your session: say how long you've been away from the keyboard (the boot-time heat guard can't see it)."""
    from .devices import heat_guard as hg

    try:
        DESK_INPUT.parent.mkdir(parents=True, exist_ok=True)
        hg.write_desk_input(DESK_INPUT, hg.user_idle_seconds(), time.time())
    except OSError as e:
        log.info("could not write the desk input file", extra={"error": str(e)[:120]})


def only_one(port: int):
    """Hold a local port for as long as this supervisor runs; None when another one already holds it."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name == "nt":
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # type: ignore[attr-defined]
    try:
        s.bind(("127.0.0.1", port))
        s.listen(1)
    except OSError:
        s.close()
        return None
    return s


def plan(args: argparse.Namespace) -> list[tuple[str, list[str]]]:
    """Which processes this supervisor keeps running, from its flags and argus.yaml's ari.listen / ari.popup.

    "Hey Ari" and the island belong to the PC you sit at: the machine with a worker in your session. They talk to
    Argus over ARGUS_URL, so they stay on the PC when Argus itself moves to the laptop."""
    host = (socket.gethostname() or "pc").lower()  # as the boot-time worker names itself: worker-<host>
    if getattr(args, "child", False):  # inside Ari's child session: only the Workstation's own worker
        return [("workstation", ["-m", "argus.worker.cli", "--cap", "workstation", "--cap", "childsession", "--id",
                                 f"workstation-{host}", "--no-demo", "--log-file", "logs/workstation.log"])]
    if args.desk_only:  # at logon on the PC after the move; the boot-time worker (--no-session) does the GPU work
        # desktop + session: the PC tools (open apps, volume, windows, keys, the screen) need both; with "session"
        # alone no worker could take them and Ari waited on them for ever. "workstation": Ari's Workstation as a
        # virtual desktop here (argusd prefers the child session's worker while it is online)
        out = [("desktop", ["-m", "argus.worker.cli", "--cap", "desktop", "--cap", "session", "--cap", "workstation",
                            "--id", f"desktop-{host}", "--log-file", "logs/desktop.log"])]
        desk = True
    else:
        out = [] if args.no_argusd else [("argusd", ["-m", "argus"])]
        desk = not args.no_worker and not args.no_session
    if desk and listen_on():  # "Hey Ari" on this PC's microphone
        out.append(("ari-listen", ["-m", "argus.ari.ari_listen", "--log-file", "logs/ari.log"]))
    if desk and expressive_on():  # Ari's expressive voice (Chatterbox, in its own Python environment)
        a = load_ari()
        out.append(("ari-voice", [f"exe:{a.expressive_python}", "core/argus/voice/voice_server.py", "--model",
                                  a.expressive_model, "--port", str(port_of(a.expressive_url)), "--warm",
                                  *(["--clip", a.voice_clip] if a.voice_clip else []),
                                  *(["--host", "0.0.0.0"] if a.expressive_share else [])]))  # noqa: S104
    if desk and ari_on("popup"):  # Ari's island at the top of the screen
        out.append(("ari-popup", ["-m", "argus.ari.ari_popup"]))
    if desk and workstation_where() == "child":  # the window that holds Ari's child session (its own worker in there)
        out.append(("workstation-host", ["-m", "argus.child_session", "host"]))
    if desk and eyes_on():  # the robot eyes on the cooler's screen (tiny: plain Python and pyusb)
        out.append(("eyes", ["-m", "argus.devices.eyes", "run", "--log-file", "logs/eyes.log",
                             "--stop-file", EYES_STOP]))
    if not args.no_worker and not args.desk_only:
        caps = ["--cap", "desktop", "--cap", "gpu"] + ([] if args.no_session else ["--cap", "session", "--cap",
                                                                                 "workstation"])
        out.append(("worker", ["-m", "argus.worker.cli", *caps, "--log-file", "logs/worker.log"]))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="argus-supervisor")
    p.add_argument("--interval", type=float, default=60, help="seconds between checks for new code")
    # ARGUS_URL first: on the PC after the move Argus is on the laptop (pc-worker.ps1 sets it), and the
    # supervisor's own calls (game mode, "is a job running?") must go there, not to a 127.0.0.1 nobody answers
    p.add_argument("--url", default=os.environ.get("ARGUS_URL") or "http://127.0.0.1:8600")
    p.add_argument("--no-worker", action="store_true", help="argusd only (the laptop, when the PC is the worker)")
    p.add_argument("--no-session", action="store_true",
                   help="the worker is not in your logged-in Windows session (started at boot): no PC-app tools")
    p.add_argument("--no-argusd", action="store_true",
                   help="the worker only (the PC after the move: set ARGUS_URL to the laptop, e.g. http://laptop:8600)")
    p.add_argument("--desk-only", action="store_true",
                   help="your logged-in session only (the PC after the move, started at logon): Ari's PC tools, "
                        "\"Hey Ari\" and the island; Argus and the GPU worker run elsewhere")
    p.add_argument("--child", action="store_true",
                   help="inside Ari's child session: only the Workstation's worker (found by itself at sign-in)")
    p.add_argument("--only-in-child", action="store_true",
                   help="the Startup-folder entry (scripts/workstation-setup.ps1): in Ari's child session run its "
                        "worker; in your own session do nothing")
    args = p.parse_args(argv)
    if not args.child and (args.only_in_child or args.desk_only or not args.no_session):
        from .child_session import in_child_session

        args.child = in_child_session()  # sign-in in the child session starts us there too: be its worker only
    if args.only_in_child and not args.child:
        return 0  # your own session: the desk supervisor (logon task) has it
    lock = only_one(LOCK_PORTS["child" if args.child else "desk" if args.desk_only else "main"])
    if lock is None:  # a second start (the task at boot and a manual start, `dev.ps1 up` twice): two workers
        print("argus-supervisor is already running here in this mode.", file=sys.stderr)
        return 0
    setup_logging("INFO", ROOT / "logs" / ("supervisor-child.log" if args.child else "supervisor-desk.log"
                                           if args.desk_only else "supervisor.log"))
    env = parse_env_file(ROOT / ".env")
    token = os.environ.get("ARGUS_WORKER_TOKEN") or env.get("ARGUS_WORKER_TOKEN")

    children = [Child(name, argv, marker_path() if name == "argusd" else None,
                      ROOT / EYES_STOP if name == "eyes" else None) for name, argv in plan(args)]
    commit, deps = head(), deps_hash()
    log.info("supervising", extra={"commit": (commit or "?")[:10], "processes": [c.name for c in children]})
    for c in children:
        c.check()
        time.sleep(2)  # argusd first
    changed_at: float | None = None
    last_look = time.monotonic()
    games = None if args.child else game_watch(args.url, token, children)
    game_at = 0.0
    desk_at = 0.0
    keeper = None
    guard = None
    waker = None
    if not args.desk_only and not args.no_worker and not args.child:  # the PC with the GPU worker: Ollama must be up
        cfg = None
        try:
            from .config import load_config

            cfg = load_config(ROOT / "argus.yaml")
            keeper = OllamaKeeper(os.environ.get("ARGUS_OLLAMA_URL") or cfg.ollama.url,
                                  paused=lambda: bool((api_call(args.url, token, "/ari/game") or {}).get("on")))
        except (*_CONFIG_ERRORS, AttributeError) as e:  # no config here: nothing to keep
            log.info("not watching Ollama", extra={"error": str(e)[:120]})
        guard = heat_guard(args.url, token, cfg)
        if args.no_argusd and cfg is not None:  # Argus is on the laptop: wake it if it's off
            waker = laptop_waker(args.url, cfg)
    try:
        while True:
            for c in children:
                try:
                    c.check()
                except OSError as e:  # could not start it: try again later
                    log.error("could not start", extra={"proc": c.name, "error": str(e)})
                    c.next_start = time.monotonic() + 60
            if games is not None and time.monotonic() - game_at >= 5:
                game_at = time.monotonic()
                try:
                    games.tick()
                except Exception as e:  # noqa: BLE001  # boundary: GameWatch probes GPUs and processes; never stop supervising for this
                    log.warning("game mode check failed", extra={"error": str(e)[:200]}, exc_info=True)
            if args.desk_only and time.monotonic() - desk_at >= 5:
                desk_at = time.monotonic()
                desk_input_tick()
            if guard is not None:
                try:
                    guard.tick()
                except Exception as e:  # noqa: BLE001  # boundary: a sensor hiccup must never stop supervising
                    log.warning("heat guard check failed", extra={"error": str(e)[:200]}, exc_info=True)
            if waker is not None:
                try:
                    waker.tick()
                except Exception as e:  # noqa: BLE001  # boundary: never stop supervising for this
                    log.warning("laptop wake check failed", extra={"error": str(e)[:200]}, exc_info=True)
                    waker = None
            if time.monotonic() - last_look >= args.interval:
                last_look = time.monotonic()
                if keeper is not None:
                    keeper.check()
                now_commit = head()
                if now_commit and commit and now_commit != commit:
                    changed_at = changed_at or time.monotonic()
                    waited = time.monotonic() - changed_at
                    if busy(args.url, token) and waited < 1800:
                        log.info("new code; waiting for running jobs", extra={"commit": now_commit[:10]})
                    else:
                        log.info("new code; restarting", extra={"from": commit[:10], "to": now_commit[:10]})
                        if deps_hash() != deps and not (args.desk_only or args.child):  # the boot one updates them
                            log.info("dependencies changed; updating packages")
                            try:
                                r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-e",
                                                    ".[dev,plugins]"], cwd=ROOT, capture_output=True, text=True,
                                                   timeout=900)
                                if r.returncode:
                                    log.error("package update failed", extra={"error": r.stderr[-500:]})
                            except (OSError, subprocess.SubprocessError) as e:
                                log.error("package update failed", extra={"error": str(e)})
                            deps = deps_hash()
                        for c in reversed(children):
                            c.stop()
                        for c in children:
                            c.fails, c.next_start, c.proc = 0, 0.0, None
                            try:
                                c.start()
                            except OSError as e:
                                log.error("could not start", extra={"proc": c.name, "error": str(e)})
                            time.sleep(2)
                        commit, changed_at = now_commit, None
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        for c in reversed(children):
            c.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
