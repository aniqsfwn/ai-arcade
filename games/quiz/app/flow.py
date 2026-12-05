"""The round state machine, timed by the server's clock.

A game has a fixed number of rounds, prepared when the game is created (public question, the host's opening lines,
each contestant's final pick and think time; the keys are in the secret store). Each round goes
ready -> open -> locked:
- open: the page asks for the next round; the server sets opens_at (after the host's introduction) and closes_at;
- answers: the player answers once, only while the server's clock is between opens_at and closes_at plus a fixed
  network allowance; a contestant "submits" when its think time has passed;
- locked: at the buzzer, or as soon as the player and every contestant have submitted. Locking happens lazily, on
  the first request after that moment, inside the game's lock, and only once: the round is scored by
  `app.scoring` (the only reader of the key) and its result becomes public.
After the last round the game is finished, the winner decided and the result queued for the gateway.
"""

from __future__ import annotations

from app import host, scoring
from app.config import Settings
from app.models import PublicQuestion


class FlowError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def new_game(game_id: str, player_id: str, publics: list[PublicQuestion], decisions: list[dict[str, dict]],
             contestants: list[str], now: float, host_lines: list[dict] | None = None) -> dict:
    """host_lines: the host agent's opening lines per round; the authored ones stand in where there are none."""
    total = len(publics)
    rounds = []
    for n, (public, picks) in enumerate(zip(publics, decisions, strict=True), start=1):
        lines = dict(host_lines[n - 1]) if host_lines else host.opening(public, n, total, f"{game_id}:{n}")
        rounds.append({"n": n, "status": "ready", "final": n == total, "question": public.model_dump(mode="json"),
                       "opens_at": None, "closes_at": None, "locked_at": None, "player": None,
                       "contestants": {c: picks[c] for c in contestants}, "host": lines, "result": None})
    return {"id": game_id, "player_id": player_id, "status": "playing", "created_at": now, "finished_at": None,
            "contestants": contestants, "rounds": rounds, "winner": None, "closing": None,
            "scores": {who: {"points": 0, "correct": 0, "wrong": 0, "unanswered": 0}
                       for who in ["player", *contestants]}}


def new_preparing(game_id: str, player_id: str, rounds: int, contestants: list[str], now: float) -> dict:
    """A game whose rounds are still being written: it exists at once, so the page can play the show's opening
    while the agents work; `fill_round` adds each round as it is ready and the game turns to "playing" with the last."""
    return {"id": game_id, "player_id": player_id, "status": "preparing", "created_at": now, "finished_at": None,
            "contestants": contestants, "prepared": 0, "fallbacks": 0,
            "rounds": [{"n": n, "status": "ready", "final": n == rounds, "question": None, "opens_at": None,
                        "closes_at": None, "locked_at": None, "player": None, "contestants": {}, "host": None,
                        "result": None} for n in range(1, rounds + 1)],
            "winner": None, "closing": None,
            "scores": {who: {"points": 0, "correct": 0, "wrong": 0, "unanswered": 0} for who in ["player", *contestants]}}


def fill_round(state: dict, n: int, public: PublicQuestion, picks: dict[str, dict], host_lines: dict,
               fallback: bool = False) -> None:
    rnd = state["rounds"][n - 1]
    if rnd["question"] is not None:
        return
    rnd.update({"question": public.model_dump(mode="json"), "host": dict(host_lines),
                "contestants": {c: picks[c] for c in state["contestants"]}})
    state["prepared"] = state.get("prepared", 0) + 1
    state["fallbacks"] = state.get("fallbacks", 0) + int(fallback)
    if all(r["question"] is not None for r in state["rounds"]):
        state["status"] = "playing"


def current_round(state: dict) -> dict | None:
    return next((r for r in state["rounds"] if r["status"] != "locked"), None)


def _round(state: dict, n: int) -> dict:
    if not 1 <= n <= len(state["rounds"]):
        raise FlowError(404, "No such round.")
    return state["rounds"][n - 1]


def open_round(state: dict, n: int, now: float, settings: Settings) -> bool:
    """Opens round n if it is the next one. Opening a round that is already open or over changes nothing."""
    rnd = _round(state, n)
    if rnd["status"] != "ready":
        return False
    current = current_round(state)
    if state["status"] == "preparing":
        raise FlowError(409, "Tonight's questions are still being written.")
    if state["status"] != "playing" or current is None or current["n"] != n:
        raise FlowError(409, "That round cannot be opened yet.")
    rnd["status"] = "open"
    rnd["opens_at"] = now + settings.quiz_intro_seconds
    rnd["closes_at"] = rnd["opens_at"] + settings.quiz_round_seconds
    return True


def answer(state: dict, n: int, option: str, nonce: str, now: float, settings: Settings) -> str:
    """The player's one answer. Returns 'recorded', or 'repeat' for the same answer sent again (counted once).
    Whatever the page says about time is ignored: only the server's clock decides."""
    rnd = _round(state, n)
    if rnd["status"] == "ready":
        raise FlowError(409, "This round has not started.")
    if rnd["status"] == "locked":
        raise FlowError(409, "Time is up: this round is over.")
    if now < rnd["opens_at"]:
        raise FlowError(409, "The question is not open yet.")
    if now > rnd["closes_at"] + settings.quiz_grace_seconds:
        raise FlowError(409, "Time is up: this round is over.")
    mine = rnd["player"]
    if mine is not None:
        if mine["nonce"] == nonce and mine["option"] == option:
            return "repeat"
        raise FlowError(409, "You have already answered this round.")
    rnd["player"] = {"option": option, "nonce": nonce, "at": now}
    return "recorded"


def contestant_answers(rnd: dict, contestant: str, settings: Settings) -> bool:
    """A contestant whose think time runs past the buzzer gives no answer."""
    return rnd["contestants"][contestant]["think_s"] <= settings.quiz_round_seconds


def contestant_submitted(rnd: dict, contestant: str, now: float, settings: Settings) -> bool:
    return (rnd["opens_at"] is not None and contestant_answers(rnd, contestant, settings)
            and now >= rnd["opens_at"] + rnd["contestants"][contestant]["think_s"])


def settle(state: dict, now: float, settings: Settings) -> list[str]:
    """Locks and scores every open round whose time is up or in which everybody has submitted; finishes the game
    after its last round. Returns what happened ('locked:<n>', 'finished')."""
    events = []
    for rnd in state["rounds"]:
        if rnd["status"] != "open":
            continue
        everyone = rnd["player"] is not None and all(
            contestant_submitted(rnd, c, now, settings) for c in state["contestants"])
        if now >= rnd["closes_at"] + settings.quiz_grace_seconds or everyone:
            _lock(state, rnd, now, settings)
            events.append(f"locked:{rnd['n']}")
    if state["status"] == "playing" and all(r["status"] == "locked" for r in state["rounds"]):
        ids = scoring.winner(state["scores"])
        state["status"] = "finished"
        state["finished_at"] = now
        state["winner"] = {"ids": ids, "you_won": "player" in ids, "shared": len(ids) > 1}
        state["closing"] = host.closing("player" in ids, len(ids) > 1)
        events.append("finished")
    return events


def _lock(state: dict, rnd: dict, now: float, settings: Settings) -> None:
    picks: dict[str, str | None] = {"player": rnd["player"]["option"] if rnd["player"] else None}
    for c in state["contestants"]:
        picks[c] = rnd["contestants"][c]["pick"] if contestant_answers(rnd, c, settings) else None
    result = scoring.score_round(settings.quiz_data_dir, state["id"], rnd["n"], picks, rnd["final"])
    result["picks"] = picks
    for who, outcome in result["outcome"].items():
        score = state["scores"][who]
        score["points"] += result["points"][who]
        score[{"right": "correct", "wrong": "wrong", "unanswered": "unanswered"}[outcome]] += 1
    rnd["host"]["reveal"] = host.reveal(PublicQuestion(**rnd["question"]), result, state["contestants"],
                                        f"{state['id']}:{rnd['n']}:r")
    rnd["result"] = result
    rnd["status"] = "locked"
    rnd["locked_at"] = now


def result_payload(state: dict) -> dict:
    """What the gateway's leaderboard receives for a finished game (docs/LEADERBOARD.md)."""
    mine = state["scores"]["player"]
    return {"game": "quiz", "game_id": state["id"], "player_id": state["player_id"], "points": mine["points"],
            "correct": mine["correct"], "wrong": mine["wrong"], "unanswered": mine["unanswered"],
            "won": bool(state["winner"] and state["winner"]["you_won"])}
