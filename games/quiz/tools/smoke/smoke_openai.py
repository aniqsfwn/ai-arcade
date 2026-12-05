"""Smoke test: one ADK LlmAgent on OpenAI through LiteLlm with a Pydantic output_schema. Prints usage, never the key."""
import asyncio, os, sys, time
from pathlib import Path
from dotenv import dotenv_values
from pydantic import BaseModel, Field
from typing import Literal
from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

env = dotenv_values(Path(sys.argv[1]))
key, model = env.get("OPENAI_API_KEY", ""), env.get("OPENAI_MODEL") or "gpt-6-luna"
print("key present:", bool(key), "model:", model)

class Pick(BaseModel):
    pick: Literal["A", "B", "C", "D"]
    line: str = Field(max_length=160)

agent = LlmAgent(name="rookie", model=LiteLlm(model=f"openai/{model}", api_key=key, timeout=30, max_tokens=120),
                 instruction="You are Rookie, a nervous, enthusiastic quiz contestant. Pick one option and say one short line.",
                 include_contents="none", output_schema=Pick)

async def main():
    ss = InMemorySessionService()
    r = Runner(agent=agent, app_name="quiz", session_service=ss)
    s = await ss.create_session(app_name="quiz", user_id="u")
    t0 = time.perf_counter()
    msg = types.Content(role="user", parts=[types.Part(text='{"question": "Which planet is known as the Red Planet?", "options": {"A": "Venus", "B": "Mars", "C": "Jupiter", "D": "Mercury"}}')])
    async for ev in r.run_async(user_id="u", session_id=s.id, new_message=msg):
        txt = ev.content.parts[0].text if ev.content and ev.content.parts else None
        print("EV", ev.author, repr(txt)[:200], ev.usage_metadata, getattr(ev, "model_version", None))
    print("latency", round(time.perf_counter() - t0, 2))

async def twice():
    for _ in range(2): await main()
asyncio.run(twice())
