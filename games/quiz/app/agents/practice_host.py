"""The host's practice model: the authored opening lines of app.host, as the host agent's JSON reply."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from app import host as authored
from app.models import PublicQuestion


class PracticeHostLlm(BaseLlm):
    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False
                                     ) -> AsyncGenerator[LlmResponse, None]:
        request = json.loads("".join(p.text or "" for c in llm_request.contents for p in (c.parts or [])))
        question = PublicQuestion.model_validate(request["question"])
        lines = authored.opening(question, request["round"], request["rounds"], f"{question.text}:{request['round']}")
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=json.dumps(lines))]))
