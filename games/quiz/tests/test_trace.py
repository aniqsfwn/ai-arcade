"""scripts/trace.py: one game's trace round by round, from the store and the ledger; never a key before its round
locks, never a prompt."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from tests.conftest import answer, keys_of, new_game, open_round, state_of

SPEC = importlib.util.spec_from_file_location("quiz_trace", Path(__file__).resolve().parents[1] / "scripts" / "trace.py")
trace = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trace)


def test_the_trace_shows_each_rounds_calls_and_a_key_only_after_its_round_locks(client, clock, settings, tmp_path):
    view = new_game(client)
    gid = view["id"]
    keys = keys_of(settings, gid)
    open_round(client, gid, 1)
    clock.advance(settings.quiz_intro_seconds + 0.5)
    answer(client, gid, 1, keys[1][0])
    clock.advance(settings.quiz_round_seconds + settings.quiz_grace_seconds + 1)
    client.get(f"/games/{gid}")                                       # round 1 locks; round 2 is still to come
    ledger = tmp_path / "calls.jsonl"
    rows = [{"call": i, "agent": agent, "input_tokens": 300, "output_tokens": 90, "cost_usd": 0.000075, "latency_s": 1.5,
             "parsed": True, "error": None, "game_id": gid, "round": n, "started_at": f"2026-12-05T20:00:0{i}.000Z",
             "request": "f" * 16}
            for i, (n, agent) in enumerate([(1, "writer"), (1, "checker"), (1, "host"), (1, "contestant"), (2, "writer")])]
    rows.append({**rows[0], "game_id": "another-game-id1"})            # another game's call is not shown
    ledger.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    text = trace.render(state_of(client, gid), trace.ledger_rows(gid, [ledger]))
    round1, round2 = text.split("round 2")[0], "round 2" + text.split("round 2")[1]
    assert "model calls (4; 1560 tokens" in round1 and "writer" in round1 and "checker" in round1
    assert f"right answer {keys[1][0]}" in round1 and "pick " in round1
    assert "model calls (1; 390 tokens" in round2
    assert "hidden until the round locks" in round2
    assert keys[2][1] not in text and keys[1][1] not in text           # explanations never (the store keeps none)
    assert "model calls in all: 5" in text and "ffffffffffffffff" not in text
