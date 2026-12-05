"""Forward a signed-in player's game calls to the right game service.

The gateway decides who the player is (from the JWT cookie) and passes only the player ID on, with the
internal secret. Cookies, the JWT and browser headers never reach a game service. Only paths under
`games/` are forwarded, so the services' `/internal/*` routes cannot be reached from the page.
"""

from __future__ import annotations

import re

import httpx
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse

from app.deps import ApiError, Player, current_player, too_many
from app.logs import log, request_id_var
from app.ratelimit import GAME_ACTION, GAME_READ, NEW_GAME, Limit, seconds_until_midnight_utc

router = APIRouter(tags=["games"])

MAX_BODY_BYTES = 32 * 1024
ALLOWED_PATH = re.compile(r"^games(/[A-Za-z0-9_-]{1,64}){0,4}/?$")
FORWARDED_REQUEST_HEADERS = ("content-type", "accept")
PASSED_RESPONSE_HEADERS = ("content-type", "retry-after")


def _limit_for(method: str, path: str) -> Limit:
    if method == "GET":
        return GAME_READ
    if method == "POST" and path.rstrip("/") == "games":
        return NEW_GAME
    return GAME_ACTION


def _check_limits(request: Request, player_id: str, method: str, path: str) -> None:
    store = request.app.state.limits
    limit = _limit_for(method, path)
    verdict = store.hit(player_id, limit)
    if not verdict.allowed:
        raise too_many(verdict, limit)
    if method != "GET":
        budget = request.app.state.settings.daily_token_budget
        if store.tokens_used(player_id) >= budget:
            log.warning("daily model budget used up", extra={"event": "budget_exceeded", "outcome": "rejected"})
            wait = seconds_until_midnight_utc()
            raise ApiError(429, f"You have used today's AI budget. Try again in {wait} seconds.",
                           headers={"Retry-After": str(wait)})


@router.api_route("/api/games/{game}/{path:path}", methods=["GET", "POST", "DELETE"])
async def forward(game: str, path: str, request: Request, player: Player = Depends(current_player)) -> Response:
    settings = request.app.state.settings
    base_url = settings.game_urls.get(game)
    if base_url is None or not ALLOWED_PATH.fullmatch(path):
        raise ApiError(404, "Not found.")
    _check_limits(request, player.user.id, request.method, path)

    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise ApiError(413, "That request is too large.")
    headers = {name: request.headers[name] for name in FORWARDED_REQUEST_HEADERS if name in request.headers}
    headers.update({
        "X-Internal-Secret": settings.internal_secret,
        "X-Player-Id": player.user.id,
        "X-Request-Id": request_id_var.get(),
    })
    client: httpx.AsyncClient = request.app.state.http
    upstream = client.build_request(request.method, f"{base_url}/{path}", params=request.query_params,
                                    content=body, headers=headers, timeout=settings.game_timeout_s)
    try:
        reply = await client.send(upstream, stream=True)
    except httpx.TimeoutException:
        log.warning("game timed out", extra={"event": "game_timeout", "game": game, "outcome": "timeout"})
        raise ApiError(504, "The game is taking too long to answer. Please try again.") from None
    except httpx.HTTPError:
        log.error("game unreachable", extra={"event": "game_unreachable", "game": game, "outcome": "error"})
        raise ApiError(503, "The game is not available right now. Please try again in a moment.") from None

    if reply.status_code >= 500:
        await reply.aclose()
        log.error("game error", extra={"event": "game_error", "game": game, "upstream_status": reply.status_code,
                                       "outcome": "error"})
        raise ApiError(502, "The game had a problem. Your game is saved; please try again.")

    content_type = reply.headers.get("content-type", "")
    if content_type.startswith("text/event-stream"):
        async def relay():  # noqa: ANN202
            try:
                # aiter_bytes undoes any gzip from the game, since the Content-Encoding header is not passed on.
                async for chunk in reply.aiter_bytes():
                    yield chunk
            except httpx.HTTPError:
                log.warning("game stream cut", extra={"event": "stream_cut", "game": game, "outcome": "error"})
            finally:
                await reply.aclose()

        return StreamingResponse(relay(), status_code=reply.status_code, media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no"})

    content = await reply.aread()
    await reply.aclose()
    passed = {name: reply.headers[name] for name in PASSED_RESPONSE_HEADERS if name in reply.headers}
    return Response(content=content, status_code=reply.status_code, headers=passed)
