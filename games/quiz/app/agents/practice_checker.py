"""The fact checker's practice model: it "knows" the bank's facts, so it answers a bank question correctly and calls
anything else unverifiable. It never sees the key; it finds the right option by the bank's text."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from app.models import LETTERS, PublicQuestion
from app.writer import BANK


class PracticeCheckerLlm(BaseLlm):
    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False
                                     ) -> AsyncGenerator[LlmResponse, None]:
        question = PublicQuestion.model_validate_json(
            "".join(p.text or "" for c in llm_request.contents for p in (c.parts or [])))
        bank = json.loads(BANK.read_text(encoding="utf-8"))["questions"]
        known = next((q for q in bank if q["text"] == question.text), None)
        if known and known["options"][0] in question.options:
            reply = {"verdict": "sound", "answer": LETTERS[question.options.index(known["options"][0])],
                     "confidence": 0.95, "issues": ""}
        else:
            reply = {"verdict": "unverifiable", "answer": "A", "confidence": 0.2, "issues": "not a known fact"}
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=json.dumps(reply))]))
