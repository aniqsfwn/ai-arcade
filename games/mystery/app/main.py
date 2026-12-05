"""Midnight Mansion service: FastAPI in front of the LangGraph. Listens on 127.0.0.1 and accepts calls only from
the gateway (shared internal secret), which passes the signed-in player's ID.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import re
import secrets
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import rules
from app.case.generator import generate
from app.config import Settings, get_settings
from app.graph import Services, build_graph
from app.llm import make_model
from app.logs import log, player_id_var, request_id_var, setup_logging
from app.retrieval import Embedder
from app.secret_store import delete_secret, write_secret
from app.store import Store
from app.view import public_view

PLAYER_ID = re.compile(r"^AA-[0-9A-Z]{8}$")
REQUEST_ID = re.compile(r"^req_[A-Za-z0-9]{8,40}$")
GAME_ID = re.compile(r"^[A-Za-z0-9_-]{16}$")


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


class NewGameIn(BaseModel):
    difficulty: str = Field(default="auto", pattern="^(auto|easy|normal|hard)$")
    # For automated playtests only: the room the murder happens in. Honoured only with the practice model
    # (LLM_PROVIDER=fake), so a real game can never be set up by the player.
    murder_room: str | None = Field(default=None, max_length=32, pattern="^[a-z_]+$")
    killer: str | None = Field(default=None, max_length=32, pattern="^[a-z_]+$")  # practice model only, as above


class AskIn(BaseModel):
    suspect: str = Field(max_length=32)
    question: str = Field(max_length=2000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=3)
    tone: str | None = Field(default=None, pattern="^(polite|accusatory)$")


class SearchIn(BaseModel):
    room: str = Field(max_length=40)
    object: str = Field(max_length=40)


class FilesIn(BaseModel):
    query: str = Field(max_length=500)


class PresentIn(BaseModel):
    suspect: str = Field(max_length=32)
    evidence_id: str = Field(max_length=40)


class AccuseIn(BaseModel):
    suspect: str = Field(max_length=32)
    weapon: str = Field(max_length=32)
    evidence_ids: list[str] = Field(default_factory=list, max_length=5)


class ConfirmIn(BaseModel):
    confirm: bool


class WorldIn(BaseModel):
    changes: list[dict] = Field(default_factory=list, max_length=20)


class BoardIn(BaseModel):
    pins: list[str] = Field(default_factory=list, max_length=40)
    links: list[dict] = Field(default_factory=list, max_length=60)
    notes: list[str] = Field(default_factory=list, max_length=20)


def create_app(settings: Settings | None = None, *, model=None, embedder=None,  # noqa: ANN001, C901
               gateway_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_dir)
    data_dir = Path(settings.mystery_data_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ANN202
        data_dir.mkdir(parents=True, exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(str(data_dir / "checkpoints.db")) as saver:
            app.state.saver = saver
            app.state.graph = build_graph().compile(checkpointer=saver)
            app.state.gateway = httpx.AsyncClient(transport=gateway_transport, timeout=5)
            flusher = asyncio.create_task(_flush_results_forever(app))
            yield
            flusher.cancel()
            await app.state.gateway.aclose()

    app = FastAPI(title="Midnight Mansion", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.store = Store(data_dir / "games.db")
    app.state.model = model or make_model(settings)
    app.state.embedder = embedder if embedder is not None else (
        Embedder(settings) if settings.llm_provider == "openai" else None)
    app.state.locks = defaultdict(asyncio.Lock)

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

    @app.exception_handler(rules.RuleError)
    async def rule_error(_r: Request, error: rules.RuleError) -> JSONResponse:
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
        return JSONResponse({"error": "The mansion's clocks stopped for a moment. Please try again."}, status_code=500)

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
            raise ApiError(404, "No such case.")  # another player's case looks the same as a missing one
        return game_id

    def config_for(game_id: str, services: Services) -> dict:
        return {"configurable": {"thread_id": game_id, "services": services}}

    def services() -> Services:
        return Services(model=app.state.model, settings=settings, embedder=app.state.embedder)

    async def acquire(game_id: str) -> asyncio.Lock:
        """One action at a time per case. A lock left behind by a dropped stream is replaced after 90 seconds."""
        lock = app.state.locks[game_id]
        try:
            await asyncio.wait_for(lock.acquire(), timeout=90)
        except TimeoutError:
            log.warning("stale case lock replaced", extra={"event": "lock_timeout", "outcome": "error"})
            lock = app.state.locks[game_id] = asyncio.Lock()
            await lock.acquire()
        return lock

    async def view_of(game_id: str) -> dict:
        snapshot = await app.state.graph.aget_state({"configurable": {"thread_id": game_id}})
        pending = None
        if snapshot.next == ("confirm",):
            interrupts = [i for task in snapshot.tasks for i in task.interrupts]
            pending = interrupts[0].value if interrupts else None
        return public_view(game_id, snapshot.values, pending)

    async def after_run(game_id: str, player_id: str, svc: Services) -> None:
        """Record model calls for the cost report and tell the gateway how many tokens were spent."""
        tokens = 0
        for call in svc.calls:
            app.state.store.record_call(game_id, request_id_var.get(), call)
            usage = call["usage"]
            tokens += usage.input_tokens + usage.output_tokens
            log.info("model call", extra={"event": "model_call", "step": call["step"], "model": usage.model,
                                          "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                                          "latency_ms": round((usage.ended - usage.started) * 1000, 1),
                                          "cost": round(usage.input_tokens * settings.price_input_per_m / 1e6
                                                        + usage.output_tokens * settings.price_output_per_m / 1e6, 6),
                                          "outcome": call["outcome"], "game_id": game_id})
        if tokens:
            try:
                await app.state.gateway.post(f"{settings.gateway_internal_url}/internal/usage",
                                             json={"player_id": player_id, "game": "mystery", "tokens": tokens},
                                             headers={"X-Internal-Secret": settings.internal_secret})
            except httpx.HTTPError:
                log.warning("usage not reported", extra={"event": "usage_report_failed", "outcome": "error"})

    async def run_action(game_id: str, player_id: str, action: dict) -> dict:
        svc = services()
        lock = await acquire(game_id)
        try:
            out = await app.state.graph.ainvoke({"action": action}, config_for(game_id, svc))
        finally:
            lock.release()
        await after_run(game_id, player_id, svc)
        return out

    # ------------------------------------------------------------------ routes
    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.post("/games", status_code=201)
    async def new_game(body: NewGameIn, player_id: str = Depends(player)) -> dict:
        difficulty = body.difficulty
        profile = app.state.store.profile(player_id)
        if difficulty == "auto":
            skill = profile["skill"]
            difficulty = "easy" if skill < 0.4 else "normal" if skill < 0.7 else "hard"
        seed = secrets.randbits(48)
        playable = [r.strip() for r in settings.mystery_playable_rooms.split(",") if r.strip()] or None
        required = [r.strip() for r in settings.mystery_required_suspects.split(",") if r.strip()] or None
        practice = settings.llm_provider == "fake"
        room = body.murder_room if practice else None
        killer = body.killer if practice else None
        try:
            case = await run_in_threadpool(generate, seed, difficulty, None, playable_rooms=playable,
                                           required_suspects=required, murder_room=room, killer=killer)
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=422)
        game_id = secrets.token_urlsafe(12)
        write_secret(game_id, case.secret)
        app.state.store.add_game(game_id, player_id, difficulty)
        state = {
            "game_id": game_id, "player_id": player_id, "case": case.public, "clock": 0, "act": 1,
            "status": "investigating", "questions_left": case.public["question_budget"], "questions_used": 0,
            "history": [], "clues_found": [], "searched": {},
            "suspects": {s["id"]: rules.new_suspect_state() for s in case.public["suspects"]},
            "shared": [], "world": {}, "board": {"pins": [], "links": [], "notes": []}, "hint_rungs": {},
            "hints_used": 0, "tokens_used": 0, "power_out": False, "accusation": None, "verdict": None,
            "action": {"kind": "start"},
        }
        await app.state.graph.ainvoke(state, config_for(game_id, services()))
        log.info("case opened", extra={"event": "new_game", "game_id": game_id, "kind": difficulty})
        return await view_of(game_id)

    @app.get("/games")
    async def my_games(player_id: str = Depends(player)) -> dict:
        """The player's cases, newest first, so the page can resume an open case after a refresh."""
        return {"games": app.state.store.list_games(player_id)}

    @app.get("/games/{game_id}")
    async def get_game(game_id: str, player_id: str = Depends(player)) -> dict:
        return await view_of(owned(game_id, player_id))

    @app.get("/games/{game_id}/npcs")
    async def npcs(game_id: str, player_id: str = Depends(player)) -> dict:
        view = await view_of(owned(game_id, player_id))
        return {"clock": view["clock"], "act": view["act"], "npcs": view["npcs"]}

    async def ask(game_id: str, body: AskIn, player_id: str) -> StreamingResponse:
        owned(game_id, player_id)
        action = {"kind": "interrogate", **body.model_dump()}
        svc = services()
        lock = await acquire(game_id)
        stream = app.state.graph.astream({"action": action}, config_for(game_id, svc),
                                         stream_mode=["custom", "updates"])
        buffered: list[tuple] = []
        try:
            buffered.append(await anext(stream))   # errors before the first word become a normal JSON error
        except StopAsyncIteration:
            pass
        except BaseException:
            lock.release()
            raise

        async def events():  # noqa: ANN202
            result = None
            try:
                async def all_events():  # noqa: ANN202
                    for item in buffered:
                        yield item
                    async for item in stream:
                        yield item

                async for mode, chunk in all_events():
                    if mode == "custom" and "token" in chunk:
                        yield f"event: token\ndata: {json.dumps({'t': chunk['token']})}\n\n"
                    elif mode == "updates":
                        for update in chunk.values():
                            if isinstance(update, dict) and "result" in update:
                                result = update["result"]
            except rules.RuleError as error:
                yield f"event: error\ndata: {json.dumps({'error': error.message})}\n\n"
                return
            except Exception:  # noqa: BLE001
                log.exception("stream failed", extra={"event": "stream_error", "outcome": "error"})
                yield f"event: error\ndata: {json.dumps({'error': 'The conversation was interrupted.'})}\n\n"
                return
            finally:
                lock.release()
            await after_run(game_id, player_id, svc)
            yield f"event: done\ndata: {json.dumps({'result': result, 'game': await view_of(game_id)})}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.post("/games/{game_id}/ask")
    async def ask_route(game_id: str, body: AskIn, player_id: str = Depends(player)) -> StreamingResponse:
        return await ask(game_id, body, player_id)

    @app.post("/games/{game_id}/interrogate")
    async def interrogate_route(game_id: str, body: AskIn, player_id: str = Depends(player)) -> StreamingResponse:
        return await ask(game_id, body, player_id)

    async def simple(game_id: str, player_id: str, action: dict) -> dict:
        out = await run_action(owned(game_id, player_id), player_id, action)
        return {"result": out.get("result"), "game": await view_of(game_id)}

    @app.post("/games/{game_id}/search")
    async def search(game_id: str, body: SearchIn, player_id: str = Depends(player)) -> dict:
        return await simple(game_id, player_id, {"kind": "search_room", **body.model_dump()})

    @app.post("/games/{game_id}/files")
    async def files(game_id: str, body: FilesIn, player_id: str = Depends(player)) -> dict:
        return await simple(game_id, player_id, {"kind": "consult_files", **body.model_dump()})

    @app.post("/games/{game_id}/present")
    async def present(game_id: str, body: PresentIn, player_id: str = Depends(player)) -> dict:
        return await simple(game_id, player_id, {"kind": "present", **body.model_dump()})

    @app.post("/games/{game_id}/hint")
    async def hint(game_id: str, player_id: str = Depends(player)) -> dict:
        return await simple(game_id, player_id, {"kind": "hint"})

    @app.post("/games/{game_id}/world")
    async def world(game_id: str, body: WorldIn, player_id: str = Depends(player)) -> dict:
        return await simple(game_id, player_id, {"kind": "world", **body.model_dump()})

    @app.post("/games/{game_id}/board")
    async def board(game_id: str, body: BoardIn, player_id: str = Depends(player)) -> dict:
        return await simple(game_id, player_id, {"kind": "board", **body.model_dump()})

    @app.post("/games/{game_id}/accuse")
    async def accuse(game_id: str, body: AccuseIn, player_id: str = Depends(player)) -> dict:
        out = await run_action(owned(game_id, player_id), player_id, {"kind": "accuse", **body.model_dump()})
        pause = (out.get("__interrupt__") or [None])[0]
        if pause is None:
            raise ApiError(409, "The accusation could not be prepared.")
        return {"status": "confirm_required", **pause.value, "game": await view_of(game_id)}

    @app.post("/games/{game_id}/accuse/confirm")
    async def confirm(game_id: str, body: ConfirmIn, player_id: str = Depends(player)) -> dict:
        owned(game_id, player_id)
        lock = await acquire(game_id)
        try:
            snapshot = await app.state.graph.aget_state({"configurable": {"thread_id": game_id}})
            if snapshot.next != ("confirm",):
                raise ApiError(409, "There is no accusation waiting for confirmation.")
            svc = services()
            out = await app.state.graph.ainvoke(Command(resume={"confirm": body.confirm}), config_for(game_id, svc))
        finally:
            lock.release()
        verdict = out.get("verdict")
        if verdict:
            app.state.store.finish(game_id, verdict)
            app.state.store.queue_result(game_id, {"game": "mystery", "game_id": game_id, "player_id": player_id,
                                                   "solved": verdict["solved"],
                                                   "questions_used": verdict["questions_used"],
                                                   "hints_used": verdict["hints_used"]})
            _update_profile(app.state.store, player_id, out)
            asyncio.create_task(_flush_results(app))
        return {"result": out.get("result"), "game": await view_of(game_id)}

    @app.delete("/internal/players/{player_id}")
    async def forget_player(player_id: str, _: None = Depends(internal_only)) -> dict:
        if not PLAYER_ID.fullmatch(player_id):
            raise ApiError(404, "No such player.")
        game_ids = app.state.store.delete_player(player_id)
        for game_id in game_ids:
            await app.state.saver.adelete_thread(game_id)
            delete_secret(game_id)
        log.info("player data deleted", extra={"event": "player_deleted", "outcome": "ok"})
        return {"deleted_games": len(game_ids)}

    return app


def _update_profile(store: Store, player_id: str, state: dict) -> None:
    """Adaptive difficulty across cases: D = 0.35C + 0.25I + 0.20E + 0.20R (starting weights, not yet tuned)."""
    case = state["case"]
    decisive = [c for c in case["clues"].values() if c["importance"] == "decisive"]
    found = set(state["clues_found"])
    c_score = sum(c["id"] in found for c in decisive) / max(1, len(decisive))
    pressure = sum(1 for e in state["history"] if e["kind"] == "evidence_shown" and e.get("reaction") in
                   ("contradiction", "exposed"))
    i_score = min(1.0, pressure / max(1, state.get("questions_used", 0)))
    decisive_ids = {c["id"] for c in decisive}
    links = state.get("board", {}).get("links", [])
    e_score = min(1.0, sum(1 for link in links if link["from"] in decisive_ids or link["to"] in decisive_ids) / 3)
    r_score = 1.0 if state["verdict"]["solved"] else 0.0
    d = 0.35 * c_score + 0.25 * i_score + 0.20 * e_score + 0.20 * r_score
    profile = store.profile(player_id)
    games = profile["games"] + 1
    skill = round((profile["skill"] * profile["games"] + d) / games, 3) if profile["games"] else round(d, 3)
    detail = {"last": {"C": round(c_score, 2), "I": round(i_score, 2), "E": round(e_score, 2), "R": r_score,
                       "D": round(d, 3)},
              "next_difficulty": "easy" if skill < 0.4 else "normal" if skill < 0.7 else "hard"}
    store.save_profile(player_id, games, skill, detail)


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
