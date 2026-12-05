"""Account rules owned by plain code: email, username and password checks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from email_validator import EmailNotValidError, validate_email

RULES_DIR = Path(__file__).parent / "rules"

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,20}$")
PASSWORD_MIN = 10
PASSWORD_MAX = 256
EMAIL_MAX = 254

PASSWORD_RULES = [
    {"id": "length", "text": f"{PASSWORD_MIN} to {PASSWORD_MAX} characters"},
    {"id": "not_email", "text": "Not the same as your email"},
    {"id": "not_username", "text": "Not the same as your username"},
    {"id": "not_common", "text": "Not a common password"},
]
USERNAME_RULE = "3 to 20 characters: letters, numbers and underscore only"

_LEET = str.maketrans({"4": "a", "3": "e", "0": "o", "1": "i", "5": "s", "7": "t"})


class RuleError(ValueError):
    """A player input broke a rule. `field` names the form field, `message` is safe to show."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


@dataclass(frozen=True)
class Blocklist:
    reserved: frozenset[str]
    offensive: frozenset[str]


@lru_cache
def common_passwords() -> frozenset[str]:
    return frozenset(_read_words(RULES_DIR / "common_passwords.txt"))


@lru_cache
def username_blocklist() -> Blocklist:
    reserved: set[str] = set()
    offensive: set[str] = set()
    section = None
    for line in (RULES_DIR / "blocked_usernames.txt").read_text(encoding="utf-8").splitlines():
        word = line.strip().lower()
        if not word or word.startswith("#"):
            continue
        if word in ("[reserved]", "[offensive]"):
            section = word
        elif section == "[reserved]":
            reserved.add(word)
        elif section == "[offensive]":
            offensive.add(word)
    return Blocklist(frozenset(reserved), frozenset(offensive))


def _read_words(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip().lower() for line in lines if line.strip() and not line.startswith("#")]


def normalize_email(raw: str) -> str:
    """Trim spaces, check the format with email-validator, return it in lowercase."""
    candidate = (raw or "").strip()
    if not candidate or len(candidate) > EMAIL_MAX:
        raise RuleError("email", "Enter a valid email address.")
    try:
        checked = validate_email(candidate, check_deliverability=False)
    except EmailNotValidError as error:
        raise RuleError("email", "Enter a valid email address.") from error
    return checked.normalized.lower()


def check_username(raw: str) -> str:
    username = (raw or "").strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise RuleError("username", f"Username must be {USERNAME_RULE}.")
    blocklist = username_blocklist()
    bare = re.sub(r"[_0-9]", "", username.lower())
    if bare in blocklist.reserved:
        raise RuleError("username", "That username is reserved. Choose another.")
    deleeted = username.lower().translate(_LEET).replace("_", "")
    if any(word in deleeted or word in bare for word in blocklist.offensive):
        raise RuleError("username", "That username is not allowed. Choose another.")
    return username


def password_failures(password: str, email: str = "", username: str = "") -> list[str]:
    """IDs of the password rules this password breaks (empty list means it is acceptable)."""
    failures = []
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        failures.append("length")
    lowered = password.strip().lower()
    if email and lowered == email.strip().lower():
        failures.append("not_email")
    if username and lowered == username.strip().lower():
        failures.append("not_username")
    if lowered in common_passwords():
        failures.append("not_common")
    return failures


def check_password(password: str, again: str | None, *, email: str, username: str, field: str = "password") -> None:
    failures = password_failures(password, email, username)
    if failures:
        texts = {rule["id"]: rule["text"] for rule in PASSWORD_RULES}
        raise RuleError(field, "Password must be: " + "; ".join(texts[f] for f in failures) + ".")
    if again is not None and password != again:
        raise RuleError(f"{field}_again", "The two passwords do not match.")
