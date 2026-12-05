"""Gateway settings, read from the environment and the repository's .env file."""

from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
MIN_SECRET_BYTES = 32


def _secret_byte_length(secret: str) -> int:
    """Length in bytes of a secret given as url-safe base64 or as plain text."""
    padded = secret + "=" * (-len(secret) % 4)
    try:
        return len(base64.urlsafe_b64decode(padded.encode()))
    except ValueError:
        return len(secret.encode())


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    jwt_secret: str
    internal_secret: str
    database_url: str = f"sqlite:///{(REPO_ROOT / 'var' / 'arcade.db').as_posix()}"
    redis_url: str = ""

    cookie_secure: bool = True
    trusted_proxies: str = "127.0.0.1,::1"
    allowed_origins: str = ""
    app_base_url: str = "https://localhost:3443"
    gateway_host: str = "127.0.0.1"
    gateway_port: int = 8300

    access_token_minutes: int = 15
    refresh_token_days: int = 7
    reset_token_minutes: int = 30
    daily_token_budget: int = 200_000

    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "AI Arcade <no-reply@arcade.localhost>"
    smtp_starttls: bool = False

    mystery_url: str = "http://127.0.0.1:8301"
    kitchen_url: str = "http://127.0.0.1:8302"
    quiz_url: str = "http://127.0.0.1:8303"
    game_timeout_s: float = 60.0

    log_dir: str = ""
    log_level: str = "INFO"

    @field_validator("jwt_secret", "internal_secret")
    @classmethod
    def _long_enough(cls, value: str) -> str:
        if _secret_byte_length(value) < MIN_SECRET_BYTES:
            raise ValueError(f"must be at least {MIN_SECRET_BYTES} random bytes")
        return value

    @field_validator("log_dir")
    @classmethod
    def _log_dir_from_repo_root(cls, value: str) -> str:
        if value and not Path(value).is_absolute():
            return str(REPO_ROOT / value)
        return value

    @property
    def trusted_proxy_list(self) -> list[str]:
        return _split_csv(self.trusted_proxies)

    @property
    def allowed_origin_list(self) -> list[str]:
        return _split_csv(self.allowed_origins)

    @property
    def mail_enabled(self) -> bool:
        return bool(self.smtp_host)

    @property
    def game_urls(self) -> dict[str, str]:
        return {"mystery": self.mystery_url, "kitchen": self.kitchen_url, "quiz": self.quiz_url}


@lru_cache
def get_settings() -> Settings:
    return Settings()
