"""Runs one agent once, in a fresh in-memory session that is thrown away afterwards, and validates its reply."""

from __future__ import annotations

import json
import re
from typing import TypeVar

from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


async def run_once(agent: LlmAgent, text: str) -> str:
    """The agent's final reply to one message. The session (and with it any history) exists only for this call."""
    sessions = InMemorySessionService()
    runner = Runner(agent=agent, app_name="quiz_showdown", session_service=sessions)
    session = await sessions.create_session(app_name="quiz_showdown", user_id="quiz")
    reply = ""
    message = types.Content(role="user", parts=[types.Part(text=text)])
    async for event in runner.run_async(user_id="quiz", session_id=session.id, new_message=message):
        if event.author == agent.name and event.content and event.content.parts:
            reply = "".join(part.text or "" for part in event.content.parts) or reply
    await sessions.delete_session(app_name="quiz_showdown", user_id="quiz", session_id=session.id)
    return reply


def parse(text: str, schema: type[T]) -> T:
    """The reply as the schema's type; raises ValueError if it is not valid JSON of that shape."""
    cleaned = _FENCE.sub("", text.strip())
    try:
        return schema.model_validate(json.loads(cleaned))
    except (json.JSONDecodeError, ValueError) as error:
        raise ValueError(f"invalid {schema.__name__} reply") from error
