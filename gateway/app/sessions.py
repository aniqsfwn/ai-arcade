"""Starting, rotating and ending sign-in sessions."""

from __future__ import annotations

import secrets

from fastapi import Request, Response
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.clock import clock
from app.models import RefreshToken, RevokedToken, User

_ID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O or U


def new_player_id() -> str:
    return "AA-" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))


def start_session(request: Request, db: Session, user: User, response: Response,
                  family_id: str | None = None) -> None:
    """Issue an access token and a refresh token and put both in HttpOnly cookies."""
    tokens = request.app.state.tokens
    family = family_id or secrets.token_urlsafe(16)
    access = tokens.issue_access(user.id, user.role, user.token_version)
    refresh = tokens.issue_refresh(user.id, user.role, user.token_version, family)
    db.add(RefreshToken(jti=refresh.jti, user_id=user.id, family_id=family, expires_at=refresh.expires_at))
    db.commit()
    tokens.set_cookies(response, access, refresh)


def revoke_access_token(db: Session, jti: str, expires_at) -> None:  # noqa: ANN001
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at < clock.now()))
    if db.get(RevokedToken, jti) is None:
        db.add(RevokedToken(jti=jti, expires_at=expires_at))


def revoke_all_sessions(db: Session, user: User) -> None:
    """Sign out everywhere: every access token stops working (token version) and every refresh token dies."""
    user.token_version += 1
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id).values(revoked=True))


def revoke_family(db: Session, family_id: str) -> None:
    db.execute(update(RefreshToken).where(RefreshToken.family_id == family_id).values(revoked=True))
