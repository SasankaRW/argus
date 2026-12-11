"""Spotify through its web API: play, pause, skip and queue without clicking the app.

Why: clicking the Spotify app is slow and breaks when Spotify changes its window. The web API does the same things
in a fraction of a second, from anywhere Argus runs. It needs Spotify Premium, and one sign-in (Authorization Code
with PKCE, so no client secret is kept anywhere): open `/spotify/connect` once. The tokens live in the data folder
next to the database (`spotify.json`, never in Git) and are refreshed when they run out.

Everything here is sync and talks through an injectable `http` (`request(method, url, headers, body) -> (status,
headers, body bytes)`), so tests use a fake Spotify and never the network. Argus calls it from a thread.

When the API can't do it for a reason that isn't "Spotify said no" (not set up, not signed in, no device open, the
network), the callers fall back to clicking the app, unchanged: those are `SpotifyUnavailable`. A real "no"
(Premium needed, too many requests, nothing found) is a `SpotifyRefused` with a plain message to say aloud.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from .config import SpotifyConfig

log = logging.getLogger("argus.spotify")

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"  # noqa: S105 - Spotify's token address, not a secret
API = "https://api.spotify.com/v1"
SCOPES = "user-modify-playback-state user-read-playback-state user-read-currently-playing"
SIGN_IN_MINUTES = 10  # how long a started sign-in waits for Spotify's answer


class SpotifyUnavailable(Exception):
    """The API can't be used right now (not set up, not signed in, no device, network): click the app instead."""


class SpotifyRefused(Exception):
    """Spotify said no, in a way clicking won't fix. The message is plain words, fit to say aloud."""


class Http(Protocol):
    def request(self, method: str, url: str, headers: dict[str, str], body: bytes | None
                ) -> tuple[int, dict[str, str], bytes]: ...


class UrlHttp:
    """The real thing: urllib, 15 seconds, HTTP errors returned as answers (not raised)."""

    def request(self, method: str, url: str, headers: dict[str, str], body: bytes | None
                ) -> tuple[int, dict[str, str], bytes]:
        req = urllib.request.Request(url, data=body, headers=headers, method=method)  # noqa: S310 - https only
        try:
            with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310
                return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
        except urllib.error.HTTPError as e:
            return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise SpotifyUnavailable(f"couldn't reach Spotify ({e})") from None


def pkce_pair() -> tuple[str, str]:
    """(verifier, challenge): a random secret kept here, and its SHA-256 sent to Spotify (RFC 7636, method S256)."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _words(s: str) -> list[str]:
    return [w for w in "".join(c.lower() if c.isalnum() else " " for c in s).split() if w]


def pick(query: str, found: dict[str, Any]) -> dict | None:
    """The best match in one search answer (Spotify's {tracks, artists, albums, playlists}): an artist, album or
    playlist whose name is exactly what was asked ("play Taylor Swift"); otherwise the first track; otherwise the
    first album, artist or playlist. -> {"uri", "kind", "name", "by"} or None."""
    def items(key: str) -> list[dict]:
        return [i for i in ((found.get(key) or {}).get("items") or []) if isinstance(i, dict) and i.get("uri")]

    def shape(i: dict, kind: str) -> dict:
        by = ", ".join(a.get("name", "") for a in i.get("artists") or [] if isinstance(a, dict) and a.get("name"))
        return {"uri": i["uri"], "kind": kind, "name": str(i.get("name") or ""), "by": by}

    want = _words(query)
    for key, kind in (("artists", "artist"), ("albums", "album"), ("playlists", "playlist")):
        for i in items(key):
            if _words(str(i.get("name") or "")) == want:
                return shape(i, kind)
    for key, kind in (("tracks", "track"), ("albums", "album"), ("artists", "artist"), ("playlists", "playlist")):
        got = items(key)
        if got:
            return shape(got[0], kind)
    return None


def title_of(hit: dict) -> str:
    """"Famous by Kanye West"; an artist or a playlist is just its name."""
    return f"{hit['name']} by {hit['by']}" if hit.get("by") else str(hit.get("name") or "that")


class SpotifyApi:
    def __init__(self, cfg: SpotifyConfig, data_dir: Path, http: Http | None = None, clock=time.time):
        self.cfg = cfg
        self.path = Path(data_dir) / "spotify.json"
        self.http: Http = http or UrlHttp()
        self.clock = clock
        self._pending: dict[str, tuple[str, str, float]] = {}  # state -> (verifier, redirect_uri, started)
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ signing in

    @property
    def configured(self) -> bool:
        return bool(self.cfg.client_id)

    def _tokens(self) -> dict:
        try:
            got = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return got if isinstance(got, dict) else {}

    @property
    def connected(self) -> bool:
        return self.configured and bool(self._tokens().get("refresh_token"))

    def status(self) -> dict:
        return {"configured": self.configured, "connected": self.connected}

    def begin(self, redirect_uri: str) -> str:
        """Start a sign-in: the Spotify page to send the browser to. The verifier waits here for the callback."""
        if not self.configured:
            raise SpotifyUnavailable("set spotify.client_id in argus.yaml first")
        now = self.clock()
        self._pending = {s: v for s, v in self._pending.items() if now - v[2] < SIGN_IN_MINUTES * 60}
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(16)
        self._pending[state] = (verifier, redirect_uri, now)
        return AUTH_URL + "?" + urllib.parse.urlencode({
            "client_id": self.cfg.client_id, "response_type": "code", "redirect_uri": redirect_uri,
            "scope": SCOPES, "state": state, "code_challenge_method": "S256", "code_challenge": challenge})

    def finish(self, state: str, code: str) -> None:
        """Spotify's answer: trade the code (and the verifier) for the tokens and keep them."""
        verifier, redirect, started = self._pending.pop(state, ("", "", 0.0))
        if not verifier or self.clock() - started > SIGN_IN_MINUTES * 60:
            raise SpotifyRefused("That sign-in link is too old or wasn't started here. Open /spotify/connect again.")
        got = self._token_call({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
                                "client_id": self.cfg.client_id or "", "code_verifier": verifier})
        self._save(got, {})

    def _token_call(self, form: dict[str, str]) -> dict:
        status, _h, body = self.http.request(
            "POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
            urllib.parse.urlencode(form).encode())
        got = _json(body)
        if status != 200 or not got.get("access_token"):
            why = str(got.get("error_description") or got.get("error") or f"answer {status}")
            if got.get("error") == "invalid_grant" and form.get("grant_type") == "refresh_token":
                raise SpotifyUnavailable("Spotify took the sign-in back: open /spotify/connect again")
            raise SpotifyRefused(f"Spotify wouldn't sign in: {why[:120]}")
        return got

    def _save(self, got: dict, old: dict) -> None:
        keep = {"refresh_token": got.get("refresh_token") or old.get("refresh_token"),
                "access_token": got["access_token"],
                "expires_at": self.clock() + float(got.get("expires_in") or 3600)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(keep), encoding="utf-8")
        tmp.replace(self.path)

    def _access(self, force: bool = False) -> str:
        with self._lock:
            tok = self._tokens()
            if not self.configured or not tok.get("refresh_token"):
                raise SpotifyUnavailable("Spotify isn't signed in: open /spotify/connect once")
            if not force and tok.get("access_token") and float(tok.get("expires_at") or 0) > self.clock() + 60:
                return str(tok["access_token"])
            got = self._token_call({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                    "client_id": self.cfg.client_id or ""})
            self._save(got, tok)
            return str(got["access_token"])

    # ------------------------------------------------------------------ the API

    def call(self, method: str, path: str, params: dict | None = None, body: dict | None = None
             ) -> tuple[int, dict]:
        """One API call. A 401 refreshes the token and tries once more; a 429 or a Premium-only answer is a
        SpotifyRefused with plain words. Anything else comes back as (status, json) for the caller to read."""
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        raw = json.dumps(body).encode() if body is not None else None
        for attempt in (0, 1):
            headers = {"Authorization": f"Bearer {self._access(force=attempt == 1)}"}
            if raw is not None:
                headers["Content-Type"] = "application/json"
            status, hdrs, answer = self.http.request(method, url, headers, raw)
            if status == 401 and attempt == 0:
                continue
            break
        got = _json(answer)
        err = got.get("error") if isinstance(got.get("error"), dict) else {}
        if status == 401:
            raise SpotifyUnavailable("Spotify took the sign-in back: open /spotify/connect again")
        if status == 429:
            wait = _int(hdrs.get("retry-after"), 5)
            raise SpotifyRefused(f"Spotify says too many requests. Try again in {wait} seconds.")
        if status == 403 and (err.get("reason") == "PREMIUM_REQUIRED" or "premium" in str(err.get("message")).lower()):
            raise SpotifyRefused("Spotify only lets Argus play music with Premium, and this account isn't Premium.")
        if status == 403:
            raise SpotifyRefused(f"Spotify said no: {str(err.get('message') or 'forbidden')[:100]}")
        if status == 404 and err.get("reason") == "NO_ACTIVE_DEVICE":
            raise SpotifyUnavailable("no Spotify is open: open Spotify on the PC first")
        if status >= 500:
            raise SpotifyUnavailable(f"Spotify had a problem ({status})")
        return status, got

    def _ok(self, status: int, got: dict, what: str) -> None:
        if status >= 400:
            err = got.get("error") if isinstance(got.get("error"), dict) else {}
            raise SpotifyRefused(f"Spotify wouldn't {what}: {str(err.get('message') or status)[:100]}")

    def devices(self) -> list[dict]:
        status, got = self.call("GET", "/me/player/devices")
        self._ok(status, got, "list its devices")
        return [d for d in got.get("devices") or [] if isinstance(d, dict) and d.get("id")]

    def pick_device(self) -> str | None:
        """Where to play: the device Spotify is active on (None: no device_id needed), else the PC's by name
        (`spotify.device`, or the only computer), else nothing open: SpotifyUnavailable."""
        devs = self.devices()
        if any(d.get("is_active") for d in devs):
            return None
        name = (self.cfg.device or "").strip().lower()
        if name:
            for d in devs:
                if name in str(d.get("name") or "").lower():
                    return str(d["id"])
        computers = [d for d in devs if str(d.get("type")).lower() == "computer"]
        if not name and len(computers) == 1:
            return str(computers[0]["id"])
        raise SpotifyUnavailable("no Spotify is open: open Spotify on the PC first")

    def search(self, query: str) -> dict | None:
        """The best match for "Famous by Kanye": the track by that artist first, else a plain search."""
        q = query.strip()
        tries = []
        if " by " in q.lower():
            i = q.lower().rindex(" by ")
            tries.append(f"track:{q[:i].strip()} artist:{q[i + 4:].strip()}")
        tries.append(q)
        for t in tries:
            status, got = self.call("GET", "/search", {"q": t, "type": "track,artist,album,playlist", "limit": 5})
            self._ok(status, got, "search")
            hit = pick(q, got)
            if hit:
                return hit
        return None

    def play(self, query: str) -> dict:
        """"Play Famous by Kanye": search, then start it on the right device. -> {"playing": "Famous by Kanye West"}."""
        hit = self.search(query)
        if hit is None:
            raise SpotifyRefused(f"I couldn't find {query.strip()} on Spotify.")
        device = self.pick_device()
        body = {"uris": [hit["uri"]]} if hit["kind"] == "track" else {"context_uri": hit["uri"]}
        status, got = self.call("PUT", "/me/player/play", {"device_id": device} if device else None, body)
        self._ok(status, got, "play that")
        return {"playing": title_of(hit), "kind": hit["kind"]}

    def queue(self, query: str) -> dict:
        """"Add Famous to the queue": the best track match goes to the end of the queue."""
        status, got = self.call("GET", "/search", {"q": query.strip(), "type": "track", "limit": 1})
        self._ok(status, got, "search")
        hit = pick(query, {"tracks": got.get("tracks")})
        if hit is None:
            raise SpotifyRefused(f"I couldn't find {query.strip()} on Spotify.")
        device = self.pick_device()
        status, got = self.call("POST", "/me/player/queue",
                                {"uri": hit["uri"], **({"device_id": device} if device else {})})
        self._ok(status, got, "queue that")
        return {"queued": title_of(hit)}

    def _simple(self, method: str, path: str, what: str) -> None:
        status, got = self.call(method, path)
        self._ok(status, got, what)

    def pause(self) -> None:
        self._simple("PUT", "/me/player/pause", "pause")

    def resume(self) -> None:
        self._simple("PUT", "/me/player/play", "carry on")

    def next(self) -> None:
        self._simple("POST", "/me/player/next", "skip")

    def previous(self) -> None:
        self._simple("POST", "/me/player/previous", "go back")

    def now_playing(self) -> dict:
        """What's on: {"playing": bool, "title": "Famous by Kanye West" | None}. Nothing on gives title None."""
        status, got = self.call("GET", "/me/player/currently-playing")
        item = got.get("item") if status == 200 else None
        if not isinstance(item, dict) or not item.get("name"):
            return {"playing": False, "title": None}
        by = ", ".join(a.get("name", "") for a in item.get("artists") or [] if isinstance(a, dict))
        return {"playing": bool(got.get("is_playing")), "title": title_of({"name": item["name"], "by": by})}


def _json(body: bytes | str | None) -> dict:
    try:
        got = json.loads(body or b"{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def _int(v: Any, default: int) -> int:
    try:
        return max(1, int(str(v)))
    except ValueError:
        return default


# ---------------------------------------------------------------------- what Ari's tools do with it

def play_tool(api: SpotifyApi, args: dict) -> dict | None:
    """play_on_spotify through the API. None: use the clicking path (not set up, not signed in, no device open, or
    Spotify couldn't be reached). Otherwise the same shape the clicking path answers: {"done", "playing"|"problem"}."""
    if not api.connected:
        return None
    try:
        return {"done": True, **api.play(str(args.get("query") or "")), "in": "Spotify"}
    except SpotifyUnavailable as e:
        log.info("spotify api not used, clicking instead: %s", e)
        return None
    except SpotifyRefused as e:
        return {"done": False, "problem": str(e)}


def media_tool(api: SpotifyApi, args: dict) -> dict | None:
    """media_control through the API, only while Spotify is the thing playing (the keys also drive YouTube and
    friends, so a paused Spotify never takes "pause" from them). None: send the keys as before."""
    if not api.connected:
        return None
    act = str(args.get("action") or "")
    try:
        if not api.now_playing()["playing"]:
            return None
        if act == "next":
            api.next()
        elif act == "previous":
            api.previous()
        elif act in ("play_pause", "stop"):
            api.pause()
        else:
            return None
        return {"done": True, "via": "spotify"}
    except SpotifyUnavailable as e:
        log.info("spotify api not used, keys instead: %s", e)
        return None
    except SpotifyRefused as e:
        return {"done": False, "problem": str(e)}


def queue_tool(api: SpotifyApi, args: dict) -> dict:
    """"add X to the queue": only the API can do this, so say plainly when it isn't ready."""
    if not api.connected:
        return {"done": False, "problem": "Spotify isn't connected for queueing yet: open /spotify/connect once."}
    try:
        got = api.queue(str(args.get("query") or ""))
    except SpotifyUnavailable as e:
        return {"done": False, "problem": _plain(e)}
    except SpotifyRefused as e:
        return {"done": False, "problem": str(e)}
    return {"done": True, "queued": got["queued"]}


def now_tool(api: SpotifyApi, _args: dict) -> dict:
    if not api.connected:
        return {"done": False, "problem": "Spotify isn't connected: open /spotify/connect once."}
    try:
        got = api.now_playing()
    except (SpotifyUnavailable, SpotifyRefused) as e:
        return {"done": False, "problem": _plain(e)}
    return {"done": True, **got}


def _plain(e: Exception) -> str:
    s = str(e)
    return s[:1].upper() + s[1:] + ("" if s.endswith(".") else ".")
