"""What the page may see of a game. Built from an allow-list of fields.

Never included: the secret file, the seed, suspects' prompt knowledge, clue annotations (who a clue contradicts or
exposes), undiscovered clues and their places, or the raw case. A test scans every response for these.
"""

from __future__ import annotations

from app import rules
from app.case import data as D
from app.case.layout import load_layout

ACT_TITLES = {1: "Arrival", 2: "The household scatters", 3: "The storm breaks", 4: "Dawn approaches"}


def trust_band(trust: int) -> str:
    return "warm" if trust >= 60 else "cold" if trust < 30 else "neutral"


def npc_positions(state: dict) -> list[dict]:
    case = state["case"]
    act = str(state["act"])
    return [{"id": s["id"], "room": case["schedule"][s["id"]][act]} for s in case["suspects"]]


def journal_line(event: dict, names: dict, clue_titles: dict) -> str:
    kind = event["kind"]
    if kind == "arrival":
        return "You arrive at Hale House as the storm closes in."
    if kind == "interrogate":
        return f"Questioned {names.get(event['suspect'], 'someone')}."
    if kind == "search":
        found = ", ".join(clue_titles[c] for c in event.get("new_clues", []) if c in clue_titles)
        return f"Searched the {event['object'].replace('_', ' ')}." + (f" Found: {found}." if found else "")
    if kind == "files":
        return f"Searched the case files for \"{event['query']}\"."
    if kind == "evidence_shown":
        return f"Showed {clue_titles.get(event['clue'], 'evidence')} to {names.get(event['suspect'], 'someone')}."
    if kind == "act":
        return f"Act {event['act']}: {ACT_TITLES[event['act']]}."
    if kind == "power_failure":
        return "The storm cuts the power. The house falls into candlelight."
    if kind == "evidence_disposed":
        return "Somewhere below, a furnace door clangs shut."
    if kind == "gossip":
        return f"{names.get(event['owner'], 'Someone')} has heard what you showed the others."
    if kind == "volunteered":
        return f"{names.get(event['suspect'], 'Someone')} comes to you with something to confess."
    if kind == "hint":
        return "You consult your notes for a lead."
    if kind == "injection_attempt":
        return f"{names.get(event['suspect'], 'Someone')} looks at you as if you had lost your mind."
    if kind == "model_failed":
        return f"{names.get(event['suspect'], 'Someone')} would not answer."
    if kind.startswith("accusation"):
        return {"accusation_prepared": "You prepare to name the killer.",
                "accusation_confirmed": "You name the killer.",
                "accusation_withdrawn": "You hold back your accusation."}[kind]
    if kind == "verdict":
        return "The case is closed." if event.get("solved") else "The case remains open."
    return kind


def public_view(game_id: str, state: dict, pending_confirmation: dict | None = None) -> dict:
    layout = load_layout()
    case = state["case"]
    names = {s["id"]: s["name"] for s in case["suspects"]}
    found = state["clues_found"]
    clue_titles = {c: case["clues"][c]["title"] for c in found}
    clues = []
    for clue_id in found:
        clue = case["clues"][clue_id]
        source = clue.get("suspect") and names[clue["suspect"]] or (
            "the body" if clue.get("object") == "body" else
            layout.objects[clue["object"]]["name"] if clue.get("object") in layout.objects else "case files")
        clues.append({"id": clue_id, "kind": clue["kind"], "title": clue["title"], "text": clue["text"],
                      "confidence": clue["confidence"], "source": source,
                      "room": clue.get("room") if clue.get("discovery") == "search" else None,
                      "object": clue.get("object") if clue.get("discovery") == "search" else None})
    rooms = [{"id": r["id"], "name": r["name"], "floor": r["floor"],
              "locked": bool(case["locks"].get(r["id"]) and case["locks"][r["id"]] not in found)}
             for r in layout.rooms.values()]
    suspects = [{"id": s["id"], "name": s["name"], "role": s["role"], "age": s["age"], "pronoun": D.pronouns(s["id"])["he"],
                 "personality": s["personality"], "outfit": s["outfit"], "palette": s["palette"],
                 "mood": rules.mood_of(state["suspects"][s["id"]]),
                 "trust": trust_band(state["suspects"][s["id"]]["trust"])} for s in case["suspects"]]
    view = {
        "id": game_id,
        "status": state["status"],
        "difficulty": case["difficulty"],
        "clock": rules.clock_text(state["clock"]),
        "act": state["act"],
        "act_title": ACT_TITLES[state["act"]],
        "dawn": rules.is_dawn(state["clock"]),
        "power_out": state.get("power_out", False),
        "questions_left": state["questions_left"],
        "question_budget": case["question_budget"],
        "hints_used": state.get("hints_used", 0),
        "victim": {"name": case["victim"]["name"], "role": case["victim"]["role"]},
        "murder_room": case["murder_room"],
        "suspects": suspects,
        "weapons": case["weapons"],
        "rooms": rooms,
        "clues": clues,
        "documents": [doc["title"] for doc in rules.available_documents(state)],
        "world": state.get("world", {}),
        "board": state.get("board", {"pins": [], "links": [], "notes": []}),
        "npcs": npc_positions(state),
        "journal": [{"at": e["at"], "text": journal_line(e, names, clue_titles)} for e in state["history"][-60:]],
        "verdict": state.get("verdict"),
    }
    if pending_confirmation:
        view["confirm"] = pending_confirmation
    return view
