"""The fact checker agent: given only the public question, it judges whether the question is sound and answers it
itself. Python accepts a question only if the verdict is "sound", the checker's own answer equals the key and its
confidence is at least 0.7 (ARCHITECTURE section 4); the checker never sees the key."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from app.agents.run import parse, run_once
from app.agents.schemas import CheckerOut
from app.models import PublicQuestion

INSTRUCTION = (
    "You check one multiple-choice quiz question. Decide whether exactly one option is correct and the question is "
    "fair, and answer it yourself. Reply with JSON only: {\"verdict\": \"sound|ambiguous|unverifiable|wrong_premise\", "
    "\"answer\": \"A|B|C|D\", \"confidence\": 0.0-1.0, \"issues\": \"short note or empty\"}.")
MIN_CONFIDENCE = 0.7


def make_checker_agent(model: BaseLlm | str) -> LlmAgent:
    return LlmAgent(name="fact_checker", model=model, instruction=INSTRUCTION, include_contents="none",
                    output_schema=CheckerOut, tools=[])


async def check(agent: LlmAgent, question: PublicQuestion) -> CheckerOut:
    return parse(await run_once(agent, question.model_dump_json()), CheckerOut)


def accepts(verdict: CheckerOut, key_letter: str) -> bool:
    """Python's comparison of two independent answers: the writer's key and the checker's own answer."""
    return verdict.verdict == "sound" and verdict.answer == key_letter and verdict.confidence >= MIN_CONFIDENCE
