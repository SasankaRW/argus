"""Configuration: one argus.yaml plus a .env file for secrets, validated at startup.

A bad config stops argusd with a clear message instead of failing later.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator, model_validator


class ConfigError(Exception):
    """Raised when the configuration cannot be loaded. The message is meant for a human."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InstanceConfig(_Strict):
    name: str = "argus"
    host: Literal["pc", "laptop"] = "pc"


class ServerConfig(_Strict):
    host: str = "127.0.0.1"
    port: int = Field(8600, ge=1, le=65535)


class DatabaseConfig(_Strict):
    path: Path = Path("data/argus.db")


class LoggingConfig(_Strict):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    file: Path | None = Path("logs/argus.log")


class OllamaConfig(_Strict):
    url: str = "http://127.0.0.1:11434"
    timeout_seconds: float = Field(120, gt=0, le=3600)
    keep_alive: str = "10m"  # how long Ollama keeps the last model loaded
    # The context every request asks for (tokens). One size for all, so the model isn't reloaded to change it;
    # longer prompts get more. Bigger uses more GPU memory.
    num_ctx: int = Field(8192, ge=2048, le=131072)


class TierConfig(_Strict):
    provider: Literal["ollama", "claude"]
    model: str | None = None  # Ollama model name; for Claude an optional --model alias
    label: str | None = None  # shown on the map
    group: str | None = None  # map group, e.g. pc or cloud


def _default_tiers() -> dict[str, TierConfig]:
    return {
        "T1": TierConfig(provider="ollama", model="qwen2.5-coder:7b", group="pc"),
        "T2": TierConfig(provider="ollama", model="qwen2.5-coder:14b", group="pc"),
        "T3": TierConfig(provider="claude", group="cloud"),
    }


class ModelsConfig(_Strict):
    tiers: dict[str, TierConfig] = Field(default_factory=_default_tiers)
    chain: list[str] = Field(default_factory=lambda: ["T1", "T2", "T3"])  # default escalation order
    attempts_per_tier: int = Field(2, ge=1, le=5)  # tries (with feedback) before moving up a tier
    breaker_failures: int = Field(3, ge=1, le=100)  # consecutive failures that open the circuit breaker
    breaker_open_seconds: float = Field(60, gt=0, le=3600)
    # What a worker must offer to run model work (Ari's replies, Ask, guidance). Empty: any worker. On the laptop:
    # [gpu], so the PC's worker (with Ollama) does it and the laptop wakes the PC for it instead of trying itself.
    needs: list[str] = Field(default_factory=list)
    # Every model call kept for Helios > Models > Calls: model, prompt, raw reply, verdict, time (pictures never).
    call_log: bool = True
    call_log_days: float = Field(7, gt=0, le=90)
    call_log_mb: int = Field(200, ge=10, le=5000)
    call_log_prompts: bool = True  # false: replies and metadata only, not what was sent

    @field_validator("tiers")
    @classmethod
    def _tier_names(cls, v: dict[str, TierConfig]) -> dict[str, TierConfig]:
        for name in v:
            if not name.replace("_", "").isalnum() or len(name) > 20:
                raise ValueError(f"tier name {name!r} must be short letters/digits, like T1")
        return v

    def model_post_init(self, _ctx) -> None:
        unknown = [t for t in self.chain if t not in self.tiers]
        if unknown:
            raise ValueError(f"chain names unknown tiers: {', '.join(unknown)}")


class ClaudeConfig(_Strict):
    # The claude CLI, called in print mode with every tool removed: text in, text out, nothing else.
    command: list[str] = Field(default_factory=lambda: ["claude"])
    args: list[str] = Field(default_factory=lambda: [
        "-p", "--output-format", "json", "--max-turns", "1", "--disallowedTools", "*",
        "--no-session-persistence",
    ])
    timeout_seconds: float = Field(300, gt=0, le=3600)
    calls_per_day: int = Field(30, ge=0, le=10000)
    # Each plugin's share when its manifest doesn't say (permissions.claude_calls_per_day; 0 there turns it off).
    # Claude is the last try when the local models can't do something; after that the plugin asks you.
    plugin_calls_per_day: int = Field(10, ge=0, le=1000)


# Job priorities (higher runs first): interactive work, then jobs resuming after an approval, then scheduled
# work, then night batches. Within a priority, oldest first.
PRIORITY_INTERACTIVE = 90
PRIORITY_RESUMED = 80
PRIORITY_SCHEDULED = 50
PRIORITY_BATCH = 20


class JobsConfig(_Strict):
    lease_seconds: int = Field(60, ge=5, le=3600)
    heartbeat_seconds: int = Field(15, ge=1, le=600)
    max_attempts: int = Field(3, ge=1, le=20)
    backoff_seconds: list[int] = Field(default_factory=lambda: [10, 60, 600])
    watchdog_interval_seconds: float = Field(5, gt=0, le=300)
    plugin_queue_limit: int = Field(100, ge=1)
    plugin_concurrency: int = Field(1, ge=1, le=64)  # jobs of one plugin running at once (backpressure)
    concurrency: dict[str, int] = Field(default_factory=dict)  # per-plugin overrides, e.g. {demo: 4}

    def limit_for(self, plugin: str) -> int:
        return self.concurrency.get(plugin, self.plugin_concurrency)

    @field_validator("backoff_seconds")
    @classmethod
    def _backoff_not_empty(cls, v: list[int]) -> list[int]:
        if not v or any(x < 0 for x in v):
            raise ValueError("must be a non-empty list of seconds (0 or more)")
        return v


class EventsConfig(_Strict):
    retention_days: int = Field(90, ge=1, le=3650)
    stream_queue: int = Field(200, ge=10, le=10000)  # batches a slow viewer may lag before it is dropped


class NotifyConfig(_Strict):
    """Phone notifications, delivered by the Argus phone app (it asks for its messages; see outbox.py)."""

    # Quiet by default: a plugin's ordinary messages (ctx.notify with priority min/low/default) wait for the evening
    # summary. Approvals, failures, reminders, warnings and high/urgent messages always come at once.
    quiet: bool = True
    keep_hours: float = Field(48, gt=0, le=24 * 30)  # a message the phone never collected is dropped after this
    max_attempts: int = Field(8, ge=1, le=50)  # for push senders (webhooks later): then marked failed


class ApprovalsConfig(_Strict):
    # The phone's Approve / Reject buttons are links the app opens against Argus (over Tailscale), or against
    # public_url when that is set. `buttons` is no longer used ("tailscale" is accepted, ignored).
    buttons: Literal["app", "tailscale"] = "app"
    public_url: str | None = None  # how the phone reaches Argus, e.g. https://saspc.tail1234.ts.net
    phone: str | None = None  # the phone's Tailscale device name; empty = no "back online" push
    presence_seconds: float = Field(30, ge=5, le=3600)  # how often `tailscale status` is checked
    back_online_cooldown_minutes: float = Field(15, ge=0, le=24 * 60)  # at most one push per this long
    tailscale_command: list[str] = Field(default_factory=lambda: ["tailscale"])
    remind_hours: float = Field(24, gt=0, le=24 * 30)   # one reminder if nobody decided by then
    expire_hours: float = Field(168, gt=0, le=24 * 90)  # then the approval counts as "no" and the job goes on

    @field_validator("public_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v is None or v.strip() == "":
            return None
        if not v.startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return v.rstrip("/")


def _check_cron(v: str) -> str:
    from .cron import CronError, parse

    try:
        parse(v)
    except CronError as e:
        raise ValueError(str(e)) from None
    return v


class _JobSpec(_Strict):
    """What a schedule or trigger enqueues."""

    plugin: str = Field(min_length=1, max_length=100)
    workflow: str = Field(min_length=1, max_length=100)
    input: dict = Field(default_factory=dict)
    needs: list[str] = Field(default_factory=list)
    priority: int = Field(PRIORITY_SCHEDULED, ge=0, le=100)
    model: str | None = None  # the model the job mostly uses: GPU jobs are grouped by it (fewer model swaps)
    window: str | None = None  # a name from `windows`: the job only starts inside that window


class ScheduleConfig(_JobSpec):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,62}$")
    cron: str  # "0 7 * * *", "@daily", "*/15 * * * *" (local time)
    enabled: bool = True

    @field_validator("cron")
    @classmethod
    def _cron_ok(cls, v: str) -> str:
        return _check_cron(v)


class FolderTrigger(_JobSpec):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,62}$")
    path: str  # on the worker's machine
    worker: str  # the worker (id or host) that watches it
    patterns: list[str] = Field(default_factory=lambda: ["*"])
    ignore: list[str] = Field(default_factory=lambda: ["*.crdownload", "*.part", "*.tmp", "~$*", ".*"])
    settle_seconds: float = Field(120, ge=0, le=3600)  # unchanged this long before it counts as finished
    recursive: bool = False
    priority: int = Field(PRIORITY_SCHEDULED, ge=0, le=100)


class WebhookTrigger(_JobSpec):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{0,62}$")
    secret_env: str  # the .env variable holding this hook's secret (never the secret itself)
    style: Literal["argus", "github"] = "argus"
    priority: int = Field(PRIORITY_INTERACTIVE, ge=0, le=100)


class TriggersConfig(_Strict):
    folders: list[FolderTrigger] = Field(default_factory=list)
    webhooks: list[WebhookTrigger] = Field(default_factory=list)


class HeatGuardConfig(_Strict):
    # The PC's supervisor watches CPU and GPU temperatures after a boot or wake; climbing at idle (the dust cover
    # left on) tells the phone and shuts the PC down. on: alert and shut down, watch: alert only, off.
    mode: Literal["on", "watch", "off"] = "on"
    watch_minutes: float = Field(45, ge=5, le=24 * 60)  # how long after a wake it watches
    check_seconds: float = Field(30, ge=5, le=600)
    cpu_limit_c: float = Field(85, ge=40, le=110)  # this hot on two idle readings in a row
    gpu_limit_c: float = Field(80, ge=40, le=110)
    climb_c: float = Field(15, ge=3, le=60)  # or climbed this much ...
    climb_minutes: float = Field(10, ge=1, le=120)  # ... within this long, while idle
    climb_floor_c: float = Field(60, ge=20, le=110)  # ... to at least this
    idle_load_pct: float = Field(25, ge=1, le=100)  # CPU and GPU load under this counts as idle
    user_away_s: float = Field(300, ge=30, le=3600)  # no key or mouse this long: nobody at the PC
    grace_seconds: float = Field(120, ge=0, le=1800)  # time to come back and cancel before the shutdown


class PowerConfig(_Strict):
    # simulated: Argus only logs "would wake" / "would shut down" (the PC while developing). real comes with the
    # laptop deployment (Wake-on-LAN and the desktop runner's shutdown).
    mode: Literal["simulated", "real"] = "simulated"
    idle_minutes: float = Field(20, ge=1, le=24 * 60)  # nothing for the PC to do this long -> shut it down
    pc_needs: list[str] = Field(default_factory=lambda: ["gpu", "desktop"])  # job needs only the PC can serve
    # Buttons in Helios (Power page, phone). Wake-on-LAN is sent by argusd, so it works once argusd runs on the
    # laptop; sleep / shut down / restart run on the PC's worker.
    # Waking the laptop (Calypso) from the PC, for when Argus doesn't answer at PC startup (the reverse of the Wake
    # button; sent by the PC's supervisor, so it needs no Argus). Both of the laptop's cards, wired and Wi-Fi.
    laptop_macs: list[str] = Field(default_factory=list)  # e.g. ["34:73:5A:C1:29:3B"]; empty: off
    laptop_ip: str | None = None  # the laptop's address, for a packet straight to it (optional)
    wake_laptop_at_boot: bool = True  # PC supervisor: no Argus within ~2 minutes of starting -> wake the laptop once
    pc_mac: str | None = None  # the PC's wired network card, e.g. 04:7C:16:AB:CD:EF (ipconfig /all)
    wol_broadcast: str = "255.255.255.255"
    # The PC's own address on the home network (e.g. 192.168.8.192; keep it fixed in the router). The wake packet
    # also goes straight to it: many routers don't pass a broadcast from Wi-Fi to their wired ports, but do pass this.
    # On the laptop, deploy/linux/pc-wake-setup.sh (once, as root) keeps the PC's card known even while it's off.
    pc_ip: str | None = None
    wol_port: int = Field(9, ge=1, le=65535)
    shutdown_delay_seconds: int = Field(60, ge=0, le=3600)  # time to cancel a shutdown or restart
    warn_minutes: float = Field(5, ge=0, le=120)  # real mode: phone warning this long before an automatic shutdown
    shutdown_manual_sessions: bool = False  # real mode: also shut down a PC you switched on yourself
    # When the phone joins the home Wi-Fi and the PC is off, ask "You're home. Wake the PC?" (one Wake button; it
    # never wakes by itself). Needs pc_mac. Not asked again for arrive_prompt_cooldown_minutes.
    arrive_prompt: bool = True
    arrive_prompt_cooldown_minutes: float = Field(120, ge=1, le=7 * 24 * 60)
    # Home = the phone's Wi-Fi address is inside one of this machine's own networks. List networks here (CIDRs, like
    # 192.168.8.0/24) when argusd can't tell (not Linux) or the phone is on another network (a guest or mesh one).
    home_networks: list[str] = Field(default_factory=list)
    # Wake the PC by itself when GPU/desktop work is waiting. Off: only the Wake button or asking Ari turns it on,
    # and PC work waits until the PC is on.
    auto_wake: bool = False
    heat_guard: HeatGuardConfig = Field(default_factory=HeatGuardConfig)

    @field_validator("pc_mac")
    @classmethod
    def _mac(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        h = re.sub(r"[^0-9A-Fa-f]", "", v)
        if len(h) != 12:
            raise ValueError(f"pc_mac {v!r} is not a MAC address like 04:7C:16:AB:CD:EF")
        return ":".join(h[i:i + 2] for i in range(0, 12, 2)).upper()

    @field_validator("home_networks")
    @classmethod
    def _home_networks(cls, v: list[str]) -> list[str]:
        import ipaddress

        out = []
        for n in v:
            try:
                out.append(str(ipaddress.ip_network(str(n).strip(), strict=False)))
            except ValueError:
                raise ValueError(f"home_networks entry {n!r} is not a network like 192.168.8.0/24") from None
        return out

    @field_validator("laptop_macs")
    @classmethod
    def _macs(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for m in v:
            h = re.sub(r"[^0-9A-Fa-f]", "", m)
            if len(h) != 12:
                raise ValueError(f"laptop_macs: {m!r} is not a MAC address like 34:73:5A:C1:29:3B")
            mac = ":".join(h[i:i + 2] for i in range(0, 12, 2)).upper()
            if mac not in out:
                out.append(mac)
        return out

    @field_validator("pc_ip", "laptop_ip")
    @classmethod
    def _ip(cls, v: str | None, info: ValidationInfo) -> str | None:
        if v is None or not str(v).strip():
            return None
        import ipaddress

        try:
            return str(ipaddress.IPv4Address(str(v).strip()))
        except ValueError:
            raise ValueError(f"{info.field_name} {v!r} is not an address like 192.168.8.192") from None


class PluginsConfig(_Strict):
    dirs: list[Path] = Field(default_factory=lambda: [Path("plugins")])  # folders holding one folder per plugin
    live: list[str] = Field(default_factory=list)  # plugins promoted out of dry-run
    config: dict[str, dict] = Field(default_factory=dict)  # per-plugin settings over the manifest defaults
    # Where a plugin's jobs run, over its manifest's runs_on: e.g. {web: desktop} when its service (SearXNG) is on
    # the PC and its address is 127.0.0.1 there; {tracker: laptop} once Tracker runs on the laptop.
    runs_on: dict[str, Literal["laptop", "desktop", "any"]] = Field(default_factory=dict)
    # Plugins switched off: not loaded at all (no schedules, triggers, Ari tools or buttons; jobs are refused).
    # Their folders and data stay as they are; take an id out of the list to switch it back on.
    off: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _off_key(cls, values: Any) -> Any:
        """YAML reads a bare `off:` key as the boolean false; it means the `off` setting here."""
        if isinstance(values, dict) and False in values:
            values = {("off" if k is False else k): v for k, v in values.items()}
        return values

    @model_validator(mode="after")
    def _off_not_live(self) -> PluginsConfig:
        both = sorted(set(self.live) & set(self.off))
        if both:
            raise ValueError(f"{', '.join(both)} listed in both live and off: remove it from one of them")
        return self


class NotionConfig(_Strict):
    # The Notion internal integration's secret, for the work log in the diary (plugins/worklog). Paste it here or put
    # NOTION_TOKEN in .env or the environment (those win). Empty: not set. Read on the machine running the plugin.
    token: str | None = None


class ShareConfig(_Strict):
    max_mb: float = Field(50, gt=0, le=2000)  # per share, all files together
    keep_days: float = Field(7, gt=0, le=365)  # shared files are deleted after this


class SendClipConfig(_Strict):
    """Clipboard and link sync between the PC and the phone (docs/superpowers/specs/2026-11-18-clipboard-sync-*)."""

    enabled: bool = True  # the runtime switch (island menu) is kept in <data_dir>/clip.json and wins over this
    peer: str | None = Field(None, pattern=r"^[a-z0-9-]{1,32}$")  # who clips go to (default: phone, or pc on the phone)


class SendConfig(_Strict):
    """Argus Send: the agent that sends and receives files between my devices (core/argus/send, contract in
    docs/send-protocol.md). Off unless `enabled`. Addresses and names come from here and devices.json, never code."""

    enabled: bool = False
    device_id: str | None = Field(None, pattern=r"^[a-z0-9-]{1,32}$")  # pc, calypso, phone
    name: str | None = None  # shown to the others ("PC", "Calypso")
    host: str = "0.0.0.0"
    port: int = Field(8610, ge=1, le=65535)
    data_dir: str | None = None  # key, devices.json, send-queue.db (default ~/.argus-send)
    root: str | None = None  # where received files go (default ~/Argus Shared)
    argus_url: str | None = None  # optional helper; the agent works without it
    lan: list[str] = Field(default_factory=list)  # my own addresses to advertise, ip:port
    tailscale: str | None = None  # my MagicDNS name, host or host:port
    holder: str | None = None  # device id of the holding agent (Calypso) for offline targets
    holding: bool = False  # this agent is the holding area
    holding_max_gb: float = Field(20, gt=0)
    holding_days: float = Field(7, gt=0)
    keep_waiting_days: float = Field(7, gt=0)
    mdns: bool = True
    chunk_bytes: int = Field(8 * 1024 * 1024, ge=1024, le=8 * 1024 * 1024)
    parallel: int = Field(4, ge=1, le=4)
    lan_probe_seconds: float = Field(5, gt=0)
    probe_timeout_seconds: float = Field(2, gt=0)
    retry_seconds: float = Field(30, gt=0)
    register_seconds: float = Field(30, gt=0)
    clip: SendClipConfig = Field(default_factory=SendClipConfig)


GONE_ARI = ("voice", "voice_engine", "live", "follow_up")


class AriConfig(_Strict):
    @model_validator(mode="before")
    @classmethod
    def _gone_settings(cls, values: Any) -> Any:
        """Settings that are gone still load (ignored): `voice` and `voice_engine` (Piper; Ari has one voice now),
        `live` and `follow_up` (the old one-request-per-"Hey Ari" listener; the conversation is the only mode)."""
        if isinstance(values, dict):
            values = {k: v for k, v in values.items() if k not in GONE_ARI}
        return values

    # Who Ari is, in a few sentences (empty: the witty companion, worker/think.py PERSONA). Used in every reply.
    personality: str = ""
    call_me: str = ""  # what Ari calls you now and then (e.g. "Sas"); empty: no name
    # A request with several steps ("find the invoice and open it, then turn the volume down") is planned by Claude
    # first (text only: the request, where the chat stands and the tools' names; never pictures or private chats);
    # the local model then does the steps. false: the local model works it out alone.
    plan_with_claude: bool = True
    # Where Ari's Workstation is: "desktop" (a Windows virtual desktop in your session; apps can pull you over to
    # it) or "child" (a separate Windows session in a window, Windows 10/11 Pro: python -m argus.child_session
    # enable, once as administrator; then it never touches your windows).
    workstation: Literal["desktop", "child"] = "desktop"
    keep_warm: bool = True  # keep the first local model loaded in Ollama while the listener runs (fast replies)
    # ...but not while you're away: after this many minutes with no keyboard, mouse or question, the model is let go
    # (GPU memory and power); it is loaded again the moment you're back. 0: always warm.
    rest_after_min: int = Field(30, ge=0, le=1440)
    # Ari's voice: one voice, Chatterbox on the PC's GPU (moods, real laughs and sighs; its own Python environment,
    # see docs/setup.md). If it can't speak, Ari shows the words and stays silent; there is no second voice.
    expressive_url: str = "http://127.0.0.1:8611"
    expressive_python: str = ".venv-voice/Scripts/python.exe"  # the environment Chatterbox is installed in
    expressive_model: Literal["turbo", "standard"] = "turbo"
    # On the PC: the expressive voice also answers over Tailscale (the worker token required), so Argus on the
    # laptop uses it for Helios and the phone (its expressive_url: http://<pc>.<tailnet>.ts.net:8611).
    expressive_share: bool = False
    # 5-15 s of the voice Ari should sound like (empty: data/voices/ari-clip.wav on the PC, else Chatterbox's own)
    voice_clip: str = ""
    # How Ari hears you: "browser" (the browser's speech recognition) or "whisper" (Whisper on the PC: private and
    # better with accents; the browser is used while the PC is off).
    hearing: Literal["browser", "whisper"] = "browser"
    whisper_model: str = "small.en"  # tiny.en, base.en, small.en, medium.en, large-v3 (bigger: better, slower)
    # "Hey Ari" on the PC's microphone, no browser (python -m argus.ari.ari_listen; `dev.ps1 up` starts it when on).
    listen: bool = False
    listen_wake_model: str = "tiny.en"  # listens for the wake phrase (small and fast; the command uses whisper_model)
    # Only these languages are for Ari: talk in other languages (Sinhala with friends, a video) is ignored instead
    # of being turned into a made-up English question. A small multilingual model tells the language (empty
    # list: off).
    languages: list[str] = Field(default_factory=lambda: ["en"])
    language_model: str = "small"  # tells the language (multilingual; tiny was too unsure of accented English)
    # A wake-word model for "Hey Ari" (openWakeWord .onnx, e.g. data/models/hey_ari.onnx; pip install -e .[wake]).
    # Empty: Whisper listens for "Hey Ari" at the start of what it hears.
    wake_model: str = ""
    wake_threshold: float = Field(0.5, gt=0, le=1)
    # Ignore the PC's own sound (videos, music, Ari) coming back through the mic: it listens to the speakers too
    # (WASAPI loopback, pip install -e .[listen]); while the PC plays, only a clear "Hey Ari" wakes Ari.
    playback_guard: bool = True
    # In a call (a calling app has the mic: Teams, Zoom, Discord, WhatsApp, ... or one named in call_apps) or a
    # fullscreen game, Ari answers on the island instead of out loud. false: always out loud.
    quiet_in_calls: bool = True
    call_apps: list[str] = Field(default_factory=list)
    live_words: bool = True  # the island shows the words as you say them (the small model hears you every second)
    # Game mode (the island's game key): Ari off, the PC's local models unloaded and refused, Ari's voice and
    # "Hey Ari" stopped, so the game gets the GPU. Auto: on after a game has been in front this long, off again after
    # this long without one (only if it turned itself on).
    game_mode_auto: bool = True
    game_on_after_s: int = Field(20, ge=5, le=600)
    game_off_after_s: int = Field(60, ge=10, le=1800)
    game_mode_stop_ollama: bool = True  # game mode stops Ollama itself (its few hundred MB too), not only its models
    # After an answer, carry on without "Hey Ari" for this long (not while the PC plays sound, and not with a long
    # stream of words); talk over Ari to interrupt; "thanks Ari" ends it. Smart Turn (downloaded once) knows when
    # you've finished a sentence.
    talk_idle_s: int = Field(10, ge=5, le=300)
    # Ari waits when you pause mid-sentence: after words that sound unfinished ("and", "remind me to", "can you", a
    # comma) the silence that ends your turn is this many times longer (needs the live words on). 1: no extra wait.
    wait_at_pauses: float = Field(2.5, ge=1, le=4)
    # The longest Ari ever waits in silence for an unfinished sentence, in seconds (so it never hangs on a pause).
    wait_max_s: float = Field(3.0, ge=1, le=8)
    # Talking over Ari only interrupts after this much clear, unbroken speech, in milliseconds; coughs, clicks and
    # a quick "mm" or "yeah" are shorter and don't stop it. Lower: easier to interrupt.
    barge_in_ms: int = Field(500, ge=200, le=1500)
    # Names Ari should expect to hear (people, apps, places): Whisper is biased towards these spellings. Names in
    # what Ari remembers are added by themselves.
    vocabulary: list[str] = Field(default_factory=list)
    # What Whisper writes -> what you meant, e.g. {"kancha": "Kaancha"} (whole words, any case)
    heard_as: dict[str, str] = Field(default_factory=dict)
    # Ari says important phone messages out loud at the PC (an overdue issue, a failed backup, an approval): only
    # while you're at the PC, between these hours, at most one every 10 minutes. Off: they stay on the island and
    # the phone, and Ari only speaks when you've spoken to it.
    speak_up: bool = True  # important news out loud: now at the PC, or in one line when you're back
    speak_hours: str = Field("08:00-22:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")
    # Ari's popup over the whole screen while Ari listens, thinks or talks (python -m argus.ari.ari_popup; needs
    # pip install -e .[popup]; `dev.ps1 up` starts it when on).
    popup: bool = False
    # The Ari pill's look: "pulse" (a soft light that breathes with the voice) or "comet" (a soft light travelling
    # round the edge). Each browser can pick its own on the Ari page.
    pill: Literal["pulse", "comet"] = "pulse"


class EyesConfig(_Strict):
    # Robot eyes on the cooler's screen (DeepCool LM360): python -m argus.devices.eyes run;
    # `dev.ps1 up` starts it when on.
    # Needs pip install -e .[eyes] and DeepCool's own app closed (only one program can hold the screen).
    enabled: bool = False
    away_after_s: int = Field(600, ge=30, le=86400)  # nobody at the PC this long (or it's locked): the screen goes dark
    ignore: list[str] = Field(default_factory=list)  # programs that never change the eyes (e.g. ["obs64", "discord"])


class GuidanceConfig(_Strict):
    enabled: bool = True
    at: str = Field("03:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # the nightly review (needs Claude)
    keep_samples: int = Field(200, ge=10, le=5000)  # model answers kept per playbook (marked ones always stay)
    max_per_review: int = Field(12, ge=1, le=50)  # mistakes shown to Claude per playbook
    # Lesson sets tried per playbook: each one after the first fixes what the best so far still gets wrong on the
    # tests (the GEPA idea); the best scoring set is offered. More: better lessons, more Claude calls.
    candidates: int = Field(3, ge=1, le=6)
    # Every few hours a worker looks whether you moved back, renamed again or moved elsewhere what a job did
    # (your fix counts as a wrong answer); a change left alone for a day counts as a yes. 0: off.
    followup_hours: float = Field(6, ge=0, le=48)
    examples: bool = True  # experience memory: the most similar confirmed answers go with the prompt


class AriHealthConfig(_Strict):
    enabled: bool = True  # a daily look at what Ari needs (Ollama, SearXNG, the voice, Whisper, the listener)
    # local time; the phone hears only if something is wrong
    at: str = Field("09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class BriefConfig(_Strict):
    enabled: bool = True
    at: str = Field("07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # local time: the phone gets the morning brief
    weather: str = Field("", max_length=80)  # a town ("Colombo", "Kandy, LK"): today's forecast in the brief
    # The first time you sit at the PC each day (logon, or back after 3+ hours away) the island shows the brief and
    # Ari says it (only the card in a call or a game). Not at the PC by fallback_time: a short note to the phone.
    greet_on_login: bool = True
    fallback_time: str = Field("09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class SummaryConfig(_Strict):
    enabled: bool = True
    at: str = Field("20:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # the evening summary: today, time saved


class HealthConfig(_Strict):
    # The PC's worker checks WSL and Docker every `every_minutes` (while the PC is on; never wakes it) and tells the
    # phone when something changed: a container in `containers` stopped, one reports unhealthy, Docker is down.
    enabled: bool = False
    every_minutes: int = Field(30, ge=5, le=1440)
    containers: list[str] = Field(default_factory=list)  # must be running, e.g. [eclaire-app, eclaire-db]


class BackupConfig(_Strict):
    enabled: bool = True
    at: str = Field("02:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # local time, every night
    keep: int = Field(5, ge=1, le=100)  # newest backups kept (here and in copy_to)
    copy_to: str | None = None  # a folder on the PC, e.g. G:/ArgusBackups: the PC worker fetches each new backup


class SecurityConfig(_Strict):
    # Known flaws (Argus Sentry): once a day argusd downloads CISA's list of exploited flaws and asks OSV.dev about
    # the program versions the sentries report. Off until you turn it on (it is meant for Calypso, the machine that
    # runs argusd all day); only www.cisa.gov and api.osv.dev are ever contacted.
    flaws: bool = False
    flaws_at: str = Field("04:30", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # local time


class PathsConfig(_Strict):
    allowed: list[Path] = Field(default_factory=list)
    blocked: list[Path] = Field(default_factory=list)


class SpotifyConfig(_Strict):
    # Control Spotify through its web API (needs Premium): docs/setup.md "Spotify". None = off (the app is clicked).
    client_id: str | None = None  # from your app at developer.spotify.com (not a secret; PKCE needs no client secret)
    redirect_uri: str | None = None  # default: <approvals.public_url or the address you opened>/spotify/callback
    device: str | None = None  # part of the PC's name in Spotify's device list; empty = the only computer there is

    @field_validator("client_id", "device", "redirect_uri")
    @classmethod
    def _blank(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None


class Secrets(BaseModel):
    """Values from .env and the environment. Never logged."""

    model_config = ConfigDict(extra="ignore")
    admin_password: str | None = Field(None, repr=False)
    worker_token: str | None = Field(None, repr=False)
    webhooks: dict[str, str] = Field(default_factory=dict, repr=False)  # hook name -> its secret
    env: dict[str, str] = Field(default_factory=dict, repr=False)  # .env as read, for secrets named later


class Config(_Strict):
    instance: InstanceConfig = Field(default_factory=InstanceConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    ollama: OllamaConfig = Field(default_factory=OllamaConfig)
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    claude: ClaudeConfig = Field(default_factory=ClaudeConfig)
    jobs: JobsConfig = Field(default_factory=JobsConfig)
    events: EventsConfig = Field(default_factory=EventsConfig)
    notify: NotifyConfig = Field(default_factory=NotifyConfig)
    approvals: ApprovalsConfig = Field(default_factory=ApprovalsConfig)
    windows: dict[str, str] = Field(default_factory=lambda: {"night": "01:00-06:00"})
    schedules: list[ScheduleConfig] = Field(default_factory=list)
    triggers: TriggersConfig = Field(default_factory=TriggersConfig)
    power: PowerConfig = Field(default_factory=PowerConfig)
    plugins: PluginsConfig = Field(default_factory=PluginsConfig)
    share: ShareConfig = Field(default_factory=ShareConfig)
    notion: NotionConfig = Field(default_factory=NotionConfig)
    send: SendConfig = Field(default_factory=SendConfig)
    ari: AriConfig = Field(default_factory=AriConfig)
    eyes: EyesConfig = Field(default_factory=EyesConfig)
    brief: BriefConfig = Field(default_factory=BriefConfig)
    guidance: GuidanceConfig = Field(default_factory=GuidanceConfig)
    ari_health: AriHealthConfig = Field(default_factory=AriHealthConfig)
    summary: SummaryConfig = Field(default_factory=SummaryConfig)
    health: HealthConfig = Field(default_factory=HealthConfig)
    backup: BackupConfig = Field(default_factory=BackupConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    paths: PathsConfig = Field(default_factory=PathsConfig)
    spotify: SpotifyConfig = Field(default_factory=SpotifyConfig)

    def model_post_init(self, _ctx) -> None:
        from .cron import CronError, parse_window

        for name, text in self.windows.items():
            try:
                parse_window(text)
            except CronError as e:
                raise ValueError(f"windows.{name}: {e}") from None
        specs = [*self.schedules, *self.triggers.folders, *self.triggers.webhooks]
        for spec in specs:
            if spec.window and spec.window not in self.windows:
                raise ValueError(f"window {spec.window!r} is not defined under windows")
        for kind, items in (("schedule", [s.id for s in self.schedules]),
                            ("folder trigger", [f.name for f in self.triggers.folders]),
                            ("webhook", [w.name for w in self.triggers.webhooks])):
            dup = {x for x in items if items.count(x) > 1}
            if dup:
                raise ValueError(f"{kind} names must be unique: {', '.join(sorted(dup))}")

    # Filled in by load_config, not read from YAML.
    base_dir: Path = Field(default=Path("."), exclude=True)
    secrets: Secrets = Field(default_factory=Secrets, exclude=True)

    def resolve(self, p: Path) -> Path:
        """Relative paths in the config are relative to the config file's folder."""
        return p if p.is_absolute() else (self.base_dir / p).resolve()

    @property
    def db_path(self) -> Path:
        return self.resolve(self.database.path)

    @property
    def log_path(self) -> Path | None:
        return self.resolve(self.logging.file) if self.logging.file else None

    @property
    def log_dir(self) -> Path:
        """Where every process's log lives (argusd's, the worker's, Ollama's when `up` started it)."""
        return self.log_path.parent if self.log_path else self.resolve(Path("logs"))


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for lineno, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigError(f"{path.name} line {lineno}: expected KEY=value, got {raw!r}")
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _format_validation_error(path: Path, err: ValidationError) -> str:
    lines = [f"Config error in {path}:"]
    for e in err.errors():
        where = ".".join(str(p) for p in e["loc"]) or "(top level)"
        msg = e["msg"]
        if e["type"] == "extra_forbidden":
            msg = "unknown setting (check the spelling against argus.example.yaml)"
        lines.append(f"  - {where}: {msg}")
    return "\n".join(lines)


def load_config(path: str | os.PathLike | None = None) -> Config:
    """Load and validate the config. Raises ConfigError with a readable message on any problem."""
    cfg_path = Path(path or os.environ.get("ARGUS_CONFIG", "argus.yaml")).resolve()
    if not cfg_path.exists():
        raise ConfigError(
            f"Config file not found: {cfg_path}\n"
            "  Copy argus.example.yaml to argus.yaml, or set ARGUS_CONFIG to its path."
        )
    try:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8-sig")) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"Config file {cfg_path} is not valid YAML:\n  {e}") from e
    if not isinstance(raw, dict):
        raise ConfigError(f"Config file {cfg_path} must be a mapping of sections, got {type(raw).__name__}")

    try:
        cfg = Config.model_validate(raw)
    except ValidationError as e:
        raise ConfigError(_format_validation_error(cfg_path, e)) from e

    cfg.base_dir = cfg_path.parent
    env = parse_env_file(cfg_path.parent / ".env")
    env.update({k: v for k, v in os.environ.items() if k.startswith("ARGUS_")})
    cfg.secrets = Secrets(
        admin_password=env.get("ARGUS_ADMIN_PASSWORD") or None,
        worker_token=env.get("ARGUS_WORKER_TOKEN") or None,  # an empty value means "not set"
    )
    cfg.secrets.env = env
    missing = []
    for hook in cfg.triggers.webhooks:
        secret = env.get(hook.secret_env) or os.environ.get(hook.secret_env)
        if not secret or len(secret) < 16:
            missing.append(hook.secret_env)
        else:
            cfg.secrets.webhooks[hook.name] = secret
    if missing:
        raise ConfigError("Webhook secrets missing or shorter than 16 characters in .env: " + ", ".join(missing))
    if not cfg.secrets.worker_token and cfg.server.host not in ("127.0.0.1", "localhost", "::1"):
        raise ConfigError(
            f"server.host is {cfg.server.host}, but ARGUS_WORKER_TOKEN is not set in .env.\n"
            "  Argus refuses to serve its API beyond this computer without a token."
        )
    return cfg
