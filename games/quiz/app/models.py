"""The public question and the request bodies.

`PublicQuestion` is the only form in which a question travels beyond the writer: it has no field for the key, the
correct letter or the explanation, and refuses any extra field. The contestants and the host receive this type and
nothing else.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

LETTERS = ("A", "B", "C", "D")


class PublicQuestion(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category: str = Field(max_length=40)
    difficulty: str = Field(pattern="^(easy|medium|hard)$")
    text: str = Field(max_length=300)
    options: tuple[str, str, str, str]


class NewGameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OpenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    round: int = Field(ge=1, le=20)


class AnswerIn(BaseModel):
    """The player's one final answer. Nothing about time, score or correctness is accepted from the page."""

    model_config = ConfigDict(extra="forbid")

    round: int = Field(ge=1, le=20)
    option: str = Field(pattern="^[ABCD]$")
    nonce: str = Field(pattern="^[A-Za-z0-9_-]{8,64}$")
