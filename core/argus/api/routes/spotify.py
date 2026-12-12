"""Signing in to Spotify's web API, once: /spotify/connect, /spotify/callback and /spotify/status."""

from __future__ import annotations

import asyncio
import html

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ...spotify_api import SpotifyRefused, SpotifyUnavailable
from ._deps import Deps


def page(title: str, text: str, code: int = 200) -> HTMLResponse:
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title>"
                        f"<body style='font:16px sans-serif;max-width:34em;margin:3em auto'>"
                        f"<h2>{html.escape(title)}</h2><p>{html.escape(text)}</p>", status_code=code)


def build_router(deps: Deps) -> APIRouter:
    argus = deps.argus
    router = APIRouter()
    api = argus.spotify

    def redirect_uri(request: Request) -> str:
        """What Spotify sends the browser back to: spotify.redirect_uri, else the address Argus is reached on
        (approvals.public_url when set). It must match one in your Spotify app, letter for letter."""
        if argus.cfg.spotify.redirect_uri:
            return argus.cfg.spotify.redirect_uri
        base = argus.cfg.approvals.public_url or str(request.base_url).rstrip("/")
        return base + "/spotify/callback"

    def check(authorization: str | None, token: str | None) -> None:
        if not deps.token_ok(authorization, token):
            raise HTTPException(status_code=401, detail="missing or wrong token")

    @router.get("/spotify/status", include_in_schema=False)
    async def status(request: Request, authorization: str | None = Header(default=None),
                     token: str | None = None) -> dict:
        """{configured, connected, redirect_uri}: what to add in your Spotify app, and whether sign-in is done."""
        check(authorization, token)
        return {**api.status(), "redirect_uri": redirect_uri(request)}

    @router.get("/spotify/connect", include_in_schema=False)
    async def connect(request: Request, authorization: str | None = Header(default=None), token: str | None = None):
        """Opens Spotify's page to allow Argus (a browser address: `?token=` works like everywhere else)."""
        check(authorization, token)
        try:
            return RedirectResponse(api.begin(redirect_uri(request)))
        except SpotifyUnavailable:
            return page("Spotify isn't set up", "Put your app's client id in argus.yaml under spotify: client_id, "
                        "restart Argus, then open this page again.", 400)

    @router.get("/spotify/callback", include_in_schema=False)
    async def callback(code: str = "", state: str = "", error: str = ""):
        """Spotify sends the browser here. No token: the one-time `state` from /spotify/connect is the proof."""
        if error or not code:
            return page("Spotify didn't allow it", "Open /spotify/connect to try again.", 400)
        try:
            await asyncio.to_thread(api.finish, state, code)
        except (SpotifyRefused, SpotifyUnavailable) as e:
            return page("Spotify didn't connect", str(e), 400)
        return page("Spotify is connected", "Argus can play, pause and queue on Spotify now. You can close this page.")

    return router
