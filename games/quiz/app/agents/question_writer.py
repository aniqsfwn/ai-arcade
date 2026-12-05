"""The question writer agent. Its reply is the only place outside the key store where a key exists: Python validates
it, shuffles the options (so the key's letter is spread evenly) and splits it into the public question and the key at
once; the reply itself is not kept, and no other agent ever sees it."""

from __future__ import annotations

import json

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from app.agents.run import parse, run_once
from app.agents.schemas import WriterOut
from app.models import LETTERS
from app.writer import Written, shuffle_and_split

INSTRUCTION = (
    "You write one multiple-choice question for a family quiz show: one clearly correct answer and three plausible "
    "wrong ones, all short and distinct, facts that are stable and checkable, nothing offensive. Do not repeat any of "
    "the questions listed under avoid. Use the category and difficulty you are given. Reply with JSON only: {\"category\", \"difficulty\" (easy|medium|hard), "
    "\"question\", \"options\" (four strings), \"answer\" (the letter of the correct option), \"explanation\" (one "
    "sentence)}.")


def make_writer_agent(model: BaseLlm | str) -> LlmAgent:
    return LlmAgent(name="question_writer", model=model, instruction=INSTRUCTION, include_contents="none",
                    output_schema=WriterOut, tools=[])


async def write(agent: LlmAgent, game_id: str, n: int, rounds: int, avoid: list[str], category: str = "") -> Written:
    """One question for round n, validated, shuffled and split (raises ValueError if the reply is not usable)."""
    request = {"game": game_id, "round": n, "rounds": rounds, "category": category,
               "difficulty": "hard" if n == rounds else "easy" if n <= 2 else "medium", "avoid": avoid}
    out = parse(await run_once(agent, json.dumps(request)), WriterOut)
    options = [o.strip() for o in out.options]
    if any(not o or len(o) > 80 for o in options) or len({o.lower() for o in options}) < 4:
        raise ValueError("the options must be four distinct, short, non-empty answers")
    if any(o.lower() in out.question.lower() for o in options if len(o) > 3):
        raise ValueError("an option is given away in the question")
    if out.question.strip() in avoid:
        raise ValueError("a repeated question")
    return shuffle_and_split(out.category, out.difficulty, out.question.strip(), options, LETTERS.index(out.answer),
                             out.explanation, game_id, n)
