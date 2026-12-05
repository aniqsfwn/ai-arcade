"""The rules of Fridge Wars. Plain Python: no model output can change any value or decision in this file.

The models write words (a pantry report, a recipe, a review, a critique). This module decides the outcomes.
"""

from __future__ import annotations

from typing import Literal

PASS_SCORE = 7          # the critic's score (0 to 10) must reach this for the dish to be served
MIN_SCORE = 0
MAX_SCORE = 10
MAX_REDOS = 2           # after the first attempt the chef may cook again at most twice
MAX_ATTEMPTS = MAX_REDOS + 1

MIN_INGREDIENTS = 1
MAX_INGREDIENTS = 12
MAX_ALLERGIES = 10

Decision = Literal["serve", "redo", "refuse"]


class RuleError(Exception):
    """A request the rules refuse. The message is safe to show the player."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message, self.status = message, status


def clamp_score(raw: object) -> int:
    """The critic's score as an integer in 0..10. Anything that is not a number counts as 0."""
    try:
        value = round(float(raw))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return MIN_SCORE
    return max(MIN_SCORE, min(MAX_SCORE, value))


def decide(*, dish_is_safe: bool, rules_kept: bool, score: int | None, redos_used: int) -> Decision:
    """Serve only a safe dish that kept the kitchen rules and reached the pass mark; otherwise redo while redos
    remain; otherwise refuse. An unsafe dish is never served, whatever its score."""
    passed = dish_is_safe and rules_kept and score is not None and score >= PASS_SCORE
    if passed:
        return "serve"
    if redos_used < MAX_REDOS:
        return "redo"
    return "refuse"


def leaderboard_points(outcome: str, score: int | None) -> int:
    """Points this round adds to the player's board total: the critic's score for a served dish, else nothing."""
    return clamp_score(score) if outcome == "served" and score is not None else 0
