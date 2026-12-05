"""The contestant agents (Rookie, Professor, Joker). Each answers honestly from the public question alone; Python
then applies the personality (`app.contestants.apply_personality`).

This module and the contestant's practice model are the contestant's whole path. They must not import the writer,
the bank, the key store, scoring or the game's state, and the agent has no tools and sees no history
(`include_contents="none"`): its one input is the public question as JSON. Tests check all of it.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from app.agents.run import parse, run_once
from app.agents.schemas import ContestantOut
from app.models import PublicQuestion

PERSONAS = {
    "rookie": ("You are Pip Parker, nineteen, a quiz-show rookie: eager, a bit nervous, answering from gut feeling. "
               "Answer the multiple-choice question you are given."),
    "professor": ("You are Ada Quill, a calm professor in her sixties. Answer the multiple-choice question you are "
                  "given carefully."),
    "joker": ("You are Ziggy Zing, a prankster who loves a wild guess. Answer the multiple-choice question you are "
              "given."),
}
REPLY = ('Reply with JSON only: {"pick": "A|B|C|D", "second": "A|B|C|D", "confidence": 0.0-1.0, '
         '"line": "one short in-character sentence as you lock in, which must not name or hint at your choice"}.')


def make_contestant_agent(contestant: str, model: BaseLlm | str) -> LlmAgent:
    return LlmAgent(name=contestant, model=model, instruction=f"{PERSONAS[contestant]} {REPLY}",
                    include_contents="none", output_schema=ContestantOut, tools=[])


async def answer(agent: LlmAgent, question: PublicQuestion) -> ContestantOut:
    """The contestant's own answer to the public question (raises ValueError on an invalid reply)."""
    if not isinstance(question, PublicQuestion):
        raise TypeError("contestants receive the public question only")
    reply = parse(await run_once(agent, question.model_dump_json()), ContestantOut)
    if reply.second == reply.pick:
        raise ValueError("second choice equals the pick")
    return reply
