"""Finished-game results and the three leaderboards (one per game).

- `POST /internal/results`: a game service reports a finished game. Internal secret only, so the page can never
  post a score. Each `(game, game_id)` is counted once: a repeat of the same report is accepted and ignored.
- `GET /api/leaderboard/{game}`: the top ten for one game (username and Game ID only, never an email) plus the
  signed-in player's own rank. Each game has its own ranking rule (`RULES` below). Rate-limited per player and
  cached for 30 seconds; a new result for that game clears its cache at once.

Result rows belong to a player (`ON DELETE CASCADE`), so deleting an account removes the player from every board.
The contract is written down for the game services in `docs/LEADERBOARD.md`.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.clock import as_utc, clock
from app.db import Base
from app.deps import ApiError, Player, current_player, enforce, get_db
from app.logs import log, player_id_var
from app.models import User
from app.ratelimit import Limit
from app.routes.internal import require_internal_secret

GAMES = ("mystery", "kitchen", "quiz")
LEADERBOARD = Limit("leaderboard", 60, 60)  # key: player ID
CACHE_SECONDS = 30
TOP = 10

PLAYER_ID = r"^AA-[0-9A-Z]{8}$"
GAME_ID = r"^[A-Za-z0-9_-]{8,64}$"


class Result(Base):
    """One finished game. The per-game numbers are mapped onto a few shared columns (see `_row_values`)."""

    __tablename__ = "game_results"
    __table_args__ = (UniqueConstraint("game", "game_id", name="uq_game_results_game_game_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game: Mapped[str] = mapped_column(String(16), index=True)
    game_id: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    won: Mapped[bool] = mapped_column(Boolean)       # mystery: solved; kitchen: served; quiz: won the show
    score: Mapped[int] = mapped_column(Integer)      # mystery: 0; kitchen: critic score; quiz: points
    used: Mapped[int] = mapped_column(Integer)       # mystery: questions used; kitchen: redos; quiz: 0
    extra_a: Mapped[int] = mapped_column(Integer)    # mystery: hints used; kitchen: attempts; quiz: correct
    extra_b: Mapped[int] = mapped_column(Integer)    # mystery: 0; kitchen: 0; quiz: wrong
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------------------------------------- what games send
class _ResultIn(BaseModel):
    # Fields a service adds later are ignored rather than refused, so a newer game can talk to an older gateway.
    model_config = ConfigDict(extra="ignore")

    player_id: str = Field(pattern=PLAYER_ID)
    game_id: str = Field(pattern=GAME_ID)


class MysteryResultIn(_ResultIn):
    game: Literal["mystery"]
    solved: bool
    questions_used: int = Field(ge=0, le=10_000)
    hints_used: int = Field(default=0, ge=0, le=10_000)


class KitchenResultIn(_ResultIn):
    game: Literal["kitchen"]
    served: bool
    score: int = Field(ge=0, le=100)          # the critic's score counted for the board (0 when not served)
    redos: int = Field(ge=0, le=10)
    attempts: int = Field(default=1, ge=0, le=10)


class QuizResultIn(_ResultIn):
    game: Literal["quiz"]
    points: int = Field(ge=0, le=100_000)
    correct: int = Field(default=0, ge=0, le=100)
    wrong: int = Field(default=0, ge=0, le=100)
    unanswered: int = Field(default=0, ge=0, le=100)
    won: bool = False


ResultIn = Annotated[MysteryResultIn | KitchenResultIn | QuizResultIn, Field(discriminator="game")]


class ResultEnvelope(BaseModel):
    result: ResultIn


def _row_values(body: MysteryResultIn | KitchenResultIn | QuizResultIn) -> dict:
    if isinstance(body, MysteryResultIn):
        return {"won": body.solved, "score": 0, "used": body.questions_used, "extra_a": body.hints_used,
                "extra_b": 0}
    if isinstance(body, KitchenResultIn):
        # Only a served dish earns points on the board, whatever the service sent for an unserved one.
        return {"won": body.served, "score": body.score if body.served else 0, "used": body.redos,
                "extra_a": body.attempts, "extra_b": 0}
    return {"won": body.won, "score": body.points, "used": 0, "extra_a": body.correct, "extra_b": body.wrong}


# ---------------------------------------------------------------------------------------------- ranking rules
@dataclass
class Totals:
    user_id: str
    username: str
    games: int = 0
    wins: int = 0
    score: int = 0
    used: int = 0
    last_finish: float = 0.0


@dataclass(frozen=True)
class Rule:
    text: str
    sort_key: Callable[[Totals], tuple]
    stats: Callable[[Totals], dict]


RULES: dict[str, Rule] = {
    "mystery": Rule(
        "Most cases solved, then fewest questions used on solved cases.",
        lambda t: (-t.wins, t.used, t.last_finish, t.username.lower()),
        lambda t: {"cases_solved": t.wins, "questions_used": t.used, "games_finished": t.games},
    ),
    "kitchen": Rule(
        "Highest total of critic scores for served dishes, then fewest redos on served dishes.",
        lambda t: (-t.score, t.used, t.last_finish, t.username.lower()),
        lambda t: {"critic_total": t.score, "redos": t.used, "dishes_served": t.wins, "games_finished": t.games},
    ),
    "quiz": Rule(
        "Most total points across finished games, then most games finished.",
        lambda t: (-t.score, -t.games, t.last_finish, t.username.lower()),
        lambda t: {"points": t.score, "games_finished": t.games, "shows_won": t.wins},
    ),
}
# Last tie-breaks for every game: who reached the total first (earlier latest finish), then the username.


def _standings(db: Session, game: str) -> list[Totals]:
    totals: dict[str, Totals] = {}
    rows = db.execute(
        select(Result.user_id, User.username, Result.won, Result.score, Result.used, Result.finished_at)
        .join(User, User.id == Result.user_id)
        .where(Result.game == game)
    )
    for user_id, username, won, score, used, finished_at in rows:
        entry = totals.setdefault(user_id, Totals(user_id, username))
        entry.games += 1
        entry.wins += int(won)
        entry.score += score
        if game == "quiz" or won:  # mystery and kitchen count questions or redos only on solved / served games
            entry.used += used
        entry.last_finish = max(entry.last_finish, as_utc(finished_at).timestamp())
    return sorted(totals.values(), key=RULES[game].sort_key)


class _Cache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._boards: dict[str, tuple[float, list[Totals]]] = {}

    def get(self, game: str, load: Callable[[], list[Totals]]) -> list[Totals]:
        now = clock.time()
        with self._lock:
            cached = self._boards.get(game)
            if cached and cached[0] > now:
                return cached[1]
        board = load()
        with self._lock:
            self._boards[game] = (now + CACHE_SECONDS, board)
        return board

    def clear(self, game: str) -> None:
        with self._lock:
            self._boards.pop(game, None)


def _cache(request: Request) -> _Cache:
    state = request.app.state
    if not hasattr(state, "leaderboard_cache"):
        state.leaderboard_cache = _Cache()
    return state.leaderboard_cache


def _entry(rank: int, totals: Totals, game: str) -> dict:
    # The player ID is the public "Game ID" shown on boards. Never an email.
    return {"rank": rank, "username": totals.username, "game_id": totals.user_id, **RULES[game].stats(totals)}


# ---------------------------------------------------------------------------------------------- routes
internal_router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal_secret)])
public_router = APIRouter(prefix="/api/leaderboard", tags=["leaderboard"])


@internal_router.post("/results")
async def record_result(request: Request, db: Session = Depends(get_db)) -> JSONResponse:
    """A game reports one finished game. 201 the first time, 200 for a repeat, 409 if the player no longer exists."""
    try:
        payload = await request.json()
    except ValueError:
        raise ApiError(422, "Some fields are missing or not valid.") from None
    if not isinstance(payload, dict):
        raise ApiError(422, "Some fields are missing or not valid.")
    try:
        body = ResultEnvelope.model_validate({"result": payload}).result
    except ValueError:
        log.warning("result refused", extra={"event": "result_rejected", "game": str(payload.get("game"))[:16],
                                             "outcome": "rejected"})
        raise ApiError(422, "Some fields are missing or not valid.") from None
    player_id_var.set(body.player_id)

    existing = db.scalar(select(Result).where(Result.game == body.game, Result.game_id == body.game_id))
    if existing is not None:
        if existing.user_id != body.player_id:
            log.warning("result for another player", extra={"event": "result_conflict", "game": body.game,
                                                            "game_id": body.game_id, "outcome": "rejected"})
            raise ApiError(409, "That game was already recorded for another player.")
        return JSONResponse({"recorded": False, "duplicate": True}, status_code=200)
    if db.get(User, body.player_id) is None:
        # The account was deleted after the game ended: nothing to record, and the service may stop retrying.
        return JSONResponse({"recorded": False, "error": "No such player."}, status_code=409)

    db.add(Result(game=body.game, game_id=body.game_id, user_id=body.player_id, finished_at=clock.now(),
                  **_row_values(body)))
    try:
        db.commit()
    except IntegrityError:  # the same report arrived twice at the same moment
        db.rollback()
        return JSONResponse({"recorded": False, "duplicate": True}, status_code=200)
    _cache(request).clear(body.game)
    log.info("game result recorded", extra={"event": "result_recorded", "game": body.game, "game_id": body.game_id,
                                            "outcome": "ok"})
    return JSONResponse({"recorded": True}, status_code=201)


@public_router.get("/{game}")
def leaderboard(game: str, request: Request, player: Player = Depends(current_player),
                db: Session = Depends(get_db)) -> dict:
    if game not in GAMES:
        raise ApiError(404, "Not found.")
    enforce(request, player.user.id, LEADERBOARD)
    board = _cache(request).get(game, lambda: _standings(db, game))
    mine = next(((rank, t) for rank, t in enumerate(board, start=1) if t.user_id == player.user.id), None)
    return {
        "game": game,
        "rule": RULES[game].text,
        "top": [_entry(rank, t, game) for rank, t in enumerate(board[:TOP], start=1)],
        "me": _entry(*mine, game) if mine else None,
        "players": len(board),
        "cached_seconds": CACHE_SECONDS,
    }


router = APIRouter()
router.include_router(internal_router)
router.include_router(public_router)
