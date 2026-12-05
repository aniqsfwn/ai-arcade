"""The only code that reads the killer and the weapon.

The secret file never enters a prompt, the game state, a log line or a response. A suspect's confession is just
words from the language model; it cannot reach this function. Guilt is decided here, by comparing the player's
accusation with the secret file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from app.secret_store import secret_path


@dataclass(frozen=True)
class Verdict:
    solved: bool
    suspect_correct: bool
    weapon_correct: bool


def _read_secret(game_id: str) -> dict:
    return json.loads(secret_path(game_id).read_text(encoding="utf-8"))


def judge_accusation(game_id: str, suspect_id: str, weapon_id: str) -> Verdict:
    secret = _read_secret(game_id)
    suspect_ok = suspect_id == secret["killer"]
    weapon_ok = weapon_id == secret["weapon"]
    return Verdict(solved=suspect_ok and weapon_ok, suspect_correct=suspect_ok, weapon_correct=weapon_ok)
