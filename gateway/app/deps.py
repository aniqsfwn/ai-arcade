"""Shared request helpers: errors, client IP, database session, the signed-in player."""

from __future__ import annotations

import ipaddress
from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logs import player_id_var
from app.models import RevokedToken, User
from app.ratelimit import Limit, Verdict
from app.tokens import ACCESS_COOKIE, TokenError


class ApiError(HTTPException):
    """An error whose message is safe to show the player. Never carries input values or internals."""

    def __init__(self, status: int, message: str, *, fields: dict[str, str] | None = None,
                 headers: dict[str, str] | None = None) -> None:
        body: dict = {"error": message}
        if fields:
            body["fields"] = fields
        super().__init__(status_code=status, detail=body, headers=headers)


def too_many(verdict: Verdict, limit: Limit) -> ApiError:
    from app.logs import log

    log.warning("rate limit hit", extra={"event": "rate_limited", "limit": limit.name,
                                         "retry_after": verdict.retry_after, "outcome": "rejected"})
    return ApiError(
        429,
        f"Too many tries. Try again in {verdict.retry_after} seconds.",
        headers={"Retry-After": str(verdict.retry_after)},
    )


def enforce(request: Request, key: str, limit: Limit) -> None:
    verdict = request.app.state.limits.hit(key, limit)
    if not verdict.allowed:
        raise too_many(verdict, limit)


def client_ip(request: Request) -> str:
    """The caller's IP. X-Forwarded-For is believed only when the direct peer is one of our own proxies."""
    peer = request.client.host if request.client else "unknown"
    trusted = request.app.state.settings.trusted_proxy_list
    if peer not in trusted:
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    # Walk from the right: the first address not belonging to our own proxies is the real client.
    for hop in reversed(hops):
        if hop in trusted:
            continue
        try:
            return str(ipaddress.ip_address(hop))
        except ValueError:
            return peer
    return peer


def mark_player(request: Request, player_id: str) -> None:
    """Tag this request's logs with the player ID (also the request log line written by the middleware)."""
    request.state.player_id = player_id
    player_id_var.set(player_id)


def get_db(request: Request) -> Iterator[Session]:
    yield from request.app.state.db.session()


@dataclass(frozen=True)
class Player:
    user: User
    claims: dict


def current_player(request: Request, db: Session = Depends(get_db)) -> Player:
    """Checked on every call: signature, expiry, not revoked, player still exists, token version current."""
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise ApiError(401, "Please sign in.")
    try:
        claims = request.app.state.tokens.decode(token, "access")
    except TokenError:
        raise ApiError(401, "Your session has ended. Please sign in again.") from None
    if db.scalar(select(RevokedToken.jti).where(RevokedToken.jti == claims["jti"])):
        raise ApiError(401, "Your session has ended. Please sign in again.")
    user = db.get(User, claims["sub"])
    if user is None or user.token_version != claims["tv"]:
        raise ApiError(401, "Your session has ended. Please sign in again.")
    mark_player(request, user.id)
    return Player(user, claims)
