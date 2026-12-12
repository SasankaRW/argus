"""Wake the laptop (Calypso) from the PC: the reverse of the Wake button, with no Argus needed.

    python -m argus.devices.wake_laptop [--mac AA:BB:..]... [--ip 192.168.8.x] [--port 9]

The packet goes to the laptop's cards (power.laptop_macs in argus.yaml, or --mac) out of every home-network card of
this PC, to that network's broadcast, and straight to `power.laptop_ip` / --ip when given. The laptop must be on
a cable with Wake-on-LAN on (deploy/linux/laptop-wol-setup.sh and the BIOS): Wi-Fi can't wake it from power-off.

`LaptopWaker` is what the PC's boot-time supervisor runs: if Argus doesn't answer within ~2 minutes of starting, it
sends the wake once, then checks 3 minutes later whether Argus came back, and says so in the log.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any

from .power import broadcasts_from, lan_broadcasts, magic_packet, send_packets

log = logging.getLogger("argus.wake_laptop")

WAIT_S = 120.0  # Argus gets this long after the supervisor starts before the laptop is woken
RECHECK_S = 180.0  # after the wake: look again this long later
CHECK_EVERY_S = 10.0
SKIP_WIN = ("Loopback", "vEthernet", "Tailscale", "WireGuard", "isatap", "Teredo")  # not the home network


def windows_lans() -> list[tuple[str, str]]:  # pragma: no cover - asks the system
    """The home-network cards of a Windows PC (PowerShell's Get-NetIPAddress), as (address, broadcast)."""
    cmd = ["powershell", "-NoProfile", "-Command",
           "Get-NetIPAddress -AddressFamily IPv4 | Select-Object IPAddress,PrefixLength,InterfaceAlias | "
           "ConvertTo-Json -Compress"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return broadcasts_from(windows_rows(json.loads(p.stdout or "[]")))
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def windows_rows(rows: Any) -> list[dict]:
    """Get-NetIPAddress's JSON (one object, or a list) in the shape of `ip -j addr`, for `broadcasts_from`."""
    if isinstance(rows, dict):
        rows = [rows]
    out: list[dict] = []
    for r in rows:
        name = str(r.get("InterfaceAlias") or "")
        if name.startswith(SKIP_WIN):
            continue
        out.append({"ifname": name, "flags": ["UP"],
                    "addr_info": [{"family": "inet", "local": r.get("IPAddress"), "prefixlen": r.get("PrefixLength")}]})
    return out


def system_lans() -> list[tuple[str, str]]:  # pragma: no cover - asks the system
    return windows_lans() if sys.platform == "win32" else lan_broadcasts()


def wake_laptop(macs: list[str], ip: str | None = None, port: int = 9, broadcast: str = "255.255.255.255",
                lans: Callable[[], list[tuple[str, str]]] = system_lans) -> dict[str, Any]:
    """Send the magic packet for each MAC to the broadcast, each home network's broadcast, and `ip`.
    Raises ValueError for a bad MAC and OSError when nothing could be sent."""
    if not macs:
        raise ValueError("no laptop MAC: set power.laptop_macs in argus.yaml or pass --mac")
    targets: list[tuple[str | None, str]] = [(None, broadcast)]
    if broadcast == "255.255.255.255":
        targets += [(local, b) for local, b in lans()]
    if ip:
        targets.append((None, ip))
    sent: list[str] = []
    errors: list[str] = []
    for mac in macs:
        s, e = send_packets(magic_packet(mac), targets, port)
        sent += [f"{mac} -> {x}" for x in s]
        errors += e
    if not sent:
        raise OSError("; ".join(errors) or "no network to send on")
    return {"sent": sent, "errors": errors}


class LaptopWaker:
    """Boot-time logic: Argus silent for WAIT_S -> one wake -> look again after RECHECK_S. `answers` says whether Argus
    answers; `wake` sends the packets. Call `tick()` often; it throttles itself and is `done` when finished."""

    def __init__(self, answers: Callable[[], bool], wake: Callable[[], Any],
                 clock: Callable[[], float] = time.monotonic):
        self.answers, self.wake, self.clock = answers, wake, clock
        self.t0 = clock()
        self.woke_at: float | None = None
        self.last_check = -1e9
        self.done = False

    def tick(self) -> None:
        if self.done:
            return
        now = self.clock()
        if now - self.last_check < CHECK_EVERY_S:
            return
        self.last_check = now
        up = self.answers()
        if self.woke_at is None:
            if up:
                self.done = True  # the normal case: nothing to say
                return
            if now - self.t0 < WAIT_S:
                return
            try:
                result = self.wake()
            except (OSError, ValueError) as e:
                log.warning("Argus doesn't answer; could not wake the laptop", extra={"error": str(e)[:200]})
                self.done = True
                return
            self.woke_at = now
            log.warning("Argus doesn't answer; sent the wake to the laptop", extra={"result": result})
            return
        if up:
            log.info("the laptop woke: Argus answers again", extra={"after_s": round(now - self.woke_at)})
            self.done = True
        elif now - self.woke_at >= RECHECK_S:
            log.warning("Argus still doesn't answer after waking the laptop (cable? BIOS? see docs/setup.md)")
            self.done = True


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="wake_laptop", description="Send Wake-on-LAN to the laptop (Calypso).")
    p.add_argument("--mac", action="append", default=[],
                   help="a laptop card (repeat for each); default power.laptop_macs")
    p.add_argument("--ip", help="the laptop's address, for a packet straight to it; default power.laptop_ip")
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--config", default="argus.yaml")
    a = p.parse_args(argv)
    macs, ip, port = list(a.mac), a.ip, a.port or 9
    if not macs or not ip or a.port is None:
        try:
            from ..config import load_config

            pw = load_config(a.config).power
            macs = macs or pw.laptop_macs
            ip = ip or pw.laptop_ip
            port = a.port or pw.wol_port
        except Exception as e:  # noqa: BLE001  # boundary: no/bad config here is fine when --mac is given
            if not macs:
                print(f"No laptop MAC: pass --mac, or fix {a.config} ({str(e).splitlines()[0]})", file=sys.stderr)
                return 2
    try:
        macs = [m.upper() for m in macs]
        r = wake_laptop(macs, ip, port)
    except (ValueError, OSError) as e:
        print(f"Could not send: {e}", file=sys.stderr)
        return 1
    print("Wake sent to the laptop, by these routes:")
    for x in r["sent"]:
        print(f"  {x}")
    for x in r["errors"]:
        print(f"  failed: {x}", file=sys.stderr)
    print("It needs a cable, Wake-on-LAN on and about a minute; Wi-Fi can't wake it from power-off.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
