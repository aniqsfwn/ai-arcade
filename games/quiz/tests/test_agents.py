"""The ADK agents on their practice models: every agent sees only its own input (no history, no tools); a contestant's
request carries the public question and nothing else; the contestant's side loads nothing that holds a key; the real
models stay off unless both switches are on; and the failure policy of ARCHITECTURE section 9 holds."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from app.agents import checker, contestant, host, question_writer
from app.agents.models import models_for, practice_models
from app.agents.pipeline import prepare_game
from app.agents.practice_contestant import PracticeContestantLlm
from app.agents.schemas import CheckerOut, ContestantOut, HostOut, WriterOut
from app.config import Settings
from app.models import PublicQuestion
from app.profiles import PROFILES

QUIZ_DIR = Path(__file__).resolve().parents[1]


def prepare(game_id: str, models: dict | None = None, cast=("rookie",)):  # noqa: ANN001, ANN201
    return asyncio.run(prepare_game(game_id, 5, list(cast), PROFILES, models or practice_models()))


def test_every_agent_sees_only_its_input_and_has_no_tools():
    m = practice_models()
    agents = [(question_writer.make_writer_agent(m["writer"]), WriterOut),
              (checker.make_checker_agent(m["checker"]), CheckerOut), (host.make_host_agent(m["host"]), HostOut),
              *[(contestant.make_contestant_agent(c, m["contestant"]), ContestantOut) for c in PROFILES]]
    for agent, schema in agents:
        assert agent.include_contents == "none", agent.name
        assert agent.tools == [], agent.name
        assert agent.output_schema is schema, agent.name


def test_a_contestant_is_sent_the_public_question_and_nothing_else():
    PracticeContestantLlm.requests.clear()
    prepared = prepare("isolation-check-1")
    explanations = [e for _, _, e in prepared.keys]
    assert len(PracticeContestantLlm.requests) == 5
    for request in PracticeContestantLlm.requests:
        assert len(request.contents) == 1                                  # no history, only this message
        text = "".join(p.text or "" for p in request.contents[0].parts)
        assert set(json.loads(text)) == set(PublicQuestion.model_fields)   # category, difficulty, text, options
        everything = text + str(request.config.system_instruction)
        assert not any(e in everything for e in explanations)
        assert '"answer"' not in everything and '"correct"' not in everything and "explanation" not in everything
        assert not request.config.tools and not request.tools_dict


def test_the_contestant_side_loads_nothing_that_holds_a_key():
    code = ("import sys; import app.agents.contestant, app.agents.practice_contestant; "
            "print(sorted(m for m in sys.modules if m == 'app' or m.startswith('app.')))")
    out = subprocess.run([sys.executable, "-c", code], cwd=QUIZ_DIR, capture_output=True, text=True, check=True)
    loaded = set(json.loads(out.stdout.strip().splitlines()[-1].replace("'", '"')))
    assert loaded == {"app", "app.agents", "app.agents.contestant", "app.agents.practice_contestant",
                      "app.agents.run", "app.agents.schemas", "app.contestants", "app.models"}


def test_the_real_models_stay_off_unless_both_switches_are_on():
    for provider, live in (("practice", False), ("openai", False), ("practice", True)):
        settings = Settings(_env_file=None, internal_secret="x" * 40, llm_provider=provider, quiz_agents_live=live)
        models = models_for(settings)
        assert {type(m).__name__ for m in models.values()} == {
            "PracticeWriterLlm", "PracticeCheckerLlm", "PracticeHostLlm", "PracticeContestantLlm"}
    assert Settings(_env_file=None, internal_secret="x" * 40).quiz_agents_live is False


class Scripted(BaseLlm):
    """A model that replies with the given texts in turn (the last one repeats)."""

    replies: list[str] = []
    calls: int = 0

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False
                                     ) -> AsyncGenerator[LlmResponse, None]:
        text = self.replies[min(self.calls, len(self.replies) - 1)]
        self.calls += 1
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]))


def test_a_contestant_that_fails_twice_gives_no_answer_and_the_game_goes_on():
    models = practice_models()
    models["contestant"] = Scripted(model="broken", replies=["not json"])
    prepared = prepare("broken-contestant", models)
    assert all(d["rookie"]["think_s"] > 20 for d in prepared.decisions)    # past any buzzer: no answer
    assert models["contestant"].calls == 10                                # each round: one try and one retry


def test_a_failing_host_falls_back_to_the_authored_lines():
    models = practice_models()
    models["host"] = Scripted(model="broken", replies=["{}"])
    prepared = prepare("broken-host", models)
    assert all(h["intro"] and h["countdown"] for h in prepared.host)


def test_a_checker_that_disagrees_gets_the_question_replaced_and_then_a_bank_question():
    models = practice_models()
    models["checker"] = Scripted(model="contrary", replies=[json.dumps(
        {"verdict": "ambiguous", "answer": "A", "confidence": 0.9, "issues": "two answers fit"})])
    prepared = prepare("contrary-checker", models)
    assert models["checker"].calls == 15         # each round: the question and two replacements
    assert prepared.fallbacks == 5
    assert len({q.text for q in prepared.publics}) == 5


def test_a_writer_reply_that_gives_the_answer_away_is_not_used():
    bad = {"category": "Science", "difficulty": "easy", "question": "Is Carbon dioxide what plants take in?",
           "options": ["Carbon dioxide", "Oxygen", "Nitrogen", "Helium"], "answer": "A",
           "explanation": "Plants take in carbon dioxide."}
    models = practice_models()
    models["writer"] = Scripted(model="leaky", replies=[json.dumps(bad)])
    prepared = prepare("leaky-writer", models)
    assert prepared.fallbacks == 5 and bad["question"] not in [q.text for q in prepared.publics]


def test_one_failing_round_comes_from_the_bank_and_the_others_from_the_writer():
    from app.agents.practice_writer import PracticeWriterLlm

    class FailsRoundTwo(PracticeWriterLlm):
        async def generate_content_async(self, llm_request, stream=False):  # noqa: ANN001, ANN201
            text = "".join(p.text or "" for c in llm_request.contents for p in (c.parts or []))
            if json.loads(text)["round"] == 2:
                raise TimeoutError("the call timed out")
            async for response in super().generate_content_async(llm_request, stream):
                yield response
    models = practice_models()
    models["writer"] = FailsRoundTwo(model="flaky")
    handed: list[int] = []

    async def collect(item):  # noqa: ANN001, ANN202
        handed.append(item["n"])
    prepared = asyncio.run(prepare_game("one-flaky-round", 5, ["rookie"], PROFILES, models, on_round=collect))
    assert prepared.fallbacks == 1 and sorted(handed) == [1, 2, 3, 4, 5]
    assert len({q.text for q in prepared.publics}) == 5


def test_through_the_agents_pip_is_still_right_about_one_time_in_four():
    right = total = 0
    for g in range(60):
        prepared = prepare(f"agents-chance-{g:04d}")
        for (n, letter, _), picks in zip(prepared.keys, prepared.decisions, strict=True):
            right += picks["rookie"]["pick"] == letter
            total += 1
    assert 0.14 < right / total < 0.38, right / total


def test_the_real_call_allowance_refuses_past_its_limits_and_survives_a_restart(tmp_path):
    from app.agents.budget import Budget, BudgetExhausted

    ledger = tmp_path / "calls.jsonl"
    budget = Budget(ledger, max_calls=3, max_cost=0.05)
    for _ in range(2):
        n = budget.reserve()
        budget.record({"call": n, "agent": "contestant", "cost_usd": 0.0001})
    in_flight = budget.reserve()                       # the third call, not yet recorded
    assert in_flight == 3
    with pytest.raises(BudgetExhausted):
        budget.reserve()                               # a fourth is refused while the third is in flight
    budget.record({"call": in_flight, "agent": "host", "cost_usd": 0.0001})
    restarted = Budget(ledger, max_calls=3, max_cost=0.05)
    assert restarted.spent()[0] == 3                   # the count lives in the file
    with pytest.raises(BudgetExhausted):
        restarted.reserve()
    costly = Budget(tmp_path / "costly.jsonl", max_calls=40, max_cost=0.05)
    costly.reserve()
    costly.record({"call": 1, "agent": "writer", "cost_usd": 0.049})
    with pytest.raises(BudgetExhausted):
        costly.reserve()                               # the money limit stops it too


def test_the_cost_batch_allowance_stops_after_three_failures_in_a_row(tmp_path):
    """The batch's own ledger and limits (no real call is made here): three model failures in a row stop it for
    good, a good reply in between resets the count."""
    from app.agents.budget import (BATCH_FAILURES_IN_A_ROW, BATCH_MAX_CALLS, BATCH_MAX_COST_USD, Budget,
                                   BudgetExhausted)

    assert (BATCH_MAX_CALLS, BATCH_MAX_COST_USD, BATCH_FAILURES_IN_A_ROW) == (500, 0.15, 3)
    batch = Budget(tmp_path / "batch.jsonl", BATCH_MAX_CALLS, BATCH_MAX_COST_USD, BATCH_FAILURES_IN_A_ROW)
    for row in ({"error": "Timeout"}, {"parsed": False}, {"parsed": True}, {"error": "Timeout"}, {"parsed": False}):
        batch.reserve()
        batch.record({"cost_usd": 0.0001, **row})
    assert batch.stopped is None   # two in a row, then a good one, then two again
    batch.reserve()
    batch.record({"cost_usd": 0.0001, "error": "RateLimitError"})
    assert batch.stopped == "stopped after 3 model failures in a row"
    with pytest.raises(BudgetExhausted):
        batch.reserve()


def test_live_rounds_limits_the_agents_to_the_first_rounds():
    """QUIZ_LIVE_ROUNDS=3: the writer is asked for rounds 1 to 3 only; rounds 4 and 5 come from the bank. (With the
    practice writer, which draws on the same bank, a live round can also land on a bank question and be replaced, so
    the test counts what the writer was asked for.)"""
    from app.agents.practice_writer import PracticeWriterLlm
    from app.agents.models import practice_models
    from app.agents.pipeline import prepare_game
    from app.profiles import PROFILES

    asked: list[int] = []

    class Noting(PracticeWriterLlm):
        async def generate_content_async(self, llm_request, stream=False):  # noqa: ANN001, ANN201
            text = "".join(p.text or "" for c in llm_request.contents for p in (c.parts or []))
            asked.append(json.loads(text)["round"])
            async for response in super().generate_content_async(llm_request, stream):
                yield response

    models = practice_models()
    models["writer"] = Noting(model="noting")
    prepared = asyncio.run(prepare_game("liveRoundsGame01", 5, ["rookie"], PROFILES, models, live_rounds=3))
    assert sorted(set(asked)) == [1, 2, 3]
    assert prepared.fallbacks >= 2
