"""The round state machine against the server's clock: opening, answering, locking, scoring, finishing, the result
sent to the gateway, ownership and account deletion."""

from __future__ import annotations

import time

import httpx

from app import scoring
from app.main import _flush_results
from tests.conftest import OTHER, answer, keys_of, new_game, open_round, state_of, wait_until_playing


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "model": "practice"}


def test_new_game_shows_no_question_until_a_round_opens(client, settings):
    view = new_game(client)
    assert view["status"] == "playing" and view["rounds_total"] == settings.quiz_rounds == 5
    assert view["current"] == 1
    assert all(r == {"n": r["n"], "final": r["n"] == 5, "phase": "ready"} for r in view["rounds"])
    assert view["contestants"] == [{"id": "rookie", "name": "Pip Parker", "role": "The Rookie"}]
    assert set(keys_of(settings, view["id"])) == {1, 2, 3, 4, 5}


def test_round_opens_after_the_hosts_intro_and_shows_the_question_then(client, clock, settings):
    gid = new_game(client)["id"]
    view = open_round(client, gid, 1)
    r1 = view["rounds"][0]
    assert r1["phase"] == "intro" and "question" not in r1
    assert r1["opens_at"] == clock.now + settings.quiz_intro_seconds
    assert r1["closes_at"] == r1["opens_at"] + settings.quiz_round_seconds
    assert view["server_now"] == clock.now
    clock.advance(settings.quiz_intro_seconds)
    r1 = client.get(f"/games/{gid}").json()["rounds"][0]
    assert r1["phase"] == "answering" and len(r1["question"]["options"]) == 4


def test_rounds_open_in_order_and_opening_twice_changes_nothing(client, clock, settings):
    gid = new_game(client)["id"]
    assert client.post(f"/games/{gid}/open", json={"round": 2}).status_code == 409
    first = open_round(client, gid, 1)["rounds"][0]
    clock.advance(3)
    again = open_round(client, gid, 1)["rounds"][0]
    assert again["opens_at"] == first["opens_at"] and again["closes_at"] == first["closes_at"]
    assert client.post(f"/games/{gid}/open", json={"round": 9}).status_code == 404


def test_answer_only_while_the_server_says_the_question_is_open(client, clock, settings):
    gid = new_game(client)["id"]
    assert answer(client, gid, 1, "A").status_code == 409            # not started
    open_round(client, gid, 1)
    assert answer(client, gid, 1, "A").status_code == 409            # still the host's intro
    clock.advance(settings.quiz_intro_seconds + 1)
    assert answer(client, gid, 1, "A").status_code == 200


def test_a_late_answer_is_refused_whatever_the_client_says(client, clock, settings):
    gid = new_game(client)["id"]
    open_round(client, gid, 1)
    clock.advance(settings.quiz_intro_seconds + settings.quiz_round_seconds + settings.quiz_grace_seconds + 0.01)
    late = answer(client, gid, 1, "B")
    assert late.status_code == 409 and "Time is up" in late.json()["error"]
    # the page cannot claim an earlier time: there is no field for it
    claim = client.post(f"/games/{gid}/answer", json={"round": 1, "option": "B", "nonce": "abcdefgh12",
                                                      "answered_at": clock.now - 10})
    assert claim.status_code == 422
    view = client.get(f"/games/{gid}").json()
    assert view["rounds"][0]["phase"] == "locked"
    assert view["rounds"][0]["result"]["outcome"]["player"] == "unanswered"
    assert view["scores"]["player"]["unanswered"] == 1


def test_an_answer_inside_the_grace_after_the_buzzer_counts(client, clock, settings):
    gid = new_game(client)["id"]
    open_round(client, gid, 1)
    clock.advance(settings.quiz_intro_seconds + settings.quiz_round_seconds + settings.quiz_grace_seconds - 0.05)
    assert answer(client, gid, 1, "C").status_code == 200


def test_a_replayed_answer_is_counted_once_and_a_second_answer_is_refused(client, clock, settings):
    gid = new_game(client)["id"]
    open_round(client, gid, 1)
    clock.advance(settings.quiz_intro_seconds + 1)
    letter = keys_of(settings, gid)[1][0]
    first = answer(client, gid, 1, letter, nonce="replay-nonce-1")
    again = answer(client, gid, 1, letter, nonce="replay-nonce-1")
    assert first.status_code == again.status_code == 200
    assert answer(client, gid, 1, letter, nonce="another-nonce").status_code == 409
    other = "A" if letter != "A" else "B"
    assert answer(client, gid, 1, other, nonce="replay-nonce-1").status_code == 409
    assert answer(client, gid, 1, other, nonce="third-nonce-3").status_code == 409
    clock.advance(settings.quiz_round_seconds + 1)
    view = client.get(f"/games/{gid}").json()
    assert view["scores"]["player"] == {"points": 100, "correct": 1, "wrong": 0, "unanswered": 0}
    assert state_of(client, gid)["rounds"][0]["player"]["nonce"] == "replay-nonce-1"


def test_scores_come_only_from_the_server(client, clock, settings):
    gid = new_game(client)["id"]
    open_round(client, gid, 1)
    clock.advance(settings.quiz_intro_seconds + 1)
    for extra in ({"points": 1000}, {"correct": True}, {"score": 5}):
        sneaky = client.post(f"/games/{gid}/answer", json={"round": 1, "option": "A", "nonce": "sneaky-nonce", **extra})
        assert sneaky.status_code == 422
    letter = keys_of(settings, gid)[1][0]
    wrong = next(x for x in "ABCD" if x != letter)
    assert answer(client, gid, 1, wrong).status_code == 200
    clock.advance(settings.quiz_round_seconds + 1)
    view = client.get(f"/games/{gid}").json()
    assert view["scores"]["player"]["points"] == 0 and view["scores"]["player"]["wrong"] == 1
    assert view["rounds"][0]["result"]["correct"] == letter


def test_the_round_locks_early_once_everybody_has_answered(client, clock, settings):
    gid = new_game(client)["id"]
    open_round(client, gid, 1)
    clock.advance(settings.quiz_intro_seconds + 1)
    answer(client, gid, 1, "A")
    think = state_of(client, gid)["rounds"][0]["contestants"]["rookie"]["think_s"]
    assert 8 <= think <= 15
    clock.advance(think - 1 - 0.01)
    view = client.get(f"/games/{gid}").json()
    assert view["rounds"][0]["phase"] == "answering" and view["rounds"][0]["contestants"]["rookie"]["submitted"] is False
    clock.advance(0.02)
    view = client.get(f"/games/{gid}").json()
    assert view["rounds"][0]["phase"] == "locked"
    assert view["rounds"][0]["contestants"]["rookie"]["submitted"] is True


def test_a_contestant_who_thinks_past_the_buzzer_gives_no_answer(tmp_path, clock, gateway, settings):
    import httpx
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.conftest import PLAYER

    quick = settings.model_copy(update={"quiz_round_seconds": 5.0})
    app = create_app(quick, clock=clock, gateway_transport=httpx.MockTransport(gateway.handler))
    with TestClient(app) as c:
        c.headers.update({"X-Internal-Secret": quick.internal_secret, "X-Player-Id": PLAYER})
        gid = new_game(c)["id"]
        open_round(c, gid, 1)
        clock.advance(quick.quiz_intro_seconds + 5 + 1)
        view = c.get(f"/games/{gid}").json()
        assert view["rounds"][0]["result"]["outcome"]["rookie"] == "unanswered"
        assert view["rounds"][0]["result"]["picks"]["rookie"] is None


def play_game(client, clock, settings, choose) -> dict:  # noqa: ANN001
    gid = new_game(client)["id"]
    keys = keys_of(settings, gid)
    for n in range(1, settings.quiz_rounds + 1):
        open_round(client, gid, n)
        clock.advance(settings.quiz_intro_seconds + 1)
        pick = choose(n, keys[n][0])
        if pick:
            assert answer(client, gid, n, pick).status_code == 200
        clock.advance(settings.quiz_round_seconds + 1)
        client.get(f"/games/{gid}")
    return client.get(f"/games/{gid}").json()


def test_a_full_game_scores_the_final_round_double_and_reports_once(client, clock, settings, gateway, app):
    view = play_game(client, clock, settings, lambda n, letter: letter)   # the player knows every answer
    assert view["status"] == "finished"
    assert view["scores"]["player"] == {"points": 600, "correct": 5, "wrong": 0, "unanswered": 0}
    assert view["rounds"][4]["result"]["points"]["player"] == 200
    assert view["winner"]["you_won"] is True and view["closing"]
    for r in view["rounds"]:
        assert r["host"]["reveal"].endswith(f"{r['question']['options']['ABCD'.index(r['result']['correct'])]}.")
    client.portal.call(_flush_results, app)
    client.portal.call(_flush_results, app)
    results = [body for path, body in gateway.posts if path == "/internal/results"]
    assert results == [{"game": "quiz", "game_id": view["id"], "player_id": "AA-TESTER01", "points": 600,
                        "correct": 5, "wrong": 0, "unanswered": 0, "won": True}]
    assert keys_of(settings, view["id"]) == {}   # all revealed, so the keys are gone


def test_a_game_with_no_answers_finishes_with_nothing(client, clock, settings):
    view = play_game(client, clock, settings, lambda n, letter: None)
    assert view["scores"]["player"] == {"points": 0, "correct": 0, "wrong": 0, "unanswered": 5}
    assert view["status"] == "finished"


def test_winner_rules():
    s = lambda p, c: {"points": p, "correct": c, "wrong": 0, "unanswered": 0}  # noqa: E731
    assert scoring.winner({"player": s(300, 3), "rookie": s(200, 2)}) == ["player"]
    assert scoring.winner({"player": s(200, 1), "rookie": s(200, 2)}) == ["rookie"]
    assert scoring.winner({"player": s(200, 2), "rookie": s(200, 2)}) == ["player", "rookie"]


def test_the_same_game_id_gives_the_same_contestant_answers(client):
    from app import contestants
    from app.models import PublicQuestion
    from app.profiles import PROFILES

    q = PublicQuestion(category="Science", difficulty="hard", text="Which?", options=("a", "b", "c", "d"))
    one = contestants.decide(q, "rookie", PROFILES["rookie"], "game:1:rookie")
    two = contestants.decide(q, "rookie", PROFILES["rookie"], "game:1:rookie")
    assert one == two and one["pick"] in "ABCD"


def test_another_players_game_looks_missing(client, settings):
    gid = new_game(client)["id"]
    other = {"X-Player-Id": OTHER}
    assert client.get(f"/games/{gid}", headers=other).status_code == 404
    assert client.post(f"/games/{gid}/open", json={"round": 1}, headers=other).status_code == 404
    assert client.get("/games", headers=other).json() == {"games": []}
    assert [g["id"] for g in client.get("/games").json()["games"]] == [gid]


def test_calls_without_the_internal_secret_or_a_player_are_refused(client):
    assert client.post("/games", json={}, headers={"X-Internal-Secret": "wrong"}).status_code == 403
    assert client.post("/games", json={}, headers={"X-Player-Id": "not-a-player"}).status_code == 403
    assert client.delete("/internal/players/AA-TESTER01", headers={"X-Internal-Secret": "wrong"}).status_code == 403


def test_deleting_a_player_removes_games_and_keys(client, settings):
    gid = new_game(client)["id"]
    assert keys_of(settings, gid)
    reply = client.delete("/internal/players/AA-TESTER01")
    assert reply.json() == {"deleted_games": 1}
    assert keys_of(settings, gid) == {}
    assert client.get(f"/games/{gid}").status_code == 404


def test_one_open_game_per_player(client, clock, settings):
    first = client.post("/games", json={})
    assert first.status_code == 201
    again = client.post("/games", json={})
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert len(client.get("/games").json()["games"]) == 1
    # once it is finished, a new start makes a new game
    play_rest(client, clock, settings, first.json()["id"])
    third = client.post("/games", json={})
    assert third.status_code == 201 and third.json()["id"] != first.json()["id"]


def play_rest(client, clock, settings, gid) -> None:  # noqa: ANN001
    wait_until_playing(client, gid)
    for n in range(1, settings.quiz_rounds + 1):
        open_round(client, gid, n)
        clock.advance(settings.quiz_intro_seconds + settings.quiz_round_seconds + settings.quiz_grace_seconds + 1)
        client.get(f"/games/{gid}")
    assert client.get(f"/games/{gid}").json()["status"] == "finished"


def test_a_resent_answer_gets_the_same_accepted_result(client, clock, settings):
    """The page resends with the same nonce when the first reply was lost on the way back."""
    gid = new_game(client)["id"]
    open_round(client, gid, 1)
    clock.advance(settings.quiz_intro_seconds + 1)
    first = answer(client, gid, 1, "B", nonce="lost-reply-nonce")
    answered_at = clock.now
    clock.advance(0.4)
    resent = answer(client, gid, 1, "B", nonce="lost-reply-nonce")
    assert first.status_code == resent.status_code == 200
    assert first.json()["rounds"][0]["you"] == resent.json()["rounds"][0]["you"] == {"option": "B"}
    assert state_of(client, gid)["rounds"][0]["player"]["at"] == answered_at   # the resend did not move it
    assert state_of(client, gid)["rounds"][0]["player"]["nonce"] == "lost-reply-nonce"


def test_results_wait_and_retry_while_the_gateway_is_down(client, clock, settings, gateway, app):
    gateway.down = True
    gid = play_game(client, clock, settings, lambda n, letter: letter)["id"]
    client.portal.call(_flush_results, app)
    client.portal.call(_flush_results, app)
    assert [p for p, _ in gateway.posts] == []
    row = app.state.store._run("SELECT reported, attempts FROM results_outbox WHERE game_id = ?", (gid,))[0]
    assert (row["reported"], row["attempts"]) == (0, 3)   # the flush right after the game, then two more
    gateway.down = False
    client.portal.call(_flush_results, app)
    client.portal.call(_flush_results, app)
    assert [body["game_id"] for path, body in gateway.posts if path == "/internal/results"] == [gid]


def test_results_retry_against_a_closed_port(tmp_path, clock, settings):
    """No stub at all: the service is pointed at a port where nothing listens, as if the gateway were stopped."""
    import socket

    import httpx  # noqa: F401
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.conftest import PLAYER

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        closed = probe.getsockname()[1]
    nowhere = settings.model_copy(update={"gateway_internal_url": f"http://127.0.0.1:{closed}"})
    app = create_app(nowhere, clock=clock)
    with TestClient(app) as c:
        c.headers.update({"X-Internal-Secret": nowhere.internal_secret, "X-Player-Id": PLAYER})
        gid = play_game(c, clock, nowhere, lambda n, letter: None)["id"]
        c.portal.call(_flush_results, app)
        row = app.state.store._run("SELECT reported, attempts FROM results_outbox WHERE game_id = ?", (gid,))[0]
        assert row["reported"] == 0 and row["attempts"] >= 1
        assert [g for g, _ in app.state.store.unreported()] == [gid]


def test_a_game_exists_at_once_and_shows_its_preparation(app, client, settings):
    """While the agents write, the game is "preparing": no question, honest progress, no round can open."""
    import asyncio

    release = asyncio.Event()
    original = app.state.models["checker"].generate_content_async

    class Slow(type(app.state.models["checker"])):
        async def generate_content_async(self, llm_request, stream=False):  # noqa: ANN001, ANN201
            await release.wait()
            async for response in original(llm_request, stream):
                yield response
    app.state.models["checker"] = Slow(model="slow-checker")
    reply = client.post("/games", json={})
    assert reply.status_code == 201
    view = reply.json()
    assert view["status"] == "preparing" and view["prepared"] == 0
    assert all("question" not in r for r in view["rounds"])
    assert client.post(f"/games/{view['id']}/open", json={"round": 1}).status_code == 409
    client.portal.call(release.set)
    view = wait_until_playing(client, view["id"])
    assert view["status"] == "playing" and view["prepared"] == 5


def test_a_game_still_starts_when_every_agent_call_fails(app, client, settings):
    from google.adk.models.base_llm import BaseLlm

    class Down(BaseLlm):
        async def generate_content_async(self, llm_request, stream=False):  # noqa: ANN001, ANN201
            raise ConnectionError("the model is unreachable")
            yield  # noqa: B901
    app.state.models = {role: Down(model="down") for role in ("writer", "checker", "host", "contestant")}
    view = new_game(client)
    assert view["status"] == "playing" and view["prepared"] == 5
    state = state_of(client, view["id"])
    assert state["fallbacks"] == 5
    assert len({r["question"]["text"] for r in state["rounds"]}) == 5      # five different bank questions
    assert set(keys_of(settings, view["id"])) == {1, 2, 3, 4, 5}


def test_a_game_left_preparing_by_a_restart_is_finished_from_the_bank(settings, clock, gateway):
    import httpx
    from fastapi.testclient import TestClient

    from app import flow
    from app.main import create_app
    from tests.conftest import PLAYER

    first = create_app(settings, clock=clock, gateway_transport=httpx.MockTransport(gateway.handler))
    first.state.store.add_game(flow.new_preparing("interruptedGame1", PLAYER, 5, settings.contestants, clock.now))
    restarted = create_app(settings, clock=clock, gateway_transport=httpx.MockTransport(gateway.handler))
    with TestClient(restarted) as c:
        c.headers.update({"X-Internal-Secret": settings.internal_secret, "X-Player-Id": PLAYER})
        view = c.get("/games/interruptedGame1")
        assert view.status_code == 200 and view.json()["status"] == "playing"
        state = restarted.state.store.load("interruptedGame1")
        assert state["status"] == "playing" and state["fallbacks"] == 5


def test_a_round_with_two_contestants_waits_for_both_and_scores_both(tmp_path, clock, gateway, settings):
    import httpx
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.conftest import PLAYER

    both = settings.model_copy(update={"quiz_contestants": "rookie,professor"})
    app = create_app(both, clock=clock, gateway_transport=httpx.MockTransport(gateway.handler))
    with TestClient(app) as c:
        c.headers.update({"X-Internal-Secret": both.internal_secret, "X-Player-Id": PLAYER})
        view = new_game(c)
        assert [x["id"] for x in view["contestants"]] == ["rookie", "professor"]
        assert view["contestants"][1] == {"id": "professor", "name": "Ada Quill", "role": "The Professor"}
        gid = view["id"]
        open_round(c, gid, 1)
        clock.advance(both.quiz_intro_seconds + 1)
        answer(c, gid, 1, "A")
        thinks = {k: v["think_s"] for k, v in state_of(c, gid)["rounds"][0]["contestants"].items()}
        clock.advance(min(thinks.values()) - 1 + 0.01)
        assert c.get(f"/games/{gid}").json()["rounds"][0]["phase"] == "answering"   # one has locked in, not both
        clock.advance(max(thinks.values()) - min(thinks.values()) + 0.01)
        r1 = c.get(f"/games/{gid}").json()["rounds"][0]
        assert r1["phase"] == "locked" and set(r1["result"]["outcome"]) == {"player", "rookie", "professor"}
        assert set(c.get(f"/games/{gid}").json()["scores"]) == {"player", "rookie", "professor"}


def test_the_practice_delay_slows_the_practice_models_only_when_set(settings):
    from app.agents.models import models_for

    assert "Slowed" not in type(models_for(settings)["writer"]).__name__
    slow = settings.model_copy(update={"quiz_practice_delay_s": 0.5})
    assert type(models_for(slow)["writer"]).__name__ == "Slowed"


def test_a_player_deleted_while_their_game_is_prepared_leaves_nothing_behind(settings, clock, gateway):
    """The account is deleted while the (slowed) agents are still writing the questions: the rounds that finish
    afterwards write neither the game nor any answer key again."""
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.conftest import PLAYER

    slow = settings.model_copy(update={"quiz_practice_delay_s": 0.3})
    app = create_app(slow, clock=clock, gateway_transport=httpx.MockTransport(gateway.handler))
    with TestClient(app) as c:
        c.headers.update({"X-Internal-Secret": slow.internal_secret, "X-Player-Id": PLAYER})
        gid = c.post("/games", json={}).json()["id"]
        assert c.delete(f"/internal/players/{PLAYER}").json() == {"deleted_games": 1}
        time.sleep(2.5)  # the background preparation runs on and finishes its rounds
        assert app.state.store.games_of(PLAYER) == []
        assert keys_of(slow, gid) == {}
        assert c.get(f"/games/{gid}").status_code == 404


def test_a_games_real_model_tokens_are_reported_to_the_gateways_daily_budget(app, client, gateway):
    """The counted (real) models add each call's tokens to the game being prepared; the total goes to the gateway's
    /internal/usage once the preparation ends. A stand-in host here counts 100 tokens a call, like a real one."""
    from app.agents import models as agent_models
    from app.agents.practice_host import PracticeHostLlm

    class CountedHost(PracticeHostLlm):
        async def generate_content_async(self, llm_request, stream=False):  # noqa: ANN001, ANN201
            agent_models.GAME_TOKENS.get()["tokens"] += 100
            async for response in super().generate_content_async(llm_request, stream):
                yield response
    app.state.models = {**app.state.models, "host": CountedHost(model="counted-host")}
    view = new_game(client)
    for _ in range(80):
        usage = [body for path, body in gateway.posts if path == "/internal/usage"]
        if usage:
            break
        time.sleep(0.025)
    assert usage == [{"player_id": "AA-TESTER01", "game": "quiz", "tokens": 100 * view["rounds_total"]}]


def test_the_practice_models_report_no_usage(client, gateway):
    new_game(client)
    time.sleep(0.2)
    assert not [p for p, _ in gateway.posts if p == "/internal/usage"]


def test_the_default_cast_is_the_briefs_three_contestants(app, settings, clock, gateway):
    """By default the rookie, the professor and the joker all play, are answered for and scored (the page shows the
    joker on the scoreboard only: he has no 3D character)."""
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from tests.conftest import PLAYER

    assert Settings.model_fields["quiz_contestants"].default == "rookie,professor,joker"
    three = settings.model_copy(update={"quiz_contestants": Settings.model_fields["quiz_contestants"].default})
    with TestClient(create_app(three, clock=clock, gateway_transport=httpx.MockTransport(gateway.handler))) as c:
        c.headers.update({"X-Internal-Secret": three.internal_secret, "X-Player-Id": PLAYER})
        view = new_game(c)
        assert [x["id"] for x in view["contestants"]] == ["rookie", "professor", "joker"]
        assert set(view["scores"]) == {"player", "rookie", "professor", "joker"}
        open_round(c, view["id"], 1)
        clock.advance(three.quiz_intro_seconds + three.quiz_round_seconds + three.quiz_grace_seconds + 1)
        picks = c.get(f"/games/{view['id']}").json()["rounds"][0]["result"]["picks"]
        assert set(picks) == {"player", "rookie", "professor", "joker"}
