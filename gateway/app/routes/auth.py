"""Create account, sign in, sign out, refresh, forgot password and reset password."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clock import as_utc, clock
from app.deps import ApiError, Player, client_ip, current_player, enforce, get_db, mark_player, too_many
from app.logs import log, player_id_var
from app.mail import reset_mail
from app.models import PasswordResetToken, RefreshToken, User
from app.passwords import hash_password, needs_rehash, verify_password
from app.ratelimit import FORGOT, LOGIN_FAILURES, REFRESH, REGISTER, RESET
from app.sessions import new_player_id, revoke_access_token, revoke_all_sessions, revoke_family, start_session
from app.tokens import ACCESS_COOKIE, REFRESH_COOKIE, TokenError
from app.validation import PASSWORD_RULES, USERNAME_RULE, RuleError, check_password, check_username, normalize_email

router = APIRouter(prefix="/api/auth", tags=["auth"])

GENERIC_LOGIN_ERROR = "Wrong email or password."
FORGOT_REPLY = "If that email has an account, a link is on its way."
BAD_RESET_LINK = "This reset link is not valid or has expired. Ask for a new one."

# Generous caps so a huge body is refused before any hashing work; the real rules are checked in code.
_TEXT = Field(default="", max_length=512)
_PASSWORD = Field(default="", max_length=1024)


class RegisterIn(BaseModel):
    email: str = _TEXT
    username: str = _TEXT
    password: str = _PASSWORD
    password_again: str = _PASSWORD


class LoginIn(BaseModel):
    email: str = _TEXT
    password: str = _PASSWORD


class ForgotIn(BaseModel):
    email: str = _TEXT


class ResetIn(BaseModel):
    token: str = Field(default="", max_length=256)
    password: str = _PASSWORD
    password_again: str = _PASSWORD


def player_view(user: User) -> dict:
    """What the signed-in player may see about themself. Never the hash or token data."""
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "created_at": as_utc(user.created_at).isoformat(),
    }


def _hash_link_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@router.get("/rules")
def rules(request: Request) -> dict:
    """Rules shown on the sign-up form before the player types."""
    return {
        "password": PASSWORD_RULES,
        "username": USERNAME_RULE,
        "reset_enabled": request.app.state.settings.mail_enabled,
    }


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    enforce(request, client_ip(request), REGISTER)
    fields: dict[str, str] = {}
    email = username = ""
    try:
        email = normalize_email(body.email)
    except RuleError as error:
        fields[error.field] = error.message
    try:
        username = check_username(body.username)
    except RuleError as error:
        fields[error.field] = error.message
    try:
        check_password(body.password, body.password_again, email=email or body.email, username=username or body.username)
    except RuleError as error:
        fields[error.field] = error.message
    if not fields:
        if db.scalar(select(User.id).where(User.email == email)):
            fields["email"] = "An account with this email already exists. Sign in instead."
        if db.scalar(select(User.id).where(User.username_lower == username.lower())):
            fields["username"] = "That username is taken. Choose another."
    if fields:
        log.info("sign-up refused", extra={"event": "register_rejected", "reason": ",".join(sorted(fields)),
                                           "outcome": "rejected"})
        raise ApiError(400, "Please fix the highlighted fields.", fields=fields)

    user = User(id=new_player_id(), email=email, username=username, username_lower=username.lower(),
                password_hash=hash_password(body.password), created_at=clock.now())
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(400, "Please fix the highlighted fields.",
                       fields={"email": "That email or username is already in use."}) from None
    mark_player(request, user.id)
    log.info("account created", extra={"event": "register", "outcome": "ok"})
    start_session(request, db, user, response)
    return {"player": player_view(user)}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """One generic error for unknown email and wrong password, with the same work done in both cases."""
    raw_email = (body.email or "").strip().lower()
    try:
        email = normalize_email(body.email)
    except RuleError:
        email = raw_email
    limit_key = f"{client_ip(request)}|{email}"
    store = request.app.state.limits
    verdict = store.hit(limit_key, LOGIN_FAILURES, record=False)
    if not verdict.allowed:
        raise too_many(verdict, LOGIN_FAILURES)

    user = db.scalar(select(User).where(User.email == email)) if email else None
    password_ok = verify_password(user.password_hash if user else None, body.password)
    if not (user and password_ok):
        store.record(limit_key, LOGIN_FAILURES)
        log.info("sign-in failed", extra={"event": "login_failed", "outcome": "rejected"})
        raise ApiError(401, GENERIC_LOGIN_ERROR)

    store.clear(limit_key, LOGIN_FAILURES)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    mark_player(request, user.id)
    log.info("signed in", extra={"event": "login", "outcome": "ok"})
    start_session(request, db, user, response)
    return {"player": player_view(user)}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """Sign out this browser: revoke its access and refresh tokens and remove the cookies."""
    tokens = request.app.state.tokens
    access = request.cookies.get(ACCESS_COOKIE)
    if access:
        try:
            claims = tokens.decode(access, "access")
            revoke_access_token(db, claims["jti"], datetime.fromtimestamp(claims["exp"], tz=UTC))
        except TokenError:
            pass
    refresh = request.cookies.get(REFRESH_COOKIE)
    if refresh:
        try:
            claims = tokens.decode(refresh, "refresh")
            db.execute(update(RefreshToken).where(RefreshToken.jti == claims["jti"]).values(revoked=True))
        except TokenError:
            pass
    db.commit()
    tokens.clear_cookies(response)
    log.info("signed out", extra={"event": "logout", "outcome": "ok"})
    return {"message": "Signed out."}


@router.post("/logout-all")
def logout_all(request: Request, response: Response, player: Player = Depends(current_player),
               db: Session = Depends(get_db)) -> dict:
    user = db.get(User, player.user.id)
    revoke_all_sessions(db, user)
    db.commit()
    request.app.state.tokens.clear_cookies(response)
    log.info("signed out everywhere", extra={"event": "logout_all", "outcome": "ok"})
    return {"message": "Signed out on every device."}


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """Swap a refresh token for a new pair. A refresh token works once; reuse revokes its whole family."""
    enforce(request, client_ip(request), REFRESH)
    tokens = request.app.state.tokens
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise ApiError(401, "Please sign in.")
    try:
        claims = tokens.decode(token, "refresh")
    except TokenError:
        tokens.clear_cookies(response)
        raise ApiError(401, "Your session has ended. Please sign in again.") from None
    stored = db.get(RefreshToken, claims["jti"])
    if stored is None:
        raise ApiError(401, "Your session has ended. Please sign in again.")
    if stored.used_at is not None or stored.revoked:
        revoke_family(db, stored.family_id)
        db.commit()
        mark_player(request, stored.user_id)
        log.warning("refresh token reused", extra={"event": "refresh_reuse_detected", "outcome": "rejected"})
        raise ApiError(401, "Your session has ended. Please sign in again.")
    user = db.get(User, stored.user_id)
    if user is None or user.token_version != claims["tv"]:
        raise ApiError(401, "Your session has ended. Please sign in again.")
    stored.used_at = clock.now()
    mark_player(request, user.id)
    start_session(request, db, user, response, family_id=stored.family_id)
    return {"player": player_view(user)}


def _send_reset_link(app, email: str) -> None:  # noqa: ANN001
    """Runs after the reply is sent, so the reply time does not show whether the account exists."""
    settings = app.state.settings
    with app.state.db.open() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            return
        token = secrets.token_urlsafe(32)
        db.add(PasswordResetToken(
            user_id=user.id,
            token_hash=_hash_link_token(token),
            expires_at=clock.now() + timedelta(minutes=settings.reset_token_minutes),
        ))
        db.commit()
        player_id_var.set(user.id)
    # The token rides in the URL fragment (#...), which browsers never send to a server or put in a Referer.
    link = f"{settings.app_base_url.rstrip('/')}/reset-password#token={token}"
    app.state.mailer.send(reset_mail(email, link, settings.reset_token_minutes))
    log.info("reset link sent", extra={"event": "reset_requested", "outcome": "ok"})


@router.post("/forgot")
def forgot(body: ForgotIn, request: Request, background: BackgroundTasks) -> dict:
    settings = request.app.state.settings
    if not settings.mail_enabled:
        raise ApiError(503, "Password reset is off.")
    try:
        email = normalize_email(body.email)
    except RuleError:
        email = (body.email or "").strip().lower()
    enforce(request, f"{client_ip(request)}|{email}", FORGOT)
    if email:
        background.add_task(_send_reset_link, request.app, email)
    return {"message": FORGOT_REPLY}


@router.post("/reset")
def reset_password(body: ResetIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    enforce(request, client_ip(request), RESET)
    if not body.token:
        raise ApiError(400, BAD_RESET_LINK)
    stored = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == _hash_link_token(body.token)))
    if stored is None or stored.used_at is not None or as_utc(stored.expires_at) <= clock.now():
        log.info("reset link refused", extra={"event": "reset_rejected", "outcome": "rejected"})
        raise ApiError(400, BAD_RESET_LINK)
    user = db.get(User, stored.user_id)
    if user is None:
        raise ApiError(400, BAD_RESET_LINK)
    try:
        check_password(body.password, body.password_again, email=user.email, username=user.username)
    except RuleError as error:
        raise ApiError(400, "Please fix the highlighted fields.", fields={error.field: error.message}) from None

    user.password_hash = hash_password(body.password)
    now = clock.now()
    db.execute(update(PasswordResetToken).where(PasswordResetToken.user_id == user.id,
                                                PasswordResetToken.used_at.is_(None)).values(used_at=now))
    revoke_all_sessions(db, user)  # every existing session is signed out
    db.commit()
    request.app.state.tokens.clear_cookies(response)
    mark_player(request, user.id)
    log.info("password reset", extra={"event": "password_reset", "outcome": "ok"})
    return {"message": "Password changed. Please sign in with your new password."}
