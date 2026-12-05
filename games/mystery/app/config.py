"""Midnight Mansion service settings, read from the environment and the repository's .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    internal_secret: str
    llm_provider: str = "fake"            # fake | openai
    openai_api_key: str = ""
    openai_model: str = "gpt-6-luna"
    openai_embedding_model: str = "text-embedding-3-small"
    llm_timeout_s: float = 30.0
    price_input_per_m: float = 0.0
    price_output_per_m: float = 0.0

    mystery_host: str = "127.0.0.1"
    mystery_port: int = 8301
    mystery_data_dir: str = str(REPO_ROOT / "var" / "mystery")
    gateway_internal_url: str = "http://127.0.0.1:8300"
    game_token_budget: int = 60_000
    # Rooms and characters the 3D client has built. New cases put the murder and the weapon in these rooms and these
    # people in the cast (comma-separated; empty means no limit). Phase 5 builds the rest of the house, room by room.
    mystery_playable_rooms: str = "library,study"
    mystery_required_suspects: str = "graves,ada,vivienne"  # the butler, the housemaid and the singer exist in 3D
    log_dir: str = ""
    log_level: str = "INFO"

    @field_validator("price_input_per_m", "price_output_per_m", "llm_timeout_s", "game_token_budget", "mystery_port",
                     mode="before")
    @classmethod
    def _empty_means_default(cls, value, info):  # noqa: ANN001, ANN206
        if value in ("", None):
            return cls.model_fields[info.field_name].default
        return value

    @field_validator("mystery_data_dir", "log_dir")
    @classmethod
    def _from_repo_root(cls, value: str) -> str:
        if value and not Path(value).is_absolute():
            return str(REPO_ROOT / value)
        return value

    @field_validator("llm_provider")
    @classmethod
    def _known_provider(cls, value: str) -> str:
        value = (value or "fake").lower()
        if value not in ("fake", "openai"):
            raise ValueError("LLM_PROVIDER must be fake or openai")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
