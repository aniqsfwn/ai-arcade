"""AI Arcade gateway: accounts, sessions, server-side rate limits, and forwarding to the three games."""

from __future__ import annotations

import re
import secrets
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import Settings, get_settings
from app.db import Database
from app.logs import log, player_id_var, request_id_var, setup_logging
from app.mail import DisabledMailer, Mailer, SmtpMailer
from app.ratelimit import Store, make_store
from app.routes import auth, games, internal, me, results
from app.tokens import TokenService

REQUEST_ID_PATTERN = re.compile(r"^req_[A-Za-z0-9]{8,40}$")
MAX_BODY_BYTES = 64 * 1024
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cache-Control": "no-store",
}


def create_app(settings: Settings | None = None, *, mailer: Mailer | None = None, limits: Store | None = None,
               http_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ANN202
        app.state.http = httpx.AsyncClient(transport=http_transport)
        yield
        await app.state.http.aclose()

    app = FastAPI(title="AI Arcade gateway", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.db = Database(settings.database_url)
    app.state.db.create_all()
    app.state.tokens = TokenService(settings)
    app.state.limits = limits or make_store(settings.redis_url)
    app.state.mailer = mailer or (SmtpMailer(settings) if settings.mail_enabled else DisabledMailer())

    _add_middleware(app, settings)
    _add_error_handlers(app)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(me.router)
    app.include_router(games.router)
    app.include_router(internal.router)
    app.include_router(results.router)
    return app


def _add_middleware(app: FastAPI, settings: Settings) -> None:
    allowed_origins = set(settings.allowed_origin_list)
    trusted = set(settings.trusted_proxy_list)

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # noqa: ANN001, ANN202
        started = time.perf_counter()
        peer = request.client.host if request.client else ""
        incoming_id = request.headers.get("x-request-id", "")
        # Keep the request ID from our own proxy so one click has one ID in every service.
        request_id = incoming_id if peer in trusted and REQUEST_ID_PATTERN.fullmatch(incoming_id) \
            else f"req_{secrets.token_hex(8)}"
        request_id_var.set(request_id)
        player_id_var.set("-")

        response = None
        length = request.headers.get("content-length", "0")
        origin = request.headers.get("origin")
        if not length.isdigit() or int(length) > MAX_BODY_BYTES:
            response = JSONResponse({"error": "That request is too large."}, status_code=413)
        elif (request.method in UNSAFE_METHODS and origin and allowed_origins
              and origin not in allowed_origins and request.url.path.startswith("/api/")):
            log.warning("cross-site call refused", extra={"event": "origin_rejected", "outcome": "rejected"})
            response = JSONResponse({"error": "Forbidden."}, status_code=403)
        else:
            response = await call_next(request)

        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if settings.cookie_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        response.headers["X-Request-Id"] = request_id
        player_id_var.set(getattr(request.state, "player_id", "-"))
        log.info("request", extra={
            "event": "http_request", "method": request.method, "path": request.url.path,
            "status": response.status_code, "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        })
        return response


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, error: StarletteHTTPException) -> JSONResponse:
        if isinstance(error.detail, dict):
            body = error.detail
        elif error.status_code == 404:
            body = {"error": "Not found."}
        elif error.status_code == 405:
            body = {"error": "Method not allowed."}
        else:
            body = {"error": "Request refused."}
        return JSONResponse(body, status_code=error.status_code, headers=getattr(error, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
        # FastAPI's default reply echoes the submitted values (a password, for example). Ours never does.
        fields: dict[str, str] = {}
        for item in error.errors():
            location = [str(part) for part in item.get("loc", ()) if part not in ("body", "query", "path")]
            fields[location[-1] if location else "request"] = "This field is missing or not valid."
        return JSONResponse({"error": "Some fields are missing or not valid.", "fields": fields}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected_error(_request: Request, _error: Exception) -> JSONResponse:
        log.exception("unexpected error", extra={"event": "unhandled_error", "outcome": "error"})
        return JSONResponse({"error": "Something went wrong. Please try again.",
                             "request_id": request_id_var.get()}, status_code=500)
