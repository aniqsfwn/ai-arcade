"""The signed-in player's own account: view, change password, change username, delete."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.deps import ApiError, Player, current_player, get_db, too_many
from app.logs import log
from app.models import User
from app.passwords import hash_password, verify_password
from app.ratelimit import ACCOUNT_CHANGE
from app.routes.auth import player_view
from app.sessions import revoke_all_sessions, start_session
from app.validation import RuleError, check_password, check_username

router = APIRouter(prefix="/api/me", tags=["me"])

_PASSWORD = Field(default="", max_length=1024)
WRONG_CURRENT = "Your current password is wrong."


class ChangePasswordIn(BaseModel):
    current_password: str = _PASSWORD
    new_password: str = _PASSWORD
    new_password_again: str = _PASSWORD


class ChangeUsernameIn(BaseModel):
    current_password: str = _PASSWORD
    username: str = Field(default="", max_length=512)


class DeleteIn(BaseModel):
    password: str = _PASSWORD


def _confirm_password(request: Request, user: User, password: str, field: str) -> None:
    """Changing or deleting the account needs the current password. Wrong tries are rate-limited."""
    store = request.app.state.limits
    verdict = store.hit(user.id, ACCOUNT_CHANGE, record=False)
    if not verdict.allowed:
        raise too_many(verdict, ACCOUNT_CHANGE)
    if not verify_password(user.password_hash, password):
        store.record(user.id, ACCOUNT_CHANGE)
        log.info("current password wrong", extra={"event": "account_change_rejected", "outcome": "rejected"})
        raise ApiError(400, WRONG_CURRENT, fields={field: WRONG_CURRENT})


@router.get("")
def me(player: Player = Depends(current_player)) -> dict:
    return {"player": player_view(player.user)}


@router.post("/password")
def change_password(body: ChangePasswordIn, request: Request, response: Response,
                    player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict:
    user = db.get(User, player.user.id)
    _confirm_password(request, user, body.current_password, "current_password")
    try:
        check_password(body.new_password, body.new_password_again, email=user.email, username=user.username,
                       field="new_password")
    except RuleError as error:
        raise ApiError(400, "Please fix the highlighted fields.", fields={error.field: error.message}) from None
    user.password_hash = hash_password(body.new_password)
    revoke_all_sessions(db, user)  # other devices are signed out; this one gets fresh cookies below
    db.commit()
    start_session(request, db, user, response)
    log.info("password changed", extra={"event": "password_changed", "outcome": "ok"})
    return {"message": "Password changed. Other devices have been signed out."}


@router.post("/username")
def change_username(body: ChangeUsernameIn, request: Request, player: Player = Depends(current_player),
                    db: Session = Depends(get_db)) -> dict:
    user = db.get(User, player.user.id)
    _confirm_password(request, user, body.current_password, "current_password")
    try:
        username = check_username(body.username)
    except RuleError as error:
        raise ApiError(400, "Please fix the highlighted fields.", fields={error.field: error.message}) from None
    taken = db.scalar(select(User.id).where(User.username_lower == username.lower(), User.id != user.id))
    if taken:
        raise ApiError(400, "Please fix the highlighted fields.",
                       fields={"username": "That username is taken. Choose another."})
    user.username = username
    user.username_lower = username.lower()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(400, "Please fix the highlighted fields.",
                       fields={"username": "That username is taken. Choose another."}) from None
    log.info("username changed", extra={"event": "username_changed", "outcome": "ok"})
    return {"player": player_view(user)}


async def _forget_player_in_games(request: Request, player_id: str) -> None:
    """Ask every game service to delete this player's saved games. A service that is down is logged."""
    settings = request.app.state.settings
    client: httpx.AsyncClient = request.app.state.http
    for game, base_url in settings.game_urls.items():
        try:
            reply = await client.delete(
                f"{base_url}/internal/players/{player_id}",
                headers={"X-Internal-Secret": settings.internal_secret},
                timeout=10,
            )
            outcome = "ok" if reply.status_code < 400 or reply.status_code == 404 else "error"
        except httpx.HTTPError:
            outcome = "error"
        log.info("player data removed from game", extra={"event": "player_data_deleted", "game": game,
                                                          "outcome": outcome})


@router.post("/delete")
async def delete_account(body: DeleteIn, request: Request, response: Response,
                         player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict:
    def remove_account() -> str:
        user = db.get(User, player.user.id)
        _confirm_password(request, user, body.password, "password")
        db.delete(user)  # refresh tokens and reset links go with it (ON DELETE CASCADE)
        db.commit()
        return user.id

    player_id = await run_in_threadpool(remove_account)  # Argon2 and the database stay off the event loop
    await _forget_player_in_games(request, player_id)
    request.app.state.tokens.clear_cookies(response)
    log.info("account deleted", extra={"event": "account_deleted", "outcome": "ok"})
    return {"message": "Your account and your data have been deleted."}
