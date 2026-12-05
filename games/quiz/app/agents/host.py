"""The host agent: from the public question it writes the round's opening lines (introduction, the question read out,
the countdown). The lines after a reveal stay authored in Python (app.host), chosen by what happened."""

from __future__ import annotations

import json

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from app.agents.run import parse, run_once
from app.agents.schemas import HostOut
from app.models import PublicQuestion

INSTRUCTION = (
    "You are Vivi Volt, the bright, welcoming host of Quiz Showdown. For the round you are given, write a short "
    "introduction naming the round and the category, the question as you read it out, and a short countdown line. "
    "Never hint at which option is right. Reply with JSON only: {\"intro\", \"question\", \"countdown\"}.")


def make_host_agent(model: BaseLlm | str) -> LlmAgent:
    return LlmAgent(name="host", model=model, instruction=INSTRUCTION, include_contents="none",
                    output_schema=HostOut, tools=[])


async def opening(agent: LlmAgent, question: PublicQuestion, n: int, rounds: int) -> HostOut:
    request = {"round": n, "rounds": rounds, "final": n == rounds, "question": question.model_dump(mode="json")}
    return parse(await run_once(agent, json.dumps(request)), HostOut)
