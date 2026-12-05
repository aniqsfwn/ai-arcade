"""Test fixtures: a fresh SQLite database, a recording mailer, fake game services and a movable clock."""

from __future__ import annotations

import json
import secrets
from collections.abc import Iterator
from dataclasses import dataclass, field

import fakeredis
import httpx
import pytest
from fastapi.testclient import TestClient

from app.clock import clock
from app.config import Settings
from app.mail import RecordingMailer
from app.main import create_app
from app.ratelimit import MemoryStore, RedisStore

GOOD_PASSWORD = "violet-harbour-lantern"
BASE_URL = "https://arcade.test"


class ChunkStream(httpx.AsyncByteStream):
    """A body that arrives in pieces, like a real streamed reply."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def __aiter__(self):  # noqa: ANN204
        for chunk in self._chunks:
            yield chunk


@dataclass
class FakeGames:
    """Stands in for the three game services. Records every forwarded request."""

    received: list[httpx.Request] = field(default_factory=list)
    status: int = 200
    body: dict = field(default_factory=lambda: {"ok": True})
    stream_chunks: list[bytes] | None = None
    raise_error: type[Exception] | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.received.append(request)
        if self.raise_error:
            raise self.raise_error("fake failure", request=request)
        if self.stream_chunks is not None:
            return httpx.Response(self.status, headers={"content-type": "text/event-stream"},
                                  stream=ChunkStream(self.stream_chunks))
        return httpx.Response(self.status, json=self.body)


@pytest.fixture(autouse=True)
def reset_clock() -> Iterator[None]:
    yield
    clock._offset = 0.0  # noqa: SLF001


@pytest.fixture
def settings(tmp_path) -> Settings:  # noqa: ANN001
    return Settings(
        _env_file=None,
        jwt_secret=secrets.token_urlsafe(48),
        internal_secret=secrets.token_urlsafe(48),
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        redis_url="",
        cookie_secure=True,
        trusted_proxies="127.0.0.1",
        allowed_origins=BASE_URL,
        app_base_url=BASE_URL,
        smtp_host="mailpit.test",
        mystery_url="http://mystery.test",
        kitchen_url="http://kitchen.test",
        quiz_url="http://quiz.test",
        log_level="WARNING",
    )


@pytest.fixture
def mailer() -> RecordingMailer:
    return RecordingMailer()


@pytest.fixture
def fake_games() -> FakeGames:
    return FakeGames()


@pytest.fixture(params=["memory", "redis"])
def limits(request):  # noqa: ANN001, ANN201
    """Every test that uses this runs twice: in-memory counters and Redis counters (fakeredis)."""
    if request.param == "memory":
        return MemoryStore()
    return RedisStore(fakeredis.FakeRedis(decode_responses=True))


@pytest.fixture
def app(settings, mailer, fake_games, limits):  # noqa: ANN001, ANN201
    return create_app(settings, mailer=mailer, limits=limits, http_transport=httpx.MockTransport(fake_games.handler))


@pytest.fixture
def client(app) -> Iterator[TestClient]:  # noqa: ANN001
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client


def new_browser(app) -> TestClient:  # noqa: ANN001
    """A second browser with its own cookie jar, for the same running app."""
    return TestClient(app, base_url="https://testserver")


def register(client: TestClient, email: str = "Alice@Example.com", username: str = "alice",
             password: str = GOOD_PASSWORD, again: str | None = None) -> httpx.Response:
    return client.post("/api/auth/register", json={
        "email": email, "username": username, "password": password,
        "password_again": password if again is None else again,
    })


def login(client: TestClient, email: str = "alice@example.com", password: str = GOOD_PASSWORD) -> httpx.Response:
    return client.post("/api/auth/login", json={"email": email, "password": password})


def reset_link_token(mailer: RecordingMailer) -> str:
    body = mailer.sent[-1].body
    return body.split("#token=", 1)[1].split()[0]


def dump(response: httpx.Response) -> str:
    """Everything a response carries: status line, headers and body."""
    headers = json.dumps(dict(response.headers))
    return f"{response.status_code} {headers} {response.text}"
