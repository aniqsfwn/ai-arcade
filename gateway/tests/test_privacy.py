"""Section 4.4 of the brief, gateway side: responses carry only what the page needs; logs hold no secrets."""

from __future__ import annotations

import io
import json
import logging

from sqlalchemy import select

from app.logs import JsonFormatter
from app.models import User
from tests.conftest import GOOD_PASSWORD, dump, login, register, reset_link_token


def test_no_secret_appears_in_any_response(client, app, settings, mailer):
    replies = [
        register(client),
        login(client),
        client.get("/api/me"),
        client.post("/api/auth/refresh"),
        client.post("/api/auth/forgot", json={"email": "alice@example.com"}),
        client.post("/api/auth/register", json={"email": "x", "password": GOOD_PASSWORD}),
        client.get("/api/does-not-exist"),
        client.post("/api/games/mystery/games", json={}),
    ]
    token = reset_link_token(mailer)
    replies.append(client.post("/api/auth/reset", json={"token": token, "password": "x", "password_again": "x"}))
    with app.state.db.open() as db:
        password_hash = db.scalar(select(User)).password_hash
    secrets = [GOOD_PASSWORD, password_hash, settings.jwt_secret, settings.internal_secret, token, "$argon2",
               "Traceback"]
    for reply in replies:
        text = dump(reply)
        for secret in secrets:
            assert secret not in text, f"secret leaked in {reply.request.url}"


def test_validation_errors_never_echo_the_input(client):
    reply = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "p" * 2000})
    assert reply.status_code == 422
    assert "p" * 50 not in reply.text


def test_personal_answers_are_not_cached_and_carry_security_headers(client):
    register(client)
    reply = client.get("/api/me")
    assert reply.headers["cache-control"] == "no-store"
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert reply.headers["x-frame-options"] == "DENY"
    assert "max-age=" in reply.headers["strict-transport-security"]
    assert reply.headers["x-request-id"].startswith("req_")
    assert "server" not in {name.lower() for name in reply.headers}


def test_cross_site_post_is_refused(client):
    reply = client.post("/api/auth/login", json={"email": "a@example.com", "password": "x" * 12},
                        headers={"Origin": "https://evil.example"})
    assert reply.status_code == 403


def test_log_lines_are_json_and_hold_no_secrets(client, settings):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("gateway")
    logger.addHandler(handler)
    logger.setLevel("INFO")
    try:
        register(client)
        client.cookies.clear()
        login(client, password="wrong-password-here")
        login(client)
        access_token = client.cookies.get("aa_access")
    finally:
        logger.removeHandler(handler)
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert lines, "nothing was logged"
    events = {line.get("event") for line in lines}
    assert {"register", "login_failed", "login", "http_request"} <= events
    for line in lines:
        assert {"time", "service", "level", "request_id", "player_id"} <= line.keys()
    signed_in_requests = [line for line in lines if line.get("event") == "http_request"
                          and line["player_id"].startswith("AA-")]
    assert signed_in_requests, "request log lines must carry the player ID once signed in"
    text = stream.getvalue()
    for secret in (GOOD_PASSWORD, "wrong-password-here", "alice@example.com", access_token, settings.jwt_secret):
        assert secret not in text


def test_logger_drops_fields_that_are_not_on_the_allow_list():
    record = logging.LogRecord("gateway", logging.INFO, __file__, 1, "careless", None, None)
    record.password = GOOD_PASSWORD  # a careless extra={"password": ...}
    assert GOOD_PASSWORD not in JsonFormatter().format(record)
