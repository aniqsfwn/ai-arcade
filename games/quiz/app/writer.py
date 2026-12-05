"""The practice question writer: picks a game's questions from the fixed bank, shuffles each question's options and
splits every question into the public question (text, options, category, difficulty) and the key (the correct
letter and the explanation).

This is the only module that reads the bank. The caller hands the keys straight to the secret store and keeps only
the public questions. Phase 7 replaces this with the ADK question writer, which returns the same two parts.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from pathlib import Path

from app.models import LETTERS, PublicQuestion

BANK = Path(__file__).resolve().parent / "data" / "bank.json"
_ORDER = {"easy": 0, "medium": 1, "hard": 2}


@dataclass(frozen=True)
class Written:
    public: PublicQuestion
    letter: str          # the key: never leaves this object except into the secret store
    explanation: str


def _rng(game_id: str, salt: str) -> random.Random:
    return random.Random(int.from_bytes(hashlib.sha256(f"{game_id}:{salt}".encode()).digest()[:8], "big"))


def bank_questions(game_id: str, rounds: int) -> list[dict]:
    """The game's questions from the bank (the correct option first), easiest first, seeded by the game ID."""
    bank = json.loads(BANK.read_text(encoding="utf-8"))["questions"]
    if rounds > len(bank):
        raise ValueError("not enough questions in the bank")
    chosen = _rng(game_id, "pick").sample(bank, rounds)
    chosen.sort(key=lambda q: _ORDER[q["difficulty"]])
    return chosen


def shuffle_and_split(category: str, difficulty: str, text: str, options: list[str], correct: int, explanation: str,
                      game_id: str, n: int) -> Written:
    """Shuffles the options (seeded by game and round, so the key's letter is spread evenly whatever letter the writer
    favoured) and splits the question into its public part and its key."""
    order = list(range(4))
    _rng(game_id, f"shuffle:{n}").shuffle(order)
    shuffled = tuple(options[i] for i in order)
    letter = LETTERS[order.index(correct)]
    public = PublicQuestion(category=category, difficulty=difficulty, text=text, options=shuffled)
    return Written(public=public, letter=letter, explanation=explanation)


def write_game(game_id: str, rounds: int) -> list[Written]:
    """The whole game from the bank in one call (tools and tests; the service goes through the writer agent)."""
    return [shuffle_and_split(q["category"], q["difficulty"], q["text"], q["options"], 0, q["explanation"], game_id, n)
            for n, q in enumerate(bank_questions(game_id, rounds), start=1)]
