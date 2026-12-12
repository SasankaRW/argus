"""Talking with Ari like a conversation, on the PC (ari_listen uses this).

What modern voice agents do (Pipecat, LiveKit Agents, OpenAI Realtime), done locally:

1. Voice activity: Silero VAD (the ONNX model faster-whisper ships) scores every 32 ms of sound; speech starts after
   0.2 s of voice. Without it, a loudness gate does the same job, less well.
2. End of turn: a short pause doesn't mean you're done. When you pause, Smart Turn v3 (an 8 MB model that listens
   to how the sentence sounds) says whether you finished; if not, Ari waits (up to 2.5 s of silence) so you can
   finish the thought. Without the model, 0.8 s of silence ends the turn. The words so far count too: after "and",
   "remind me to" or a comma Ari waits 2.5x longer (3 s at most), after a full question a little less.
3. Conversation mode: after "Hey Ari" you just talk back and forth; it ends after 20 s of quiet, or when you say
   "thanks Ari" / "that's all" / "bye".
4. Barge-in: while Ari talks, your voice (clearly louder than the speakers' echo, for 0.5 s) pauses it at once.
   What you said is written down: Ari's own words coming back, or just "mm" / "yeah", and it carries on where it
   paused (false-interruption recovery); anything else stops it, and what you said is the next turn.
5. Sentence by sentence: the answer is spoken a sentence at a time, the first one as soon as it is ready.
6. No beeping while an answer takes a while: a short spoken "hmm, let me check" at most.

Everything here is plain logic with the audio, models and Argus passed in, so it can be tested without sound.
"""

from __future__ import annotations

import hashlib
import io
import logging
import random
import re
import threading
import time
import urllib.request
import zipfile
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..expressive import phrases

log = logging.getLogger("argus.voice_live")
RATE = 16000
FRAME = 512  # 32 ms: what Silero scores at a time

# ------------------------------------------------------------------ voice activity (Silero)


class Silero:
    """Silero VAD, one 32 ms frame at a time (state kept between frames). Takes faster-whisper's
    silero_vad_v6.onnx (inputs input/h/c) or the classic silero_vad.onnx (input/state/sr)."""

    def __init__(self, path: str | Path):
        import numpy as np
        import onnxruntime as ort  # type: ignore[import-not-found]

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.log_severity_level = 4
        self.s = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"], sess_options=opts)
        self.v6 = "h" in {i.name for i in self.s.get_inputs()}
        self.np = np
        self.reset()

    def reset(self) -> None:
        np = self.np
        self.ctx = np.zeros((1, 64), dtype=np.float32)
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros((1, 1, 128), dtype=np.float32)
        self.state = np.zeros((2, 1, 128), dtype=np.float32)

    def __call__(self, frame) -> float:
        np = self.np
        x = np.concatenate([self.ctx, np.asarray(frame, dtype=np.float32).reshape(1, FRAME)], axis=1)
        if self.v6:
            out, self.h, self.c = self.s.run(None, {"input": x, "h": self.h, "c": self.c})
        else:
            out, self.state = self.s.run(None, {"input": x, "state": self.state, "sr": np.array(RATE, dtype=np.int64)})
        self.ctx = x[:, -64:]
        return float(np.asarray(out).reshape(-1)[0])


def silero_path() -> Path | None:
    """faster-whisper's copy of the Silero model (installed with Ari's hearing)."""
    try:
        import faster_whisper  # type: ignore[import-not-found]
    except ImportError:
        return None
    p = Path(faster_whisper.__file__).parent / "assets" / "silero_vad_v6.onnx"
    return p if p.exists() else None


class Quiet:
    """In front of the voice model: a plainly silent frame (not much above the room's background) is scored 0
    without running the model, so a quiet room costs next to nothing. After anything louder the model runs for a
    while (`hang_s`), so a word's start and end are still scored by it."""

    def __init__(self, vad: Callable[[Any], float], ratio: float = 2.5, least: float = 0.002, hang_s: float = 0.6):
        self.vad, self.ratio, self.least = vad, ratio, least
        self.floor = 0.004
        self.hang_frames = round(hang_s * RATE / FRAME)
        self.hang = 0
        self.ran = self.skipped = 0

    def __call__(self, frame) -> float:
        import numpy as np

        rms = float(np.sqrt(np.mean(np.square(frame)))) if len(frame) else 0.0
        # the background: follows quiet quickly, noise only slowly (a fan coming on)
        self.floor = 0.9 * self.floor + 0.1 * rms if rms < self.floor else 0.999 * self.floor + 0.001 * rms
        if rms >= max(self.floor * self.ratio, self.least):
            self.hang = self.hang_frames
        elif self.hang > 0:
            self.hang -= 1
        else:
            self.skipped += 1
            return 0.0
        self.ran += 1
        return self.vad(frame)

    def share_skipped(self) -> float:
        """How much of the time the model was not needed (since last asked)."""
        n = self.ran + self.skipped
        out = self.skipped / n if n else 0.0
        self.ran = self.skipped = 0
        return out


class LoudnessVad:
    """Without Silero: louder than the room's background (learned as it goes) counts as voice."""

    def __init__(self, ratio: float = 3.0):
        self.floor, self.ratio = 0.004, ratio

    def __call__(self, frame) -> float:
        import numpy as np

        rms = float(np.sqrt(np.mean(np.square(frame)))) if len(frame) else 0.0
        level = max(self.floor * self.ratio, 0.01)
        if rms < level:
            self.floor = 0.98 * self.floor + 0.02 * rms
        return min(1.0, rms / (2 * level))


# ------------------------------------------------------------------ end of turn (Smart Turn v3)

SMART_TURN_WHEEL = ("https://files.pythonhosted.org/packages/10/fe/566fd73f43e66ce48b9a7e5dfa9cf79c713184978681708ac5c109c"
                    "233ee/pipecat_ai-1.12.0-py3-none-any.whl")
SMART_TURN_WHEEL_SHA = "4cd3dc071b7b64da7ac700a26a224b773ae6ef8d6694a4566332d2e5e39ed6d9"
SMART_TURN_MEMBER = "pipecat/audio/turn/smart_turn/data/smart-turn-v3.2-cpu.onnx"
SMART_TURN_SHA = "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f"


def ensure_smart_turn(models: Path, fetch: Callable[[str], bytes] | None = None) -> Path | None:
    """The Smart Turn v3.2 model (BSD 2-Clause, by Daily), taken once from the pipecat-ai wheel on PyPI and checked
    by SHA-256. None when it can't be had (the turn then ends on silence alone)."""
    out = models / "smart-turn-v3.2-cpu.onnx"
    if out.exists() and hashlib.sha256(out.read_bytes()).hexdigest() == SMART_TURN_SHA:
        return out
    try:
        if fetch is None:
            with urllib.request.urlopen(SMART_TURN_WHEEL, timeout=120) as r:  # noqa: S310 - a fixed https URL
                wheel = r.read()
        else:
            wheel = fetch(SMART_TURN_WHEEL)
        if hashlib.sha256(wheel).hexdigest() != SMART_TURN_WHEEL_SHA:
            log.warning("smart turn download didn't match its checksum; not used")
            return None
        data = zipfile.ZipFile(io.BytesIO(wheel)).read(SMART_TURN_MEMBER)
        if hashlib.sha256(data).hexdigest() != SMART_TURN_SHA:
            return None
        models.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        log.info("smart turn model saved", extra={"path": str(out)})
        return out
    except Exception as e:  # noqa: BLE001 - optional: offline, PyPI down, ...
        log.warning("no smart turn model", extra={"error": str(e)[:200]})
        return None


class SmartTurn:
    """Did the speaker finish? (the last 8 s of their audio -> probability)."""

    def __init__(self, path: str | Path):
        import onnxruntime as ort  # type: ignore[import-not-found]

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 4
        self.s = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"], sess_options=opts)

    def __call__(self, audio) -> float:
        import numpy as np

        from ..whisper_features import compute_whisper_log_mel_features

        a = np.asarray(audio, dtype=np.float32)
        n = 8 * RATE
        a = a[-n:] if len(a) > n else np.pad(a, (n - len(a), 0))
        feats = compute_whisper_log_mel_features(a, do_normalize=True)[None, ...]
        return float(np.asarray(self.s.run(None, {"input_features": feats})[0]).reshape(-1)[0])


# ------------------------------------------------------------------ does the sentence sound finished?

# Words a sentence does not stop on: after one of these you are about to say more
_OPEN_WORDS = frozenset(("and but or so because the a an to of with for um uh er erm like if then my your our their "
                         "that which who in on at from about as than also plus cause cos by into onto his her its "
                         "is are was were am be i i'm").split())
# "can you", "what's the", "remind me to": a request that has only just begun
_DANGLING = re.compile(r"(?:\b(?:can|could|would|will) you|\bwhat(?:'s| is) (?:the|my|a)|\bhow (?:do|can|would) i|"
                       r"\b(?:tell|remind|show|give|help) me(?: to)?|\bi (?:want|need|'d like|would like) to|"
                       r"\bplease)\W*$", re.I)
# Short requests that are complete as they stand, even said without a full stop
_COMMAND = re.compile(r"^\W*(?:open|close|play|pause|stop|resume|skip|mute|unmute|lock|cancel|next|previous|"
                      r"turn (?:on|off|up|down)|set|what time|what's the time|what's the weather|"
                      r"how's the weather|thanks?|that's all)\b.*\w\W*$", re.I)


def ending(text: str) -> str:
    """How the words so far end: "open" (more is coming: "remind me to call my", a trailing comma), "closed" (a full
    question or a known command) or "" (can't tell: also when nothing was heard yet)."""
    t = " ".join((text or "").split())
    if not t:
        return ""
    if t.endswith(("?", "!")):
        return "closed"
    if t.endswith((",", "...", "\u2026", ";", ":", "-")):
        return "open"
    words = re.findall(r"[\w']+", t.lower())
    if not words:
        return ""
    if words[-1] in _OPEN_WORDS or _DANGLING.search(t):
        return "open"
    if t.endswith(".") or _COMMAND.match(t):
        return "closed"
    return ""


def is_backchannel(text: str) -> bool:
    """Only "mm", "yeah", "okay", "uh huh", "right": you are listening, not taking over."""
    return bool(BACKCHANNEL.match(text or ""))


# ------------------------------------------------------------------ turns: who is talking, when you're done


@dataclass
class Turns:
    """Feed it every frame with its voice score; it says when you start, when you finished a turn (with the audio),
    and when you talk over Ari. No audio devices or models in here."""

    finished: Callable[[Any], float] | None = None  # Smart Turn: audio -> P(finished); None: silence decides
    start_s: float = 0.2  # voice this long = speech started
    pause_s: float = 0.2  # a pause this long: ask Smart Turn
    max_pause_s: float = 2.5  # silence this long ends the turn whatever Smart Turn says
    no_model_pause_s: float = 0.8  # without Smart Turn
    max_turn_s: float = 15.0
    pre_s: float = 0.4  # audio kept from just before the voice started
    on: float = 0.5  # voice score that counts as voice
    off: float = 0.35  # ... and as silence
    barge_on: float = 0.8  # while Ari talks: a stricter score (its own voice comes back through the mic)
    barge_s: float = 0.3  # voice this long, in a row, over Ari's talking = interrupting (the listener passes 0.5)
    # What you have said so far, in words (the island's live words), or "" when not known: lets a pause after "and" or
    # "remind me to" wait longer than one after "what time is it?". None: only the sound decides, as before.
    words: Callable[[], str] | None = None
    open_factor: float = 2.5  # an unfinished ending needs this many times the usual silence...
    open_max_s: float = 3.0  # ...but never more than this (the hard maximum for an unfinished ending)
    closed_factor: float = 0.75  # a finished ending needs this much of the usual silence (no model only)
    _pre: deque = field(default_factory=lambda: deque(maxlen=13))
    _buf: list = field(default_factory=list)
    _voice_s: float = 0.0
    _quiet_s: float = 0.0
    _talking: bool = False
    _asked_at_quiet: float = -1.0
    _verdict: bool | None = None  # Smart Turn's answer for this pause
    quiet_at_end: float = 0.0  # how long it had been quiet when the last turn ended

    def reset(self) -> None:
        self._buf, self._voice_s, self._quiet_s, self._talking, self._asked_at_quiet = [], 0.0, 0.0, False, -1.0
        self._verdict = None
        self._pre.clear()

    @property
    def talking(self) -> bool:
        return self._talking

    def feed(self, frame, voice: float, ari_talking: bool = False) -> tuple[str, Any] | None:
        """-> ("start", None) | ("barge", None) | ("end", audio) | None."""
        dt = FRAME / RATE
        on = self.barge_on if ari_talking and not self._talking else self.on
        if not self._talking:
            self._pre.append(frame)
            self._voice_s = self._voice_s + dt if voice >= on else 0.0
            need = self.barge_s if ari_talking else self.start_s
            if self._voice_s >= need:
                self._talking, self._buf, self._quiet_s, self._asked_at_quiet = True, list(self._pre), 0.0, -1.0
                self._verdict = None
                self._pre.clear()
                return ("barge", None) if ari_talking else ("start", None)
            return None
        self._buf.append(frame)
        self._quiet_s = self._quiet_s + dt if voice < self.off else 0.0
        if self._quiet_s == 0.0:
            self._asked_at_quiet, self._verdict = -1.0, None
        if len(self._buf) * dt >= self.max_turn_s:
            return self._end()
        how = self._how_it_ends() if self._quiet_s >= self.pause_s else ""
        if self.finished is None:
            need = self.no_model_pause_s
            if how == "open":
                need = min(need * self.open_factor, self.open_max_s)
            elif how == "closed":
                need = need * self.closed_factor
            return self._end() if self._quiet_s >= need else None
        # Smart Turn is asked once per pause. An unfinished ending ("...and my") does not take its "finished" yet:
        # it waits for a longer silence (open_factor x the usual 0.8 s, never past open_max_s), then goes by the verdict
        hold = min(self.no_model_pause_s * self.open_factor, self.open_max_s) if how == "open" else 0.0
        if self._quiet_s >= (self.open_max_s if how == "open" else self.max_pause_s):
            return self._end()
        if self._quiet_s >= self.pause_s and self._asked_at_quiet < 0:
            self._asked_at_quiet = self._quiet_s  # ask once per pause
            import numpy as np

            try:
                self._verdict = self.finished(np.concatenate(self._buf)) >= 0.5
            except Exception as e:  # noqa: BLE001 - fall back to silence
                log.warning("smart turn failed", extra={"error": str(e)[:200]})
                self._verdict = self._quiet_s >= self.no_model_pause_s
        if self._verdict and self._quiet_s >= hold:
            return self._end()
        return None

    def _how_it_ends(self) -> str:
        """"open", "closed" or "" for the words so far (see `ending`); "" when the words aren't known."""
        if self.words is None:
            return ""
        try:
            return ending(self.words())
        except Exception as e:  # noqa: BLE001 - the words are only a hint
            log.info("words for the turn failed", extra={"error": str(e)[:100]})
            return ""

    def so_far(self, seconds: float = 10.0) -> Any:
        """The last `seconds` of what you are saying now (for the live words on the island)."""
        import numpy as np

        keep = max(1, round(seconds * RATE / FRAME))
        return np.concatenate(self._buf[-keep:]) if self._buf else np.zeros(0, dtype=np.float32)

    def _end(self) -> tuple[str, Any]:
        import numpy as np

        audio = np.concatenate(self._buf) if self._buf else np.zeros(0, dtype=np.float32)
        self.quiet_at_end = self._quiet_s
        self._buf, self._talking, self._voice_s, self._quiet_s = [], False, 0.0, 0.0
        return ("end", audio)


# ------------------------------------------------------------------ what was said, in a conversation

# A pause shorter than this does not end what you are saying: bits that arrive within it are one question
JOIN_GAP_S = 1.2

# "okay, give me a moment", "one sec", "hold on": at the end of what you said (or all of it), after a pause mark
HOLD = re.compile(r"^(?P<before>(?:.*?[.,!?…]\s*)?)(?:(?:ok(?:ay)?|so|um+|uh+)[\s,]+)*"
                  r"(?:give me a (?:moment|sec(?:ond)?|minute|bit)|one (?:sec(?:ond)?|moment|minute)|"
                  r"just a (?:sec(?:ond)?|moment|minute)|hold on|"
                  r"wait(?: a (?:sec(?:ond)?|moment|minute|bit))?|let me think)\W*$", re.I)
# Ari's answer asks you something open (not a yes/no "Shall I?", which comes as `pending`)
_ASKS = re.compile(r"\?\s*(?:\[\w+\]\s*)?$")


def asks_you(reply: str) -> bool:
    """Ari's answer ends with a question to you ("How was your day?")."""
    return bool(_ASKS.search(reply.strip()))


_MISHEARD_WAKE = re.compile(r"^\W*(?:(?:uh|um|so|oh|okay|ok)[\s,.]+)?(?:hey|hi|hay|ok|okay)[\s,.]+(?P<name>[\w'-]+)"
                            r"[\s,.!?]*", re.I)
_NOT_A_NAME = set(("can could would will what what's whats how how's where when who why is are do does did i"
                   " i'm you please the open play close turn set tell show find check read send text call start"
                   " stop put give make let's lets there so and listen look").split())


def misheard_wake_rest(text: str) -> str | None:
    """The quick look heard "Hey Ari" but the full listen wrote "Hey, Yachty, open Spotify": what comes after the
    greeting and the misheard name ("" when that was all). "Hey, can you ..." keeps "can you ..." (no name there)."""
    m = _MISHEARD_WAKE.match(text)
    if not m:
        return None
    if m.group("name").lower() in _NOT_A_NAME:
        return text[m.start("name"):].strip()
    return text[m.end():].strip()


BYE = re.compile(r"^\W*(?:(?:ok(?:ay)?|thanks?|thank you|cheers)[\s,]*(?:ari)?[\s,.!]*)?(?:that'?s all|that is all|"
                 r"bye|good ?bye|see you|that'?ll be all|nothing else|i'?m done|stop listening)\b|"
                 r"^\W*(?:thanks?|thank you)(?:[\s,]+ari)?\W*$", re.I)
_BC = r"(?:mm+[- ]?hm+|mm+|hmm+|uh[- ]?huh|mhm|yeah|yep|yes|ok(?:ay)?|right|sure|i see|got it|cool|nice|aha|oh)"
BACKCHANNEL = re.compile(rf"^\W*{_BC}(?:[\s,.]+{_BC})*\W*$", re.I)


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", s.lower())


GREETING = re.compile(r"^\W*(?:hey|hi|hay|ok|okay)\b", re.I)


def as_lang(v: Any) -> dict:
    """The language check's answer as {accepted, top, top_p} (an older check gives only the share)."""
    if isinstance(v, dict):
        return v
    return {"accepted": float(v), "top": "?", "top_p": 0.0}


def not_for_ari(lang: dict, following: bool) -> str | None:
    """Why this isn't for Ari, or None. Only clear cases count: accented English spreads the guess over several
    languages (your English scored 0.16-0.58 "English" on the small model), so a low English score alone is not
    enough. After "Hey Ari" it must clearly be another language; words said without it after an answer (a video, the
    room) need the other language only to come first."""
    accepted = float(lang.get("accepted") or 0.0)
    top, top_p = str(lang.get("top") or "?"), float(lang.get("top_p") or 0.0)
    ours = top in (lang.get("accept") or ["en"]) or top == "?"
    if ours:
        return None
    if following and accepted < 0.3:
        return f"another language ({top} {top_p:.0%}, English {accepted:.0%}), said without Hey Ari"
    if top_p >= 0.6 and accepted < 0.2:
        return f"another language ({top} {top_p:.0%}, English {accepted:.0%})"
    return None


def echo_of(heard: str, speaking: str) -> bool:
    """Is what the mic heard just Ari's own words coming back? (most of its words are in what Ari is saying)"""
    h, s = _words(heard), set(_words(speaking))
    return bool(h) and sum(w in s for w in h) / len(h) >= 0.6


def sentences(text: str) -> list[str]:
    """Split an answer to be spoken a sentence at a time. The first piece stays short (it decides how soon Ari
    starts talking): a long first sentence is cut at its first comma, and only a tiny one ("Hi.") is joined to the
    next. Later short bits are kept with the next one (a voice reading every few words sounds choppy)."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", text.strip()) if p.strip()]
    out: list[str] = []
    for p in parts:
        if out and len(out[-1]) < (10 if len(out) == 1 else 25):
            out[-1] = f"{out[-1]} {p}"
        else:
            out.append(p)
    if out and len(out[0]) > 60:
        m = re.search(r"[,;:\u2014]\s+", out[0][18:])  # the first comma after at least 18 characters
        if m and 18 + m.end() < len(out[0]) - 12:
            cut = 18 + m.end()
            out[0:1] = [out[0][:cut].strip(), out[0][cut:].strip()]
    return out or ([text.strip()] if text.strip() else [])


def tagged(ps: list[tuple[str, str]]) -> list[str]:
    """Phrases as sentences to speak, each with the mood it is said in ("[calm] ...")."""
    return [f"[{m}] {p}" if m != "neutral" else p for m, w in ps for p in sentences(w)]


def _takes_partial(fn: Callable) -> bool:
    import inspect

    try:
        return len(inspect.signature(fn).parameters) >= 2
    except (TypeError, ValueError):
        return False


def after_spoken(final: str, spoken: str) -> str | None:
    """What of the final reply is left once `spoken` (its start, streamed earlier) has been said; None when the final
    reply doesn't start that way (it was written again). Letters and digits are compared; tags, punctuation and
    spaces are ignored."""
    want = [c for c in re.sub(r"\[[^\]]*\]", "", spoken).lower() if c.isalnum()]
    if not want:
        return None
    k = 0
    i = 0
    text = final
    while i < len(text) and k < len(want):
        if text[i] == "[":  # a tag: skip it
            j = text.find("]", i)
            if j > 0:
                i = j + 1
                continue
        c = text[i].lower()
        if c.isalnum():
            if c != want[k]:
                return None
            k += 1
        i += 1
    if k < len(want):
        return None
    while i < len(text) and not text[i].isalnum() and text[i] != "[":
        i += 1  # the sentence end that was said too
    return text[i:].strip()


_SMALL = {"the", "a", "an", "and", "or", "to", "of", "is", "it", "my", "me", "you", "what", "what's", "how", "can",
          "could", "please", "for", "in", "on", "at", "about", "ari", "hey", "tell", "do", "does"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in _SMALL and len(w) > 2}


def joined(before: str, after: str) -> str:
    """Two bits of one utterance as one ("Yeah." + "Read it" -> "Yeah. Read it")."""
    return f"{before.strip()} {after.strip()}".strip()


@dataclass
class Talk:
    """The conversation: wake phrase, back and forth without it, barge-in, ending. Uses `Turns` for the audio, and
    is handed everything that touches the world (so it can be tested without sound)."""

    turns: Turns
    transcribe: Callable[[Any], str]  # the good model (ari.whisper_model)
    wake_rest: Callable[[str], str | None]  # text -> what follows "Hey Ari", or None
    ask: Callable[[str], dict]  # text -> Ari's answer {reply, pending}
    player: Any  # .say(sentences), .pause(), .resume(), .stop(), .busy (bool), .text (what it's saying)
    report: Callable[[str], None] = lambda phase: None
    chime: Callable[[], None] = lambda: None
    clock: Callable[[], float] = time.monotonic
    idle_s: float = 20.0  # conversation ends after this long without you speaking
    transcribe_wake: Callable[[Any], str] | None = None  # the small model, for "is this for Ari?" (first 3 s)
    on_false_barge: Callable[[], None] = lambda: None  # it was Ari's own voice: be harder to interrupt
    in_talk_until: float = 0.0
    live_words: Callable[[Any], str] | None = None  # the small model: audio so far -> words (shown while you talk)
    show: Callable[[str, str], None] | None = None  # (phase, text): the island's words
    live_every_s: float = 1.0
    run: Callable[[Callable[[], None]], None] = lambda f: threading.Thread(target=f, daemon=True).start()
    # The timeline (Helios > Ari > Timeline): speech that wasn't taken as a request and why, and how long an answer
    # took from the moment you finished speaking. `last_heard`: how the newest request was heard (sent with it).
    on_ignored: Callable[[dict], None] = lambda d: None
    on_answered: Callable[[dict], None] = lambda d: None
    last_heard: dict = field(default_factory=dict)
    quiet: Callable[[], bool] = lambda: False  # in a call or a game: answers are shown on the island, not spoken
    # After an answer, is this (said without "Hey Ari") for Ari? The listener says no while the PC plays sound and
    # for long streams of words (a video, a call). Skipped when Ari asked something or you pressed Talk.
    follow_ok: Callable[[str], bool] = lambda text: True
    # audio -> {accepted, top, top_p} (or just how sure it is a language Ari understands, 0..1). Talk in another
    # language is not for Ari, however Whisper writes it down (see not_for_ari).
    # Whisper writes it down. Stricter for words said without "Hey Ari" after an answer.
    language: Callable[[Any], Any] | None = None
    # "Give me a moment", "one sec": Ari keeps listening this long for the rest, and joins it to what came before
    hold_s: float = 45.0
    # After Ari asked you something ("How was your day?"), your answer may be long: a turn can last this long
    long_turn_s: float = 45.0
    _called: bool = False  # the Talk button or "Hey Ari" alone: the next words are a request, never the TV
    _awaiting: bool = False  # Ari asked something ("Shall I?"), or Talk / "Hey Ari" alone: the next words are ours
    _held_text: str = ""  # what you said before "give me a moment"
    _hold_until: float = 0.0
    _turn_s: float = 0.0  # Turns.max_turn_s as it was set (a long answer raises it for one turn)
    _live_at: float = 0.0
    _live_busy: bool = False
    _live_text: str = ""
    _gen: int = 0
    _following: bool = False  # "following" was reported for this answer (the island's follow-up ring)
    paused_for_barge: bool = False
    # Ask in the background (the PC's listener): the loop keeps listening while Ari works. Only ever one question is
    # in flight: words said before its answer starts being spoken are joined to it and ask again (the old one is
    # cancelled); a new question waits until the previous reply is saved. False: ask and wait, as before.
    ask_async: bool = False
    # A pause shorter than this does not end what you say: bits within it are one question (0: ask at once)
    join_gap_s: float = 0.0
    cancel: Callable[[], None] = lambda: None  # the question in flight is no longer wanted (stop the model if cheap)
    slow_after_s: float = 15.0  # no answer yet after this long: "Still on it." (once)
    _ask_seq: int = 0
    _open: dict = field(default_factory=dict)  # seq -> {"q", "at", "slow", "spoken", "muted"}: the question in flight
    _pending: dict | None = None  # {"text", "due", "heard"}: said, waiting out the gap (and for the reply in flight)
    _lock: Any = field(default_factory=threading.RLock)

    @property
    def in_conversation(self) -> bool:
        return self.clock() < self.in_talk_until

    @property
    def live_text(self) -> str:
        """What you have said in the turn so far, as last heard (empty before the first look)."""
        return self._live_text

    @property
    def waiting(self) -> bool:
        """Something you said is waiting out the pause gap (the clock must tick often)."""
        return self._pending is not None

    def wake(self) -> None:
        """The island's Talk button: listen now, no wake phrase needed."""
        with self._lock:
            self.player.stop()
            self.chime()
            self.report("listening")
            self._awaiting = True
            self._called = True
            self._keep_talking()

    def frame(self, frame, voice: float) -> str | None:
        with self._lock:
            return self._frame(frame, voice)

    def _frame(self, frame, voice: float) -> str | None:
        ev = self.turns.feed(frame, voice, ari_talking=self.player.busy and not self.paused_for_barge)
        if ev is None:
            self._live()
            return None
        kind, audio = ev
        if kind == "barge":
            self.player.pause()  # stop talking the moment you do; decide below once we know what you said
            self.paused_for_barge = True
            self.report("listening")
            return "barge"
        if kind == "start":
            if self.in_conversation:
                self.report("listening")
            return "start"
        return self._turn(audio)

    def _live(self) -> None:
        """While you talk (in a conversation), now and then hear what you've said so far and put it on the island."""
        if self.live_words is None or self.show is None or not self.turns.talking:
            return
        if not (self.in_conversation or self.paused_for_barge) or self._live_busy:
            return
        now = self.clock()
        if now - self._live_at < self.live_every_s:
            return
        self._live_at, self._live_busy = now, True
        audio, gen = self.turns.so_far(), self._gen

        def work() -> None:
            try:
                text = " ".join((self.live_words(audio) or "").split())  # type: ignore[misc]
                if gen == self._gen and self.turns.talking and text and text != self._live_text:
                    self._live_text = text
                    tail = text if len(text) <= 70 else "… " + text[-68:].split(" ", 1)[-1]
                    self.show("listening", tail)  # type: ignore[misc]
            except Exception as e:  # noqa: BLE001 - the words are a nicety
                log.info("live words failed", extra={"error": str(e)[:100]})
            finally:
                self._live_busy = False

        self.run(work)

    def _turn(self, audio) -> str | None:
        t_end = self.clock()
        self._gen += 1  # words still being worked out for this turn are no longer wanted
        self._live_text = ""
        barged, self.paused_for_barge = self.paused_for_barge, False
        self.last_heard = {}
        self._restore_turn_length()
        woke = False  # "Hey Ari" was heard at the start (by the quick look)
        if not (barged or self.in_conversation) and self.transcribe_wake is not None:
            head = (self.transcribe_wake(audio[: 3 * RATE]) or "").strip()  # quick look: was it "Hey Ari …"?
            second = False
            if self.wake_rest(head) is None and GREETING.match(head) and len(head.split()) <= 6:
                # "Hey, I did it": the small model often mishears "Hey Ari". A second, better listen to the start
                again = (self.transcribe(audio[: 3 * RATE]) or "").strip()
                if self.wake_rest(again) is not None:
                    log.info("wake phrase found on a second listen", extra={"first": head[:60], "second": again[:60]})
                    head, second = again, True
                else:  # it started like "Hey ...": maybe you, misheard. Shown on the timeline (background talk isn't)
                    self.on_ignored({"why": "no wake phrase", "text": again or head})
            if self.wake_rest(head) is None:
                if head:
                    log.info("ignored: no wake phrase", extra={"text": head[:80]})
                return None
            self.last_heard = {"second_listen": True} if second else {}
            woke = True
        lang: dict = {}
        if self.language is not None:
            following = self.in_conversation and not barged and not self._awaiting
            lang = as_lang(self.language(audio))
            why = not_for_ari(lang, following)
            if why:
                log.info(f"ignored: {why}", extra={**lang, "following": following})
                self.on_ignored({"why": why, "lang": lang.get("top"), "top_p": lang.get("top_p"),
                                 "english": lang.get("accepted")})
                if barged:
                    self.player.resume()  # someone talking in the room: Ari carries on
                    return "resumed"
                return None
        text = (self.transcribe(audio) or "").strip()
        if barged:
            if not text or echo_of(text, self.player.text):
                self.on_false_barge()
                self.player.resume()  # its own voice (or a cough): carry on where it paused
                return "resumed"
            if BACKCHANNEL.match(text):
                self.player.resume()  # "mm", "yeah": you're listening, not interrupting
                return "resumed"
            self.player.stop()
            for o in self._open.values():  # an answer already being said: not said any more
                if o["spoken"]:
                    o["muted"] = True
        if not text:
            return None
        rest = self.wake_rest(text)
        if rest is None and woke:
            rest = misheard_wake_rest(text)  # the quick look heard "Hey Ari", the full listen "Hey, Yachty"
        if rest is None and not (self.in_conversation or barged or self.transcribe_wake is not None):
            return None  # not for Ari
        if rest is None and not barged and self.in_conversation and not self._awaiting and not self.follow_ok(text):
            log.info("heard after an answer, not for Ari", extra={"text": text[:80]})
            return None
        command = (rest if rest is not None else text).strip(" ,.!?")
        if (self.in_conversation or barged) and BYE.match(text):  # "thanks Ari": not a wake phrase
            command = text
        if not command:  # "Hey Ari" alone: listening
            self.chime()
            self.report("listening")
            self._awaiting = True
            self._called = True
            self._following = True  # waiting for the command: plain "listening", not the follow-up ring
            self._keep_talking()
            return "wake"
        hold = HOLD.match(command)
        if hold:  # "My day was... okay, give me a moment": keep listening for the rest, say nothing yet
            before = hold.group("before").strip()  # "My day was...", "In the morning,": kept as said
            if self._pending is not None:  # "Yeah. Hold on": what came first is kept with it
                self._held_text = joined(self._held_text, self._pending["text"])
                self._pending = None
            self._held_text = f"{self._held_text} {before}".strip()
            self._hold_until = self.clock() + self.hold_s
            self.in_talk_until = max(self.in_talk_until, self._hold_until)
            self._awaiting = True
            self._following = True
            self.report("listening")
            log.info("holding on for the rest", extra={"so_far": self._held_text[:80]})
            return "hold"
        if self._held_text:
            command = f"{self._held_text} {command}".strip()
            self._held_text = ""
        self._hold_until = 0.0
        if BYE.match(command):
            self._pending = None
            if self._open:
                self._abandon()
            self.in_talk_until = 0.0
            self.player.say(["Okay."])
            self.report("idle")
            return "bye"
        self._following = False
        heard = {**({k: lang.get(k) for k in ("accepted", "top", "top_p")} if lang else {}),
                 **({"second_listen": True} if self.last_heard.get("second_listen") else {}),
                 **({"follow_up": True} if self.in_conversation and not barged else {}),
                 # no "Hey Ari" this time and not called with Talk: argusd checks it was said to Ari (the TV?)
                 **({"no_wake": True} if self.in_conversation and not barged and rest is None and not self._called
                    else {})}
        log.info("heard", extra={"text": command, **({"english": lang.get("accepted"), "lang": lang.get("top")}
                                                      if lang else {})})
        if self._pending is not None:  # more of the same utterance (a pause is not the end)
            command = joined(self._pending["text"], command)
            heard = {**self._pending["heard"], **heard}
        else:
            cur = self._open.get(self._ask_seq)
            if cur is not None and not cur["spoken"]:  # still thinking: what you add is part of the question
                command = joined(cur["q"], command)
                self._abandon()
        quiet = max(0.0, self.turns.quiet_at_end)
        self._pending = {"text": command, "heard": heard, "due": t_end + max(0.0, self.join_gap_s - quiet)}
        self._awaiting = True  # the next words, if any, are still part of this
        if self.show is not None:
            self.show("thinking", command)  # the island keeps what you said on show while Ari works
        else:
            self.report("thinking")
        self._keep_talking()
        self._pump()
        return command

    def _abandon(self) -> None:
        """The question in flight is replaced: its answer, streamed or whole, is never spoken."""
        for seq in list(self._open):
            self._open.pop(seq)
            log.info("question replaced before its answer", extra={"seq": seq})
        try:
            self.cancel()
        except Exception as e:  # noqa: BLE001 - stopping the model is a nicety
            log.info("could not cancel", extra={"error": str(e)[:100]})

    def _pump(self) -> None:
        """Send the waiting question once the gap has passed, you are not talking and no reply is still on its way."""
        p = self._pending
        if p is None or self.turns.talking or self._open or self.clock() < p["due"]:
            return
        self._pending = None
        self._awaiting = False
        self._called = False
        command, self.last_heard = p["text"], p["heard"]
        self._ask_seq += 1
        seq = self._ask_seq
        self._open[seq] = {"q": command, "at": self.clock(), "slow": False, "spoken": False, "muted": False}
        streamed = {"text": "", "mood": "neutral"}
        if self.ask_async:
            self.run(lambda: self._answered(seq, command, self._call(seq, command, streamed), streamed))
            self._keep_talking()
            return
        self._answered(seq, command, self._call(seq, command, streamed), streamed)

    def _call(self, seq: int, command: str, streamed: dict) -> dict:
        def partial(text: str, mood: str) -> None:  # a reply still being written: its finished sentences now
            with self._lock:
                cur = self._open.get(seq)
                if cur is None or cur["muted"] or self.quiet():
                    return  # replaced, talked over, or quiet: no half answers
                if not text.startswith(streamed["text"]):
                    return
                new = text[len(streamed["text"]):].strip()
                if not new:
                    return
                ps = phrases(new, mood if not streamed["text"] else streamed["mood"])  # tags in the text win
                streamed["text"] = text
                if ps:
                    streamed["mood"] = ps[-1][0]
                if ps:
                    cur["spoken"] = True
                self.player.add(tagged(ps))

        try:
            return self.ask(command, partial) if _takes_partial(self.ask) else self.ask(command)
        except Exception as e:  # noqa: BLE001 - argusd down: say so, keep listening
            log.warning("could not reach Ari", extra={"error": str(e)[:200]})
            return {"reply": "Sorry, I can't reach Argus right now."}

    def _answered(self, seq: int, command: str, ans: dict, streamed: dict) -> None:
        """An answer is back (the turn is saved, so the next question sees it). One that was replaced or stopped
        is ignored; one you talked over is not said."""
        with self._lock:
            asked = self._open.pop(seq, None)
            if asked is None:
                return  # dropped (Stop) or replaced by a longer question
            try:
                self.on_answered({"answer_ms": round((self.clock() - float(asked.get("at") or self.clock())) * 1000),
                                  "spoken": not self.quiet() and not asked["muted"],
                                  "empty": not (ans.get("reply") or "").strip()})
            except Exception:  # noqa: BLE001 - the timeline is a nicety
                pass
            reply = (ans.get("reply") or "").strip()
            if asked["muted"]:
                reply = ""  # you talked over it: what you said next is the question now
            if reply:
                self._speak(reply, streamed)
            if self._pending is not None:
                self._pump()
                return
            if ans.get("pending"):
                self._awaiting = True  # "Shall I?": a plain yes / no is for Ari
            elif asks_you(reply):  # "How was your day?": your answer is for Ari, however long
                self._awaiting = True
                self._long_turn()
            self._keep_talking()

    def _speak(self, reply: str, streamed: dict) -> None:
        if self.quiet():  # in a call or a game: shown, not said
            if self.show is not None:
                self.show("done", reply)
            else:
                self.report("done")
            return
        rest = after_spoken(reply, streamed["text"]) if streamed["text"] else None
        if rest is not None:  # most of it is said already: the rest follows on
            self.player.add(tagged(phrases(rest, streamed["mood"])))
        else:
            # "[excited] We won! [sympathetic] Shame about the rain.": each sentence carries the mood it is said in
            self.player.say(tagged(phrases(reply)))

    def drop_pending(self) -> None:
        """Stop: answers still on their way are not said."""
        with self._lock:
            self._open.clear()
            self._pending = None
            self._awaiting = False

    def _keep_talking(self) -> None:
        self.in_talk_until = self.clock() + self.idle_s + 30.0  # the reply's own length is added by tick()

    def _long_turn(self) -> None:
        if not self._turn_s:
            self._turn_s = self.turns.max_turn_s
        self.turns.max_turn_s = max(self._turn_s, self.long_turn_s)

    def _restore_turn_length(self) -> None:
        if self._turn_s:
            self.turns.max_turn_s, self._turn_s = self._turn_s, 0.0

    def tick(self) -> None:
        """Call often: the quiet clock only runs once Ari has finished talking; at the end, back to waiting."""
        now = self.clock()
        with self._lock:
            self._pump()
            newest = self._open.get(self._ask_seq)
            if self.ask_async and newest and not newest["slow"] and now - newest["at"] > self.slow_after_s \
                    and not self.player.busy:
                newest["slow"] = True
                self.player.say(["Still on it."])
        if self.player.busy or self.turns.talking:
            if self.in_talk_until:
                self.in_talk_until = max(self.in_talk_until, now + self.idle_s)
            return
        if self._hold_until:
            if now < self._hold_until:
                return  # "give me a moment": still listening
            self._hold_until = 0.0
            if self._held_text:
                log.info("nothing more after \"give me a moment\"", extra={"dropped": self._held_text[:80]})
                self._held_text = ""
            self.in_talk_until = min(self.in_talk_until, now)
        if self.in_talk_until and self.in_talk_until > now + self.idle_s:
            self.in_talk_until = now + self.idle_s
        if self.in_talk_until and not self._following:  # answered: still listening, no "Hey Ari" needed
            self._following = True
            self.report("following")
        if self.in_talk_until and now >= self.in_talk_until:
            self.in_talk_until = 0.0
            self._following = False
            self._awaiting = False
            self.report("idle")


# ------------------------------------------------------------------ telling you from Ari's own voice


class EchoGate:
    """While Ari talks, its voice comes back through the mic and Silero rightly calls it speech. This learns how
    loud that echo is (the median of the last 1.5 s while Ari talks) and only lets through sound clearly louder:
    you, talking over it. Each time it was fooled anyway (the words were Ari's own), it gets a bit stricter.
    With headphones there is no echo and any voice gets through."""

    def __init__(self, ratio: float = 2.5, least: float = 0.01):
        self.ratio, self.least = ratio, least
        self._levels: deque = deque(maxlen=47)

    def __call__(self, frame, ari_talking: bool) -> bool:
        if not ari_talking:
            self._levels.clear()
            return True
        import numpy as np

        rms = float(np.sqrt(np.mean(np.square(frame)))) if len(frame) else 0.0
        echo = float(np.median(self._levels)) if len(self._levels) >= 8 else rms
        self._levels.append(rms)
        return len(self._levels) >= 8 and rms > max(self.least, self.ratio * echo)

    def fooled(self) -> None:
        self.ratio = min(self.ratio * 1.25, 6.0)


class PlaybackGuard:
    """The PC's own sound (a video, music, a call, Ari itself) comes back through the mic and sounds like someone
    talking. This listens to what the speakers play (WASAPI loopback, fed to `played`) and learns how much of it
    reaches the mic (the coupling, the median mic/speaker ratio while something plays). A mic frame no louder than
    that echo is the PC's sound, not you, and is ignored. While the PC plays, `active` is true: then only a clear
    "Hey Ari" wakes Ari (ari_listen.STRICT).

    With headphones nothing comes back: the coupling learns ~0 and everything you say gets through."""

    OWN_TAIL_S = 0.5  # the speakers still carry Ari's last word this long after it stopped

    def __init__(self, margin: float = 2.2, quiet: float = 0.006, window_s: float = 0.4, hold_s: float = 1.5,
                 clock: Callable[[], float] = time.monotonic, own: Callable[[], bool] | None = None):
        self.margin, self.quiet, self.window_s, self.hold_s, self.clock = margin, quiet, window_s, hold_s, clock
        self.own = own  # is Ari itself speaking now? (its voice is not "the PC playing something")
        self._played: deque = deque()  # (time, rms) of the speakers, the last window_s
        self._ratios: deque = deque(maxlen=300)  # mic / speakers while something plays (about 10 s)
        self._loud_at = -1e9
        self._other_at = -1e9  # the last time the speakers played something that wasn't Ari
        self._own_at = -1e9

    def played(self, rms: float) -> None:
        now = self.clock()
        if self.own is not None and self.own():
            self._own_at = now
        self._played.append((now, rms))
        while self._played and now - self._played[0][0] > self.window_s:
            self._played.popleft()
        if rms > self.quiet:
            self._loud_at = now
            if now - self._own_at > self.OWN_TAIL_S:
                self._other_at = now

    @property
    def active(self) -> bool:
        """The speakers played something just now (Ari included): its echo in the mic is not you."""
        return self.clock() - self._loud_at < self.hold_s

    @property
    def others(self) -> bool:
        """The PC is playing something other than Ari (a video, music, a call): then only a clear "Hey Ari" counts.
        Ari's own voice doesn't count, or what you say right after its answer would be thrown away."""
        return self.clock() - self._other_at < self.hold_s

    def coupling(self) -> float:
        if len(self._ratios) < 20:
            return 0.5  # not learned yet: assume a fair bit comes back (laptop / desk speakers)
        r = sorted(self._ratios)
        return r[len(r) // 2]

    def explains(self, mic_rms: float) -> bool:
        """True: this mic frame is just the PC's own sound coming back (ignore it)."""
        if not self.active:
            return False
        loud = max((r for _, r in self._played), default=0.0)  # the speakers over the last moment (the delay)
        if loud <= self.quiet:
            return False
        self._ratios.append(mic_rms / loud)
        return mic_rms <= self.margin * self.coupling() * loud


# ------------------------------------------------------------------ speaking: sentence by sentence, can pause


class Player:
    """Speaks an answer a sentence at a time: the first sentence plays while the next is being made. Pause and
    resume (for barge-in), stop, a soft "thinking" pulse and short cues (the chime). The sound card is reached
    through `open_stream(rate, callback)` (sounddevice in real life), so all of this can be tested without one.

    `synth(text)` -> (samples float32, rate) or None. `report(phase, text)` is told "speaking" and "done"."""

    TAIL_S = 0.35  # the room still rings this long after the last word: not you talking yet

    def __init__(self, synth: Callable[[str], tuple[Any, int] | None], open_stream: Callable[[int, Callable], Any],
                 report: Callable[[str, str], None] = lambda phase, text: None, rate: int = 22050,
                 clock: Callable[[], float] = time.monotonic, show: Callable[[str], None] = lambda text: None):
        import numpy as np

        self.np, self.synth, self.open_stream, self.report, self.clock, self.show = (
            np, synth, open_stream, report, clock, show)
        self.rate = rate
        self._stream: Any = None
        self._lock = threading.Lock()
        self._open_lock = threading.Lock()
        self._chunks: deque = deque()  # sound waiting to play (float32 arrays at self.rate)
        self._pos = 0
        self._cues: deque = deque()  # chime etc.: played over everything, never paused
        self._gen = 0  # bumped by say()/stop(): an older answer still being made is dropped
        self._making = False
        self._more: list[str] = []  # sentences added while the earlier ones are still being made (add())
        self._paused = False
        self._thinking = False
        self._think_t = 0
        self._ended_at = 0.0
        self._began = time.perf_counter()
        self._was_busy = False
        self.text = ""
        self.out_levels: deque = deque(maxlen=64)  # how loud each block Ari played was (rms), for the live view

    # --- the sound card's side (called every few ms from its thread)
    def callback(self, outdata, frames, t=None, status=None) -> None:  # noqa: ARG002 - sounddevice's signature
        np = self.np
        out = np.zeros(frames, dtype=np.float32)
        with self._lock:
            if not self._paused and not self._cues:  # a cue (the chime, "hmm, let me check") first
                n = 0
                while n < frames and self._chunks:
                    c = self._chunks[0]
                    take = min(frames - n, len(c) - self._pos)
                    out[n:n + take] = c[self._pos:self._pos + take]
                    n += take
                    self._pos += take
                    if self._pos >= len(c):
                        self._chunks.popleft()
                        self._pos = 0
                if n and not self._chunks and not self._making:
                    self._ended_at = self.clock()
            m = 0
            while m < frames and self._cues:
                c = self._cues[0]
                take = min(frames - m, len(c))
                out[m:m + take] += c[:take]
                m += take
                if take < len(c):
                    self._cues[0] = c[take:]
                else:
                    self._cues.popleft()
        outdata[:, 0] = out
        self.out_levels.append(float(np.sqrt(np.mean(np.square(out)))) if frames else 0.0)

    # --- Ari's side
    @property
    def busy(self) -> bool:
        """Talking (or about to, or the room still ringing). False while paused only to the sound card."""
        with self._lock:
            if self._chunks or self._making or self._cues:
                return True
            return self.clock() - self._ended_at < self.TAIL_S

    def _ensure(self, rate: int) -> None:
        with self._open_lock:
            self._ensure_locked(rate)

    def _ensure_locked(self, rate: int) -> None:
        if self._stream is not None and rate == self.rate:
            return
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception:  # noqa: BLE001
                pass
        self.rate = rate
        self._stream = self.open_stream(rate, self.callback)

    def say(self, parts: list[str]) -> None:
        """Speak these sentences in order (stops whatever was being said)."""
        parts = [p for p in parts if p.strip()]
        thinking = self._thinking
        self.stop()
        if not parts:
            return
        with self._lock:
            self._thinking = thinking  # the pulse goes on until the first sentence is ready
            self._gen += 1
            gen = self._gen
            self._making = True
            self.text = " ".join(parts)
        self.show(self.text)
        self._began = time.perf_counter()
        threading.Thread(target=self._make, args=(gen, parts), daemon=True, name="ari-voice").start()

    def add(self, parts: list[str]) -> None:
        """Speak these sentences after what is being said now, without stopping it (a reply arriving in pieces)."""
        parts = [p for p in parts if p.strip()]
        if not parts:
            return
        with self._lock:
            going = self._making or bool(self._chunks)
            self.text = f"{self.text} {' '.join(parts)}".strip() if going else " ".join(parts)
            if self._making:
                self._more.extend(parts)
                start = False
            else:
                self._making, start, gen = True, True, self._gen
        self.show(self.text)
        if start:
            self._began = time.perf_counter()
            threading.Thread(target=self._make, args=(gen, parts), daemon=True, name="ari-voice").start()

    def _make(self, gen: int, parts: list[str]) -> None:
        np = self.np
        first = True
        try:
            while True:
                for part in parts:
                    t0 = time.perf_counter()
                    got = self.synth(part)
                    if got is None:
                        continue
                    log.info("voice made", extra={"chars": len(part), "ms": int((time.perf_counter() - t0) * 1000),
                                                  "since_start_ms": int((time.perf_counter() - self._began) * 1000),
                                                  "first": first})
                    audio, rate = got
                    with self._lock:
                        if gen != self._gen:
                            return
                    self._ensure(rate)
                    with self._lock:
                        if gen != self._gen:
                            return
                        self._thinking = False
                        gap = np.zeros(int(0.12 * rate) if (self._chunks or not first) else 0, dtype=np.float32)
                        self._chunks.append(np.concatenate([gap, np.asarray(audio, dtype=np.float32)]))
                    if first:
                        self.report("speaking", self.text)
                        first = False
                with self._lock:
                    if gen != self._gen:
                        return
                    if not self._more:  # done: in the same lock as add() looks, so nothing added is lost
                        self._making, self._thinking = False, False
                        if not self._chunks:
                            self._ended_at = self.clock()
                        return
                    parts, self._more = self._more, []
        except Exception as e:  # noqa: BLE001 - the voice failing must not stop Ari listening
            log.warning("speaking failed", extra={"error": str(e)[:200]})
        finally:
            with self._lock:
                if gen == self._gen and self._making:  # it failed part way
                    self._making, self._thinking = False, False
                    self._more = []
                    if not self._chunks:
                        self._ended_at = self.clock()

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False

    def stop(self) -> None:
        with self._lock:
            self._gen += 1
            had = bool(self._chunks) or self._making
            self._chunks.clear()
            self._more = []
            self._pos, self._making, self._paused, self._thinking = 0, False, False, False
            if had:
                self._ended_at = self.clock()

    def thinking(self, on: bool) -> None:
        """Ari is working on an answer (silent: no beeping; the Helios pill and the spoken filler show it)."""
        if on:
            self._ensure(self.rate)
        with self._lock:
            self._thinking, self._think_t = on, 0

    def cue(self, samples, rate: int) -> None:
        """A short sound over everything (the chime)."""
        np = self.np
        self._ensure(self.rate)
        a = np.asarray(samples, dtype=np.float32)
        if rate != self.rate:
            a = np.interp(np.arange(0, len(a), rate / self.rate), np.arange(len(a)), a).astype(np.float32)
        with self._lock:
            self._cues.append(a)

    def filler(self, samples, rate: int) -> None:
        """A short spoken filler while Ari works ("hmm, let me check"): like a cue, then the soft pulse."""
        self.cue(samples, rate)
        with self._lock:
            self._thinking, self._think_t = True, 0

    def poll(self) -> None:
        """Call often: tells Argus when Ari has finished talking."""
        busy = self.busy
        if self._was_busy and not busy:
            self.report("done", self.text)
        self._was_busy = busy


def chime_samples(rate: int = RATE):
    """Two soft rising notes."""
    import numpy as np

    t = np.linspace(0, 0.12, int(rate * 0.12), endpoint=False)
    fade = np.minimum(1.0, np.minimum(t, 0.12 - t) / 0.01)
    return (np.concatenate([np.sin(2 * np.pi * 880 * t) * fade, np.sin(2 * np.pi * 1320 * t) * fade]) * 0.2
            ).astype(np.float32)


def wav_samples(data: bytes) -> tuple[Any, int]:
    import wave

    import numpy as np

    with wave.open(io.BytesIO(data)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        return a, w.getframerate()


FILLERS = ["[calm] Hmm, let me check.", "[calm] One sec.", "[calm] Okay, give me a moment.",
           "[calm] Mm, let me see.", "[cheerful] On it."]


class Fillers:
    """A few short fillers, made once in the background with Ari's voice, so one plays at once when an answer takes a
    moment (better than silence or a tone). `synth(text)` -> (samples, rate) or None."""

    def __init__(self, synth, texts: list[str] | None = None, rng: random.Random | None = None,
                 version: Any = None):
        self.ready: list[tuple] = []
        self.rng = rng or random.Random()
        self._last = -1
        self.synth, self.texts = synth, texts or FILLERS
        self.version = version  # () -> int: the voice changed when it does (the fillers are made again)
        self._made_for = version() if version else 0
        self._start()

    def _start(self) -> None:
        threading.Thread(target=self._make, args=(self.synth, self.texts), daemon=True, name="fillers").start()

    def _make(self, synth, texts, tries: int = 10, wait: float = 30) -> None:
        for _ in range(tries):  # Argus may still be starting
            for t in texts:
                try:
                    got = synth(t)
                except Exception:  # noqa: BLE001 - no voice yet: the pulse alone
                    got = None
                if got is not None:
                    self.ready.append(got)
            if self.ready:
                return
            time.sleep(wait)

    def pick(self):
        if self.version is not None and self.version() != self._made_for:  # a new voice: new fillers
            self._made_for = self.version()
            self.ready = []
            self._start()
            return None
        if not self.ready:
            return None
        i = self.rng.randrange(len(self.ready))
        if i == self._last and len(self.ready) > 1:
            i = (i + 1) % len(self.ready)
        self._last = i
        return self.ready[i]
