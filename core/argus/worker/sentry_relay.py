"""The worker's side of Argus Sentry: every minute, ask this machine's argus-sentry for its report over the local
channel (a named pipe on Windows, a Unix socket on Linux; the sentry opens no network port) and post it to argusd
as this worker. No sentry installed: nothing is posted, and that is said once in the log.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import sys
import threading
from collections.abc import Callable
from typing import Any

log = logging.getLogger("argus.sentry")

PIPE = r"\\.\pipe\argus-sentry"
SOCKET = "/run/argus-sentry/sentry.sock"
EVERY = 60.0
MAX_REPORT = 8 * 1024 * 1024


def ask_sentry(request: dict, timeout: float = 20.0) -> dict:
    """One request line, one answer line, over the local channel. Raises OSError when there is no sentry."""
    line = (json.dumps(request) + "\n").encode()
    if sys.platform == "win32":
        with open(PIPE, "r+b", buffering=0) as pipe:  # noqa: PTH123 - a named pipe, not a file
            pipe.write(line)
            buf = b""
            while not buf.endswith(b"\n") and len(buf) < MAX_REPORT:
                chunk = pipe.read(65536)
                if not chunk:
                    break
                buf += chunk
    else:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(SOCKET)
            s.sendall(line)
            buf = b""
            while not buf.endswith(b"\n") and len(buf) < MAX_REPORT:
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
    return json.loads(buf.decode("utf-8", "replace") or "{}")


class SentryRelay:
    """Asks the sentry and posts the report, every EVERY seconds, until `stop` is set."""

    def __init__(self, post: Callable[[str, Any], Any], worker_id: str,
                 ask: Callable[[dict], dict] = ask_sentry, every: float = EVERY):
        self.post, self.worker_id, self.ask, self.every = post, worker_id, ask, every
        self.stop = threading.Event()
        self._missing_said = False

    def once(self) -> bool:
        try:
            report = self.ask({"op": "report"})
        except (OSError, ValueError) as e:
            if not self._missing_said:
                log.info("no argus-sentry on this machine (or it isn't running); Security shows it as not installed",
                         extra={"why": str(e)[:200]})
                self._missing_said = True
            return False
        self._missing_said = False
        if "error" in report:
            log.warning("argus-sentry answered with an error", extra={"error": str(report["error"])[:200]})
            return False
        try:
            self.post("/security/reports", {"worker": self.worker_id, "report": report})
        except Exception as e:  # noqa: BLE001 - argusd away: the next round sends a fresh report
            log.info("couldn't send the sentry report; next round", extra={"why": str(e)[:200]})
            return False
        return True

    def run_forever(self) -> None:
        while not self.stop.is_set():
            self.once()
            self.stop.wait(self.every)


def start(post: Callable[[str, Any], Any], worker_id: str) -> SentryRelay | None:
    """The relay thread, unless ARGUS_SENTRY=0."""
    if os.environ.get("ARGUS_SENTRY", "1") == "0":
        return None
    relay = SentryRelay(post, worker_id)
    threading.Thread(target=relay.run_forever, name="sentry-relay", daemon=True).start()
    return relay
