"""Spotify's web API with a fake Spotify: sign-in (PKCE), refreshing, playing on the right device, queueing, the
plain "no" messages, and clicking the app as before when the API isn't ready. No network."""

from __future__ import annotations

import base64
import hashlib
import json
import urllib.parse

import pytest
from fastapi.testclient import TestClient

from argus.api import create_app
from argus.config import SpotifyConfig, load_config
from argus.context import Argus
from argus.spotify_api import (
    SCOPES,
    SpotifyApi,
    SpotifyRefused,
    SpotifyUnavailable,
    media_tool,
    pick,
    pkce_pair,
    play_tool,
    queue_tool,
)
from argus.tools import Tool
from conftest import run

TRACK = {"tracks": {"items": [{"uri": "spotify:track:t1", "name": "Famous",
                               "artists": [{"name": "Kanye West"}]}]},
         "artists": {"items": [{"uri": "spotify:artist:a1", "name": "Kanye West"}]}}
PC = {"id": "dev-pc", "name": "SASPC", "type": "Computer", "is_active": False}
PHONE = {"id": "dev-phone", "name": "Pixel", "type": "Smartphone", "is_active": False}


class FakeSpotify:
    """Answers by (method, path). `calls` keeps (method, path, query, body, bearer) for every request."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.devices = [PC]
        self.search = TRACK
        self.token_n = 0
        self.expired = False  # the next API call is answered 401 once
        self.play_answer: tuple[int, dict] = (204, {})
        self.player: dict = {"is_playing": True, "item": {"name": "Famous", "artists": [{"name": "Kanye West"}]}}
        self.retry_after = "7"

    def request(self, method, url, headers, body):
        u = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.netloc == "accounts.spotify.com":
            form = dict(urllib.parse.parse_qsl(body.decode()))
            self.token_n += 1
            self.calls.append((method, u.path, form, None, None))
            out = {"access_token": f"AT{self.token_n}", "expires_in": 3600}
            if form["grant_type"] == "authorization_code":
                out["refresh_token"] = "RT1"
            return 200, {}, json.dumps(out).encode()
        data = json.loads(body) if body else None
        self.calls.append((method, u.path, q, data, headers.get("Authorization")))
        if self.expired:
            self.expired = False
            return 401, {}, b'{"error": {"status": 401, "message": "The access token expired"}}'
        path = u.path.removeprefix("/v1")
        if path == "/search":
            return 200, {}, json.dumps(self.search).encode()
        if path == "/me/player/devices":
            return 200, {}, json.dumps({"devices": self.devices}).encode()
        if path == "/me/player/currently-playing":
            return (200, {}, json.dumps(self.player).encode()) if self.player else (204, {}, b"")
        if path == "/me/player/play":
            return self.play_answer[0], {"retry-after": self.retry_after}, json.dumps(self.play_answer[1]).encode()
        return 204, {}, b""

    def api_calls(self, *, path=None):
        return [c for c in self.calls if c[1].startswith("/v1") and (path is None or c[1] == "/v1" + path)]


def signed_in(tmp_path, fake=None, **cfg):
    fake = fake or FakeSpotify()
    api = SpotifyApi(SpotifyConfig(client_id="CID", **cfg), tmp_path, fake)
    api.begin("http://127.0.0.1:8610/spotify/callback")
    state = next(iter(api._pending))
    api.finish(state, "CODE")
    return api, fake


def test_pkce_challenge_is_the_sha256_of_the_verifier():
    verifier, challenge = pkce_pair()
    assert 43 <= len(verifier) <= 128
    assert challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert pkce_pair()[0] != verifier


def test_sign_in_sends_pkce_and_the_three_scopes_and_keeps_the_tokens_in_the_data_folder(tmp_path):
    fake = FakeSpotify()
    api = SpotifyApi(SpotifyConfig(client_id="CID"), tmp_path, fake)
    assert not api.connected
    url = urllib.parse.urlsplit(api.begin("http://127.0.0.1:8610/spotify/callback"))
    q = dict(urllib.parse.parse_qsl(url.query))
    assert q["client_id"] == "CID" and q["code_challenge_method"] == "S256" and q["scope"] == SCOPES
    assert q["redirect_uri"] == "http://127.0.0.1:8610/spotify/callback" and "client_secret" not in q
    verifier = api._pending[q["state"]][0]
    api.finish(q["state"], "CODE")
    form = fake.calls[0][2]
    assert form["code"] == "CODE" and form["code_verifier"] == verifier and "client_secret" not in form
    assert api.connected and (tmp_path / "spotify.json").exists()
    with pytest.raises(SpotifyRefused):  # the state works once
        api.finish(q["state"], "CODE")


def test_an_expired_token_is_refreshed_before_the_call(tmp_path):
    api, fake = signed_in(tmp_path)
    api.clock = lambda: 10**10  # long after the token ran out
    api.pause()
    refresh = [c for c in fake.calls if c[2].get("grant_type") == "refresh_token"]
    assert len(refresh) == 1 and refresh[0][2]["refresh_token"] == "RT1"
    assert fake.api_calls()[-1][4] == "Bearer AT2"
    assert json.loads((tmp_path / "spotify.json").read_text())["refresh_token"] == "RT1"  # kept


def test_a_401_refreshes_once_and_tries_again(tmp_path):
    api, fake = signed_in(tmp_path)
    fake.expired = True
    api.pause()
    pauses = fake.api_calls(path="/me/player/pause")
    assert [c[4] for c in pauses] == ["Bearer AT1", "Bearer AT2"]


def test_play_a_search_uses_the_active_device_and_the_track(tmp_path):
    api, fake = signed_in(tmp_path)
    fake.devices = [{**PHONE, "is_active": True}, PC]
    got = api.play("Famous by Kanye")
    assert got["playing"] == "Famous by Kanye West"
    search = fake.api_calls(path="/search")[0]
    assert search[2]["q"] == "track:Famous artist:Kanye"
    play = fake.api_calls(path="/me/player/play")[0]
    assert play[3] == {"uris": ["spotify:track:t1"]} and "device_id" not in play[2]


def test_play_picks_the_pc_by_name_when_nothing_is_active(tmp_path):
    api, fake = signed_in(tmp_path, device="saspc")
    fake.devices = [PHONE, PC]
    api.play("Famous")
    assert fake.api_calls(path="/me/player/play")[0][2]["device_id"] == "dev-pc"


def test_play_picks_the_only_computer_without_a_name_and_gives_up_when_it_is_ambiguous(tmp_path):
    api, fake = signed_in(tmp_path)
    fake.devices = [PHONE, PC]
    api.play("Famous")
    assert fake.api_calls(path="/me/player/play")[0][2]["device_id"] == "dev-pc"
    fake.devices = [PHONE]
    with pytest.raises(SpotifyUnavailable, match="open Spotify on the PC first"):
        api.play("Famous")


def test_an_artist_asked_by_name_plays_as_a_context_and_nothing_found_says_so(tmp_path):
    api, fake = signed_in(tmp_path)
    fake.search = {"tracks": {"items": [{"uri": "spotify:track:x", "name": "Taylor", "artists": []}]},
                   "artists": {"items": [{"uri": "spotify:artist:ts", "name": "Taylor Swift"}]}}
    api.play("Taylor Swift")
    assert fake.api_calls(path="/me/player/play")[0][3] == {"context_uri": "spotify:artist:ts"}
    fake.search = {}
    with pytest.raises(SpotifyRefused, match="couldn't find Nothing"):
        api.play("Nothing")
    assert pick("x", {}) is None


def test_queue_adds_the_track(tmp_path):
    api, fake = signed_in(tmp_path)
    fake.devices = [{**PC, "is_active": True}]
    assert api.queue("Famous") == {"queued": "Famous by Kanye West"}
    queued = fake.api_calls(path="/me/player/queue")[0]
    assert queued[0] == "POST" and queued[2]["uri"] == "spotify:track:t1"


def test_controls_and_now_playing(tmp_path):
    api, fake = signed_in(tmp_path)
    api.pause(), api.resume(), api.next(), api.previous()  # type: ignore[func-returns-value]
    assert [(c[0], c[1][3:]) for c in fake.api_calls()] == [
        ("PUT", "/me/player/pause"), ("PUT", "/me/player/play"), ("POST", "/me/player/next"),
        ("POST", "/me/player/previous")]
    assert api.now_playing() == {"playing": True, "title": "Famous by Kanye West"}
    fake.player = {}
    assert api.now_playing() == {"playing": False, "title": None}


def test_premium_required_is_said_in_plain_words(tmp_path):
    api, fake = signed_in(tmp_path)
    fake.devices = [{**PC, "is_active": True}]
    fake.play_answer = (403, {"error": {"status": 403, "reason": "PREMIUM_REQUIRED", "message": "Premium required"}})
    with pytest.raises(SpotifyRefused, match="Premium"):
        api.play("Famous")
    assert play_tool(api, {"query": "Famous"})["done"] is False


def test_too_many_requests_says_how_long(tmp_path):
    api, fake = signed_in(tmp_path)
    fake.devices = [{**PC, "is_active": True}]
    fake.play_answer = (429, {})
    with pytest.raises(SpotifyRefused, match="7 seconds"):
        api.play("Famous")


def test_the_tools_fall_back_to_clicking_when_the_api_cant_help(tmp_path):
    off = SpotifyApi(SpotifyConfig(), tmp_path, FakeSpotify())  # no client id
    assert play_tool(off, {"query": "Famous"}) is None and media_tool(off, {"action": "next"}) is None
    nobody = SpotifyApi(SpotifyConfig(client_id="CID"), tmp_path, FakeSpotify())  # not signed in
    assert play_tool(nobody, {"query": "Famous"}) is None
    api, fake = signed_in(tmp_path)
    fake.devices = [PHONE]  # no Spotify open on the PC: the clicking path opens the app
    assert play_tool(api, {"query": "Famous"}) is None
    assert queue_tool(api, {"query": "Famous"})["problem"].startswith("No Spotify is open")
    assert "isn't connected" in queue_tool(off, {"query": "x"})["problem"]


def test_media_keys_are_only_taken_over_while_spotify_is_playing(tmp_path):
    api, fake = signed_in(tmp_path)
    assert media_tool(api, {"action": "play_pause"}) == {"done": True, "via": "spotify"}
    assert fake.api_calls()[-1][1] == "/v1/me/player/pause"
    assert media_tool(api, {"action": "next"})["done"] and fake.api_calls()[-1][1] == "/v1/me/player/next"
    fake.player = {**fake.player, "is_playing": False}  # paused: it may be YouTube the user means
    assert media_tool(api, {"action": "play_pause"}) is None


def make(tmp_path, client_id=None):
    cfg = tmp_path / "argus.yaml"
    cfg.write_text("logging:\n  file: null\n" + (f"spotify:\n  client_id: {client_id}\n" if client_id else ""),
                   encoding="utf-8")
    return Argus(load_config(cfg))


def test_a_connected_play_goes_through_the_api_and_otherwise_queues_the_clicking_job(tmp_path):
    argus = make(tmp_path, "CID").open()
    try:
        fake = FakeSpotify()
        argus.spotify = SpotifyApi(argus.cfg.spotify, tmp_path, fake)
        tools = create_app(argus).state.tools
        queued: list = []

        async def enqueue(tool, args, *, parent, key):
            queued.append((tool.name, args))
            raise RuntimeError("clicking job queued")  # stop here: the point is it got this far

        tools.enqueue = enqueue
        builtin_all = tools.all  # the workstation plugin isn't loaded in a test: stand in for its tool
        plugin_tool = Tool("play_on_spotify", "play", {"query": {"type": "string"}}, ["query"],
                           plugin="workstation", workflow="spotify")
        tools.all = lambda: {**builtin_all(), "play_on_spotify": plugin_tool}
        assert "queue_on_spotify" in tools.all()
        with pytest.raises(RuntimeError):  # not signed in: the plugin job
            run(tools.run_now("play_on_spotify", {"query": "Famous"}))
        assert queued == [("play_on_spotify", {"query": "Famous"})]
        api, fake = signed_in(tmp_path, fake)
        argus.spotify = api
        fake.devices = [{**PC, "is_active": True}]
        got = run(tools.run_now("play_on_spotify", {"query": "Famous"}))
        assert got["done"] and got["playing"] == "Famous by Kanye West" and len(queued) == 1
        assert run(tools.run_now("queue_on_spotify", {"query": "Famous"}))["queued"] == "Famous by Kanye West"
    finally:
        argus.store.close()


def test_the_queue_and_now_playing_tools_exist_only_with_a_client_id(tmp_path):
    argus = make(tmp_path).open()
    try:
        names = create_app(argus).state.tools.all()
        assert "queue_on_spotify" not in names and "spotify_now_playing" not in names
    finally:
        argus.store.close()


def test_the_routes_guard_connect_and_status_and_the_callback_needs_the_state(tmp_path):
    argus = make(tmp_path, "CID")
    argus.cfg.secrets.worker_token = "tok"
    argus.open()
    fake = FakeSpotify()
    argus.spotify = SpotifyApi(argus.cfg.spotify, tmp_path, fake)
    try:
        with TestClient(create_app(argus)) as c:
            assert c.get("/spotify/status").status_code == 401
            assert c.get("/spotify/connect", follow_redirects=False).status_code == 401
            s = c.get("/spotify/status", headers={"Authorization": "Bearer tok"}).json()
            assert s["configured"] and not s["connected"] and s["redirect_uri"].endswith("/spotify/callback")
            r = c.get("/spotify/connect?token=tok", follow_redirects=False)
            assert r.status_code in (302, 307) and r.headers["location"].startswith("https://accounts.spotify.com/")
            assert c.get("/spotify/callback?code=x&state=wrong").status_code == 400
            state = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query))["state"]
            assert c.get(f"/spotify/callback?code=x&state={state}").status_code == 200
            assert c.get("/spotify/status", headers={"Authorization": "Bearer tok"}).json()["connected"]
    finally:
        argus.store.close()


def test_ari_hears_the_queue_ask_and_says_what_happened():
    from argus.worker.think import SPOTIFY_QUEUE, said_back

    for text, want in (("add Famous to the queue", "Famous"), ("Ari, put Famous by Kanye on the Spotify queue please",
                                                              "Famous by Kanye"),
                       ("queue up Famous", "Famous"), ("queue Famous on Spotify", "Famous")):
        m = SPOTIFY_QUEUE.match(text)
        assert m and (m.group("q") or m.group("q2") or m.group("q3")) == want
    assert not SPOTIFY_QUEUE.match("queue the downloads job")
    assert said_back("queue_on_spotify", {}, {"done": True, "queued": "Famous by Kanye West"}) == \
        "Queued Famous by Kanye West."
    said = said_back("media_control", {"action": "next"}, {"done": False, "problem": "Spotify needs Premium."})
    assert "Premium" in said
