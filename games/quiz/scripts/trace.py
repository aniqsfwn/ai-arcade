"""One Quiz Showdown game's trace, round by round (brief section 6, "Trace per round"), from the game store and the
real-call ledgers:

  for each round: the model calls made to prepare it (writer, fact checker, host, each contestant) with tokens,
  latency, cost and outcome; the round's timing (opened, answering from, closed, locked); the player's answer and
  each contestant's lock-in; once the round has locked, the result: the right letter, every pick and the points.

It never shows a round's key (the right letter, the explanation, a contestant's pick) before that round has locked,
and never a prompt or a model's reply: the ledgers hold neither, and the key store is never opened. Calls are matched
to a game by the game id and round on each ledger line (recorded since 5 December 2026, late; older lines have none,
and games on the practice models make no recorded calls).

From the repository root:
  games\\quiz\\.venv\\Scripts\\python games\\quiz\\scripts\\trace.py <game_id>
  ... [--data var/quiz/data] [--ledger var/quiz/report-rows/calls-....jsonl ...]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # games/quiz
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT))

from app.store import Store  # noqa: E402

LEDGERS = [REPO / "var" / "quiz" / "real-calls.jsonl", REPO / "var" / "quiz" / "batch-calls.jsonl",
           REPO / "var" / "quiz" / "eval-calls.jsonl", *sorted((REPO / "var" / "quiz" / "report-rows").glob("calls-*.jsonl"))]
AGENT_ORDER = {"writer": 0, "checker": 1, "host": 2, "contestant": 3}


def when(t: float | None) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%H:%M:%S.%f")[:-3] if t else "-"


def ledger_rows(game_id: str, paths: list[Path]) -> list[dict]:
    rows = []
    for path in paths:
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    if row.get("game_id") == game_id:
                        rows.append(row)
    return rows


def call_line(r: dict) -> str:
    outcome = "error " + str(r["error"]) if r.get("error") else ("ok" if r.get("parsed") else "unparsed")
    return (f"    {r.get('agent', '?'):<10} in {r.get('input_tokens', 0):>4}  out {r.get('output_tokens', 0):>4}  "
            f"{r.get('latency_s', 0):>5.2f} s  ${r.get('cost_usd', 0):.7f}  {outcome}")


def render(state: dict, rows: list[dict]) -> str:
    """The trace as text. Only the state's public parts and, for locked rounds, their results are shown."""
    out = [f"game {state['id']}  status {state['status']}  created {when(state.get('created_at'))}  "
           f"finished {when(state.get('finished_at'))}",
           f"cast: player, {', '.join(state['contestants'])}  rounds from the bank: {state.get('fallbacks', 0)}"]
    unassigned = [r for r in rows if not r.get("round")]
    for rnd in state["rounds"]:
        n = rnd["n"]
        locked = rnd["status"] == "locked"
        out.append(f"round {n}{' (final, counts double)' if rnd['final'] else ''}: {rnd['status']}")
        mine = sorted((r for r in rows if r.get("round") == n), key=lambda r: (r.get("started_at", ""), AGENT_ORDER.get(r.get("agent"), 9)))
        if mine:
            out.append(f"  model calls ({len(mine)}; {sum(r.get('input_tokens', 0) + r.get('output_tokens', 0) for r in mine)} tokens, "
                       f"${sum(r.get('cost_usd', 0) for r in mine):.7f}):")
            out.extend(call_line(r) for r in mine)
        else:
            out.append("  model calls: none recorded for this round (practice models, the bank, or calls made before rounds were recorded)")
        q = rnd.get("question")
        if q:
            out.append(f"  question: {q['category']}, {q['difficulty']}" + (f": {q['text']}" if rnd["status"] != "ready" else ""))
        out.append(f"  opened {when(rnd.get('opens_at'))}  closes {when(rnd.get('closes_at'))}  "
                   f"locked {when(rnd.get('locked_at'))}")
        player = rnd.get("player")
        out.append(f"  player: {player['option'] + ' at ' + when(player['at']) if player else 'no answer'}")
        for c, d in (rnd.get("contestants") or {}).items():
            if locked:
                out.append(f"  {c}: thinks {d.get('think_s')} s, pick {d.get('pick')}, confidence {d.get('confidence')}, line \"{d.get('line')}\"")
            else:
                out.append(f"  {c}: thinks {d.get('think_s')} s (pick hidden until the round locks)")
        if locked and rnd.get("result"):
            res = rnd["result"]
            out.append(f"  result: right answer {res['correct']}; picks {res['picks']}; outcome {res['outcome']}; points {res['points']}")
        else:
            out.append("  result: hidden until the round locks")
    out.append(f"scores: {state['scores']}")
    if state.get("winner"):
        out.append(f"winner: {state['winner']}")
    if unassigned:
        out.append(f"calls for this game without a round: {len(unassigned)}")
        out.extend(call_line(r) for r in unassigned)
    out.append(f"model calls in all: {len(rows)}, {sum(r.get('input_tokens', 0) for r in rows)} input and "
               f"{sum(r.get('output_tokens', 0) for r in rows)} output tokens, ${sum(r.get('cost_usd', 0) for r in rows):.7f}")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="One Quiz Showdown game's trace, round by round.")
    parser.add_argument("game_id")
    parser.add_argument("--data", default=str(REPO / "var" / "quiz" / "data"), help="the service's data folder")
    parser.add_argument("--ledger", nargs="*", help="ledger files to read (default: every real-call ledger)")
    options = parser.parse_args()
    data = Path(options.data)
    data = data if data.is_absolute() else REPO / data
    state = Store(data / "games.db").load(options.game_id)
    if state is None:
        print(f"No game {options.game_id} in {data}.")
        return 1
    paths = [Path(p) if Path(p).is_absolute() else REPO / p for p in options.ledger] if options.ledger else LEDGERS
    print(render(state, ledger_rows(options.game_id, paths)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
