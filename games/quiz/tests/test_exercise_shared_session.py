"""The brief's exercise (section 3.3): give a contestant the writer's session, show how the answer leaks, then undo it.

The first test builds the leak on purpose: the writer and a contestant run in ONE shared ADK session, and the
contestant is an ordinary agent that reads the session's history (ADK's default). The writer's reply, answer key and
explanation included, is then part of what the contestant's model is sent. The second test is the undo, as shipped:
`app.agents.contestant` gives each contestant its own fresh session for every call (`run.run_once`) and an agent that
reads no history (`include_contents="none"`), so its model is sent the public question and nothing else.
"""

from __future__ import annotations

import asyncio
import json
from typing import ClassVar

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.agents import contestant, question_writer
from app.agents.practice_writer import PracticeWriterLlm
from app.agents.schemas import ContestantOut
from app.models import PublicQuestion


class RecordingContestantLlm(BaseLlm):
    """A contestant model that keeps everything it is sent (as text) and always answers A."""

    seen: ClassVar[list[str]] = []

    async def generate_content_async(self, llm_request, stream: bool = False):  # noqa: ANN001, ANN201
        RecordingContestantLlm.seen.append(
            "".join(p.text or "" for c in llm_request.contents for p in (c.parts or [])))
        reply = {"pick": "A", "second": "B", "confidence": 0.5, "line": "Locked in."}
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=json.dumps(reply))]))


async def say(runner: Runner, session_id: str, text: str, author: str) -> str:
    reply = ""
    message = types.Content(role="user", parts=[types.Part(text=text)])
    async for event in runner.run_async(user_id="quiz", session_id=session_id, new_message=message):
        if event.author == author and event.content and event.content.parts:
            reply = "".join(p.text or "" for p in event.content.parts) or reply
    return reply


def test_a_contestant_given_the_writers_session_sees_the_answer_key():
    RecordingContestantLlm.seen.clear()

    async def leak() -> dict:
        sessions = InMemorySessionService()
        session = await sessions.create_session(app_name="quiz_showdown", user_id="quiz")
        writer = question_writer.make_writer_agent(PracticeWriterLlm(model="practice-writer"))
        request = {"game": "exercise-game-01", "round": 1, "rounds": 5, "category": "Science", "difficulty": "easy", "avoid": []}
        written = json.loads(await say(Runner(agent=writer, app_name="quiz_showdown", session_service=sessions),
                                       session.id, json.dumps(request), "question_writer"))
        # the mistake: an ordinary agent (it reads the session's history) on the writer's own session
        leaky = LlmAgent(name="rookie", model=RecordingContestantLlm(model="recording"), output_schema=ContestantOut,
                         instruction="Answer the multiple-choice question.")
        public = {"text": written["question"], "options": written["options"]}
        await say(Runner(agent=leaky, app_name="quiz_showdown", session_service=sessions), session.id,
                  json.dumps(public), "rookie")
        return written

    written = asyncio.run(leak())
    sent = RecordingContestantLlm.seen[-1]
    assert written["explanation"] in sent                      # the key's explanation reached the contestant
    assert f'"answer": "{written["answer"]}"' in sent or f'"answer":"{written["answer"]}"' in sent  # and the letter


def test_the_shipped_contestant_has_its_own_session_and_sees_only_the_public_question():
    RecordingContestantLlm.seen.clear()
    question = PublicQuestion(category="Science", difficulty="easy", text="How many legs does a spider have?",
                              options=("Six", "Eight", "Ten", "Twelve"))
    agent = contestant.make_contestant_agent("rookie", RecordingContestantLlm(model="recording"))
    assert agent.include_contents == "none" and not agent.tools
    for _ in range(2):  # two calls: neither carries anything from the other
        asyncio.run(contestant.answer(agent, question))
    assert RecordingContestantLlm.seen == [question.model_dump_json()] * 2
