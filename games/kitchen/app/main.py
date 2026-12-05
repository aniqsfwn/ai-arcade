"""Fridge Wars service: FastAPI in front of the CrewAI kitchen. Listens on 127.0.0.1 and accepts calls only from the
gateway (shared internal secret), which passes the signed-in player's ID.
"""

from __future__ import annotations

import asyncio
import hmac
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

# CrewAI sends anonymous telemetry and prints coloured progress unless told not to. The brief allows the cloud only
# for model calls, so both are switched off before CrewAI is imported.
for _name, _value in (("CREWAI_DISABLE_TELEMETRY", "true"), ("OTEL_SDK_DISABLED", "true"),
                      ("CREWAI_TRACING_ENABLED", "false"), ("CREWAI_DISABLE_TRACKING", "true")):
    os.environ.setdefault(_name, _value)

import httpx  # noqa: E402
from fastapi import Depends, FastAPI, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from starlette.exceptions import HTTPException as StarletteHTTPException  # noqa: E402

from app import rules  # noqa: E402
from app.allergens import CATALOGUE  # noqa: E402
from app.cleaning import CookIn, DraftIn, InputRejected, UNITS, clean_request  # noqa: E402
from app.config import Settings, get_settings  # noqa: E402
from app.jobs import RESTART_MESSAGE, JobRunner, LlmFactory, default_llm_factory  # noqa: E402
from app.lexicon import catalogue  # noqa: E402
from app.logs import log, player_id_var, request_id_var, setup_logging  # noqa: E402
from app.store import ActiveRoundExists, DirLock, Store  # noqa: E402
from app.view import public_view, rules_view, summary  # noqa: E402

PLAYER_ID = re.compile(r"^AA-[0-9A-Z]{8}$")
REQUEST_ID = re.compile(r"^req_[A-Za-z0-9]{8,40}$")
ROUND_ID = re.compile(r"^[A-Za-z0-9_-]{16}$")


class ApiError(Exception):
    def __init__(self, status: int, message: str, extra: dict | None = None) -> None:
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra or {}


def create_app(settings: Settings | None = None, *, llm_factory: LlmFactory | None = None,
               gateway_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:  # noqa: C901
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_dir)
    data_dir = Path(settings.kitchen_data_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ANN202
        # A second copy pointed at the same data folder must not fail this copy's running rounds: it stops here.
        lock = DirLock(data_dir)
        app.state.gateway = httpx.AsyncClient(transport=gateway_transport, timeout=5)
        app.state.runner = JobRunner(app.state.store, settings, app.state.llm_factory, _after_round)
        failed = app.state.store.fail_unfinished(RESTART_MESSAGE)
        if failed:
            log.warning("rounds interrupted by a restart", extra={"event": "rounds_failed_on_start",
                                                                  "count": len(failed), "outcome": "error"})
        flusher = asyncio.create_task(_flush_forever(app))
        yield
        flusher.cancel()
        for round_id in list(app.state.runner.cancels):
            app.state.runner.cancel(round_id)
        await app.state.gateway.aclose()
        lock.release()

    app = FastAPI(title="Fridge Wars", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.store = Store(data_dir / "kitchen.db")
    app.state.llm_factory = llm_factory or default_llm_factory(settings)

    async def _after_round(round_id: str, player_id: str, tokens: int) -> None:
        if tokens:
            try:
                await app.state.gateway.post(f"{settings.gateway_internal_url}/internal/usage",
                                             json={"player_id": player_id, "game": "kitchen", "tokens": tokens},
                                             headers={"X-Internal-Secret": settings.internal_secret})
            except httpx.HTTPError:
                log.warning("usage not reported", extra={"event": "usage_report_failed", "outcome": "error"})
        await _flush_results(app)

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
        return JSONResponse({"error": error.message, **error.extra}, status_code=error.status)

    @app.exception_handler(InputRejected)
    async def input_rejected(_r: Request, error: InputRejected) -> JSONResponse:
        return JSONResponse({"error": error.message, "fields": error.fields}, status_code=422)

    @app.exception_handler(rules.RuleError)
    async def rule_error(_r: Request, error: rules.RuleError) -> JSONResponse:
        return JSONResponse({"error": error.message}, status_code=error.status)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_r: Request, error: StarletteHTTPException) -> JSONResponse:
        return JSONResponse({"error": "Not found." if error.status_code == 404 else "Request refused."},
                            status_code=error.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_r: Request, error: RequestValidationError) -> JSONResponse:
        # Never echo the submitted values back.
        fields: dict[str, str] = {}
        for item in error.errors():
            location = [str(p) for p in item.get("loc", ()) if p not in ("body", "query", "path")]
            fields[".".join(location) or "request"] = "This field is missing or not valid."
        return JSONResponse({"error": "Some fields are missing or not valid.", "fields": fields}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(_r: Request, _e: Exception) -> JSONResponse:
        log.exception("unexpected error", extra={"event": "unhandled_error", "outcome": "error"})
        return JSONResponse({"error": "Something went wrong in the kitchen. Please try again.",
                             "request_id": request_id_var.get()}, status_code=500)

    def internal_only(request: Request) -> None:
        sent = request.headers.get("x-internal-secret", "")
        if not hmac.compare_digest(sent.encode(), settings.internal_secret.encode()):
            log.warning("call without the internal secret", extra={"event": "internal_auth_failed",
                                                                   "outcome": "rejected"})
            raise ApiError(403, "Forbidden.")

    def player(request: Request, _: None = Depends(internal_only)) -> str:
        player_id = request.headers.get("x-player-id", "")
        if not PLAYER_ID.fullmatch(player_id):
            raise ApiError(401, "Please sign in.")
        player_id_var.set(player_id)
        return player_id

    def own_round(round_id: str, player_id: str):  # noqa: ANN202
        row = app.state.store.get_round(round_id, player_id) if ROUND_ID.fullmatch(round_id) else None
        if row is None:
            raise ApiError(404, "That round could not be found.")
        return row

    def view_of(round_id: str) -> dict:
        store = app.state.store
        return public_view(store.get_round(round_id), store.events(round_id))

    # ------------------------------------------------------------------ routes
    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "game": "kitchen"}

    @app.get("/games/catalogue")
    def get_catalogue(_player: str = Depends(player)) -> dict:
        return {"fridge": catalogue(), "allergens": [{"id": a.id, "label": a.label} for a in CATALOGUE],
                "units": sorted(set(UNITS.values())), "rules": rules_view()}

    @app.post("/games", status_code=201)
    def new_round(player_id: str = Depends(player)) -> JSONResponse:
        store = app.state.store
        try:
            round_id = store.create_round(player_id)
        except ActiveRoundExists as active:
            return JSONResponse({**view_of(active.round_id), "resumed": True}, status_code=200)
        log.info("round created", extra={"event": "round_created", "game_id": round_id, "outcome": "ok"})
        return JSONResponse({**view_of(round_id), "resumed": False}, status_code=201)

    @app.get("/games")
    def list_rounds(player_id: str = Depends(player)) -> dict:
        store = app.state.store
        active = store.active_round(player_id)
        return {"games": [summary(r) for r in store.list_rounds(player_id)],
                "active": active["id"] if active else None}

    @app.get("/games/{round_id}")
    def get_round(round_id: str, after: int = 0, player_id: str = Depends(player)) -> dict:
        row = own_round(round_id, player_id)
        view = public_view(row, app.state.store.events(round_id))
        if after > 0:
            view["events"] = [e for e in view["events"] if e["seq"] > after]
        return view

    @app.post("/games/{round_id}/draft")
    def save_draft(round_id: str, body: DraftIn, player_id: str = Depends(player)) -> dict:
        own_round(round_id, player_id)
        if not app.state.store.save_draft(round_id, body.model_dump()):
            raise ApiError(409, "This round has already been submitted.")
        return {"saved": True}

    @app.post("/games/{round_id}/cook", status_code=202)
    async def cook(round_id: str, body: CookIn, player_id: str = Depends(player)) -> dict:
        row = own_round(round_id, player_id)
        if row["status"] != "draft":
            raise ApiError(409, "This round is already cooking or finished.", {"game": view_of(round_id)})
        request = clean_request(body)
        store = app.state.store
        submitted_at = time.time()
        if not store.submit(round_id, request.as_dict()):
            raise ApiError(409, "This round is already cooking or finished.", {"game": view_of(round_id)})
        store.add_event(round_id, "submitted", "queued", 0, {
            "ingredients": [i.as_dict() for i in request.ingredients], "allergies": request.allergy_entries})
        app.state.runner.start(round_id, player_id, request, submitted_at)
        log.info("round submitted", extra={"event": "round_submitted", "game_id": round_id,
                                           "count": len(request.ingredients), "outcome": "ok"})
        return view_of(round_id)

    @app.delete("/games/{round_id}")
    def abandon(round_id: str, player_id: str = Depends(player)) -> dict:
        own_round(round_id, player_id)
        if not app.state.store.abandon(round_id):
            raise ApiError(409, "A round that is cooking cannot be abandoned.")
        return {"deleted": True}

    @app.delete("/internal/players/{player_id}")
    def forget_player(player_id: str, _: None = Depends(internal_only)) -> dict:
        if not PLAYER_ID.fullmatch(player_id):
            raise ApiError(404, "No such player.")
        store = app.state.store
        app.state.runner.forget_player(player_id)
        deleted = store.delete_player(player_id)
        log.info("player data deleted", extra={"event": "player_deleted", "count": len(deleted), "outcome": "ok"})
        return {"deleted_games": len(deleted)}

    return app


async def _flush_results(app: FastAPI) -> None:
    settings = app.state.settings
    for round_id, payload in app.state.store.unreported():
        try:
            reply = await app.state.gateway.post(f"{settings.gateway_internal_url}/internal/results", json=payload,
                                                 headers={"X-Internal-Secret": settings.internal_secret})
        except httpx.HTTPError:
            continue                    # gateway down: keep the result and try again later, without using a try
        if reply.status_code in (200, 201, 409):          # 409: the gateway already has it (counted once)
            app.state.store.mark_reported(round_id, True)
        elif reply.status_code in (400, 403, 422):        # refused: count the try, give up after the store's cap
            app.state.store.mark_reported(round_id, False)
        # 404, 405, 5xx: the gateway cannot take results yet; keep the result for a later flush


async def _flush_forever(app: FastAPI) -> None:
    while True:
        await asyncio.sleep(30)
        try:
            await _flush_results(app)
        except Exception:  # noqa: BLE001
            log.exception("result flush failed", extra={"event": "result_flush_failed", "outcome": "error"})
