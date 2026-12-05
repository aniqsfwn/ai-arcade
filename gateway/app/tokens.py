"""JWT sign-in tokens in HttpOnly cookies.

- Access token: about 15 minutes. Claims sub (player ID), iat, exp, jti, role, plus typ and tv (token version).
- Refresh token: longer-lived, rotated on every use. Presenting an already-used refresh token revokes its
  whole family, because it means a copy was stolen.
- HS256 only. Any other algorithm, `none` included, is refused.
- The payload is readable by anyone, so it never holds an email, password or key.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime

import jwt
from fastapi import Response

from app.config import Settings

ALGORITHM = "HS256"
ISSUER = "ai-arcade-gateway"
AUDIENCE = "ai-arcade"
ACCESS_COOKIE = "aa_access"
REFRESH_COOKIE = "aa_refresh"
REFRESH_COOKIE_PATH = "/api/auth"
REQUIRED_CLAIMS = ["sub", "iat", "exp", "jti", "role", "typ", "tv", "iss", "aud"]


class TokenError(Exception):
    pass


@dataclass(frozen=True)
class IssuedToken:
    token: str
    jti: str
    expires_at: datetime


class TokenService:
    def __init__(self, settings: Settings) -> None:
        self._secret = settings.jwt_secret
        self._access_s = settings.access_token_minutes * 60
        self._refresh_s = settings.refresh_token_days * 24 * 3600
        self._cookie_secure = settings.cookie_secure

    def _issue(self, *, player_id: str, role: str, token_version: int, kind: str, lifetime_s: int,
               family_id: str | None = None) -> IssuedToken:
        now = int(time.time())
        jti = secrets.token_urlsafe(24)
        claims = {
            "sub": player_id,
            "iat": now,
            "exp": now + lifetime_s,
            "jti": jti,
            "role": role,
            "typ": kind,
            "tv": token_version,
            "iss": ISSUER,
            "aud": AUDIENCE,
        }
        if family_id:
            claims["fam"] = family_id
        token = jwt.encode(claims, self._secret, algorithm=ALGORITHM)
        return IssuedToken(token, jti, datetime.fromtimestamp(now + lifetime_s, tz=UTC))

    def issue_access(self, player_id: str, role: str, token_version: int) -> IssuedToken:
        return self._issue(player_id=player_id, role=role, token_version=token_version,
                           kind="access", lifetime_s=self._access_s)

    def issue_refresh(self, player_id: str, role: str, token_version: int, family_id: str) -> IssuedToken:
        return self._issue(player_id=player_id, role=role, token_version=token_version,
                           kind="refresh", lifetime_s=self._refresh_s, family_id=family_id)

    def decode(self, token: str, expected_type: str) -> dict:
        """Check signature, algorithm, expiry, issuer and audience. Raises TokenError on any problem."""
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != ALGORITHM:
                raise TokenError("wrong algorithm")
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=ISSUER,
                options={"require": REQUIRED_CLAIMS},
            )
        except jwt.PyJWTError as error:
            raise TokenError(type(error).__name__) from error
        if claims.get("typ") != expected_type:
            raise TokenError("wrong token type")
        return claims

    def set_cookies(self, response: Response, access: IssuedToken, refresh: IssuedToken) -> None:
        response.set_cookie(
            ACCESS_COOKIE, access.token, max_age=self._access_s, path="/",
            httponly=True, secure=self._cookie_secure, samesite="strict",
        )
        response.set_cookie(
            REFRESH_COOKIE, refresh.token, max_age=self._refresh_s, path=REFRESH_COOKIE_PATH,
            httponly=True, secure=self._cookie_secure, samesite="strict",
        )

    def clear_cookies(self, response: Response) -> None:
        response.delete_cookie(ACCESS_COOKIE, path="/", httponly=True, secure=self._cookie_secure,
                               samesite="strict")
        response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, httponly=True,
                               secure=self._cookie_secure, samesite="strict")
