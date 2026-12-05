"""Fixtures: a fresh data folder, the practice model (the only one there is until phase 7), a movable clock, a fake
gateway, and helpers to read server-side truth (tests only)."""

from __future__ import annotations

import json
import secrets
import time
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PLAYER = "AA-TESTER01"
OTHER = "AA-OTHER002"


class Clock:
    """The server's clock in tests: starts at a fixed time and moves only when a test moves it."""

    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeGateway:
    """A stand-in for the gateway's /internal/results. `down = True` makes it refuse connections, as a stopped
    gateway would."""

    def __init__(self) -> None:
        self.posts: list[tuple[str, dict]] = []
        self.down = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        self.posts.append((request.url.path, json.loads(request.content or b"{}")))
        return httpx.Response(201, json={"ok": True})


@pytest.fixture
def settings(tmp_path) -> Settings:  # noqa: ANN001
    return Settings(_env_file=None, internal_secret=secrets.token_urlsafe(48), llm_provider="practice",
                    quiz_data_dir=str(tmp_path / "quiz"), gateway_internal_url="http://gateway.test", quiz_contestants="rookie",
                    log_level="WARNING")


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def gateway() -> FakeGateway:
    return FakeGateway()


@pytest.fixture
def app(settings, clock, gateway):  # noqa: ANN001, ANN201
    return create_app(settings, clock=clock, gateway_transport=httpx.MockTransport(gateway.handler))


@pytest.fixture
def client(app, settings) -> Iterator[TestClient]:  # noqa: ANN001
    with TestClient(app) as test_client:
        test_client.headers.update({"X-Internal-Secret": settings.internal_secret, "X-Player-Id": PLAYER})
        yield test_client


def new_game(client: TestClient) -> dict:
    """Starts a game and waits until the agents have prepared it (the practice models take well under a second)."""
    reply = client.post("/games", json={})
    assert reply.status_code == 201, reply.text
    return wait_until_playing(client, reply.json()["id"])


def wait_until_playing(client: TestClient, game_id: str) -> dict:
    for _ in range(400):
        view = client.get(f"/games/{game_id}").json()
        if view["status"] != "preparing":
            return view
        time.sleep(0.025)
    raise AssertionError("the game never finished preparing")


def keys_of(settings: Settings, game_id: str) -> dict[int, tuple[str, str]]:
    """The answer keys straight from the key file (tests only)."""
    db = sqlite3.connect(Path(settings.quiz_data_dir) / "keys.db")
    try:
        rows = db.execute("SELECT round, letter, explanation FROM keys WHERE game_id = ?", (game_id,)).fetchall()
    finally:
        db.close()
    return {n: (letter, explanation) for n, letter, explanation in rows}


def state_of(client: TestClient, game_id: str) -> dict:
    """The full server-side state (tests only; never sent to a page)."""
    return client.app.state.store.load(game_id)


def open_round(client: TestClient, game_id: str, n: int) -> dict:
    reply = client.post(f"/games/{game_id}/open", json={"round": n})
    assert reply.status_code == 200, reply.text
    return reply.json()


def answer(client: TestClient, game_id: str, n: int, option: str, nonce: str | None = None):  # noqa: ANN201
    return client.post(f"/games/{game_id}/answer",
                       json={"round": n, "option": option, "nonce": nonce or secrets.token_urlsafe(12)})
