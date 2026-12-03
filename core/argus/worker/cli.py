"""argus-worker: run a worker next to (or far from) argusd.

    argus-worker                                  demo plugin, http://127.0.0.1:8600
    argus-worker --url http://laptop:8600 --plugin myplugins.files --cap fs
    argus-worker --once                           run one job (if any) and exit
    argus-worker --cap desktop --cap gpu          the PC: runs desktop and GPU plugins

Capabilities come from --cap and ARGUS_WORKER_CAPS (comma separated, env or .env). Plugins from the plugins
folder are loaded from argusd's list when the worker has what they need.

The token comes from --token, $ARGUS_WORKER_TOKEN, or ARGUS_WORKER_TOKEN in ./.env.
Exit codes: 0 ok, 2 bad arguments or plugin import failed, 4 argus unreachable, 75 restart me (Helios asked: the
worker finished its job and left on purpose; the supervisor or systemd starts it again, docs/controls.md).
"""

from __future__ import annotations

import argparse
import importlib
import logging
import os
import signal
import sys
import threading
import time
from pathlib import Path

from .. import __version__
from ..config import parse_env_file
from ..exitcodes import EXIT_RESTART
from ..logs import setup_logging
from .client import ArgusClient, Unreachable
from .runner import Worker, fast_lane

log = logging.getLogger("argus.worker")


def register_patiently(worker, wait_s: float = 600, every_s: float = 15, sleep=time.sleep,
                       clock=time.monotonic) -> None:
    """Register, waiting while Argus can't be reached yet (at boot the PC can't resolve the laptop's Tailscale name
    for a minute or two): instead of exiting and being started again by the supervisor, try every `every_s`."""
    end = clock() + wait_s
    while True:
        try:
            worker.register()
            return
        except Unreachable as e:
            if clock() >= end:
                raise
            log.info("Argus isn't reachable yet; trying again shortly", extra={"error": str(e)[:160]})
            sleep(every_s)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="argus-worker", description="Argus worker")
    p.add_argument("--url", default=os.environ.get("ARGUS_URL", "http://127.0.0.1:8600"))
    p.add_argument("--token", default=None)
    p.add_argument("--id", default=os.environ.get("ARGUS_WORKER_ID"), help="worker id (default: worker-<host>)")
    p.add_argument("--plugin", action="append", default=[], help="python module with workflows (repeatable)")
    p.add_argument("--cap", action="append", default=[], help="extra capability, e.g. gpu (repeatable)")
    p.add_argument("--ollama-url", default=os.environ.get("ARGUS_OLLAMA_URL"),
                   help="Ollama address as this machine sees it (default: the one argusd hands out)")
    p.add_argument("--no-demo", action="store_true", help="do not load the built-in demo plugin")
    p.add_argument("--once", action="store_true", help="run at most one job, then exit")
    p.add_argument("--no-fast-lane", action="store_true",
                   help="no second loop for interactive jobs (Ari, Ask Argus); they then wait for the running job")
    p.add_argument("--log-level", default="INFO")
    p.add_argument("--log-file", default=os.environ.get("ARGUS_WORKER_LOG"),
                   help="also write JSON-lines logs here (rotated), e.g. logs/worker.log; Helios shows it")
    p.add_argument("--version", action="version", version=f"argus-worker {__version__}")
    args = p.parse_args(argv)

    setup_logging(args.log_level, Path(args.log_file) if args.log_file else None)
    token = args.token or os.environ.get("ARGUS_WORKER_TOKEN") or parse_env_file(Path(".env")).get(
        "ARGUS_WORKER_TOKEN")

    env = parse_env_file(Path(".env"))
    caps_env = os.environ.get("ARGUS_WORKER_CAPS") or env.get("ARGUS_WORKER_CAPS") or ""
    caps = sorted(set(args.cap) | {c.strip() for c in caps_env.split(",") if c.strip()})

    modules = ([] if args.no_demo else ["argus.worker.demo"]) + args.plugin
    for name in modules:
        try:
            importlib.import_module(name)
        except Exception as e:
            print(f"Could not load plugin {name}: {e}", file=sys.stderr)
            return 2

    worker = Worker(ArgusClient(args.url, token), args.id, capabilities=caps, ollama_url=args.ollama_url)

    presses = 0
    lane_thread: threading.Thread | None = None

    def on_signal(signum, frame):
        nonlocal presses
        presses += 1
        if presses > 1 or not worker.busy:
            raise KeyboardInterrupt
        log.info("stopping after the current job (press Ctrl+C again to stop now)")
        worker.stopping.set()

    signal.signal(signal.SIGINT, on_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, on_signal)

    try:
        if args.once:
            worker.register()
            worker.run_once(wait=0)
        else:
            register_patiently(worker)  # at boot Argus's name (Tailscale) takes a minute or two to resolve
            from .sentry_relay import start as start_sentry_relay

            start_sentry_relay(worker.client.post, args.id)  # this machine's argus-sentry report, every minute
            if not args.no_fast_lane:  # Ari and Ask Argus never wait behind a long job
                worker.register()
                lane = fast_lane(worker)
                lane_thread = threading.Thread(target=lane.run_forever, name="fast-lane", daemon=True)
                lane_thread.start()
            worker.run_forever()
            if worker.restart.is_set():  # Helios: Restart worker. Never in the middle of a job: wait for the other lane
                if lane_thread is not None:
                    lane_thread.join()
                log.info("worker restarting as asked", extra={"jobs": worker.jobs_done, "exit_code": EXIT_RESTART})
                for h in logging.getLogger().handlers:
                    h.flush()
                return EXIT_RESTART
    except Unreachable as e:
        print(f"Argus is not reachable at {args.url}: {e}", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        log.info("worker stopped" if not worker.busy else "stopped now; the running job will be retried")
        return 0
    log.info("worker stopped", extra={"jobs": worker.jobs_done})
    return 0


if __name__ == "__main__":
    sys.exit(main())
