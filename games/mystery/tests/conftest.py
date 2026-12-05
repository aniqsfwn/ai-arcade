"""Fixtures: a fresh data folder, the practice model, a fake gateway, and helpers to read server-side truth."""

from __future__ import annotations

import json
import secrets
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm import FakeModel
from app.main import create_app

PLAYER = "AA-TESTER01"
OTHER = "AA-OTHER002"


class FakeGateway:
    def __init__(self) -> None:
        self.posts: list[tuple[str, dict]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.posts.append((request.url.path, json.loads(request.content or b"{}")))
        return httpx.Response(200, json={"ok": True})


@pytest.fixture
def settings(tmp_path, monkeypatch) -> Settings:  # noqa: ANN001
    s = Settings(_env_file=None, internal_secret=secrets.token_urlsafe(48), llm_provider="fake",
                 mystery_data_dir=str(tmp_path / "mystery"), gateway_internal_url="http://gateway.test", log_level="WARNING")
    monkeypatch.setattr("app.secret_store.get_settings", lambda: s)
    return s


@pytest.fixture
def model() -> FakeModel:
    return FakeModel()


@pytest.fixture
def gateway() -> FakeGateway:
    return FakeGateway()


@pytest.fixture
def app(settings, model, gateway):  # noqa: ANN001, ANN201
    return create_app(settings, model=model, gateway_transport=httpx.MockTransport(gateway.handler))


@pytest.fixture
def client(app, settings) -> Iterator[TestClient]:  # noqa: ANN001
    with TestClient(app) as test_client:
        test_client.headers.update({"X-Internal-Secret": settings.internal_secret, "X-Player-Id": PLAYER})
        yield test_client


def server_state(client: TestClient, game_id: str) -> dict:
    """The full server-side state (tests only; never sent to a page)."""
    snapshot = client.portal.call(client.app.state.graph.aget_state, {"configurable": {"thread_id": game_id}})
    return snapshot.values


def secret_of(settings: Settings, game_id: str) -> dict:
    from pathlib import Path

    return json.loads((Path(settings.mystery_data_dir) / "secrets" / f"{game_id}.json").read_text(encoding="utf-8"))


def new_game(client: TestClient, difficulty: str = "normal") -> dict:
    reply = client.post("/games", json={"difficulty": difficulty})
    assert reply.status_code == 201, reply.text
    return reply.json()


def ask(client: TestClient, game_id: str, suspect: str, question: str, **extra) -> tuple[list[str], dict]:
    """Ask a question and return (streamed words, the final 'done' payload)."""
    reply = client.post(f"/games/{game_id}/ask", json={"suspect": suspect, "question": question, **extra})
    if reply.headers.get("content-type", "").startswith("application/json"):
        return [], {"status": reply.status_code, **reply.json()}
    words, done, error = [], None, None
    for block in reply.text.split("\n\n"):
        if not block.strip():
            continue
        event = block.split("\n")[0].removeprefix("event: ")
        data = json.loads(block.split("\n", 1)[1].removeprefix("data: "))
        if event == "token":
            words.append(data["t"])
        elif event == "done":
            done = data
        elif event == "error":
            error = data
    return words, done or {"error": error}


def find_body_room(view: dict) -> str:
    return view["murder_room"]


def search(client: TestClient, game_id: str, room: str, obj: str) -> dict:
    return client.post(f"/games/{game_id}/search", json={"room": room, "object": obj})


def examine_body(client: TestClient, game_id: str, room: str) -> None:
    for _ in range(3):
        assert search(client, game_id, room, "body").status_code == 200
