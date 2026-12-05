"""The contestants' practice model: an ADK `BaseLlm` that answers with no network call. It knows nothing, so it makes
a seeded guess from the question it was sent (the same question gives the same guess). It records every request it
receives, so tests can check that a contestant was sent the public question and nothing else.

Like contestant.py it must not import the writer, the bank, the key store or scoring.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections.abc import AsyncGenerator
from typing import ClassVar

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from app.contestants import LOCK_LINES, _practice_guess
from app.models import PublicQuestion

_NAME = re.compile(r'internal name is "([a-z]+)"')


class PracticeContestantLlm(BaseLlm):
    requests: ClassVar[list[LlmRequest]] = []

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False
                                     ) -> AsyncGenerator[LlmResponse, None]:
        PracticeContestantLlm.requests.append(llm_request)
        text = "".join(p.text or "" for c in llm_request.contents for p in (c.parts or []))
        question = PublicQuestion.model_validate_json(text)
        found = _NAME.search(str(llm_request.config.system_instruction or ""))
        who = found.group(1) if found else "contestant"
        rng = random.Random(int.from_bytes(hashlib.sha256(f"{who}:{text}".encode()).digest()[:8], "big"))
        pick, second, confidence = _practice_guess(question, rng)
        lines = LOCK_LINES.get(who, {"sure": ["Locked in."], "unsure": ["Locked in."]})
        line = rng.choice(lines["sure" if confidence >= 0.6 else "unsure"])
        reply = json.dumps({"pick": pick, "second": second, "confidence": confidence, "line": line})
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=reply)]),
                          usage_metadata=types.GenerateContentResponseUsageMetadata(
                              prompt_token_count=len(text) // 4, candidates_token_count=len(reply) // 4))
