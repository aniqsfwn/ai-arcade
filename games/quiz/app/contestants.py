"""The AI contestants' answers, practice version: a contestant sees the public question and nothing else.

The practice "model" has no knowledge: it makes a seeded guess (a pick, a second choice, a confidence) from the
public question alone, so in practice games the contestants are right about one time in four. The personality
profile then changes the pick the way the character would (the Rookie second-guesses himself and panics on hard
questions) and sets how long the contestant thinks before locking in. Phase 7 puts the ADK contestant agents in place
of the guess; the profiles stay.

This module must not import the writer, the secret store or scoring, must not open files or databases, and receives
only a `PublicQuestion` (which has no key field). Tests fail if any of that changes.
"""

from __future__ import annotations

import hashlib
import random
import re

from app.models import LETTERS, PublicQuestion

LOCK_LINES = {
    "rookie": {"sure": ["Ooh, I know this one! Locking it in!", "Gut says yes. Final answer!"],
               "unsure": ["Um... okay, going with my gut. I think?", "Eeny, meeny... no wait. That one!"]},
    "professor": {"sure": ["Elementary.", "Quite certain."], "unsure": ["Hmm. On balance, that one."]},
    "joker": {"sure": ["Easy peasy!", "Watch and learn!"], "unsure": ["Living dangerously!", "Spin the wheel!"]},
}


def _rng(seed: str) -> random.Random:
    return random.Random(int.from_bytes(hashlib.sha256(seed.encode()).digest()[:8], "big"))


def _practice_guess(question: PublicQuestion, rng: random.Random) -> tuple[str, str, float]:
    """The practice model's honest answer: no knowledge, so a seeded guess and a middling confidence."""
    pick = rng.choice(LETTERS)
    second = rng.choice([x for x in LETTERS if x != pick])
    confidence = round(rng.uniform(0.3, 0.9), 2)
    return pick, second, confidence


def decide(question: PublicQuestion, contestant: str, profile: dict, seed: str) -> dict:
    """The practice path in one call: the practice guess, then the personality (tests and tools use this; the
    service goes through the contestant agent, whose answer feeds `apply_personality`)."""
    if not isinstance(question, PublicQuestion):
        raise TypeError("contestants receive the public question only")
    rng = _rng(seed)
    pick, second, confidence = _practice_guess(question, rng)
    return apply_personality({"pick": pick, "second": second, "confidence": confidence}, question, contestant,
                             profile, seed)


def apply_personality(answer: dict, question: PublicQuestion, contestant: str, profile: dict, seed: str) -> dict:
    """The contestant's final pick for one round and when they lock it in (seconds after the question opens), from
    the model's own answer {pick, second, confidence[, line]}. seed: made from the game ID, the round and the
    contestant, so a replayed game gives the same result."""
    if not isinstance(question, PublicQuestion):
        raise TypeError("contestants receive the public question only")
    rng = _rng(seed + ":profile")
    pick, second, confidence = answer["pick"], answer["second"], float(answer["confidence"])
    difficulty = question.difficulty
    if contestant == "rookie":
        if confidence < profile["second_guess_below"] and rng.random() < profile["second_guess"]:
            pick = second
        if difficulty == "hard" and rng.random() < profile["panic_on_hard"]:
            pick = rng.choice([x for x in LETTERS if x != pick])
    elif contestant == "professor":
        if confidence < profile["overthink_below"] and rng.random() < profile["overthink"][difficulty]:
            pick = second
    elif contestant == "joker":
        if rng.random() < profile["wildcard"][difficulty]:
            pick = rng.choice([x for x in LETTERS if x != pick])
    low, high = profile["think_s"]
    think = low + (high - low) * (1.0 - confidence if contestant == "professor" else rng.random())
    lines = LOCK_LINES.get(contestant, {"sure": ["Locked in."], "unsure": ["Locked in."]})
    own = answer.get("line") or ""
    # A stock line can contain an option's word by accident ("That one!" when an option is "One"), so the stock
    # lines are filtered by the same rule as the model's own line.
    stock = [text for text in lines["sure" if confidence >= 0.6 else "unsure"] if not gives_away(text, question)]
    line = own if own and not gives_away(own, question) else rng.choice(stock or ["Locked in."])
    return {"pick": pick, "confidence": confidence, "think_s": round(think, 2), "line": line}


def gives_away(line: str, question: PublicQuestion) -> bool:
    """True if a lock-in line names one of the options or a letter as a choice. The page shows the line as soon as
    the contestant locks in, before the reveal, so it must not tell anyone what they picked."""
    text = f" {line.lower()} "
    for option in question.options:
        words = option.lower().strip()
        if len(words) <= 2:
            if re.search(rf"(?<![a-z0-9]){re.escape(words)}(?![a-z0-9])", text) and not words.isalpha():
                return True
        elif words in text or words.removeprefix("the ") in text:
            return True
    return bool(re.search(r"\b(?:option|answer|letter|pick|going with|it'?s)\s*[abcd]\b|(?<![a-z])[abcd][!.]", text))
