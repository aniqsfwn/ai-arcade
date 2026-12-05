"""Calls from the game services to the gateway. Only callers holding the internal secret are accepted.

These routes are never forwarded from the page: Nuxt forwards only `/api/*`, and the gateway listens on
127.0.0.1 (or the private Docker network).
"""

from __future__ import annotations

import hmac
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.deps import ApiError
from app.logs import log, player_id_var


def require_internal_secret(request: Request) -> None:
    sent = request.headers.get("x-internal-secret", "")
    expected = request.app.state.settings.internal_secret
    if not hmac.compare_digest(sent.encode(), expected.encode()):
        log.warning("internal call refused", extra={"event": "internal_auth_failed", "outcome": "rejected"})
        raise ApiError(403, "Forbidden.")


router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal_secret)])


class UsageIn(BaseModel):
    player_id: str = Field(min_length=3, max_length=16)
    game: Literal["mystery", "kitchen", "quiz"]
    tokens: int = Field(ge=0, le=10_000_000)


@router.post("/usage")
def record_usage(body: UsageIn, request: Request) -> dict:
    """A game reports model tokens it spent for a player; the gateway keeps the daily budget."""
    player_id_var.set(body.player_id)
    total = request.app.state.limits.add_tokens(body.player_id, body.tokens)
    log.info("model tokens recorded", extra={"event": "usage", "game": body.game, "tokens": body.tokens})
    return {"tokens_today": total}
