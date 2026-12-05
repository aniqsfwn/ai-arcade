"""Finished-game results and the three leaderboards (brief section 4.3)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.clock import clock
from app.models import User
from tests.conftest import GOOD_PASSWORD, dump, new_browser, register

# Exactly what each game service sends today (games/mystery/app/main.py, games/kitchen/app/jobs.py) and what Quiz
# Showdown will send (docs/LEADERBOARD.md).
def mystery(player: str, game_id: str, solved: bool = True, questions: int = 10, hints: int = 0) -> dict:
    return {"game": "mystery", "game_id": game_id, "player_id": player, "solved": solved,
            "questions_used": questions, "hints_used": hints}


def kitchen(player: str, game_id: str, served: bool = True, score: int = 80, redos: int = 0) -> dict:
    return {"game": "kitchen", "game_id": game_id, "player_id": player, "served": served, "score": score,
            "redos": redos, "attempts": redos + 1}


def quiz(player: str, game_id: str, points: int = 300, won: bool = False) -> dict:
    correct = min(5, points // 100)
    return {"game": "quiz", "game_id": game_id, "player_id": player, "points": points, "correct": correct,
            "wrong": 5 - correct, "unanswered": 0, "won": won}


def me_id(client) -> str:  # noqa: ANN001
    return client.get("/api/me").json()["player"]["id"]


def post(client, settings, body: dict, secret: str | None = None):  # noqa: ANN001, ANN201
    return client.post("/internal/results", json=body,
                       headers={"X-Internal-Secret": settings.internal_secret if secret is None else secret})


def add_players(app, count: int) -> list[str]:  # noqa: ANN001
    """Players written straight into the database (registration is rate-limited per IP)."""
    ids = []
    with app.state.db.open() as db:
        for n in range(count):
            player_id = f"AA-TEST{n:04d}"
            db.add(User(id=player_id, email=f"p{n}@example.com", username=f"player{n}", username_lower=f"player{n}",
                        password_hash="not-a-real-hash", created_at=datetime.now(UTC)))
            ids.append(player_id)
        db.commit()
    return ids


def g(n: int) -> str:
    return f"game{n:012d}"


# ------------------------------------------------------------------------------------------------ who may post
def test_results_need_the_internal_secret(client, settings):
    register(client)
    player = me_id(client)
    assert post(client, settings, quiz(player, g(1)), secret="").status_code == 403
    assert post(client, settings, quiz(player, g(1)), secret="wrong-secret").status_code == 403
    assert client.get("/api/leaderboard/quiz").json()["top"] == []


def test_the_page_cannot_post_a_score(client, settings, fake_games):
    register(client)
    player = me_id(client)
    body = quiz(player, g(1), points=99_999)
    assert client.post("/api/leaderboard/quiz", json=body).status_code == 405
    assert client.post("/api/games/quiz/internal/results", json=body).status_code == 404
    assert client.post("/api/internal/results", json=body).status_code == 404
    assert client.post("/internal/results", json=body).status_code == 403  # a signed-in cookie is not the secret
    assert fake_games.received == []
    assert client.get("/api/leaderboard/quiz").json()["top"] == []


# ------------------------------------------------------------------------------------------------ what is accepted
@pytest.mark.parametrize("make", [mystery, kitchen, quiz])
def test_each_game_reports_in_its_own_shape(client, settings, make):
    register(client)
    player = me_id(client)
    reply = post(client, settings, make(player, g(1)))
    assert reply.status_code == 201, reply.text
    board = client.get(f"/api/leaderboard/{make.__name__}").json()
    assert board["top"][0]["game_id"] == player
    assert board["me"]["rank"] == 1


def test_extra_fields_from_a_newer_service_are_ignored(client, settings):
    register(client)
    body = {**quiz(me_id(client), g(1)), "rounds": 5, "category": "science"}
    assert post(client, settings, body).status_code == 201


@pytest.mark.parametrize("change", [
    {"game": "chess"},
    {"game_id": "short"},
    {"game_id": "../../etc/passwd"},
    {"player_id": "alice@example.com"},
    {"points": -5},
    {"points": "lots"},
    {"won": "maybe"},
])
def test_malformed_quiz_results_are_refused(client, settings, change):
    register(client)
    reply = post(client, settings, {**quiz(me_id(client), g(1)), **change})
    assert reply.status_code == 422
    assert "etc/passwd" not in reply.text and "example.com" not in reply.text  # input is never echoed


@pytest.mark.parametrize("body", [
    {"game": "kitchen", "served": True, "score": 101, "redos": 0},
    {"game": "kitchen", "served": True, "score": 50, "redos": -1},
    {"game": "mystery", "solved": True},
    {"game": "quiz"},
])
def test_out_of_range_or_missing_values_are_refused(client, settings, body):
    register(client)
    assert post(client, settings, {"game_id": g(1), "player_id": me_id(client), **body}).status_code == 422


def test_body_that_is_not_an_object_is_refused(client, settings):
    for content in (b"[1, 2]", b"not json", b'"text"'):
        reply = client.post("/internal/results", content=content,
                            headers={"X-Internal-Secret": settings.internal_secret, "content-type": "application/json"})
        assert reply.status_code == 422


# ------------------------------------------------------------------------------------------------ counted once
def test_a_repeated_report_is_counted_once(client, settings):
    register(client)
    player = me_id(client)
    assert post(client, settings, quiz(player, g(1), points=300)).status_code == 201
    repeat = post(client, settings, quiz(player, g(1), points=300))
    assert repeat.status_code == 200 and repeat.json() == {"recorded": False, "duplicate": True}
    board = client.get("/api/leaderboard/quiz").json()
    assert board["me"]["points"] == 300 and board["me"]["games_finished"] == 1


def test_a_game_id_cannot_be_claimed_by_a_second_player(app, client, settings):
    register(client)
    first = me_id(client)
    other = add_players(app, 1)[0]
    assert post(client, settings, quiz(first, g(1))).status_code == 201
    assert post(client, settings, quiz(other, g(1), points=500)).status_code == 409
    assert client.get("/api/leaderboard/quiz").json()["players"] == 1


def test_the_same_game_id_may_exist_in_different_games(client, settings):
    register(client)
    player = me_id(client)
    assert post(client, settings, quiz(player, g(1))).status_code == 201
    assert post(client, settings, mystery(player, g(1))).status_code == 201


def test_result_for_a_deleted_player_is_answered_409_so_the_service_stops_retrying(client, settings):
    assert post(client, settings, quiz("AA-ZZZZZZZZ", g(1))).status_code == 409


# ------------------------------------------------------------------------------------------------ ranking rules
def test_quiz_rule_points_then_games_finished(app, client, settings):
    register(client)
    a, b, c = add_players(app, 3)
    post(client, settings, quiz(a, g(1), points=500))            # 500 in 1 game
    post(client, settings, quiz(b, g(2), points=300))
    post(client, settings, quiz(b, g(3), points=200))            # 500 in 2 games: ahead of a
    post(client, settings, quiz(c, g(4), points=900, won=True))  # 900: first
    top = client.get("/api/leaderboard/quiz").json()["top"]
    assert [(e["game_id"], e["points"], e["games_finished"]) for e in top] == [(c, 900, 1), (b, 500, 2), (a, 500, 1)]
    assert top[0]["shows_won"] == 1


def test_mystery_rule_cases_solved_then_fewest_questions(app, client, settings):
    register(client)
    a, b, c = add_players(app, 3)
    post(client, settings, mystery(a, g(1), questions=20))
    post(client, settings, mystery(b, g(2), questions=12))
    post(client, settings, mystery(b, g(3), solved=False, questions=40))  # unsolved cases do not add questions
    post(client, settings, mystery(c, g(4), questions=30))
    post(client, settings, mystery(c, g(5), questions=30))
    top = client.get("/api/leaderboard/mystery").json()["top"]
    assert [(e["game_id"], e["cases_solved"], e["questions_used"]) for e in top] == [
        (c, 2, 60), (b, 1, 12), (a, 1, 20)]


def test_kitchen_rule_critic_total_then_fewest_redos(app, client, settings):
    register(client)
    a, b, c = add_players(app, 3)
    post(client, settings, kitchen(a, g(1), score=70, redos=2))
    post(client, settings, kitchen(b, g(2), score=70, redos=0))
    post(client, settings, kitchen(b, g(3), served=False, score=95, redos=2))  # not served: no points, no redos
    post(client, settings, kitchen(c, g(4), score=90, redos=1))
    top = client.get("/api/leaderboard/kitchen").json()["top"]
    assert [(e["game_id"], e["critic_total"], e["redos"]) for e in top] == [(c, 90, 1), (b, 70, 0), (a, 70, 2)]


def test_each_game_has_its_own_board(client, settings):
    register(client)
    player = me_id(client)
    post(client, settings, quiz(player, g(1)))
    assert client.get("/api/leaderboard/quiz").json()["players"] == 1
    assert client.get("/api/leaderboard/mystery").json()["top"] == []
    assert client.get("/api/leaderboard/kitchen").json()["top"] == []


# ------------------------------------------------------------------------------------------------ what is shown
def test_top_ten_shows_username_and_game_id_only_and_my_rank_outside_it(app, client, settings):
    register(client)
    me = me_id(client)
    others = add_players(app, 12)
    for n, player in enumerate(others):
        post(client, settings, quiz(player, g(n), points=1000 + n * 100))
    post(client, settings, quiz(me, g(99), points=100))
    reply = client.get("/api/leaderboard/quiz")
    board = reply.json()
    assert len(board["top"]) == 10
    assert board["me"]["rank"] == 13 and board["me"]["game_id"] == me
    assert {tuple(sorted(e)) for e in board["top"]} == {
        ("game_id", "games_finished", "points", "rank", "shows_won", "username")}
    assert "@" not in dump(reply)  # no email anywhere in the reply
    assert reply.headers["cache-control"] == "no-store"


def test_me_is_null_before_my_first_finished_game(client):
    register(client)
    assert client.get("/api/leaderboard/quiz").json()["me"] is None


def test_board_needs_sign_in_and_a_known_game(client):
    assert client.get("/api/leaderboard/quiz").status_code == 401
    register(client)
    assert client.get("/api/leaderboard/chess").status_code == 404


def test_board_is_rate_limited_with_retry_after(client):
    register(client)
    for _ in range(60):
        assert client.get("/api/leaderboard/quiz").status_code == 200
    blocked = client.get("/api/leaderboard/quiz")
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0


def test_a_new_result_shows_at_once_and_the_board_is_otherwise_cached(app, client, settings):
    register(client)
    me = me_id(client)
    post(client, settings, quiz(me, g(1), points=100))
    assert client.get("/api/leaderboard/quiz").json()["me"]["points"] == 100
    post(client, settings, quiz(me, g(2), points=200))                  # a new result clears the cache
    assert client.get("/api/leaderboard/quiz").json()["me"]["points"] == 300

    with app.state.db.open() as db:                                       # a change the gateway did not make itself
        db.get(User, me).username = "renamed"
        db.commit()
    assert client.get("/api/leaderboard/quiz").json()["me"]["username"] == "alice"  # cached
    clock.advance(31)
    assert client.get("/api/leaderboard/quiz").json()["me"]["username"] == "renamed"


def test_deleting_an_account_removes_the_player_from_every_board(app, client, settings):
    register(client)
    me = me_id(client)
    for n, make in enumerate((mystery, kitchen, quiz)):
        post(client, settings, make(me, g(n)))
    watcher = new_browser(app)
    register(watcher, email="bob@example.com", username="bob")
    for game in ("mystery", "kitchen", "quiz"):
        assert watcher.get(f"/api/leaderboard/{game}").json()["players"] == 1

    assert client.post("/api/me/delete", json={"password": GOOD_PASSWORD}).status_code == 200
    clock.advance(31)  # boards may be cached for up to 30 seconds
    for game in ("mystery", "kitchen", "quiz"):
        assert watcher.get(f"/api/leaderboard/{game}").json()["top"] == []
