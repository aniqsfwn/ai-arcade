"""Section 4.2 of the brief: server-side rate limits. Every test runs against memory and Redis counters."""

from __future__ import annotations

from app.clock import clock
from tests.conftest import GOOD_PASSWORD, login, register


def assert_limited(reply) -> int:  # noqa: ANN001
    assert reply.status_code == 429
    retry_after = int(reply.headers["Retry-After"])
    assert retry_after > 0
    assert f"Try again in {retry_after} seconds" in reply.json()["error"]
    return retry_after


def test_sixth_wrong_password_is_refused_then_works_after_the_wait(client):
    register(client)
    client.cookies.clear()
    for _ in range(5):
        assert login(client, password="wrong-password-here").status_code == 401
    sixth = login(client, password="wrong-password-here")
    retry_after = assert_limited(sixth)
    assert retry_after <= 15 * 60
    # Even the right password waits: the limit is on the server, not in the page.
    assert login(client).status_code == 429
    clock.advance(retry_after + 1)
    assert login(client).status_code == 200


def test_login_limit_is_per_email_and_ip(client):
    register(client)
    register(client, email="bob@example.com", username="bob")
    client.cookies.clear()
    for _ in range(5):
        login(client, password="wrong-password-here")
    assert login(client).status_code == 429
    assert login(client, email="bob@example.com").status_code == 200


def test_successful_sign_in_resets_the_failure_count(client):
    register(client)
    client.cookies.clear()
    for _ in range(4):
        login(client, password="wrong-password-here")
    assert login(client).status_code == 200
    for _ in range(4):
        assert login(client, password="wrong-password-here").status_code == 401


def test_create_account_is_limited_to_10_per_hour_per_ip(client):
    for number in range(10):
        reply = register(client, email=f"p{number}@example.com", username=f"player{number}")
        assert reply.status_code == 201
    assert_limited(register(client, email="p10@example.com", username="player10"))


def test_forgot_password_is_limited_to_3_per_hour(client):
    register(client)
    for _ in range(3):
        assert client.post("/api/auth/forgot", json={"email": "alice@example.com"}).status_code == 200
    assert_limited(client.post("/api/auth/forgot", json={"email": "alice@example.com"}))


def test_wrong_current_password_is_limited(client):
    register(client)
    for _ in range(5):
        client.post("/api/me/username", json={"current_password": "not-it-at-all", "username": "alice_two"})
    assert_limited(client.post("/api/me/username", json={"current_password": GOOD_PASSWORD, "username": "alice_two"}))


def test_x_forwarded_for_is_ignored_from_an_unknown_peer(client):
    register(client)
    client.cookies.clear()
    for number in range(5):
        # A script rotating a fake X-Forwarded-For must not get fresh counters.
        login(client, password="wrong-password-here")
        client.headers["X-Forwarded-For"] = f"10.0.0.{number}"
    assert login(client).status_code == 429


def test_x_forwarded_for_is_used_from_our_own_proxy(settings, mailer, limits, fake_games):
    import httpx
    from fastapi.testclient import TestClient

    from app.main import create_app

    settings.trusted_proxies = "testclient"  # the TestClient plays the Nuxt server here
    app = create_app(settings, mailer=mailer, limits=limits, http_transport=httpx.MockTransport(fake_games.handler))
    with TestClient(app, base_url="https://testserver") as proxied:
        register(proxied)
        proxied.cookies.clear()
        proxied.headers["X-Forwarded-For"] = "203.0.113.7"
        for _ in range(5):
            login(proxied, password="wrong-password-here")
        assert login(proxied).status_code == 429
        proxied.headers["X-Forwarded-For"] = "203.0.113.8"  # a different real player
        assert login(proxied).status_code == 200
