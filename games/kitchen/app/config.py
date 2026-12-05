"""Fridge Wars service settings, read from the environment and the repository's .env file."""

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
    llm_timeout_s: float = 30.0
    price_input_per_m: float = 0.0
    price_output_per_m: float = 0.0

    kitchen_host: str = "127.0.0.1"
    kitchen_port: int = 8302
    kitchen_data_dir: str = str(REPO_ROOT / "var" / "kitchen")
    # The whole round (every agent, every redo) must finish within this many seconds, or it is marked failed.
    kitchen_job_timeout_s: float = 240.0
    # How many rounds may cook at the same time across all players; the rest wait as "queued".
    kitchen_max_parallel_jobs: int = 4
    # Developer and test use only: JSON (or a path to a JSON file) scripting the practice model's replies, for
    # example {"critic": [4, 5, 3]} to force two redos and a refusal. Ignored when LLM_PROVIDER=openai.
    kitchen_fake_script: str = ""
    gateway_internal_url: str = "http://127.0.0.1:8300"
    log_dir: str = ""
    log_level: str = "INFO"

    @field_validator("price_input_per_m", "price_output_per_m", "llm_timeout_s", "kitchen_port",
                     "kitchen_job_timeout_s", "kitchen_max_parallel_jobs", mode="before")
    @classmethod
    def _empty_means_default(cls, value, info):  # noqa: ANN001, ANN206
        if value in ("", None):
            return cls.model_fields[info.field_name].default
        return value

    @field_validator("internal_secret")
    @classmethod
    def _secret_long_enough(cls, value: str) -> str:
        # The same rule as the gateway: at least 32 bytes. An empty secret would let any caller in.
        if len(value.encode()) < 32:
            raise ValueError("INTERNAL_SECRET must be at least 32 bytes")
        return value

    @field_validator("kitchen_data_dir", "log_dir")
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
