"""Quiz Showdown service settings, read from the environment and the repository's .env file.

The service prepares every game through its Google ADK agents (app/agents/). Until real calls are switched on they run
their practice models: the fixed question bank for the writer and the fact checker, authored lines for the host and
seeded guesses for the contestants. LLM_PROVIDER is shared by all three games; the quiz's agents go live only when it
is openai and QUIZ_AGENTS_LIVE is true.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    internal_secret: str
    llm_provider: str = "practice"        # practice | fake | openai
    # The ADK agents use their practice models unless BOTH llm_provider is openai AND this is true (the
    # switch for real calls); the key is read from .env and never logged.
    quiz_agents_live: bool = False
    openai_api_key: str = ""
    openai_model: str = "gpt-6-luna"
    llm_timeout_s: float = 30.0
    price_input_per_m: float = 0.0        # US dollars per million tokens, for the real-call ledger
    price_output_per_m: float = 0.0

    quiz_host: str = "127.0.0.1"
    quiz_port: int = 8303
    quiz_data_dir: str = str(REPO_ROOT / "var" / "quiz" / "data")
    gateway_internal_url: str = "http://127.0.0.1:8300"
    quiz_rounds: int = 5                  # rounds per game; the last one counts double
    quiz_round_seconds: float = 20.0      # answering time once the question is shown
    quiz_intro_seconds: float = 4.0       # the host's introduction before the answering time starts
    quiz_grace_seconds: float = 0.5       # network allowance after the buzzer (fixed, documented)
    # the AI contestants (comma-separated personality ids): the brief's three. The Joker has no 3D character yet: he
    # plays, scores and is introduced, and the page shows him on the scoreboard only
    quiz_contestants: str = "rookie,professor,joker"
    quiz_practice_delay_s: float = 0.0    # development only: each practice-model reply waits this long, like a real
                                          # model, so the opening's progress can be seen and tested without real calls
    quiz_live_rounds: int = 0             # 0: every round by the agents; N: only the first N, the rest from the bank
                                          # (for a run on a small call allowance: whole live rounds, not half of each)
    log_dir: str = ""
    log_level: str = "INFO"

    @field_validator("quiz_port", "quiz_rounds", "quiz_round_seconds", "quiz_intro_seconds", "quiz_grace_seconds",
                     "llm_timeout_s", "quiz_agents_live", "price_input_per_m", "price_output_per_m",
                     "quiz_practice_delay_s", "quiz_live_rounds", "quiz_contestants", mode="before")
    @classmethod
    def _empty_means_default(cls, value, info):  # noqa: ANN001, ANN206
        if value in ("", None):
            return cls.model_fields[info.field_name].default
        return value

    @field_validator("quiz_data_dir", "log_dir")
    @classmethod
    def _from_repo_root(cls, value: str) -> str:
        if value and not Path(value).is_absolute():
            return str(REPO_ROOT / value)
        return value

    @field_validator("llm_provider")
    @classmethod
    def _known_provider(cls, value: str) -> str:
        value = (value or "practice").lower()
        if value not in ("practice", "fake", "openai"):
            raise ValueError("LLM_PROVIDER must be practice, fake or openai")
        return value

    @property
    def contestants(self) -> list[str]:
        return [c.strip() for c in self.quiz_contestants.split(",") if c.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
