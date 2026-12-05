"""The only code that reads the answer keys, and the only code that decides points.

A round is scored once, after it has locked: the picks of the player and of every contestant are compared with the
key, and the points come from `scoring.json`. Nothing the page sends about correctness or score is used anywhere.
After scoring, the correct letter and the explanation become part of the round's public result (the reveal).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from app.secret_store import key_file

RULES = json.loads((Path(__file__).resolve().parent / "scoring.json").read_text(encoding="utf-8"))


def _read_key(data_dir: str, game_id: str, round_n: int) -> tuple[str, str]:
    db = sqlite3.connect(key_file(data_dir))
    try:
        row = db.execute("SELECT letter, explanation FROM keys WHERE game_id = ? AND round = ?",
                         (game_id, round_n)).fetchone()
    finally:
        db.close()
    if row is None:
        raise LookupError("no key for this round")
    return row[0], row[1]


def score_round(data_dir: str, game_id: str, round_n: int, picks: dict[str, str | None], final: bool) -> dict:
    """picks: participant id ('player' or a contestant id) to the letter picked, or None for no answer.
    Returns {"correct", "explanation", "outcome": {id: right|wrong|unanswered}, "points": {id: points}}."""
    letter, explanation = _read_key(data_dir, game_id, round_n)
    factor = RULES["final_multiplier"] if final else 1
    outcome, points = {}, {}
    for who, pick in picks.items():
        if pick is None:
            outcome[who], points[who] = "unanswered", RULES["unanswered"] * factor
        elif pick == letter:
            outcome[who], points[who] = "right", RULES["correct"] * factor
        else:
            outcome[who], points[who] = "wrong", RULES["wrong"] * factor
    return {"correct": letter, "explanation": explanation, "outcome": outcome, "points": points}


def winner(scores: dict[str, dict]) -> list[str]:
    """The highest total wins; a tie goes to more correct answers; a tie after that is shared."""
    best = max((s["points"], s["correct"]) for s in scores.values())
    return sorted(who for who, s in scores.items() if (s["points"], s["correct"]) == best)
