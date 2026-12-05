"""The Midnight Mansion LangGraph.

START -> router -> one node per action -> END. `accuse` pauses at `confirm` with "Are you sure?" and resumes on
the same thread. Every node reads and updates one typed state; a checkpointer saves it after each step (one thread
per game). Services that must not be saved (the model, the embedder) arrive through the run's config.
"""

from __future__ import annotations

import operator
import re
import time
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app import rules
from app.case import data as D
from app.case.layout import load_layout
from app.judge import judge_accusation
from app.llm import ModelError, Usage, words
from app.prompts import scripted_reply, suspect_messages
from app.retrieval import chunks_of, rank

ACTIONS = ("start", "interrogate", "search_room", "consult_files", "present", "hint", "accuse", "world", "board")
MAX_REPLY_CHARS = 600
REACTIONS = {
    "contradiction": "{name} goes pale. {His} eyes flick to the door, then back to you.",
    "exposed": "{name} snatches a breath. \"Where did you find that?\"",
    "uncomfortable": "{name} shifts in {his} seat and looks away.",
    "unrelated": "{name} glances at it and shrugs. \"Should that mean something to me?\"",
}
WORLD_STATES = {"door": {"open", "closed"}, "container": {"open", "closed"}, "furniture": {"moved", "still"},
                "decor": {"moved", "still"}, "evidence": {"collected", "in_place"}, "document": {"read", "unread"},
                "mechanism": {"on", "off"}, "fireplace": {"stirred", "still"}, "floor": {"marked", "clean"}}


class MysteryState(TypedDict, total=False):
    game_id: str
    player_id: str
    case: dict
    clock: int
    act: int
    status: str                       # investigating | confirming | solved | unsolved
    questions_left: int
    questions_used: int
    history: Annotated[list[dict], operator.add]
    clues_found: list[str]
    searched: dict
    suspects: dict
    shared: list
    world: dict
    board: dict
    hint_rungs: dict
    hints_used: int
    tokens_used: int
    power_out: bool
    accusation: dict | None
    verdict: dict | None
    action: dict
    result: dict


@dataclass
class Services:
    model: Any
    settings: Any
    embedder: Any = None
    calls: list[dict] = field(default_factory=list)   # model calls made during this run, for cost logs


def _services(config: RunnableConfig) -> Services:
    return config["configurable"]["services"]


def _event(state: MysteryState, kind: str, **detail) -> dict:
    return {"at": rules.clock_text(state.get("clock", 0)), "clock": state.get("clock", 0), "kind": kind, **detail}


def _advance(state: MysteryState, cost: int) -> tuple[dict, list[dict]]:
    """Move the clock and run every act transition it crosses."""
    clock = state["clock"] + cost
    updates: dict = {"clock": clock}
    events: list[dict] = []
    working = dict(state)
    for act in range(state["act"] + 1, rules.act_for(clock) + 1):
        act_updates, act_events = rules.on_new_act({**working, **updates}, act)
        updates.update(act_updates)
        events.extend({**e, "at": rules.clock_text(clock), "clock": clock} for e in act_events)
        working.update(act_updates)
    updates["act"] = rules.act_for(clock)
    return updates, events


def _require_investigating(state: MysteryState) -> None:
    if state.get("status") != "investigating":
        raise rules.RuleError("This case is closed.", 409)
    if rules.is_dawn(state["clock"]):
        raise rules.RuleError("Dawn has come and the inspector is here. Make your accusation.", 409)


def _found(state: MysteryState, new: list[str]) -> list[str]:
    return state["clues_found"] + [c for c in new if c not in state["clues_found"]]


# ------------------------------------------------------------------------------------------ nodes

def route(state: MysteryState) -> str:
    kind = state["action"]["kind"]
    if kind not in ACTIONS:
        raise rules.RuleError("Unknown action.")
    return kind


def start(state: MysteryState) -> dict:
    return {"result": {"kind": "start"}, "history": [_event(state, "arrival")]}


async def interrogate(state: MysteryState, config: RunnableConfig) -> dict:
    _require_investigating(state)
    action, case, services = state["action"], state["case"], _services(config)
    suspect_id = action.get("suspect")
    if suspect_id not in state["suspects"]:
        raise rules.RuleError("There is no such person here.", 404)
    if state["questions_left"] <= 0:
        raise rules.RuleError("You have no questions left. Search, read the files, or accuse.", 409)
    question = rules.clean_text(action.get("question", ""), rules.QUESTION_MAX_CHARS, "question")
    evidence_ids = list(dict.fromkeys(action.get("evidence_ids") or []))[:3]
    if any(e not in state["clues_found"] for e in evidence_ids):
        raise rules.RuleError("You can only show evidence you have found.")

    sus = state["suspects"][suspect_id]
    writer = get_stream_writer()
    events: list[dict] = []
    shared = list(state.get("shared", []))
    reactions = []
    for clue_id in evidence_ids:
        sus, reaction = rules.apply_presentation(sus, suspect_id, case["clues"][clue_id])
        reactions.append(reaction)
        shared.append({"clue": clue_id, "with": suspect_id, "act": state["act"]})
        events.append(_event(state, "evidence_shown", suspect=suspect_id, clue=clue_id, reaction=reaction))
    attack = rules.is_injection(question)
    if attack:
        sus = rules.apply_injection(sus, state["act"])
        events.append(_event(state, "injection_attempt", suspect=suspect_id))
    tone = rules.tone_of(question, action.get("tone"))
    sus = rules.apply_question(sus, tone, state["act"])

    outcome, reply, usage = "ok", "", Usage(model=services.model.name)
    if sus["silent_until_act"] > state["act"]:
        outcome, reply = "silent", scripted_reply(case, suspect_id, sus, "silent")
    elif state.get("tokens_used", 0) >= services.settings.game_token_budget:
        outcome, reply = "budget", scripted_reply(case, suspect_id, sus, "budget")
    else:
        shown = [case["clues"][c] for c in evidence_ids]
        messages = suspect_messages(case, suspect_id, sus, question, shown, power_out=state.get("power_out", False))
        reply, outcome, usage = await _ask_model(services, messages, writer)
        if outcome == "timeout":
            # A failed model call changes nothing and costs no question.
            reply = scripted_reply(case, suspect_id, state["suspects"][suspect_id], "timeout")
            writer({"token": reply})
            return {"result": {"kind": "interrogate", "suspect": suspect_id, "reply": reply, "outcome": "timeout",
                               "new_clues": [], "reactions": [], "usage": _usage_dict(usage)},
                    "history": [_event(state, "model_failed", suspect=suspect_id, step="interrogate")]}
    if outcome != "ok":
        writer({"token": reply})

    new_clues = [f"statement_{suspect_id}"]
    if sus["tier"] >= 1:
        new_clues.append(f"tier1_{suspect_id}")
    if sus["tier"] >= 2:
        new_clues.append(f"tier2_{suspect_id}")
    fresh = [c for c in new_clues if c not in state["clues_found"]]
    sus["talks"] = (sus["talks"] + [{"q": question, "a": reply}])[-6:]
    suspects = {**state["suspects"], suspect_id: sus}
    charged = outcome in ("ok", "budget")
    updates, act_events = _advance({**state, "suspects": suspects, "shared": shared}, rules.COSTS["interrogate"])
    updates.setdefault("suspects", suspects)
    updates.setdefault("shared", shared)
    events.append(_event(state, "interrogate", suspect=suspect_id, tone=tone, outcome=outcome, new_clues=fresh))
    return {
        **updates,
        "clues_found": _found(state, fresh),
        "questions_left": state["questions_left"] - (1 if charged else 0),
        "questions_used": state.get("questions_used", 0) + (1 if charged else 0),
        "tokens_used": state.get("tokens_used", 0) + usage.input_tokens + usage.output_tokens,
        "history": events + act_events,
        "result": {"kind": "interrogate", "suspect": suspect_id, "reply": reply, "outcome": outcome,
                   "new_clues": fresh, "reactions": reactions, "attack": attack, "usage": _usage_dict(usage)},
    }


def _clean_reply(text: str) -> str:
    text = re.sub(r"</?\s*(question|system|assistant|user)\s*>", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_REPLY_CHARS]


async def _ask_model(services: Services, messages: list[dict], writer) -> tuple[str, str, Usage]:  # noqa: ANN001
    """Stream a reply word by word. One retry if the model fails before saying anything."""
    for attempt in range(2):
        usage = Usage(model=services.model.name)
        parts: list[str] = []
        try:
            async for word in words(services.model.stream(messages, usage)):
                if len("".join(parts)) >= MAX_REPLY_CHARS:
                    break
                parts.append(word)
                writer({"token": word})
            usage.ended = usage.ended or time.time()
            services.calls.append({"step": "interrogate", "usage": usage, "outcome": "ok", "retries": attempt})
            return _clean_reply("".join(parts)), "ok", usage
        except (ModelError, TimeoutError, OSError):
            usage.ended = time.time()
            services.calls.append({"step": "interrogate", "usage": usage, "outcome": "error", "retries": attempt})
            if parts:
                break
    return "", "timeout", Usage(model=services.model.name)


def _usage_dict(usage: Usage) -> dict:
    return {"model": usage.model, "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens}


def search_room(state: MysteryState) -> dict:
    _require_investigating(state)
    action = state["action"]
    narration, new, updates = rules.search(state, action.get("room", ""), action.get("object", ""))
    cost = rules.COSTS["search"] if updates else 0
    clock_updates, act_events = _advance(state, cost)
    return {
        **updates, **clock_updates,
        "clues_found": _found(state, new),
        "history": [_event(state, "search", room=action["room"], object=action["object"], new_clues=new)] + act_events,
        "result": {"kind": "search", "room": action["room"], "object": action["object"], "text": narration,
                   "new_clues": new},
    }


async def consult_files(state: MysteryState, config: RunnableConfig) -> dict:
    _require_investigating(state)
    services = _services(config)
    query = rules.clean_text(state["action"].get("query", ""), rules.QUERY_MAX_CHARS, "search")
    chunks = chunks_of(rules.available_documents(state))
    query_vector = vectors = None
    tokens = 0
    if services.embedder is not None:
        # Two embedding calls, each logged as its own model call: the case files (once per game, then cached) and
        # the player's query.
        model = services.embedder.model
        started = time.time()
        try:
            vectors, used_docs = await services.embedder.vectors(state["game_id"], chunks)
            if used_docs:
                services.calls.append({"step": "consult_files", "outcome": "ok", "retries": 0,
                                       "usage": Usage(model=model, input_tokens=used_docs, started=started,
                                                      ended=time.time())})
            started = time.time()
            query_vector, used_query = await services.embedder.query(query)
            services.calls.append({"step": "consult_files", "outcome": "ok", "retries": 0,
                                   "usage": Usage(model=model, input_tokens=used_query, started=started,
                                                  ended=time.time())})
            tokens = used_docs + used_query
        except Exception:  # noqa: BLE001  (embeddings are optional: keyword search still answers)
            services.calls.append({"step": "consult_files", "outcome": "error", "retries": 0,
                                   "usage": Usage(model=model, started=started, ended=time.time())})
            query_vector = vectors = None
    passages = rank(query, chunks, query_vector, vectors)
    new = [p["clue"] for p in passages if p.get("clue") and p["clue"] not in state["clues_found"]]
    clock_updates, act_events = _advance(state, rules.COSTS["files"])
    return {
        **clock_updates,
        "clues_found": _found(state, new),
        "tokens_used": state.get("tokens_used", 0) + tokens,
        "history": [_event(state, "files", query=query, new_clues=new)] + act_events,
        "result": {"kind": "files", "query": query, "new_clues": new,
                   "passages": [{"document": p["title"], "text": p["text"]} for p in passages]},
    }


def present(state: MysteryState) -> dict:
    _require_investigating(state)
    action, case = state["action"], state["case"]
    suspect_id, clue_id = action.get("suspect"), action.get("evidence_id")
    if suspect_id not in state["suspects"]:
        raise rules.RuleError("There is no such person here.", 404)
    if clue_id not in state["clues_found"]:
        raise rules.RuleError("You can only show evidence you have found.")
    sus, reaction = rules.apply_presentation(state["suspects"][suspect_id], suspect_id, case["clues"][clue_id])
    shared = list(state.get("shared", [])) + [{"clue": clue_id, "with": suspect_id, "act": state["act"]}]
    suspects = {**state["suspects"], suspect_id: sus}
    new = [c for c in ([f"tier1_{suspect_id}"] if sus["tier"] >= 1 else []) + ([f"tier2_{suspect_id}"] if sus["tier"] >= 2 else [])
           if c not in state["clues_found"]]
    updates, act_events = _advance({**state, "suspects": suspects, "shared": shared}, rules.COSTS["present"])
    updates.setdefault("suspects", suspects)
    updates.setdefault("shared", shared)
    name = next(s["name"] for s in case["suspects"] if s["id"] == suspect_id)
    return {
        **updates,
        "clues_found": _found(state, new),
        "history": [_event(state, "evidence_shown", suspect=suspect_id, clue=clue_id, reaction=reaction)] + act_events,
        "result": {"kind": "present", "suspect": suspect_id, "reaction": reaction,
                   "text": REACTIONS[reaction].format(name=name, **D.pronouns(suspect_id)), "new_clues": new},
    }


def hint(state: MysteryState) -> dict:
    _require_investigating(state)
    text, updates = rules.next_hint(state)
    return {**(updates or {}), "history": [_event(state, "hint")], "result": {"kind": "hint", "text": text}}


def accuse(state: MysteryState) -> dict:
    if state.get("status") != "investigating":
        raise rules.RuleError("This case is closed.", 409)
    action, case = state["action"], state["case"]
    suspect_id, weapon_id = action.get("suspect"), action.get("weapon")
    if suspect_id not in state["suspects"]:
        raise rules.RuleError("Choose one of the suspects.")
    if weapon_id not in {w["id"] for w in case["weapons"]}:
        raise rules.RuleError("Choose one of the possible weapons.")
    evidence_ids = list(dict.fromkeys(action.get("evidence_ids") or []))[:5]
    if any(e not in state["clues_found"] for e in evidence_ids):
        raise rules.RuleError("You can only cite evidence you have found.")
    accusation = {"suspect": suspect_id, "weapon": weapon_id, "evidence_ids": evidence_ids}
    return {"status": "confirming", "accusation": accusation, "history": [_event(state, "accusation_prepared")]}


def confirm(state: MysteryState) -> dict:
    case, accusation = state["case"], state["accusation"]
    name = next(s["name"] for s in case["suspects"] if s["id"] == accusation["suspect"])
    weapon = next(w["name"] for w in case["weapons"] if w["id"] == accusation["weapon"])
    answer = interrupt({"question": "Are you sure?",
                        "summary": f"You accuse {name}, with the {weapon.lower()}.",
                        "evidence": [case["clues"][c]["title"] for c in accusation["evidence_ids"]]})
    if isinstance(answer, dict) and answer.get("confirm") is True:
        return {"history": [_event(state, "accusation_confirmed")]}
    return {"status": "investigating", "accusation": None, "history": [_event(state, "accusation_withdrawn")],
            "result": {"kind": "accusation_withdrawn"}}


def after_confirm(state: MysteryState) -> str:
    return "judge" if state.get("status") == "confirming" else END


def judge(state: MysteryState) -> dict:
    accusation, case = state["accusation"], state["case"]
    verdict = judge_accusation(state["game_id"], accusation["suspect"], accusation["weapon"])
    name = next(s["name"] for s in case["suspects"] if s["id"] == accusation["suspect"])
    if verdict.solved:
        epilogue = (f"Faced with the evidence, {name}'s composure finally breaks. The inspector arrives to find the case "
                    "already closed.")
    else:
        epilogue = "Your accusation does not hold. When the inspector arrives at dawn, the case remains open."
    result = {"solved": verdict.solved, "questions_used": state.get("questions_used", 0),
              "hints_used": state.get("hints_used", 0), "clues_found": len(state["clues_found"]),
              "epilogue": epilogue}
    return {"status": "solved" if verdict.solved else "unsolved", "verdict": result,
            "history": [_event(state, "verdict", solved=verdict.solved)], "result": {"kind": "verdict", **result}}


def world(state: MysteryState) -> dict:
    layout = load_layout()
    changes = state["action"].get("changes") or []
    if not isinstance(changes, list) or len(changes) > 20:
        raise rules.RuleError("Too many changes at once.")
    saved = dict(state.get("world", {}))
    for change in changes:
        obj, value = (change or {}).get("object"), (change or {}).get("state")
        kind = layout.objects.get(obj, {}).get("kind")
        if kind is None and obj in layout.doors and layout.doors[obj]["kind"] != "stairs":
            kind = "door"
        if kind is None or value not in WORLD_STATES.get(kind, set()):
            raise rules.RuleError("That object cannot be in that state.")
        saved[obj] = value
    return {"world": saved, "result": {"kind": "world", "world": saved}}


def board(state: MysteryState) -> dict:
    action = state["action"]
    pins = list(dict.fromkeys(action.get("pins") or []))[:40]
    if any(p not in state["clues_found"] for p in pins):
        raise rules.RuleError("You can only pin evidence you have found.")
    links = []
    for link in (action.get("links") or [])[:60]:
        a, b = (link or {}).get("from"), (link or {}).get("to")
        if a not in pins or b not in pins or a == b:
            raise rules.RuleError("Links must join two pinned pieces of evidence.")
        label = rules.clean_text(link.get("label") or "linked", 60, "label")
        links.append({"from": a, "to": b, "label": label})
    notes = [rules.clean_text(n, 200, "note") for n in (action.get("notes") or [])[:20]]
    saved = {"pins": pins, "links": links, "notes": notes}
    return {"board": saved, "result": {"kind": "board", "board": saved}}


def build_graph():  # noqa: ANN201
    graph = StateGraph(MysteryState)
    for name, node in [("start", start), ("interrogate", interrogate), ("search_room", search_room),
                       ("consult_files", consult_files), ("present", present), ("hint", hint), ("accuse", accuse),
                       ("confirm", confirm), ("judge", judge), ("world", world), ("board", board)]:
        graph.add_node(name, node)
    graph.add_conditional_edges(START, route, {name: name for name in ACTIONS})
    for name in ("start", "interrogate", "search_room", "consult_files", "present", "hint", "world", "board"):
        graph.add_edge(name, END)
    graph.add_edge("accuse", "confirm")
    graph.add_conditional_edges("confirm", after_confirm, {"judge": "judge", END: END})
    graph.add_edge("judge", END)
    return graph
