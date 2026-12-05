"""What the page may see of a round. The player sees their own entries and every agent's public output; nothing
internal (prompts, raw model replies, the internal secret, other players) is ever in a view."""

from __future__ import annotations

import json
import sqlite3

from app import rules
from app.crew import CAST
from app.store import FINISHED

STAGES = ("queued", "inspecting_pantry", "creating_recipe", "reviewing_nutrition", "validating_allergies", "cooking",
          "judging", "redo_required", "served", "refused", "failed")


def public_view(row: sqlite3.Row, events: list[dict]) -> dict:
    status = row["status"]
    redos = sum(1 for e in events if e["kind"] == "redo")
    finished = status in FINISHED
    return {
        "id": row["id"],
        "status": status,
        "stage": row["stage"],
        "created_at": row["created_at"],
        "submitted_at": row["submitted_at"],
        "finished_at": row["finished_at"],
        "attempts": row["attempts"],
        "redos_used": redos,
        "redos_left": max(0, rules.MAX_REDOS - redos),
        "draft": json.loads(row["draft"] or "{}"),
        "request": json.loads(row["request"]) if row["request"] else None,
        "events": events,
        "outcome": status if finished and status != "failed" else None,
        "final_score": row["final_score"] if finished else None,
        "points": rules.leaderboard_points(status, row["final_score"]) if finished else 0,
        "error": row["error"] if status == "failed" else None,
    }


def summary(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "status": row["status"], "stage": row["stage"], "created_at": row["created_at"],
            "final_score": row["final_score"], "redos": row["redos"]}


def rules_view() -> dict:
    return {"pass_score": rules.PASS_SCORE, "max_score": rules.MAX_SCORE, "max_redos": rules.MAX_REDOS,
            "min_ingredients": rules.MIN_INGREDIENTS, "max_ingredients": rules.MAX_INGREDIENTS,
            "max_allergies": rules.MAX_ALLERGIES, "stages": list(STAGES),
            "cast": {key: {"name": member["name"], "role": member["role"]} for key, member in CAST.items()}}
