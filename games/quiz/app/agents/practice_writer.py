"""The question writer's practice model: takes the game's questions from the fixed bank (app/data/bank.json, through
app.writer), with the correct option first and answer "A"; Python then shuffles them like any writer's reply."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from app.writer import bank_questions


class PracticeWriterLlm(BaseLlm):
    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False
                                     ) -> AsyncGenerator[LlmResponse, None]:
        request = json.loads("".join(p.text or "" for c in llm_request.contents for p in (c.parts or [])))
        chosen = bank_questions(request["game"], request["rounds"])
        spare = [q for q in bank_questions(request["game"] + ":spare", 12) if q not in chosen]
        item = next(q for q in [chosen[request["round"] - 1], *spare] if q["text"] not in request["avoid"])
        reply = json.dumps({"category": item["category"], "difficulty": item["difficulty"], "question": item["text"],
                            "options": item["options"], "answer": "A", "explanation": item["explanation"]})
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=reply)]))
