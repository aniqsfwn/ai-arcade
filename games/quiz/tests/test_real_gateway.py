"""Against the real gateway, opt-in (QUIZ_REAL_GATEWAY=1), with the gateway running on 8300 and this service on 8303
(practice model): the two paths no in-process test can cover.

1. The results outbox: a game finished while the gateway could not be reached (the service pointed at a closed port)
   stays queued; the same data folder, restarted with the real gateway's address, delivers it, and the real
   leaderboard shows the player's points.
2. The account-deletion hook: a game started through the gateway is on the running service; deleting the account
   through the gateway makes the gateway call this service, and the player's games and answer keys are gone.

A throwaway account is registered for each test and deleted at its end. The internal secret and the gateway's
address come from .env through the service's own settings (nothing here prints them); answer keys are read from the
key file only to play the in-process game (tests only)."""

from __future__ import annotations

import os
import secrets
import socket
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import _flush_results, create_app
from tests.conftest import Clock
from tests.test_flow import play_game

pytestmark = pytest.mark.skipif(os.environ.get("QUIZ_REAL_GATEWAY") != "1",
                                reason="needs the real gateway on 8300 and this service on 8303 (QUIZ_REAL_GATEWAY=1)")


@pytest.fixture
def real() -> Settings:
    return Settings()  # from .env: the real internal secret and the gateway's internal address


@pytest.fixture
def account(real: Settings) -> Iterator[tuple[httpx.Client, str, str]]:
    """A fresh player on the real gateway, signed in (cookies kept by the client); deleted afterwards if a test did
    not delete it itself."""
    tag = secrets.token_hex(4)
    email, username = f"quiz.gateway.{tag}@example.com", f"quizgw_{tag}"
    password = f"{secrets.token_urlsafe(12)}-Qz7"
    web = httpx.Client(base_url=real.gateway_internal_url, timeout=30)
    reply = web.post("/api/auth/register", json={"email": email, "username": username, "password": password,
                                                  "password_again": password})
    assert reply.status_code == 201, reply.text
    try:
        assert web.post("/api/auth/login", json={"email": email, "password": password}).status_code == 200
        # the gateway's cookies are Secure: a browser sends them to http://localhost, httpx will not over plain http,
        # so the access cookie goes in a header (its value never printed)
        web.headers["Cookie"] = "; ".join(f"{c.name}={c.value}" for c in web.cookies.jar if c.name == "aa_access")
        web.cookies.clear()
        player = web.get("/api/me").json()["player"]["id"]
        yield web, player, password
    finally:
        if web.get("/api/me").status_code == 200:
            web.post("/api/me/delete", json={"password": password})
        web.close()


def test_a_result_queued_while_the_gateway_was_unreachable_reaches_the_real_gateway(tmp_path, real, account):
    web, player, _ = account
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        closed = probe.getsockname()[1]
    clock = Clock()
    clock.now = time.time()
    down = real.model_copy(update={"quiz_data_dir": str(tmp_path / "quiz"), "log_dir": str(tmp_path / "logs"),
                                   "gateway_internal_url": f"http://127.0.0.1:{closed}", "llm_provider": "practice",
                                   "quiz_agents_live": False, "quiz_contestants": "rookie", "log_level": "WARNING"})
    app = create_app(down, clock=clock)
    with TestClient(app) as c:
        c.headers.update({"X-Internal-Secret": down.internal_secret, "X-Player-Id": player})
        view = play_game(c, clock, down, lambda n, letter: letter)   # the player knows every answer
        gid = view["id"]
        assert view["scores"]["player"]["points"] == 600
        c.portal.call(_flush_results, app)
        assert [g for g, _ in app.state.store.unreported()] == [gid]   # still queued: nothing to deliver it to
    # the same data folder, restarted with the real gateway's address
    up = down.model_copy(update={"gateway_internal_url": real.gateway_internal_url})
    app = create_app(up, clock=clock)
    with TestClient(app) as c:
        c.portal.call(_flush_results, app)
        assert app.state.store.unreported() == []
        row = app.state.store._run("SELECT reported FROM results_outbox WHERE game_id = ?", (gid,))[0]
        assert row["reported"] == 1
    board = web.get("/api/leaderboard/quiz").json()
    assert board["me"] is not None and board["me"]["game_id"] == player
    assert 600 in board["me"].values()   # the real leaderboard counts the delivered points


def test_deleting_the_account_through_the_gateway_removes_the_players_quiz_games(real, account):
    web, player, password = account
    started = web.post("/api/games/quiz/games", json={})
    assert started.status_code in (200, 201), started.text
    gid = started.json()["id"]
    data = Path(real.quiz_data_dir)

    def rows(db: str, sql: str, *args: str) -> int:
        con = sqlite3.connect(data / db)
        try:
            return con.execute(sql, args).fetchone()[0]
        finally:
            con.close()

    for _ in range(100):  # the running service writes the keys once the practice agents have prepared the game
        if rows("keys.db", "SELECT COUNT(*) FROM keys WHERE game_id = ?", gid):
            break
        time.sleep(0.1)
    assert rows("games.db", "SELECT COUNT(*) FROM games WHERE player_id = ?", player) >= 1
    assert rows("keys.db", "SELECT COUNT(*) FROM keys WHERE game_id = ?", gid) > 0
    reply = web.post("/api/me/delete", json={"password": password})
    assert reply.status_code == 200, reply.text
    assert rows("games.db", "SELECT COUNT(*) FROM games WHERE player_id = ?", player) == 0
    assert rows("keys.db", "SELECT COUNT(*) FROM keys WHERE game_id = ?", gid) == 0
    assert web.get("/api/me").status_code == 401   # signed out with the account gone
