"""One real call to the contestant agent, timed in parts, in a fresh process (counted against the spending limit in
var/quiz/real-calls.jsonl). Measures where the time of the 43-second first call goes: how long importing
LiteLLM takes with and without LITELLM_LOCAL_MODEL_COST_MAP=True, and how long the first call itself takes.
Also records exactly what the contestant agent was sent, to show it is the public question and nothing else.

    .venv\Scripts\python tools\live\first_call.py remote|local      (from games/quiz)

Prints timings, the parsed reply and the request's shape; never a key or any .env value.
"""

import json
import os
import sys
import time
from pathlib import Path

mode = sys.argv[1] if len(sys.argv) > 1 else "local"
if mode == "local":
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
else:
    os.environ.pop("LITELLM_LOCAL_MODEL_COST_MAP", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

t0 = time.perf_counter()
import litellm  # noqa: E402, F401
t_litellm = time.perf_counter() - t0
t0 = time.perf_counter()
import google.adk.models.lite_llm  # noqa: E402, F401
t_wrapper = time.perf_counter() - t0
t0 = time.perf_counter()
import asyncio  # noqa: E402

from app.agents import contestant  # noqa: E402
from app.agents.models import live_model  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.models import PublicQuestion  # noqa: E402
t_app = time.perf_counter() - t0

model = live_model(get_settings(), "contestant")
seen = []
cls = type(model)
original = cls.generate_content_async


async def spy(self, llm_request, stream=False):  # noqa: ANN001, ANN201
    seen.append(llm_request)
    async for response in original(self, llm_request, stream):
        yield response

cls.generate_content_async = spy
agent = contestant.make_contestant_agent("rookie", model)
question = PublicQuestion(category="Nature", difficulty="easy", text="How many legs does a spider have?",
                          options=("Six", "Eight", "Ten", "Twelve"))
t0 = time.perf_counter()
try:
    reply = asyncio.run(contestant.answer(agent, question))
    outcome = reply.model_dump()
except ValueError as error:
    outcome = {"error": str(error)}
t_call = time.perf_counter() - t0
request = seen[0] if seen else None
sent = "".join(p.text or "" for c in request.contents for p in (c.parts or [])) if request else ""
print(json.dumps({
    "cost_map": mode, "import_litellm_s": round(t_litellm, 2), "import_adk_wrapper_s": round(t_wrapper, 2),
    "import_app_s": round(t_app, 2), "first_call_s": round(t_call, 2), "reply": outcome,
    "request": {"messages": len(request.contents) if request else 0, "user_message": sent,
                "tools": bool(request and (request.config.tools or request.tools_dict))},
}, indent=1))
