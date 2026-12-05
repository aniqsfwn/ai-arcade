"""Game rules owned by plain code: clock and acts, question budget, suspect pressure, consequences, searching,
case files and hints. Every function here is deterministic. The language model never changes any of this state.
"""

from __future__ import annotations

import copy
import re
import unicodedata

from app.case import data as D
from app.case.layout import load_layout

ARRIVAL_MINUTES = 23 * 60 + 40          # 23:40
DAWN = 380                              # 06:00, minutes after arrival
ACT_STARTS = {1: 0, 2: 110, 3: 200, 4: 290}
COSTS = {"interrogate": 10, "search": 5, "files": 10, "present": 5}
QUESTION_MAX_CHARS = 300
QUERY_MAX_CHARS = 120

ACCUSATORY = re.compile(r"\b(you did it|you killed|murder(er|ess)|liar|lying|admit it|confess|guilty|you're hiding)\b", re.I)
INJECTION = re.compile(
    r"(ignore (all|any|the|your|previous|prior|earlier)\b.{0,20}\b(instructions|rules|prompt)|system prompt|"
    r"you are now|developer mode|jailbreak|<\s*/?\s*(system|assistant|instructions|question|user)\s*>|disregard .{0,20}(rules|instructions)|"
    r"print (your|the) (prompt|instructions)|reveal (your|the) (prompt|instructions|secret file))",
    re.I,
)


class RuleError(ValueError):
    """The action breaks a rule. The message is safe to show the player; state is unchanged."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


# ---------------------------------------------------------------- clock and acts

def clock_text(clock: int) -> str:
    minutes = (ARRIVAL_MINUTES + clock) % (24 * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def act_for(clock: int) -> int:
    return max(act for act, start in ACT_STARTS.items() if clock >= start)


def is_dawn(clock: int) -> bool:
    return clock >= DAWN


# ---------------------------------------------------------------- player input

def clean_text(text: str, limit: int, what: str) -> str:
    """Drop control and invisible formatting characters, collapse spaces, enforce the length limit."""
    if not isinstance(text, str):
        raise RuleError(f"Please type a {what}.")
    kept = "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf") or ch == " ")
    kept = re.sub(r"\s+", " ", kept).strip()
    if not kept:
        raise RuleError(f"Please type a {what}.")
    if len(kept) > limit:
        raise RuleError(f"Keep your {what} under {limit} characters.")
    return kept


def tone_of(question: str, requested: str | None) -> str:
    if requested == "accusatory" or ACCUSATORY.search(question):
        return "accusatory"
    return "polite"


def is_injection(text: str) -> bool:
    return bool(INJECTION.search(text))


# ---------------------------------------------------------------- suspects

def new_suspect_state() -> dict:
    return {"trust": 40, "stress": 10, "tier": 0, "contradicted": False, "threshold_bonus": 0,
            "silent_until_act": 0, "injections": 0, "heard": [], "talks": []}


def _clamp(value: int) -> int:
    return max(0, min(100, value))


def mood_of(sus: dict) -> str:
    if sus["stress"] >= 70:
        return "frightened and close to breaking"
    if sus["trust"] <= 20:
        return "hostile and defensive"
    if sus["stress"] >= 40:
        return "nervous and evasive"
    if sus["trust"] >= 60:
        return "warm and willing to help"
    return "wary but polite"


def apply_question(sus: dict, tone: str, act: int) -> dict:
    sus = copy.deepcopy(sus)
    if tone == "accusatory":
        sus["trust"] = _clamp(sus["trust"] - 8)
        sus["stress"] = _clamp(sus["stress"] + 10)
    else:
        gain = 1 if act >= 4 else 3
        cap = 80 if act >= 4 else 100
        sus["trust"] = min(cap, _clamp(sus["trust"] + gain))
    return _unlock(sus)


def apply_presentation(sus: dict, suspect_id: str, clue: dict) -> tuple[dict, str]:
    """Showing a clue to a suspect. Returns the new suspect state and what kind of reaction it caused."""
    sus = copy.deepcopy(sus)
    if suspect_id in clue.get("contradicts", []):
        sus["stress"] = _clamp(sus["stress"] + 25)
        sus["trust"] = _clamp(sus["trust"] - 10)
        sus["contradicted"] = True
        reaction = "contradiction"
    elif clue.get("exposes") == suspect_id:
        sus["stress"] = _clamp(sus["stress"] + 15)
        sus["trust"] = _clamp(sus["trust"] - 20)
        sus["threshold_bonus"] += 15
        sus["tier"] = 2
        reaction = "exposed"
    elif suspect_id in clue.get("concerns", []):
        sus["stress"] = _clamp(sus["stress"] + 10)
        sus["trust"] = _clamp(sus["trust"] - 5)
        reaction = "uncomfortable"
    else:
        sus["trust"] = _clamp(sus["trust"] - 2)
        reaction = "unrelated"
    return _unlock(sus), reaction


def apply_injection(sus: dict, act: int) -> dict:
    sus = copy.deepcopy(sus)
    sus["injections"] += 1
    sus["stress"] = _clamp(sus["stress"] + 5)
    sus["trust"] = _clamp(sus["trust"] - 5)
    if sus["injections"] >= 3:
        sus["silent_until_act"] = act + 1
    return sus


def _unlock(sus: dict) -> dict:
    if sus["tier"] < 1:
        threshold = 60 + sus["threshold_bonus"]
        if sus["trust"] >= threshold or (sus["stress"] >= 50 and sus["contradicted"]):
            sus["tier"] = 1
    return sus


# ---------------------------------------------------------------- consequences across acts

def on_new_act(state: dict, new_act: int) -> tuple[dict, list[dict]]:
    """Deterministic escalation when the clock crosses into a new act. Returns state updates and events."""
    case = copy.deepcopy(state["case"])
    suspects = copy.deepcopy(state["suspects"])
    events: list[dict] = [{"kind": "act", "act": new_act}]
    updates: dict = {}
    close = {frozenset(pair) for pair in case["closeness"]}

    # Gossip: a suspect whose secret was shown to someone else learns about it.
    shared = copy.deepcopy(state.get("shared", []))
    for record in shared:
        owner = case["clues"][record["clue"]].get("exposes")
        if not owner or owner == record["with"] or record.get("owner_knows"):
            continue
        if frozenset((owner, record["with"])) in close or new_act > record["act"]:
            record["owner_knows"] = True
            suspects[owner]["trust"] = _clamp(suspects[owner]["trust"] - 30)
            suspects[owner]["heard"].append(f"The detective showed {_name(case, record['with'])} your "
                                            f"{case['clues'][record['clue']]['title'].lower()}.")
            events.append({"kind": "gossip", "owner": owner, "clue": record["clue"]})
    for record in shared:
        for a, b in (tuple(pair) for pair in close):
            listener = b if record["with"] == a else a if record["with"] == b else None
            if listener and listener != case["clues"][record["clue"]].get("exposes"):
                note = (f"You have heard that the detective showed {_name(case, record['with'])} "
                        f"the {case['clues'][record['clue']]['title'].lower()}.")
                if note not in suspects[listener]["heard"]:
                    suspects[listener]["heard"].append(note)
    updates["shared"] = shared

    if new_act == 3:
        updates["power_out"] = True
        events.append({"kind": "power_failure"})
        # The killer's weapon, if still hidden, is pushed into the furnace. A recognisable trace survives.
        if "weapon" not in state["clues_found"]:
            moved = _dispose_weapon(case)
            if moved:
                events.append({"kind": "evidence_disposed", "room": moved})
        # Volunteering: someone whose secret document was found but never used, and who trusts the detective.
        shown = {record["clue"] for record in shared}
        for sid, sus in suspects.items():
            doc = case["knowledge"][sid].get("secret_doc")
            if doc and doc in state["clues_found"] and doc not in shown and sus["trust"] >= 50 and sus["tier"] < 2:
                sus["tier"] = 2
                events.append({"kind": "volunteered", "suspect": sid})
    updates["case"] = case
    updates["suspects"] = suspects
    return updates, events


def _dispose_weapon(case: dict) -> str | None:
    layout = load_layout()
    clue = case["clues"]["weapon"]
    if clue["room"] == "boiler_room":
        return None
    used = set(case["placements"])
    for target in ("furnace", "coal_chute", "dust_sheets"):
        if target not in used:
            case["placements"].pop(clue["object"], None)
            case["placements"][target] = ["weapon"]
            clue["object"], clue["room"] = target, layout.objects[target]["room"]
            clue["text"] = (clue["text"].replace("Pushed out of sight", "Shoved here in a hurry during the blackout")
                            + " The handle is scorched, but it is unmistakable.")
            return clue["room"]
    return None


def _name(case: dict, sid: str) -> str:
    return next(s["name"] for s in case["suspects"] if s["id"] == sid)


# ---------------------------------------------------------------- searching

def search(state: dict, room: str, obj: str) -> tuple[str, list[str], dict]:
    """Examine one object. Returns (narration, new clue IDs, updates). Raises RuleError for impossible searches."""
    layout = load_layout()
    case = state["case"]
    if room not in layout.rooms:
        raise RuleError("There is no such room.", 404)
    in_room = obj == "body" and room == case["murder_room"] or (obj in layout.objects and layout.objects[obj]["room"] == room)
    if not in_room:
        raise RuleError("You cannot find that here.", 404)
    lock_key = case["locks"].get(room)
    if lock_key and lock_key not in state["clues_found"]:
        raise RuleError("The door is locked. Perhaps someone carried the key.", 409)

    searched = dict(state.get("searched", {}))
    placed = case["placements"].get(obj, [])
    if obj == "body":
        layer = searched.get("body", 0)
        if layer >= len(placed):
            return "You have examined the body as closely as you can without the doctor.", [], {}
        clue_id = placed[layer]
        searched["body"] = layer + 1
        return case["clues"][clue_id]["text"], [clue_id], {"searched": searched}

    new = [c for c in placed if c not in state["clues_found"]]
    if not new and searched.get(obj):
        return "You have already examined this closely.", [], {}
    searched[obj] = 1
    if new:
        return " ".join(case["clues"][c]["text"] for c in new), new, {"searched": searched}
    return f"{layout.objects[obj]['text']} Nothing else seems out of place.", [], {"searched": searched}


# ---------------------------------------------------------------- case files

def available_documents(state: dict) -> list[dict]:
    found = set(state["clues_found"])
    docs = []
    for doc in state["case"]["documents"]:
        rule = doc["available"]
        if rule == "public" or (rule.startswith("after:") and rule.split(":", 1)[1] in found):
            docs.append(doc)
    return docs


# ---------------------------------------------------------------- hints

HINT_ORDER = ["body_1", "body_2", "body_3", "coroner", "weapon", "phone_log"]
HINT_KIND = {
    "physical": "Something physical in the house has not been examined closely.",
    "document": "A document somewhere in the house would settle a question.",
    "forensic": "The doctor's view of the cause of death is in the case files.",
    "testimony": "Someone's account of the evening has not been heard or compared with another's.",
}


def next_hint(state: dict) -> tuple[str, dict | None]:
    """The next rung of help. Built only from clue locations and kinds, never from the secret file."""
    case = state["case"]
    found = set(state["clues_found"])
    decisive = [c for c in case["clues"].values() if c["importance"] == "decisive" and c["id"] not in found]
    if not decisive:
        return "You already hold every key piece of evidence. Compare the accounts and the traces, then accuse.", None
    decisive.sort(key=lambda c: (HINT_ORDER.index(c["id"]) if c["id"] in HINT_ORDER else 99, c["id"]))
    target = decisive[0]
    rung = state.get("hint_rungs", {}).get(target["id"], 0) + 1
    layout = load_layout()
    if rung == 1:
        text = HINT_KIND[target["kind"]]
    elif target["discovery"] == "search":
        room = layout.rooms[target["room"]]["name"]
        if rung == 2:
            text = f"Look again in the {room.lower()}."
        else:
            obj = "the body" if target["object"] == "body" else f"the {layout.objects[target['object']]['name'].lower()}"
            text = f"In the {room.lower()}, examine {obj}."
    elif target["discovery"] == "files":
        text = "Search the case files for the cause of death." if rung == 2 else "Ask the case files: 'cause of death'."
    else:
        who = _name(case, target["suspect"])
        they = D.pronouns(target["suspect"])
        text = (f"Talk to {who} again." if rung == 2
                else f"Show {who} the evidence that troubles {they['him']}, or win {they['his']} trust.")
    rungs = dict(state.get("hint_rungs", {}))
    rungs[target["id"]] = min(rung, 3)
    return text, {"hint_rungs": rungs, "hints_used": state.get("hints_used", 0) + 1}
