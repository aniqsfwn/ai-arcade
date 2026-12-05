"""The JSON each agent must reply with. Python validates every reply against these before using it."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Letter = Literal["A", "B", "C", "D"]


class WriterOut(BaseModel):
    """A question as the writer proposes it; `answer` is the letter of the correct option in `options`."""

    model_config = ConfigDict(extra="forbid")

    category: str = Field(max_length=40)
    difficulty: Literal["easy", "medium", "hard"]
    question: str = Field(min_length=8, max_length=300)
    options: list[str] = Field(min_length=4, max_length=4)
    answer: Letter
    explanation: str = Field(min_length=8, max_length=400)


class CheckerOut(BaseModel):
    """The fact checker's verdict and its own, independent answer (it never sees the writer's)."""

    model_config = ConfigDict(extra="forbid")

    verdict: Literal["sound", "ambiguous", "unverifiable", "wrong_premise"]
    answer: Letter
    confidence: float = Field(ge=0, le=1)
    issues: str = Field(default="", max_length=300)


class HostOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intro: str = Field(max_length=200)
    question: str = Field(max_length=320)
    countdown: str = Field(max_length=120)


class ContestantOut(BaseModel):
    """A contestant's honest answer from the public question alone; the personality is applied afterwards."""

    model_config = ConfigDict(extra="forbid")

    pick: Letter
    second: Letter
    confidence: float = Field(ge=0, le=1)
    line: str = Field(default="", max_length=120)
