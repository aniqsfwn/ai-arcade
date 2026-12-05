"""The host's lines, practice version: authored templates filled from the public question and, after the round has
locked, from its public result. Phase 7's host agent writes the opening lines from the public question; the lines
after a reveal stay authored here, chosen by what actually happened."""

from __future__ import annotations

import hashlib

from app.models import LETTERS, PublicQuestion

NAMES = {"rookie": "Pip", "professor": "Ada", "joker": "Ziggy"}


def _choose(options: list[str], seed: str) -> str:
    return options[int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(options)]


def opening(question: PublicQuestion, n: int, total: int, seed: str) -> dict:
    final = n == total
    if final:
        intro = f"It's the Final Showdown! Double points on this one. The category: {question.category}!"
    elif n == 1:
        intro = _choose([f"Welcome to Quiz Showdown! Round one, and we start with {question.category}!",
                         f"Lights up, let's play! Round one: {question.category}!"], seed)
    else:
        intro = _choose([f"Round {n}! The category is {question.category}.",
                         f"On to round {n}: {question.category}. Fingers ready!"], seed)
    countdown = _choose(["Clock's running! Lock in your answer.", "Twenty seconds, starting now!"], seed + "c")
    return {"intro": intro, "question": question.text, "countdown": countdown}


def reveal(question: PublicQuestion, result: dict, contestants: list[str], seed: str) -> str:
    letter = result["correct"]
    answer = f"The answer is {letter}: {question.options[LETTERS.index(letter)]}."
    you = result["outcome"].get("player")
    right = [NAMES.get(c, c) for c in contestants if result["outcome"].get(c) == "right"]
    if you == "right" and not right:
        lead = _choose(["You nailed it, and you're the only one!", "Only you got that one. Brilliant!"], seed)
    elif you == "right":
        lead = f"You got it, and so did {' and '.join(right)}!"
    elif you == "unanswered":
        lead = "Oh, the buzzer beat you on that one!"
    elif right:
        lead = f"Not this time for you, but {' and '.join(right)} got it!"
    else:
        lead = _choose(["A tricky one: nobody got it!", "Ooh, that one caught everybody out!"], seed)
    return f"{lead} {answer}"


def closing(you_won: bool, shared: bool) -> str:
    if you_won and shared:
        return "It's a tie at the top! You share the Quiz Showdown crown tonight!"
    if you_won:
        return "And tonight's Quiz Showdown champion is... you! Congratulations!"
    return "That's the show! Not your night tonight, but come back and take the crown!"
