"""Section 4.2 of the brief: the JWT table. Tampered, foreign, expired and revoked tokens are refused."""

from __future__ import annotations

import base64
import json
import time

import jwt
import pytest
from sqlalchemy import select

from app.models import User
from app.tokens import ALGORITHM, AUDIENCE, ISSUER
from tests.conftest import GOOD_PASSWORD, new_browser, register


def payload_of(token: str) -> dict:
    """Anyone can read a JWT payload without the secret. That is why nothing private goes in it."""
    part = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def signed(settings, **overrides) -> str:  # noqa: ANN001
    now = int(time.time())
    claims = {"sub": "AA-NOBODY00", "iat": now, "exp": now + 900, "jti": "j1", "role": "player",
              "typ": "access", "tv": 0, "iss": ISSUER, "aud": AUDIENCE}
    claims.update(overrides)
    return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)


def me_with(client, token: str) -> int:  # noqa: ANN001
    client.cookies.clear()
    client.cookies.set("aa_access", token)
    return client.get("/api/me").status_code


def test_token_has_the_required_claims_and_nothing_private(client):
    register(client)
    claims = payload_of(client.cookies.get("aa_access"))
    assert {"sub", "iat", "exp", "jti", "role"} <= claims.keys()
    assert claims["sub"].startswith("AA-")
    assert 14 * 60 <= claims["exp"] - claims["iat"] <= 15 * 60
    text = json.dumps(claims).lower()
    assert "alice@example.com" not in text
    assert GOOD_PASSWORD not in text


def test_valid_token_is_accepted(client, settings):
    register(client)
    claims = payload_of(client.cookies.get("aa_access"))
    assert me_with(client, signed(settings, sub=claims["sub"], jti="fresh")) == 200


def test_alg_none_is_refused(client):
    register(client)
    claims = payload_of(client.cookies.get("aa_access"))
    header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    assert me_with(client, f"{header}.{body}.") == 401


def test_other_algorithm_is_refused(client, settings):
    register(client)
    claims = payload_of(client.cookies.get("aa_access"))
    token = jwt.encode(claims, settings.jwt_secret, algorithm="HS512")
    assert me_with(client, token) == 401


def test_tampered_payload_is_refused(client):
    register(client)
    header, _body, signature = client.cookies.get("aa_access").split(".")
    claims = payload_of(client.cookies.get("aa_access"))
    claims["role"] = "admin"
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    assert me_with(client, f"{header}.{forged}.{signature}") == 401


def test_token_signed_with_another_secret_is_refused(client):
    register(client)
    claims = payload_of(client.cookies.get("aa_access"))
    assert me_with(client, jwt.encode(claims, "x" * 64, algorithm=ALGORITHM)) == 401


def test_expired_token_is_refused(client, settings):
    register(client)
    claims = payload_of(client.cookies.get("aa_access"))
    old = int(time.time()) - 3600
    assert me_with(client, signed(settings, sub=claims["sub"], iat=old, exp=old + 900)) == 401


@pytest.mark.parametrize("missing", ["exp", "jti", "sub", "iat", "role"])
def test_token_missing_a_claim_is_refused(client, settings, missing):
    register(client)
    claims = payload_of(client.cookies.get("aa_access"))
    del claims[missing]
    assert me_with(client, jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)) == 401


def test_refresh_token_cannot_be_used_as_access_token(client):
    register(client)
    refresh = client.cookies.get("aa_refresh")
    assert me_with(client, refresh) == 401


def test_token_of_a_deleted_player_is_refused(client, app, settings):
    register(client)
    claims = payload_of(client.cookies.get("aa_access"))
    with app.state.db.open() as db:
        db.delete(db.scalar(select(User)))
        db.commit()
    assert me_with(client, signed(settings, sub=claims["sub"])) == 401


def test_refresh_rotates_the_token(client):
    register(client)
    first_refresh = client.cookies.get("aa_refresh")
    reply = client.post("/api/auth/refresh")
    assert reply.status_code == 200
    assert client.cookies.get("aa_refresh") != first_refresh
    assert client.get("/api/me").status_code == 200


def test_reused_refresh_token_is_detected_and_revokes_the_family(client, app):
    register(client)
    stolen = client.cookies.get("aa_refresh")
    assert client.post("/api/auth/refresh").status_code == 200  # the real player rotates it
    thief = new_browser(app)
    thief.cookies.set("aa_refresh", stolen)
    assert thief.post("/api/auth/refresh").status_code == 401   # reuse detected
    # The whole family is now dead, including the real player's newer refresh token.
    assert client.post("/api/auth/refresh").status_code == 401


def test_gateway_refuses_a_too_short_secret():
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, jwt_secret="short", internal_secret="x" * 64)
