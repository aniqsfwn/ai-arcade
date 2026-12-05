"""Which model each agent gets. The practice models are the default and the only ones used until real calls are switched
on: the OpenAI models (through ADK's LiteLLM wrapper) are chosen only when LLM_PROVIDER=openai AND
QUIZ_AGENTS_LIVE=true. Importing LiteLLM is deferred to that case, with its price map read from the bundled copy
(LITELLM_LOCAL_MODEL_COST_MAP=True) rather than fetched from the network at import."""

from __future__ import annotations

import os
from contextvars import ContextVar

from google.adk.models.base_llm import BaseLlm

from app.agents.practice_checker import PracticeCheckerLlm
from app.agents.practice_contestant import PracticeContestantLlm
from app.agents.practice_host import PracticeHostLlm
from app.agents.practice_writer import PracticeWriterLlm
from app.config import Settings

ROLES = ("writer", "checker", "host", "contestant")
# The real model tokens spent for the game being prepared: the service sets a fresh counter around each game's
# preparation (app/main.py) and reports the total to the gateway's daily budget (POST /internal/usage). The agents of
# one game run in tasks started from that preparation, so they all see its counter.
GAME_TOKENS: ContextVar[dict | None] = ContextVar("quiz_game_tokens", default=None)
# The round a call is made for (set by the preparation for each round's task), so each ledger line carries its game
# and round and scripts/trace.py can show one game round by round.
CURRENT_ROUND: ContextVar[int | None] = ContextVar("quiz_current_round", default=None)
# Output caps per agent, about two and a half times the longest normal reply measured with the real model on
# 5 December (writer 379, checker 121, host 160 tokens; the contestant's normal replies ran up to its old cap of 120).
# The first caps (400, 200, 250, 120) sat on top of normal replies: writer and contestant replies cut off at the cap
# did not parse, and three such failures in a row stopped a cost run. A cap only bounds a reply; it costs nothing.
MAX_TOKENS = {"writer": 900, "checker": 300, "host": 400, "contestant": 300}


def practice_models(delay_s: float = 0.0) -> dict[str, BaseLlm]:
    models = {"writer": PracticeWriterLlm(model="practice-writer"), "checker": PracticeCheckerLlm(model="practice-checker"),
              "host": PracticeHostLlm(model="practice-host"), "contestant": PracticeContestantLlm(model="practice-contestant")}
    if delay_s > 0:
        models = {role: _slowed(model, delay_s) for role, model in models.items()}
    return models


def _slowed(model: BaseLlm, delay_s: float) -> BaseLlm:
    """A practice model that takes about as long as a real one (development only, QUIZ_PRACTICE_DELAY_S)."""
    import asyncio  # noqa: PLC0415

    base = type(model)

    class Slowed(base):  # type: ignore[valid-type, misc]
        async def generate_content_async(self, llm_request, stream: bool = False):  # noqa: ANN001, ANN201
            await asyncio.sleep(delay_s)
            async for response in base.generate_content_async(self, llm_request, stream):
                yield response

    return Slowed(model=model.model)


def live(settings: Settings) -> bool:
    return settings.quiz_agents_live and settings.llm_provider == "openai"


def models_for(settings: Settings, budget=None) -> dict[str, BaseLlm]:  # noqa: ANN001
    """The four agents' models. Real ones are counted against `budget` (the wiring allowance unless the cost batch
    passes its own)."""
    if not live(settings):
        return practice_models(settings.quiz_practice_delay_s)
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    models = {role: live_model(settings, role, budget) for role in ROLES}
    warm_up(settings)
    return models


def warm_up(settings: Settings) -> None:
    """The first real call stalled the whole service for several seconds (measured 5 December 2026: the batch's first
    round took 33.6 s, a live game's Start waited about 5 s): LiteLLM loads its tokenizer (tiktoken, about 4 s here)
    and builds the OpenAI client synchronously, on the event loop. Doing both once at start, with a mocked reply (no
    network call, no cost, nothing counted), moves that wait to before the port opens. Not yet seen with a real call
    after it (the allowance was used up)."""
    try:
        import litellm  # noqa: PLC0415

        litellm.token_counter(model=f"openai/{settings.openai_model}", text="warm up")
        litellm.completion(model=f"openai/{settings.openai_model}", messages=[{"role": "user", "content": "warm up"}],
                           mock_response="ok", api_key="unused-mocked-reply")
    except Exception:  # noqa: BLE001  (a warm-up that fails changes nothing)
        pass


def live_model(settings: Settings, role: str, budget=None) -> BaseLlm:  # noqa: ANN001
    """The OpenAI model through ADK's LiteLLM wrapper, counted: every call is reserved against the spending limit
    before it is made and written to the ledger after (app/agents/budget.py)."""
    import hashlib  # noqa: PLC0415
    import json  # noqa: PLC0415
    import re  # noqa: PLC0415
    import time  # noqa: PLC0415
    from datetime import UTC, datetime  # noqa: PLC0415

    from google.adk.models.lite_llm import LiteLlm  # noqa: PLC0415  (only when real calls are allowed)

    from app.agents.budget import BUDGET  # noqa: PLC0415

    allowance = budget or BUDGET

    class CountedLiteLlm(LiteLlm):
        role: str = "agent"

        def __init__(self, model: str, role: str, **kwargs) -> None:  # noqa: ANN003
            super().__init__(model=model, **kwargs)
            self.role = role

        async def generate_content_async(self, llm_request, stream: bool = False):  # noqa: ANN001, ANN201
            number = allowance.reserve()
            started = time.perf_counter()
            started_at = datetime.now(UTC)
            # a fingerprint of the request (instruction and messages), never the text itself: a call whose request
            # equals an earlier one in the same game is a retry (the contestant asked again after an unusable reply)
            instruction = str(llm_request.config.system_instruction or "") if llm_request.config else ""
            contents = "".join(p.text or "" for c in (llm_request.contents or []) for p in (c.parts or []))
            fingerprint = hashlib.sha256((self.role + instruction + contents).encode("utf-8")).hexdigest()[:16]
            text, usage, error = "", None, None
            try:
                async for response in super().generate_content_async(llm_request, stream):
                    if response.content and response.content.parts:
                        text += "".join(p.text or "" for p in response.content.parts)
                    usage = response.usage_metadata or usage
                    yield response
            except Exception as failure:  # noqa: BLE001
                error = type(failure).__name__
                raise
            finally:
                tokens_in = (usage.prompt_token_count or 0) if usage else 0
                tokens_out = (usage.candidates_token_count or 0) if usage else 0
                counter = GAME_TOKENS.get()
                if counter is not None:
                    counter["tokens"] += tokens_in + tokens_out
                schema = llm_request.config.response_schema if llm_request.config else None
                parsed = False
                if schema is not None and text:
                    try:
                        schema.model_validate(json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())))
                        parsed = True
                    except (ValueError, TypeError):
                        parsed = False
                allowance.record({"call": number, "agent": self.role, "input_tokens": tokens_in,
                               "output_tokens": tokens_out,
                               "cost_usd": round(tokens_in * settings.price_input_per_m / 1e6
                                                 + tokens_out * settings.price_output_per_m / 1e6, 7),
                               "latency_s": round(time.perf_counter() - started, 2), "parsed": parsed,
                               "error": error, "model": self.model,
                               "started_at": started_at.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                               "ended_at": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                               "request": fingerprint, "game_id": counter.get("game_id") if counter else None,
                               "round": CURRENT_ROUND.get()})

    return CountedLiteLlm(model=f"openai/{settings.openai_model}", role=role, api_key=settings.openai_api_key,
                          timeout=settings.llm_timeout_s, max_tokens=MAX_TOKENS[role])
