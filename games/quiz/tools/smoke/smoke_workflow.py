"""Smoke test: ADK 2.16 Workflow fan-out to five LlmAgents and a JoinNode, with a recording fake model."""
import asyncio, json, time
from typing import AsyncGenerator
from google.adk import Event, Workflow
from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.workflow import JoinNode
from google.genai import types

SEEN = {}

class Fake(BaseLlm):
    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> AsyncGenerator[LlmResponse, None]:
        name = llm_request.config.system_instruction if llm_request.config else None
        texts = [p.text for c in llm_request.contents for p in (c.parts or []) if p.text]
        SEEN.setdefault(str(name)[:20], []).append({"t": time.perf_counter(), "contents": texts})
        await asyncio.sleep(0.5)
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text='{"pick": "B"}')]),
                          usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=11, candidates_token_count=3))

fake = Fake(model="fake")
def agent(n):
    return LlmAgent(name=n, model=fake, instruction=f"I am {n}", include_contents="none")

def present(node_input):
    return Event(output=json.dumps({"q": "What?", "options": {"A": "a", "B": "b", "C": "c", "D": "d"}}))

panel = [agent(n) for n in ("fact_checker", "host", "rookie", "professor", "joker")]
join = JoinNode(name="join")
def collect(node_input: dict):
    return Event(output=node_input)

wf = Workflow(name="panel", edges=[("START", present, tuple(panel), join, collect)])

async def main():
    ss = InMemorySessionService()
    r = Runner(agent=wf, app_name="quiz", session_service=ss)
    s = await ss.create_session(app_name="quiz", user_id="u")
    t0 = time.perf_counter()
    final = None
    async for ev in r.run_async(user_id="u", session_id=s.id, new_message=types.Content(role="user", parts=[types.Part(text="SECRET-WRITER-TEXT key=C")])):
        out = getattr(ev, "output", None)
        print("EV", ev.author, type(out).__name__, (str(out)[:120] if out is not None else None), ev.usage_metadata.prompt_token_count if ev.usage_metadata else "")
        if out is not None: final = out
    print("elapsed", round(time.perf_counter() - t0, 2))
    print("FINAL", final)
    for k, v in SEEN.items(): print("SEEN", k, v)

asyncio.run(main())
