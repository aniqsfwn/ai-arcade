"""Section 4.1 of the brief: one or more tests for every row of the accounts table."""

from __future__ import annotations

import statistics
import time

import pytest
from sqlalchemy import select

from app.models import PasswordResetToken, User
from app.ratelimit import LOGIN_FAILURES
from tests.conftest import GOOD_PASSWORD, dump, login, new_browser, register, reset_link_token


def stored_user(app, email: str = "alice@example.com") -> User:  # noqa: ANN001
    with app.state.db.open() as db:
        return db.scalar(select(User).where(User.email == email))


# ---------- Create account ----------

def test_create_account_needs_matching_password_again(client):
    reply = register(client, again="violet-harbour-lanterns")
    assert reply.status_code == 400
    assert "password_again" in reply.json()["fields"]


def test_create_account_signs_the_player_in(client):
    reply = register(client)
    assert reply.status_code == 201
    player = reply.json()["player"]
    assert player["username"] == "alice"
    assert player["id"].startswith("AA-")
    assert client.get("/api/me").status_code == 200


# ---------- Email checks ----------

def test_email_is_trimmed_and_stored_lowercase(client, app):
    assert register(client, email="   Alice@Example.COM  ").status_code == 201
    assert stored_user(app).email == "alice@example.com"


@pytest.mark.parametrize("bad", ["", "not-an-email", "alice@", "@example.com", "a b@example.com", "x" * 300 + "@e.com"])
def test_email_format_is_checked(client, bad):
    reply = register(client, email=bad)
    assert reply.status_code == 400
    assert "email" in reply.json()["fields"]


def test_duplicate_email_in_different_case_is_refused(client):
    assert register(client, email="alice@example.com", username="alice").status_code == 201
    reply = register(client, email="ALICE@Example.Com", username="alice2")
    assert reply.status_code == 400
    assert "already exists" in reply.json()["fields"]["email"]


# ---------- Username checks ----------

@pytest.mark.parametrize("bad", ["ab", "a" * 21, "bad name", "bad-name", "émile", "name!"])
def test_username_shape_is_checked(client, bad):
    reply = register(client, username=bad)
    assert reply.status_code == 400
    assert "username" in reply.json()["fields"]


@pytest.mark.parametrize("bad", ["admin", "ADMIN", "Admin_1", "root", "moderator"])
def test_reserved_usernames_are_refused(client, bad):
    reply = register(client, username=bad)
    assert reply.status_code == 400
    assert "reserved" in reply.json()["fields"]["username"]


@pytest.mark.parametrize("bad", ["shithead", "sh1t_lord", "xX_fuck_Xx"])
def test_offensive_usernames_are_refused(client, bad):
    reply = register(client, username=bad)
    assert reply.status_code == 400
    assert "not allowed" in reply.json()["fields"]["username"]


def test_duplicate_username_in_different_case_is_refused(client):
    assert register(client, email="a@example.com", username="Alice").status_code == 201
    reply = register(client, email="b@example.com", username="aLICE")
    assert reply.status_code == 400
    assert "taken" in reply.json()["fields"]["username"]


# ---------- Password rules ----------

@pytest.mark.parametrize("password", [
    "short1!",                       # under 10 characters
    "x" * 257,                       # over 256 characters
    "password123",                   # on the common list
    "QWERTYUIOP",                    # common, in any case
])
def test_weak_passwords_are_refused(client, password):
    reply = register(client, password=password)
    assert reply.status_code == 400
    assert "password" in reply.json()["fields"]


def test_password_same_as_email_is_refused(client):
    reply = register(client, email="longname@example.com", password="LongName@Example.com")
    assert reply.status_code == 400
    assert "email" in reply.json()["fields"]["password"]


def test_password_same_as_username_is_refused(client):
    reply = register(client, username="lanternkeeper", password="LanternKeeper")
    assert reply.status_code == 400
    assert "username" in reply.json()["fields"]["password"]


def test_password_limits_are_inclusive(client):
    assert register(client, email="a@example.com", username="tenchars", password="k" * 9 + "Z").status_code == 201
    assert register(client, email="b@example.com", username="maxchars", password="k" * 256).status_code == 201


def test_rules_are_published_before_typing(client):
    rules = client.get("/api/auth/rules").json()
    assert [rule["id"] for rule in rules["password"]] == ["length", "not_email", "not_username", "not_common"]
    assert rules["reset_enabled"] is True


# ---------- Password storage ----------

def test_password_is_stored_only_as_an_argon2_hash(client, app):
    register(client)
    saved = stored_user(app).password_hash
    assert saved.startswith("$argon2id$")
    assert GOOD_PASSWORD not in saved


def test_two_players_with_the_same_password_get_different_hashes(client, app):
    register(client, email="a@example.com", username="aaa")
    register(client, email="b@example.com", username="bbb")
    assert stored_user(app, "a@example.com").password_hash != stored_user(app, "b@example.com").password_hash


def test_password_and_hash_never_come_back(client, app):
    replies = [register(client), login(client), client.get("/api/me")]
    saved = stored_user(app).password_hash
    for reply in replies:
        assert GOOD_PASSWORD not in dump(reply)
        assert saved not in dump(reply)
        assert "$argon2" not in dump(reply)


# ---------- Sign in ----------

def test_sign_in_works_with_any_email_case(client):
    register(client)
    client.cookies.clear()
    assert login(client, email="  ALICE@example.com ").status_code == 200


def test_wrong_password_and_unknown_email_look_the_same(client):
    register(client)
    client.cookies.clear()
    wrong_password = login(client, password="not-the-right-one")
    unknown_email = login(client, email="nobody@example.com", password="not-the-right-one")
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json() == {"error": "Wrong email or password."}


def test_wrong_password_and_unknown_email_take_the_same_time(client, limits):
    register(client)
    client.cookies.clear()

    def timed(email: str) -> float:
        started = time.perf_counter()
        login(client, email=email, password="not-the-right-one")
        return time.perf_counter() - started

    known, unknown = [], []
    for round_number in range(4):
        limits.clear("testclient|alice@example.com", LOGIN_FAILURES)
        known.append(timed("alice@example.com"))
        unknown.append(timed(f"nobody{round_number}@example.com"))
    # Both paths run one Argon2 verification, so the medians stay close (generous bound for CI noise).
    ratio = statistics.median(known) / statistics.median(unknown)
    assert 0.5 < ratio < 2.0


def test_sign_in_cookie_is_httponly_secure_and_samesite(client):
    reply = register(client)
    cookies = reply.headers.get_list("set-cookie")
    assert len(cookies) == 2
    for cookie in cookies:
        lowered = cookie.lower()
        assert "httponly" in lowered
        assert "secure" in lowered
        assert "samesite=strict" in lowered


# ---------- Sessions: sign out and sign out everywhere ----------

def test_signed_out_visitor_cannot_see_the_account(client):
    assert client.get("/api/me").status_code == 401


def test_sign_out_removes_the_cookie_and_kills_the_token(client):
    register(client)
    old_access = client.cookies.get("aa_access")
    reply = client.post("/api/auth/logout")
    assert reply.status_code == 200
    assert client.get("/api/me").status_code == 401
    # The old token, replayed by someone who copied it, is revoked too.
    client.cookies.set("aa_access", old_access)
    assert client.get("/api/me").status_code == 401


def test_sign_out_everywhere_ends_every_session(client, app):
    register(client)
    other = new_browser(app)
    assert login(other).status_code == 200
    assert client.post("/api/auth/logout-all").status_code == 200
    assert other.get("/api/me").status_code == 401
    assert other.post("/api/auth/refresh").status_code == 401


# ---------- Forgot password ----------

def test_forgot_password_reply_is_the_same_for_known_and_unknown_email(client, mailer):
    register(client)
    known = client.post("/api/auth/forgot", json={"email": "alice@example.com"})
    unknown = client.post("/api/auth/forgot", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json() == {"message": "If that email has an account, a link is on its way."}
    assert [mail.to for mail in mailer.sent] == ["alice@example.com"]


def test_reset_link_keeps_the_token_out_of_the_query_string_and_stores_only_its_hash(client, app, mailer):
    register(client)
    client.post("/api/auth/forgot", json={"email": "alice@example.com"})
    body = mailer.sent[-1].body
    assert "https://arcade.test/reset-password#token=" in body
    assert "?" not in body.split("https://", 1)[1].split()[0]
    token = reset_link_token(mailer)
    with app.state.db.open() as db:
        stored = db.scalar(select(PasswordResetToken))
    assert stored.token_hash != token
    assert len(stored.token_hash) == 64


def test_forgot_password_says_reset_is_off_without_mail(settings, mailer, limits):
    from fastapi.testclient import TestClient

    from app.main import create_app

    settings.smtp_host = ""
    with TestClient(create_app(settings, limits=limits), base_url="https://testserver") as offline:
        assert offline.get("/api/auth/rules").json()["reset_enabled"] is False
        reply = offline.post("/api/auth/forgot", json={"email": "alice@example.com"})
        assert reply.status_code == 503
        assert reply.json() == {"error": "Password reset is off."}


# ---------- Reset password ----------

NEW_PASSWORD = "copper-meadow-whistle"


def test_reset_token_works_once_then_fails(client, mailer):
    register(client)
    client.post("/api/auth/forgot", json={"email": "alice@example.com"})
    token = reset_link_token(mailer)
    body = {"token": token, "password": NEW_PASSWORD, "password_again": NEW_PASSWORD}
    assert client.post("/api/auth/reset", json=body).status_code == 200
    again = client.post("/api/auth/reset", json=body)
    assert again.status_code == 400
    assert "not valid" in again.json()["error"]
    client.cookies.clear()
    assert login(client, password=GOOD_PASSWORD).status_code == 401
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_expired_reset_token_fails(client, mailer):
    from app.clock import clock

    register(client)
    client.post("/api/auth/forgot", json={"email": "alice@example.com"})
    token = reset_link_token(mailer)
    clock.advance(31 * 60)
    reply = client.post("/api/auth/reset", json={"token": token, "password": NEW_PASSWORD,
                                                  "password_again": NEW_PASSWORD})
    assert reply.status_code == 400


def test_reset_token_still_works_just_before_30_minutes(client, mailer):
    from app.clock import clock

    register(client)
    client.post("/api/auth/forgot", json={"email": "alice@example.com"})
    clock.advance(29 * 60)
    reply = client.post("/api/auth/reset", json={"token": reset_link_token(mailer), "password": NEW_PASSWORD,
                                                  "password_again": NEW_PASSWORD})
    assert reply.status_code == 200


def test_reset_password_follows_the_same_rules(client, mailer):
    register(client)
    client.post("/api/auth/forgot", json={"email": "alice@example.com"})
    token = reset_link_token(mailer)
    weak = client.post("/api/auth/reset", json={"token": token, "password": "password123",
                                                 "password_again": "password123"})
    assert weak.status_code == 400
    # The token was not used up by the refused attempt.
    good = client.post("/api/auth/reset", json={"token": token, "password": NEW_PASSWORD,
                                                 "password_again": NEW_PASSWORD})
    assert good.status_code == 200


def test_old_sessions_die_after_a_reset(client, app, mailer):
    register(client)
    other = new_browser(app)
    login(other)
    assert other.get("/api/me").status_code == 200
    client.post("/api/auth/forgot", json={"email": "alice@example.com"})
    client.post("/api/auth/reset", json={"token": reset_link_token(mailer), "password": NEW_PASSWORD,
                                         "password_again": NEW_PASSWORD})
    assert client.get("/api/me").status_code == 401
    assert other.get("/api/me").status_code == 401
    assert other.post("/api/auth/refresh").status_code == 401


def test_made_up_reset_token_fails(client):
    reply = client.post("/api/auth/reset", json={"token": "made-up", "password": NEW_PASSWORD,
                                                  "password_again": NEW_PASSWORD})
    assert reply.status_code == 400


# ---------- Change password and username ----------

def test_change_password_needs_the_current_password(client):
    register(client)
    wrong = client.post("/api/me/password", json={"current_password": "not-it-at-all",
                                                   "new_password": NEW_PASSWORD, "new_password_again": NEW_PASSWORD})
    assert wrong.status_code == 400
    right = client.post("/api/me/password", json={"current_password": GOOD_PASSWORD,
                                                   "new_password": NEW_PASSWORD, "new_password_again": NEW_PASSWORD})
    assert right.status_code == 200
    assert client.get("/api/me").status_code == 200  # this device stays signed in
    client.cookies.clear()
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_change_password_signs_out_other_devices(client, app):
    register(client)
    other = new_browser(app)
    login(other)
    client.post("/api/me/password", json={"current_password": GOOD_PASSWORD,
                                          "new_password": NEW_PASSWORD, "new_password_again": NEW_PASSWORD})
    assert other.get("/api/me").status_code == 401


def test_change_username_needs_the_current_password(client):
    register(client)
    wrong = client.post("/api/me/username", json={"current_password": "not-it-at-all", "username": "alice_two"})
    assert wrong.status_code == 400
    right = client.post("/api/me/username", json={"current_password": GOOD_PASSWORD, "username": "alice_two"})
    assert right.status_code == 200
    assert right.json()["player"]["username"] == "alice_two"


def test_change_username_follows_the_rules(client):
    register(client, email="a@example.com", username="alice")
    register(new_browser(client.app), email="b@example.com", username="bob_b")
    taken = client.post("/api/me/username", json={"current_password": GOOD_PASSWORD, "username": "BOB_B"})
    reserved = client.post("/api/me/username", json={"current_password": GOOD_PASSWORD, "username": "admin"})
    assert taken.status_code == reserved.status_code == 400


# ---------- Delete account ----------

def test_delete_account_needs_the_password_and_removes_the_player(client, app, fake_games):
    register(client)
    player_id = client.get("/api/me").json()["player"]["id"]
    assert client.post("/api/me/delete", json={"password": "not-it-at-all"}).status_code == 400
    assert client.post("/api/me/delete", json={"password": GOOD_PASSWORD}).status_code == 200
    assert stored_user(app) is None
    assert client.get("/api/me").status_code == 401
    # Every game service was asked to forget the player's saved games.
    deleted = [str(request.url) for request in fake_games.received if request.method == "DELETE"]
    assert sorted(deleted) == sorted(f"http://{game}.test/internal/players/{player_id}"
                                     for game in ("mystery", "kitchen", "quiz"))
    # The email is free again.
    assert register(new_browser(app)).status_code == 201
