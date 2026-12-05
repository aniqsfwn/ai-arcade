"""What the page may see of a game, at a given moment of the server's clock.

Before a round is locked: no correct letter, no explanation, no contestant's pick (only whether and when each has
locked in). The question's text and options appear only once the answering time has started. Every view carries
`server_now`, so the page's countdown follows the server's clock."""

from __future__ import annotations

from app.config import Settings
from app.flow import contestant_submitted, current_round
from app.profiles import PROFILES


def _phase(rnd: dict, now: float) -> str:
    if rnd["status"] == "ready":
        return "ready"
    if rnd["status"] == "locked":
        return "locked"
    return "intro" if now < rnd["opens_at"] else "answering"


def _round_view(state: dict, rnd: dict, now: float, settings: Settings) -> dict:
    phase = _phase(rnd, now)
    out: dict = {"n": rnd["n"], "final": rnd["final"], "phase": phase}
    if phase == "ready":
        return out
    q = rnd["question"]
    out.update({"category": q["category"], "difficulty": q["difficulty"], "opens_at": rnd["opens_at"],
                "closes_at": rnd["closes_at"], "host": {"intro": rnd["host"]["intro"]}})
    if phase in ("answering", "locked"):
        out["question"] = {"text": q["text"], "options": list(q["options"])}
        out["host"].update({"question": rnd["host"]["question"], "countdown": rnd["host"]["countdown"]})
    out["you"] = {"option": rnd["player"]["option"]} if rnd["player"] else None
    out["contestants"] = {}
    for c in state["contestants"]:
        done = contestant_submitted(rnd, c, now, settings)
        out["contestants"][c] = {"submitted": done, "line": rnd["contestants"][c]["line"] if done else None}
    if phase == "locked":
        result = rnd["result"]
        out["result"] = {"correct": result["correct"], "explanation": result["explanation"],
                         "picks": result["picks"], "outcome": result["outcome"], "points": result["points"]}
        out["host"]["reveal"] = rnd["host"]["reveal"]
    return out


def public_view(state: dict, now: float, settings: Settings) -> dict:
    current = current_round(state)
    return {
        "id": state["id"], "status": state["status"], "server_now": now,
        "rounds_total": len(state["rounds"]), "round_seconds": settings.quiz_round_seconds,
        "intro_seconds": settings.quiz_intro_seconds,
        "current": current["n"] if current else len(state["rounds"]),
        "contestants": [{"id": c, "name": PROFILES[c]["name"], "role": PROFILES[c]["role"]}
                        for c in state["contestants"]],
        "rounds": [_round_view(state, r, now, settings) for r in state["rounds"]],
        "scores": state["scores"],
        "winner": state["winner"], "closing": state["closing"],
        # while the agents write the questions: how many rounds are ready (honest progress for the opening show)
        "prepared": state.get("prepared", len(state["rounds"])),
    }
