"""Quiz Showdown service: FastAPI on 127.0.0.1:8303. Accepts calls only from the gateway (shared internal secret),
which passes the signed-in player's ID. The server's clock times every round; the page's view of time, score or
correctness is never used.

Every game is prepared by the Google ADK agents (app/agents/pipeline.py). Until real calls are allowed they run their
practice models: the question writer and fact checker use the fixed bank, the host speaks authored lines and the
contestants make seeded guesses from the public question.
"""

from __future__ import annotations

import asyncio
import hmac
import re
import secrets
import time
from collections import defaultdict
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import flow
from app.agents import models as agent_models
from app.agents.pipeline import PrepareError, bank_round, prepare_game
from app.config import Settings, get_settings
from app.logs import log, player_id_var, request_id_var, setup_logging
from app.models import AnswerIn, NewGameIn, OpenIn
from app.profiles import PROFILES
from app.secret_store import delete_keys, write_keys
from app.store import Store
from app.view import public_view

PLAYER_ID = re.compile(r"^AA-[0-9A-Z]{8}$")
REQUEST_ID = re.compile(r"^req_[A-Za-z0-9]{8,40}$")
GAME_ID = re.compile(r"^[A-Za-z0-9_-]{16}$")


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def create_app(settings: Settings | None = None, *, clock: Callable[[], float] = time.time,  # noqa: C901
               gateway_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_dir)
    data_dir = Path(settings.quiz_data_dir)
    unknown = [c for c in settings.contestants if c not in PROFILES]
    if unknown:
        raise ValueError(f"unknown contestants: {unknown}")

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ANN202
        loop = asyncio.get_running_loop()

        def quiet_resets(loop_: asyncio.AbstractEventLoop, context: dict) -> None:
            # On Windows the proactor loop reports a peer closing a kept-alive connection (the gateway, when a
            # browser goes) as an unhandled ConnectionResetError with a traceback; it is harmless, so say nothing.
            if isinstance(context.get("exception"), ConnectionResetError):
                return
            loop_.default_exception_handler(context)
        loop.set_exception_handler(quiet_resets)
        app.state.gateway = httpx.AsyncClient(transport=gateway_transport, timeout=5)
        log.info("service started", extra={"event": "started", "model": model_name,
                                           "reason": f"LLM_PROVIDER={settings.llm_provider}"})
        flusher = asyncio.create_task(_flush_results_forever(app))
        await finish_interrupted_preparations()
        yield
        flusher.cancel()
        for task in list(app.state.preparing):
            task.cancel()
        await app.state.gateway.aclose()

    app = FastAPI(title="Quiz Showdown", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.clock = clock
    app.state.store = Store(data_dir / "games.db")
    app.state.locks = defaultdict(asyncio.Lock)
    app.state.models = agent_models.models_for(settings)
    app.state.preparing = set()
    model_name = "live" if agent_models.live(settings) else "practice"

    # ------------------------------------------------------------------ plumbing
    @app.middleware("http")
    async def context(request: Request, call_next):  # noqa: ANN001, ANN202
        started = time.perf_counter()
        incoming = request.headers.get("x-request-id", "")
        request_id_var.set(incoming if REQUEST_ID.fullmatch(incoming) else f"req_{secrets.token_hex(8)}")
        player_id_var.set("-")
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        log.info("request", extra={"event": "http_request", "method": request.method, "path": request.url.path,
                                   "status": response.status_code,
                                   "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
        return response

    @app.exception_handler(ApiError)
    async def api_error(_r: Request, error: ApiError) -> JSONResponse:
        return JSONResponse({"error": error.message}, status_code=error.status)

    @app.exception_handler(flow.FlowError)
    async def flow_error(_r: Request, error: flow.FlowError) -> JSONResponse:
        return JSONResponse({"error": error.message}, status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_r: Request, error: RequestValidationError) -> JSONResponse:
        fields = sorted({str(item.get("loc", ["", "request"])[-1]) for item in error.errors()})
        return JSONResponse({"error": "Some fields are missing or not valid.", "fields": fields}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_r: Request, error: StarletteHTTPException) -> JSONResponse:
        return JSONResponse({"error": "Not found." if error.status_code == 404 else "Request refused."},
                            status_code=error.status_code)

    @app.exception_handler(Exception)
    async def unexpected(_r: Request, _e: Exception) -> JSONResponse:
        log.exception("unexpected error", extra={"event": "unhandled_error", "outcome": "error"})
        return JSONResponse({"error": "The studio lost the signal for a moment. Please try again."}, status_code=500)

    def internal_only(request: Request) -> None:
        sent = request.headers.get("x-internal-secret", "")
        if not hmac.compare_digest(sent.encode(), settings.internal_secret.encode()):
            log.warning("call without internal secret", extra={"event": "internal_auth_failed", "outcome": "rejected"})
            raise ApiError(403, "Forbidden.")

    def player(request: Request, _: None = Depends(internal_only)) -> str:
        player_id = request.headers.get("x-player-id", "")
        if not PLAYER_ID.fullmatch(player_id):
            raise ApiError(403, "Forbidden.")
        player_id_var.set(player_id)
        return player_id

    def owned(game_id: str, player_id: str) -> str:
        if not GAME_ID.fullmatch(game_id) or app.state.store.owner_of(game_id) != player_id:
            raise ApiError(404, "No such game.")  # another player's game looks the same as a missing one
        return game_id

    async def with_game(game_id: str, player_id: str, change: Callable[[dict, float], object] | None = None) -> dict:
        """Loads the game under its lock, applies `change` (if any), settles the rounds by the server's clock,
        saves, and returns the public view."""
        owned(game_id, player_id)
        async with app.state.locks[game_id]:
            state = app.state.store.load(game_id)
            if state is None:  # deleted between the ownership check and the lock
                raise ApiError(404, "No such game.")
            now = app.state.clock()
            if change is not None:
                change(state, now)
            events = flow.settle(state, now, settings)
            app.state.store.save(state)
        for event in events:
            log.info("round event", extra={"event": "round", "kind": event, "game_id": game_id})
        if "finished" in events:
            app.state.store.queue_result(game_id, flow.result_payload(state))
            delete_keys(settings.quiz_data_dir, game_id)  # every key has been revealed
            asyncio.create_task(_flush_results(app))
        return public_view(state, now, settings)

    # ------------------------------------------------------------------ routes
    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "model": model_name}

    @app.post("/games", status_code=201)
    async def new_game(_body: NewGameIn | None = None, player_id: str = Depends(player)) -> dict:
        # one open game per player: a second start while one is open returns that game (200), never a new one
        async with app.state.locks[f"player:{player_id}"]:
            open_id = app.state.store.open_game_of(player_id)
            if open_id:
                log.info("open game returned", extra={"event": "new_game", "kind": "resume", "game_id": open_id})
                return JSONResponse(await with_game(open_id, player_id), status_code=200)
            return await create_game(player_id)

    async def create_game(player_id: str) -> JSONResponse:
        """The game exists at once ("preparing") and the agents write its rounds in the background; the page plays
        the show's opening meanwhile and sees the progress in each read."""
        game_id = secrets.token_urlsafe(12)
        now = app.state.clock()
        state = flow.new_preparing(game_id, player_id, settings.quiz_rounds, settings.contestants, now)
        app.state.store.add_game(state)
        task = asyncio.create_task(prepare_in_background(game_id, player_id))
        app.state.preparing.add(task)
        task.add_done_callback(app.state.preparing.discard)
        log.info("game created", extra={"event": "new_game", "game_id": game_id, "model": model_name})
        return JSONResponse(public_view(state, now, settings), status_code=201)

    async def store_round(game_id: str, item: dict) -> None:
        # the key goes to the key store; only the public question stays in the game. A game deleted while it was
        # being prepared (its player's account deleted) is gone: nothing of it is written again.
        async with app.state.locks[game_id]:
            state = app.state.store.load(game_id)
            if state is None:
                return
            write_keys(settings.quiz_data_dir, game_id, [item["key"]])
            flow.fill_round(state, item["n"], item["public"], item["picks"], item["host"], item.get("fallback", False))
            app.state.store.save(state)

    async def prepare_in_background(game_id: str, player_id: str) -> None:
        counter = {"tokens": 0, "game_id": game_id}
        agent_models.GAME_TOKENS.set(counter)  # this task's own context: the agents' real calls add their tokens here
        try:
            prepared = await prepare_game(game_id, settings.quiz_rounds, settings.contestants, PROFILES,
                                          app.state.models, on_round=lambda item: store_round(game_id, item),
                                          live_rounds=settings.quiz_live_rounds)
            log.info("game prepared", extra={"event": "prepare", "game_id": game_id, "outcome": "ok",
                                             "kind": f"replaced {prepared.replaced}, from the bank {prepared.fallbacks}"})
        except Exception:  # noqa: BLE001  (never leave a game stuck: whatever is missing comes from the bank)
            log.exception("preparation failed", extra={"event": "prepare", "game_id": game_id, "outcome": "error"})
            await fill_from_bank(game_id)
        finally:
            await report_usage(player_id, counter["tokens"])

    async def report_usage(player_id: str, tokens: int) -> None:
        """The real model tokens a game's preparation spent, for the gateway's daily budget (as the other games
        report theirs). The practice models spend none, so nothing is sent for them."""
        if not tokens:
            return
        try:
            await app.state.gateway.post(f"{settings.gateway_internal_url}/internal/usage",
                                         json={"player_id": player_id, "game": "quiz", "tokens": tokens},
                                         headers={"X-Internal-Secret": settings.internal_secret})
        except httpx.HTTPError:
            log.warning("usage not reported", extra={"event": "usage_report_failed", "outcome": "error"})

    async def fill_from_bank(game_id: str) -> None:
        state = app.state.store.load(game_id)
        if state is None:
            return
        used = [r["question"]["text"] for r in state["rounds"] if r["question"]]
        for r in state["rounds"]:
            if r["question"] is None:
                item = bank_round(game_id, r["n"], len(state["rounds"]), state["contestants"], PROFILES, used)
                used.append(item["public"].text)
                await store_round(game_id, item)

    async def finish_interrupted_preparations() -> None:
        """Games still "preparing" when the service stopped get their missing rounds from the bank."""
        for game_id in app.state.store.preparing_games():
            await fill_from_bank(game_id)
            log.info("preparation finished from the bank", extra={"event": "prepare", "game_id": game_id,
                                                                  "kind": "after restart"})

    @app.get("/games")
    async def my_games(player_id: str = Depends(player)) -> dict:
        """The player's games, newest first, so the page can resume an open game after a refresh."""
        return {"games": app.state.store.list_games(player_id)}

    @app.get("/games/{game_id}")
    async def get_game(game_id: str, player_id: str = Depends(player)) -> dict:
        return await with_game(game_id, player_id)

    @app.post("/games/{game_id}/open")
    async def open_round(game_id: str, body: OpenIn, player_id: str = Depends(player)) -> dict:
        def change(state: dict, now: float) -> None:
            flow.settle(state, now, settings)  # a round whose time is up locks before the next one opens
            flow.open_round(state, body.round, now, settings)
        return await with_game(game_id, player_id, change)

    @app.post("/games/{game_id}/answer")
    async def answer(game_id: str, body: AnswerIn, player_id: str = Depends(player)) -> dict:
        outcome = {}

        def change(state: dict, now: float) -> None:
            outcome["kind"] = flow.answer(state, body.round, body.option, body.nonce, now, settings)
        view = await with_game(game_id, player_id, change)
        log.info("answer", extra={"event": "answer", "kind": outcome.get("kind"), "game_id": game_id,
                                  "round": body.round})
        return view

    @app.delete("/internal/players/{player_id}")
    async def forget_player(player_id: str, _: None = Depends(internal_only)) -> dict:
        if not PLAYER_ID.fullmatch(player_id):
            raise ApiError(404, "No such player.")
        game_ids = app.state.store.delete_player(player_id)
        for game_id in game_ids:
            delete_keys(settings.quiz_data_dir, game_id)
        log.info("player data deleted", extra={"event": "player_deleted", "outcome": "ok"})
        return {"deleted_games": len(game_ids)}

    return app


async def _flush_results(app: FastAPI) -> None:
    settings = app.state.settings
    for game_id, payload in app.state.store.unreported():
        try:
            reply = await app.state.gateway.post(f"{settings.gateway_internal_url}/internal/results", json=payload,
                                                 headers={"X-Internal-Secret": settings.internal_secret})
            app.state.store.mark_reported(game_id, reply.status_code in (200, 201, 409))
        except httpx.HTTPError:
            app.state.store.mark_reported(game_id, False)


async def _flush_results_forever(app: FastAPI) -> None:
    while True:
        await asyncio.sleep(30)
        try:
            await _flush_results(app)
        except Exception:  # noqa: BLE001
            log.exception("result flush failed", extra={"event": "result_flush_failed", "outcome": "error"})
