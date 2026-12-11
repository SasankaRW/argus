"""The heat guard: a safety net for the PC's dust cover, run by the PC's supervisor.

After the PC boots or wakes from sleep it watches the CPU and GPU temperatures for `power.heat_guard.watch_minutes`.
If they climb while the PC is idle (low load, nobody at the keyboard), something is trapping the heat: the guard
tells the phone (through argusd, `POST /power/heat`) and shuts the PC down after a short grace period. Touching the
keyboard or mouse in that time (or the phone message's **Keep it on** button) cancels it, and once someone uses the
PC the guard stands down for that wake.

It acts on the PC by itself, so it still shuts down when Calypso or the network is down (the phone message is then
only in the log). Modes: `on` (alert and shut down), `watch` (alert only), `off`.

Hot means either:
- a sensor at or over its limit (`cpu_limit_c`, `gpu_limit_c`) on two idle readings in a row, or
- a climb of `climb_c` or more within `climb_minutes` of idle readings (to at least `climb_floor_c`).

Sensors (each may be missing; the guard uses what there is):
- GPU: nvidia-smi (also found in the driver store when it isn't on PATH).
- CPU: LibreHardwareMonitor or OpenHardwareMonitor when one is running (their WMI sensors), else the ACPI thermal
  zone (needs admin and is missing on many desktops). Without either the CPU temperature is unknown.
- Load: psutil for the CPU, nvidia-smi for the GPU.
- Keyboard and mouse: the boot-time supervisor runs outside your Windows session (an S4U task) and can't see them,
  so the supervisor in your session (`--desk-only`, at logon) writes how long you've been idle to a small file
  (`logs/desk-input.json`) every few seconds and the guard reads it. No fresh file: GetLastInputInfo when the guard
  itself runs in a signed-in session, else unknown (nobody signed in counts as nobody at the PC).
"""

from __future__ import annotations

import glob
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("argus.heat_guard")

WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WIN else 0
RESUME_GAP_S = 120.0  # the wall clock jumped this much between two looks: the PC slept and woke up
DESK_FRESH_S = 30.0  # the desk supervisor's idle file counts while it is this new


@dataclass
class Reading:
    cpu_c: float | None = None
    gpu_c: float | None = None
    cpu_load: float | None = None  # percent
    gpu_load: float | None = None  # percent
    user_idle_s: float | None = None  # seconds since the last key press or mouse move; None: unknown


@dataclass
class GuardSettings:
    mode: str = "on"  # on | watch | off
    watch_minutes: float = 45
    check_seconds: float = 30
    cpu_limit_c: float = 85
    gpu_limit_c: float = 80
    climb_c: float = 15
    climb_minutes: float = 10
    climb_floor_c: float = 60
    idle_load_pct: float = 25
    user_away_s: float = 300
    grace_seconds: float = 120

    @classmethod
    def from_config(cls, hg: Any) -> GuardSettings:
        if hg is None:
            return cls()
        return cls(**{k: getattr(hg, k) for k in cls.__dataclass_fields__ if hasattr(hg, k)})


@dataclass
class _Sample:
    at: float
    temps: dict[str, float] = field(default_factory=dict)


class HeatGuard:
    """Call `tick()` often (every second is fine); it reads the sensors every `check_seconds`.

    States: off, watching, done (window over or someone used the PC), warned (grace period running), cancelled
    (someone came back during the grace period), shut_down, alerted (watch mode: told the phone, nothing more)."""

    def __init__(self, settings: GuardSettings, read: Callable[[], Reading],
                 notify: Callable[[dict[str, Any]], Any], shutdown: Callable[[str], Any], *,
                 clock: Callable[[], float] = time.time, boot_time: float | None = None,
                 kept: Callable[[], bool] | None = None):
        self.s = settings
        self.read = read
        self.notify = notify
        self.shutdown = shutdown
        self.clock = clock
        self.kept = kept  # the phone's "Keep it on" (asked through argusd during the grace period)
        now = clock()
        self.wake_at = boot_time if boot_time is not None else now
        self.last_tick = now
        self.last_read = 0.0
        self.history: list[_Sample] = []  # idle readings only, newest last
        self.over: dict[str, int] = {}  # sensor -> idle readings in a row at or over its limit
        self.warned_at: float | None = None
        self.reason: str | None = None
        self.state = "off" if settings.mode == "off" else "watching"

    def _limit(self, sensor: str) -> float:
        return self.s.cpu_limit_c if sensor == "cpu" else self.s.gpu_limit_c

    def _restart_window(self, now: float) -> None:
        self.wake_at, self.history, self.over = now, [], {}
        self.warned_at, self.reason = None, None
        self.state = "watching"
        log.info("watching temperatures after a wake")

    def _idle(self, r: Reading) -> bool:
        busy = any(v is not None and v >= self.s.idle_load_pct for v in (r.cpu_load, r.gpu_load))
        return not busy and not self._someone_here(r)

    def _someone_here(self, r: Reading) -> bool:
        return r.user_idle_s is not None and r.user_idle_s < self.s.user_away_s

    def _hot(self, sample: _Sample) -> str | None:
        """Why it is too hot, or None."""
        for sensor, t in sample.temps.items():
            self.over[sensor] = self.over.get(sensor, 0) + 1 if t >= self._limit(sensor) else 0
            if self.over[sensor] >= 2:
                return f"{sensor.upper()} at {t:.0f} °C while idle (limit {self._limit(sensor):.0f} °C)"
        since = sample.at - self.s.climb_minutes * 60
        for sensor, t in sample.temps.items():
            past = [h.temps[sensor] for h in self.history if h.at >= since and sensor in h.temps]
            if past and t >= self.s.climb_floor_c and t - min(past) >= self.s.climb_c:
                return (f"{sensor.upper()} climbed from {min(past):.0f} to {t:.0f} °C in "
                        f"{self.s.climb_minutes:.0f} min while idle")
        return None

    def tick(self) -> str:
        if self.s.mode == "off":
            return "off"
        now = self.clock()
        if now - self.last_tick > RESUME_GAP_S:  # slept and woke: a new watch
            self._restart_window(now)
        self.last_tick = now
        if self.state in ("done", "shut_down", "alerted", "cancelled"):
            return self.state
        if self.state == "warned":
            return self._grace(now)
        if now - self.wake_at > self.s.watch_minutes * 60:
            self.state = "done"
            log.info("heat guard: temperatures fine after the wake")
            return "done"
        if now - self.last_read < self.s.check_seconds:
            return self.state
        self.last_read = now
        r = self.read()
        if self._someone_here(r):  # someone is using the PC: the cover is off, nothing to guard
            self.state = "done"
            log.info("heat guard: someone is at the PC, standing down")
            return "done"
        if not self._idle(r):  # working hard is allowed to be warm: start the idle record again
            self.history, self.over = [], {}
            return self.state
        sample = _Sample(now, {k: v for k, v in (("cpu", r.cpu_c), ("gpu", r.gpu_c)) if v is not None})
        why = self._hot(sample)
        self.history.append(sample)
        self.history = [h for h in self.history if h.at >= now - max(self.s.climb_minutes, 1) * 60 * 2]
        if why is None:
            return self.state
        self.reason = why
        temps = {k: round(v) for k, v in sample.temps.items()}
        if self.s.mode == "watch":
            self.state = "alerted"
            self._tell({"reason": why, "temps": temps, "action": "alert"})
            return "alerted"
        self.state, self.warned_at = "warned", now
        self._tell({"reason": why, "temps": temps, "action": "shutdown", "in_seconds": round(self.s.grace_seconds)})
        log.warning("heat guard: too hot at idle, shutting down soon", extra={"reason": why, "temps": temps})
        return "warned"

    def _grace(self, now: float) -> str:
        assert self.warned_at is not None
        if now - self.last_read >= min(self.s.check_seconds, 10):
            self.last_read = now
            r = self.read()
            if self._someone_here(r) or self._kept():
                self.state = "cancelled"
                log.info("heat guard: shutdown cancelled (someone is at the PC, or Keep it on)")
                self._tell({"reason": self.reason, "action": "cancelled"})
                return "cancelled"
        if now - self.warned_at < self.s.grace_seconds:
            return "warned"
        self.state = "shut_down"
        log.warning("heat guard: shutting the PC down", extra={"reason": self.reason})
        try:
            self.shutdown(self.reason or "too hot at idle")
        except OSError as e:
            log.error("heat guard: shutdown failed", extra={"error": str(e)})
        return "shut_down"

    def _kept(self) -> bool:
        if self.kept is None:
            return False
        try:
            return bool(self.kept())
        except Exception as e:  # noqa: BLE001  # boundary: argusd away means no Keep it on, never a crash
            log.info("heat guard: couldn't ask argusd about Keep it on", extra={"error": str(e)[:200]})
            return False

    def _tell(self, body: dict[str, Any]) -> None:
        try:
            self.notify(body)
        except Exception as e:  # noqa: BLE001  # boundary: the phone message must never stop the shutdown
            log.warning("heat guard: could not reach argusd", extra={"error": str(e)[:200]})


# ---------------------------------------------------------------- the real sensors (Windows first)

def _nvidia_smi() -> str | None:
    exe = shutil.which("nvidia-smi")
    if exe or not WIN:
        return exe
    root = os.environ.get("SystemRoot", r"C:\Windows")
    found = sorted(glob.glob(os.path.join(root, "System32", "DriverStore", "FileRepository", "nv*", "nvidia-smi.exe")))
    return found[-1] if found else None


def parse_smi(line: str) -> tuple[float | None, float | None]:
    """'43.54, 0 %' -> (temperature, utilization)."""
    parts = [p.strip().rstrip("%").strip() for p in line.split(",")]

    def num(s: str) -> float | None:
        try:
            return float(s)
        except ValueError:
            return None

    return (num(parts[0]) if parts else None, num(parts[1]) if len(parts) > 1 else None)


CPU_PS = (
    "$ErrorActionPreference='SilentlyContinue';"
    "foreach($ns in 'root/LibreHardwareMonitor','root/OpenHardwareMonitor'){"
    "$s=Get-CimInstance -Namespace $ns -ClassName Sensor | Where-Object {$_.SensorType -eq 'Temperature' -and "
    "$_.Identifier -match 'cpu'} | Sort-Object Value -Descending | Select-Object -First 1;"
    "if($s){'{0}' -f $s.Value; exit}};"
    "$z=Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature | Select-Object -First 1;"
    "if($z){'{0}' -f ($z.CurrentTemperature/10-273.15)}"
)


def parse_cpu(out: str) -> float | None:
    try:
        t = float(out.strip().splitlines()[0].replace(",", "."))
    except (ValueError, IndexError):
        return None
    return t if 0 < t < 150 else None


def write_desk_input(path: Path, idle_s: float | None, now: float) -> None:
    """The desk supervisor (in your session) says how long you've been away from the keyboard."""
    if idle_s is None:
        return
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"idle_s": round(idle_s, 1), "at": now}), encoding="utf-8")
    os.replace(tmp, path)


def read_desk_input(path: Path, now: float, fresh: float = DESK_FRESH_S) -> float | None:
    """Seconds since your last key or mouse move, from the desk supervisor's file; None when it's missing or old."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        at, idle = float(d["at"]), float(d["idle_s"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not 0 <= now - at <= fresh:
        return None
    return idle + (now - at)


def in_signed_in_session() -> bool:  # pragma: no cover - asks Windows
    """False for a process outside any desktop session (session 0: services and S4U tasks)."""
    if not WIN:
        return False
    import ctypes

    sid = ctypes.c_ulong(0)
    if not ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid)):  # type: ignore[attr-defined]
        return False
    return sid.value != 0


def user_idle_seconds() -> float | None:  # pragma: no cover - asks Windows
    if not WIN:
        return None
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):  # type: ignore[attr-defined]
        return None
    return (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000.0  # type: ignore[attr-defined]


class SystemSensors:  # pragma: no cover - asks the system
    """The real readings. The CPU temperature costs a PowerShell start, so it is looked up at most once a minute,
    and not again for 10 minutes once no source answered."""

    def __init__(self, desk_file: Path | None = None) -> None:
        self.desk_file = desk_file
        self.own_session = in_signed_in_session()
        self.smi = _nvidia_smi()
        self.cpu_next = 0.0
        self.cpu_c: float | None = None
        try:
            import psutil

            self.psutil: Any = psutil
            psutil.cpu_percent(None)  # the first call only starts the count
        except ImportError:
            self.psutil = None

    def _run(self, cmd: list[str]) -> str:
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return p.stdout if p.returncode == 0 else ""

    def _cpu_temp(self) -> float | None:
        now = time.monotonic()
        if now < self.cpu_next:
            return self.cpu_c
        if WIN:
            self.cpu_c = parse_cpu(self._run(["powershell", "-NoProfile", "-NonInteractive", "-Command", CPU_PS]))
        elif self.psutil is not None and hasattr(self.psutil, "sensors_temperatures"):
            temps = self.psutil.sensors_temperatures() or {}
            vals = [t.current for k in ("k10temp", "coretemp", "zenpower") for t in temps.get(k, [])]
            self.cpu_c = max(vals) if vals else None
        self.cpu_next = now + (60 if self.cpu_c is not None else 600)
        return self.cpu_c

    def __call__(self) -> Reading:
        gpu_c = gpu_load = None
        if self.smi:
            out = self._run([self.smi, "--query-gpu=temperature.gpu,utilization.gpu", "--format=csv,noheader"])
            if out.strip():
                gpu_c, gpu_load = parse_smi(out.strip().splitlines()[0])
        cpu_load = self.psutil.cpu_percent(None) if self.psutil is not None else None
        idle = read_desk_input(self.desk_file, time.time()) if self.desk_file else None
        if idle is None and self.own_session:
            idle = user_idle_seconds()
        return Reading(cpu_c=self._cpu_temp(), gpu_c=gpu_c, cpu_load=cpu_load, gpu_load=gpu_load, user_idle_s=idle)


def shut_down_now(reason: str) -> None:  # pragma: no cover - switches the PC off
    """Windows still shows its own 60 s notice (`shutdown /a` stops it)."""
    if WIN:
        cmd = ["shutdown", "/s", "/t", "60", "/c", f"Argus heat guard: {reason}"[:500]]
    else:
        cmd = ["shutdown", "-h", "+1"]
    subprocess.run(cmd, capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW, check=False)


def boot_time() -> float | None:  # pragma: no cover - asks the system
    try:
        import psutil

        return float(psutil.boot_time())
    except (ImportError, OSError):
        return None
