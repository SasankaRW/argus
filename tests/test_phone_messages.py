"""POST /phone/messages: another app (Life Hub) queues a phone message for reminders."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from argus.api import create_app
from argus.config import load_config
from argus.context import Argus

AUTH = {"Authorization": "Bearer s3cret"}
GOOD = {"title": "Warranty ends soon", "text": "The fridge warranty ends on 3 Jan.", "dedupe_key": "w:fridge",
        "source": "lifehub"}


def make(tmp_path: Path) -> Argus:
    (tmp_path / "argus.yaml").write_text("logging:\n  file: null\n", encoding="utf-8")
    (tmp_path / ".env").write_text("ARGUS_WORKER_TOKEN=s3cret\n", encoding="utf-8")
    return Argus(load_config(tmp_path / "argus.yaml"))


def test_message_is_queued_once_per_dedupe_key(tmp_path):
    argus = make(tmp_path).open()
    with TestClient(create_app(argus)) as c:
        assert c.post("/phone/messages", json=GOOD, headers=AUTH).json() == {"queued": True}
        assert c.post("/phone/messages", json=GOOD, headers=AUTH).json() == {"queued": False}
        other = c.post("/phone/messages", json={**GOOD, "dedupe_key": "w:tv", "priority": "high",
                                                 "click": "/helios/"}, headers=AUTH)
        assert other.json() == {"queued": True}
        # the same key from another source is a different reminder
        assert c.post("/phone/messages", json={**GOOD, "source": "other"}, headers=AUTH).json() == {"queued": True}
        box = c.get("/outbox", headers=AUTH).json()
        assert [m["title"] for m in box["messages"]] == ["Warranty ends soon"] * 3
        assert box["counts"] == {"pending": 3}
        evs = c.get("/events?kinds=phone.message", headers=AUTH).json()["events"]
        assert len(evs) == 3  # the repeat queued nothing, so it left no event


def test_bad_messages_are_refused(tmp_path):
    argus = make(tmp_path).open()
    with TestClient(create_app(argus)) as c:
        def post(**over):
            body = {**GOOD, **over}
            for k in [k for k, v in over.items() if v is None]:
                del body[k]
            return c.post("/phone/messages", json=body, headers=AUTH).status_code

        assert post(priority="loud") == 422
        assert post(click="http://example.com/x") == 422
        assert post(click="javascript:alert(1)") == 422
        assert post(click="//evil.example/x") == 422
        assert post(dedupe_key=None) == 422
        assert post(dedupe_key="") == 422
        assert post(dedupe_key="k" * 121) == 422
        assert post(title="t" * 121) == 422
        assert post(text="x" * 1001) == 422
        assert post(source="Bad Source") == 422
        assert post(actions=[{"action": "http", "label": "x", "url": "http://x"}]) == 422  # no buttons from callers
        assert post(click="https://example.com/x") == 200
        assert post(dedupe_key="k2", click="/helios/") == 200
        assert c.get("/outbox", headers=AUTH).json()["counts"] == {"pending": 2}


def test_thirty_an_hour_per_source(tmp_path):
    argus = make(tmp_path).open()
    with TestClient(create_app(argus)) as c:
        for i in range(30):
            assert c.post("/phone/messages", json={**GOOD, "dedupe_key": f"k{i}"}, headers=AUTH).status_code == 200
        assert c.post("/phone/messages", json={**GOOD, "dedupe_key": "k30"}, headers=AUTH).status_code == 429
        # another source has its own allowance
        assert c.post("/phone/messages", json={**GOOD, "source": "other"}, headers=AUTH).status_code == 200


def test_token_is_required(tmp_path):
    argus = make(tmp_path).open()
    with TestClient(create_app(argus)) as c:
        assert c.post("/phone/messages", json=GOOD).status_code == 401
        assert c.post("/phone/messages", json=GOOD, headers={"Authorization": "Bearer nope"}).status_code == 401
        assert c.get("/outbox", headers=AUTH).json()["counts"] == {}
