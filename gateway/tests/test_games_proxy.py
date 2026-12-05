"""Forwarding to the game services: sign-in required, limits per player, only safe paths, clean failures."""

from __future__ import annotations

import httpx
import pytest

from tests.conftest import register


def player_id(client) -> str:  # noqa: ANN001
    return client.get("/api/me").json()["player"]["id"]


@pytest.mark.parametrize("game", ["mystery", "kitchen", "quiz"])
def test_signed_out_call_to_a_game_returns_401(client, fake_games, game):
    assert client.post(f"/api/games/{game}/games").status_code == 401
    assert client.get(f"/api/games/{game}/games/abc").status_code == 401
    assert fake_games.received == []  # the game service never saw the call


def test_signed_in_call_is_forwarded_with_player_id_and_internal_secret(client, fake_games, settings):
    register(client)
    me = player_id(client)
    reply = client.post("/api/games/mystery/games/g1/ask", json={"suspect": "s1", "question": "Where were you?"})
    assert reply.status_code == 200
    sent = fake_games.received[-1]
    assert str(sent.url) == "http://mystery.test/games/g1/ask"
    assert sent.headers["x-player-id"] == me
    assert sent.headers["x-internal-secret"] == settings.internal_secret
    assert sent.headers["x-request-id"].startswith("req_")
    assert "cookie" not in sent.headers  # the JWT never reaches a game service


def test_player_id_cannot_be_spoofed_by_the_page(client, fake_games):
    register(client)
    me = player_id(client)
    client.post("/api/games/quiz/games", headers={"X-Player-Id": "AA-SOMEONE1", "X-Internal-Secret": "guess"})
    sent = fake_games.received[-1]
    assert sent.headers["x-player-id"] == me
    assert sent.headers["x-internal-secret"] != "guess"


@pytest.mark.parametrize("path", ["internal/players/AA-X", "games/../internal/players", "admin", "games/a/b/c/d/e",
                                  "games/%2e%2e/internal"])
def test_only_game_paths_are_forwarded(client, fake_games, path):
    register(client)
    assert client.get(f"/api/games/mystery/{path}").status_code == 404
    assert fake_games.received == []


def test_unknown_game_is_404(client):
    register(client)
    assert client.get("/api/games/chess/games").status_code == 404


def test_game_actions_are_limited_to_30_per_minute(client):
    register(client)
    for _ in range(30):
        assert client.post("/api/games/quiz/games/g1/answer", json={"pick": "A"}).status_code == 200
    reply = client.post("/api/games/quiz/games/g1/answer", json={"pick": "A"})
    assert reply.status_code == 429
    assert int(reply.headers["Retry-After"]) > 0


def test_new_games_are_limited_to_10_per_hour(client):
    register(client)
    for _ in range(10):
        assert client.post("/api/games/kitchen/games", json={}).status_code == 200
    assert client.post("/api/games/kitchen/games", json={}).status_code == 429


def test_limits_count_per_player_not_per_ip(client, app):
    from tests.conftest import new_browser

    register(client)
    for _ in range(10):
        client.post("/api/games/kitchen/games", json={})
    other = new_browser(app)  # same IP, different player
    register(other, email="bob@example.com", username="bob")
    assert other.post("/api/games/kitchen/games", json={}).status_code == 200


def test_daily_model_budget_blocks_new_actions(client, settings):
    register(client)
    me = player_id(client)
    reply = client.post("/internal/usage", json={"player_id": me, "game": "mystery",
                                                  "tokens": settings.daily_token_budget},
                        headers={"X-Internal-Secret": settings.internal_secret})
    assert reply.status_code == 200
    blocked = client.post("/api/games/mystery/games/g1/ask", json={"question": "hi"})
    assert blocked.status_code == 429
    assert "budget" in blocked.json()["error"]
    assert int(blocked.headers["Retry-After"]) <= 24 * 3600


def test_internal_routes_need_the_internal_secret(client):
    register(client)
    me = player_id(client)
    body = {"player_id": me, "game": "quiz", "tokens": 5}
    assert client.post("/internal/usage", json=body).status_code == 403
    assert client.post("/internal/usage", json=body, headers={"X-Internal-Secret": "wrong"}).status_code == 403


@pytest.mark.parametrize(("failure", "status"), [(httpx.ReadTimeout, 504), (httpx.ConnectError, 503)])
def test_slow_or_missing_game_gives_a_clear_message(client, fake_games, failure, status):
    register(client)
    fake_games.raise_error = failure
    reply = client.post("/api/games/mystery/games", json={})
    assert reply.status_code == status
    assert "game" in reply.json()["error"]


def test_game_crash_is_not_passed_to_the_page(client, fake_games):
    register(client)
    fake_games.status = 500
    fake_games.body = {"detail": "Traceback (most recent call last): secret_killer='butler'"}
    reply = client.post("/api/games/mystery/games", json={})
    assert reply.status_code == 502
    assert "Traceback" not in reply.text
    assert "butler" not in reply.text


def test_game_refusal_is_passed_through(client, fake_games):
    register(client)
    fake_games.status = 409
    fake_games.body = {"error": "You already have a dish cooking."}
    reply = client.post("/api/games/kitchen/games", json={})
    assert reply.status_code == 409
    assert reply.json() == {"error": "You already have a dish cooking."}


def test_streamed_replies_are_relayed(client, fake_games):
    register(client)
    fake_games.stream_chunks = [b"data: I \n\n", b"data: was \n\n", b"data: home\n\n"]
    reply = client.post("/api/games/mystery/games/g1/ask", json={"question": "Where?"})
    assert reply.status_code == 200
    assert reply.headers["content-type"].startswith("text/event-stream")
    assert reply.text == "data: I \n\ndata: was \n\ndata: home\n\n"


def test_large_body_is_refused(client, fake_games):
    register(client)
    reply = client.post("/api/games/mystery/games/g1/ask", content=b"x" * (70 * 1024),
                        headers={"content-type": "application/json"})
    assert reply.status_code == 413
    assert fake_games.received == []
