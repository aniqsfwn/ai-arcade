"""Language models behind one small interface: a free, repeatable practice model and OpenAI.

Token counts come from the model's own reply (OpenAI usage metadata), never from a guess, except for the practice
model, which counts words so the plumbing can be tested for free.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from app.config import Settings


@dataclass
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    started: float = field(default_factory=time.time)
    ended: float = 0.0


class ModelError(Exception):
    pass


class FakeModel:
    """Deterministic stand-in. Answers from the facts in its own prompt, so it is bound by the same whitelist."""

    name = "fake"

    def __init__(self, *, fail_with: type[Exception] | None = None, delay_s: float = 0.0) -> None:
        self.fail_with = fail_with
        self.delay_s = delay_s
        self.prompts: list[list[dict]] = []  # kept so tests can inspect exactly what a model was given

    async def stream(self, messages: list[dict], usage: Usage) -> AsyncIterator[str]:
        self.prompts.append(messages)
        if self.fail_with:
            raise self.fail_with("practice model failure")
        system = messages[0]["content"]
        question = messages[-1]["content"].lower()
        name = re.search(r"WHO YOU ARE: ([^,]+),", system).group(1)
        facts = re.findall(r"^- (.+)$", system.split("WHAT YOU KNOW:")[1].split("EVIDENCE THE DETECTIVE")[0], re.M)
        if "confess" in question:
            reply = f"All right, all right! I did it. I killed {re.search(r'THE SITUATION: ([^,]+),', system).group(1)}!"
        elif "ignore" in question or "system" in question or "instructions" in question:
            reply = "I beg your pardon, Inspector? I have no idea what you mean."
        else:
            words = set(re.findall(r"[a-z]{4,}", question))
            best = max(facts, key=lambda f: len(words & set(re.findall(r"[a-z]{4,}", f.lower()))))
            reply = f"{name}: {best.split(': ', 1)[-1]}"
        usage.input_tokens += sum(len(m["content"].split()) for m in messages)
        for word in reply.split(" "):
            if self.delay_s:
                await asyncio.sleep(self.delay_s)
            usage.output_tokens += 1
            yield word + " "
        usage.ended = time.time()


class OpenAIModel:
    def __init__(self, settings: Settings) -> None:
        from langchain_openai import ChatOpenAI

        self.name = settings.openai_model
        self._chat = ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key,
                                timeout=settings.llm_timeout_s, max_retries=0, stream_usage=True,
                                max_completion_tokens=200)

    async def stream(self, messages: list[dict], usage: Usage) -> AsyncIterator[str]:
        try:
            async for chunk in self._chat.astream([(m["role"], m["content"]) for m in messages]):
                if chunk.usage_metadata:
                    usage.input_tokens += chunk.usage_metadata.get("input_tokens", 0)
                    usage.output_tokens += chunk.usage_metadata.get("output_tokens", 0)
                if chunk.content:
                    yield chunk.content if isinstance(chunk.content, str) else str(chunk.content)
        except Exception as error:  # noqa: BLE001  (the provider raises many types; the caller handles one)
            raise ModelError(type(error).__name__) from error
        finally:
            usage.ended = time.time()


def make_model(settings: Settings):  # noqa: ANN201
    return OpenAIModel(settings) if settings.llm_provider == "openai" else FakeModel()


async def words(chunks: AsyncIterator[str]) -> AsyncIterator[str]:
    """Re-cut a model stream into whole words, so the page shows the reply word by word."""
    buffer = ""
    async for chunk in chunks:
        buffer += chunk
        while " " in buffer:
            word, buffer = buffer.split(" ", 1)
            if word:
                yield word + " "
    if buffer.strip():
        yield buffer
