"""Print one game's trace, in order, from the service's own records.

For every player action: the graph node that ran it, when, the model calls it made (step, model, tokens, latency,
cost, outcome, retry), the guards that fired (a refused action and its reason, an injection attempt, a failed model
call, a silent or out-of-budget person) and what it changed (clock, clues found); then the pause before judging and
the verdict. The actions come from the case's LangGraph checkpoints (one thread per game, every step saved), the model
calls from the service's model_calls table, matched to the node run they happened in by time.

Never printed: the killer, the weapon, the secret file, a prompt, the player's question or a reply's text. The
accusation's person and weapon are left out too, since for a solved case they would name the killer.

Run (on the machine that holds the service's data folder; MYSTERY_DATA_DIR from .env, or --data-dir):
  games/mystery/.venv/Scripts/python games/mystery/scripts/trace.py <game_id>
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from datetime import datetime
from pathlib import Path

SERVICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVICE))

GUARD_EVENTS = {"injection_attempt": "guard: injection attempt flagged and logged",
                "model_failed": "guard: model failed, scripted reply, no question charged",
                "accusation_withdrawn": "player answered no to 'Are you sure?'"}
SAFE_ACTION_FIELDS = {"interrogate": ("suspect", "tone"), "search_room": ("room", "object"), "present": ("suspect",),
                      "world": (), "board": (), "hint": (), "consult_files": (), "accuse": (), "start": ()}


def _message(error) -> str:  # noqa: ANN001
    """A refused action's reason: the rule's own message, which is the text the player was shown."""
    return getattr(error, "message", None) or re.sub(r"^\w+\(['\"](.*)['\"]\)$", lambda m: m.group(1), str(error))


def _when(stamp: str | float) -> float:
    return stamp if isinstance(stamp, float) else datetime.fromisoformat(stamp).timestamp()


def _clock(minutes: int) -> str:
    from app import rules

    return rules.clock_text(minutes)


async def build_trace(settings, game_id: str) -> list[str]:  # noqa: ANN001, C901
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from app.graph import build_graph
    from app.store import Store

    data = Path(settings.mystery_data_dir)
    calls = Store(data / "games.db").calls_of(game_id)
    price_in, price_out = settings.price_input_per_m, settings.price_output_per_m
    async with AsyncSqliteSaver.from_conn_string(str(data / "checkpoints.db")) as saver:
        graph = build_graph().compile(checkpointer=saver)
        snaps = [s async for s in graph.aget_state_history({"configurable": {"thread_id": game_id}})][::-1]
    if not snaps:
        return [f"No game {game_id} in {data}."]

    lines = [f"Trace of game {game_id}"]
    used: set[int] = set()
    total_cost = 0.0
    for i, snap in enumerate(snaps):
        if not snap.next or snap.next[0] == "__start__":
            continue
        node = snap.next[0]
        after = snaps[i + 1] if i + 1 < len(snaps) else None
        started = _when(snap.created_at)
        ended = _when(after.created_at) if after is not None else started
        action = snap.values.get("action") or {}
        if node == "confirm":
            lines.append(f"{datetime.fromtimestamp(started):%H:%M:%S}  node confirm: pause before judging, 'Are you sure?'"
                         + ("" if after is not None else " (waiting for the player)"))
            if after is None:
                continue
        elif node == "judge":
            lines.append(f"{datetime.fromtimestamp(started):%H:%M:%S}  node judge: the player confirmed")
        else:
            shown = {k: action[k] for k in SAFE_ACTION_FIELDS.get(node, ()) if action.get(k)}
            detail = ", ".join(f"{k} {v}" for k, v in shown.items())
            lines.append(f"{datetime.fromtimestamp(started):%H:%M:%S}  action {action.get('kind', node)} -> node {node}"
                         + (f" ({detail})" if detail else ""))
        for n, call in enumerate(calls):
            if n not in used and call["step"] == node and started <= call["started_at"] <= ended:
                used.add(n)
                cost = (call["input_tokens"] * price_in + call["output_tokens"] * price_out) / 1e6
                total_cost += cost
                lines.append(f"            model call: step {call['step']}, {call['model']}, {call['input_tokens']} in "
                             f"/ {call['output_tokens']} out tokens, {call['ended_at'] - call['started_at']:.2f} s, "
                             f"${cost:.6f}, {call['outcome']}" + (f", retry {call['retries']}" if call["retries"] else ""))
        errors = [_message(t.error) for t in snap.tasks if getattr(t, "error", None)]
        if errors or after is None or after.metadata.get("source") != "loop":
            lines.append(f"            guard: action refused by a rule ({'; '.join(errors) or 'no step saved'})")
            continue
        before_events = len(snap.values.get("history", []))
        for event in after.values.get("history", [])[before_events:]:
            kind = event.get("kind")
            if kind in GUARD_EVENTS:
                lines.append(f"            {GUARD_EVENTS[kind]}")
            elif kind == "interrogate" and event.get("outcome") != "ok":
                lines.append(f"            guard: reply outcome {event.get('outcome')} (scripted, no model call)")
            elif kind == "act":
                lines.append(f"            act {event.get('act')} begins")
            elif kind == "verdict":
                lines.append(f"            verdict: {'solved' if event.get('solved') else 'not solved'}")
        clock = (snap.values.get("clock", 0), after.values.get("clock", 0))
        found = len(after.values.get("clues_found", [])) - len(snap.values.get("clues_found", []))
        if clock[1] != clock[0] or found:
            lines.append(f"            clock {_clock(clock[0])} -> {_clock(clock[1])}, {found} new clue(s)")

    final = snaps[-1].values
    stray = [c for n, c in enumerate(calls) if n not in used]
    if stray:
        lines.append(f"{len(stray)} model call(s) not matched to a step")
    verdict = final.get("verdict") or {}
    lines.append(f"Status {final.get('status')}; questions used {final.get('questions_used', 0)}, hints "
                 f"{final.get('hints_used', 0)}, clues found {len(final.get('clues_found', []))}; "
                 + (f"verdict {'solved' if verdict.get('solved') else 'not solved'}; " if verdict else "no verdict yet; ")
                 + f"{len(calls)} model calls, ${total_cost:.6f} at the .env prices")
    return lines


def main() -> int:
    options = argparse.ArgumentParser(description="Print one Midnight Mansion game's trace.")
    options.add_argument("game_id")
    options.add_argument("--data-dir", default=None, help="the service's data folder (default MYSTERY_DATA_DIR)")
    args = options.parse_args()
    from app.config import Settings

    fields = {"internal_secret": "trace-only"} if not _has_secret() else {}
    settings = Settings(**fields)
    if args.data_dir:
        settings = settings.model_copy(update={"mystery_data_dir": str(Path(args.data_dir).resolve())})
    for line in asyncio.run(build_trace(settings, args.game_id)):
        print(line)
    return 0


def _has_secret() -> bool:
    from app.config import Settings

    try:
        Settings()
        return True
    except Exception:  # noqa: BLE001
        return False


if __name__ == "__main__":
    raise SystemExit(main())
