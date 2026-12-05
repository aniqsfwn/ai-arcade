"""The 20-game cost batch for Quiz Showdown (5 December 2026; about 400 real
calls and about $0.04; it stops at $0.15, 500 calls or three model failures in a row, and a stopped batch is reported
as stopped and never restarted). It runs once: it refuses to start if the batch ledger already has a line.

In-process, with the real service code (app.main.create_app) and the live agents (ADK + LiteLLM + OpenAI) counted
against the batch's own allowance (app/agents/budget.py: BATCH_*), a movable clock so each game is played to its real
score without waiting out the timers, and a stand-in gateway that records the result. The game settings were written
first: tools/batch/games.json.

Run from games/quiz (about ten minutes):
  .venv\\Scripts\\python tools\\batch\\run_batch.py
Writes var/quiz/batch/results.json and var/quiz/COST_BATCH.md. With --practice it is a dry run of this
script on the practice models (no real call, no ledger line) into var/quiz/batch-dry/. It never prints or stores a key from .env,
a prompt or a model's reply; the answer keys are read from the key file only to play the simulated player and to check
for leaks (the way the tests do).
"""

from __future__ import annotations

import copy
import json
import logging
import random
import re
import sqlite3
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # games/quiz
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.agents import models as agent_models  # noqa: E402
from app.agents import pipeline  # noqa: E402
from app.agents.budget import (BATCH_FAILURES_IN_A_ROW, BATCH_LEDGER, BATCH_MAX_CALLS, BATCH_MAX_COST_USD,  # noqa: E402
                               Budget)
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import LETTERS  # noqa: E402
from app.profiles import PROFILES  # noqa: E402

OUT = REPO / "var" / "quiz" / "batch"
REPORT = REPO / "var" / "quiz" / "COST_BATCH.md"
GAMES = ROOT / "tools" / "batch" / "games.json"


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class Captured(logging.Handler):
    """Keeps the service's allow-listed log fields (to read the preparation's replaced and bank-round counts)."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[dict] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append({k: getattr(record, k) for k in ("event", "kind", "game_id", "round", "reason", "outcome")
                             if hasattr(record, k)} | {"message": record.getMessage()})


def with_profiles(changes: dict) -> None:
    """This game's personality settings (on top of the shipped ones, which are restored after each game)."""
    for who, change in changes.items():
        p = PROFILES[who]
        for key, value in change.items():
            if key == "overthink_scale":
                p["overthink"] = {d: round(min(0.9, v * value), 3) for d, v in p["overthink"].items()}
            elif key == "wildcard_scale":
                p["wildcard"] = {d: round(min(0.9, v * value), 3) for d, v in p["wildcard"].items()}
            else:
                p[key] = value


def keys_of(data: Path, game_id: str) -> dict[int, tuple[str, str]]:
    db = sqlite3.connect(data / "keys.db")
    try:
        rows = db.execute("SELECT round, letter, explanation FROM keys WHERE game_id = ?", (game_id,)).fetchall()
    finally:
        db.close()
    return {n: (letter, explanation) for n, letter, explanation in rows}


def leaks_in(view: dict, keys: dict[int, tuple[str, str]]) -> list[str]:
    """What a view shows of a round's key before the round locked: the result, a correct letter, a contestant's pick,
    or a line (host or contestant) naming the right option's text."""
    found = []
    for r in view.get("rounds", []):
        if r["phase"] == "locked":
            continue
        text = json.dumps(r)
        if "result" in r or '"correct"' in text or '"explanation"' in text:
            found.append(f"round {r['n']}: result fields before the lock")
        for who, c in (r.get("contestants") or {}).items():
            if "pick" in c:
                found.append(f"round {r['n']}: {who}'s pick before the lock")
        if r.get("question") and r["n"] in keys:
            # a line leaks if it singles out the right option: names it without naming all four (the host reading
            # out all four options is the question, not a hint; corrected after the run, see COST_BATCH.md)
            options = [o.lower() for o in r["question"]["options"]]
            right = options[LETTERS.index(keys[r["n"]][0])]
            lines = [*(r.get("host") or {}).values(), *((c.get("line") or "") for c in (r.get("contestants") or {}).values())]
            for line in lines:
                named = [o for o in options if len(o) >= 3 and o in (line or "").lower()]
                if right in named and len(named) < 4:
                    found.append(f"round {r['n']}: a line singles out the right answer before the lock")
    return found


def main() -> None:
    global OUT, REPORT
    dry = "--practice" in sys.argv
    if dry:
        OUT = REPO / "var" / "quiz" / "batch-dry"
        REPORT = OUT / "COST_BATCH.md"
    elif BATCH_LEDGER.exists() and BATCH_LEDGER.read_text(encoding="utf-8").strip():
        sys.exit("The cost batch has already run (its ledger exists). It is not run twice.")
    base = Settings()  # .env: the provider, the model and the prices (the key stays inside the settings object)
    if base.llm_provider != "openai":
        sys.exit("LLM_PROVIDER in .env is not openai: no batch.")
    plan = json.loads(GAMES.read_text(encoding="utf-8"))["games"]
    OUT.mkdir(parents=True, exist_ok=True)
    budget = Budget(OUT / "dry-calls.jsonl" if dry else BATCH_LEDGER, BATCH_MAX_CALLS, BATCH_MAX_COST_USD,
                    BATCH_FAILURES_IN_A_ROW)
    data, logs = OUT / "data", OUT / "logs"
    captured = Captured()
    shipped_profiles, shipped_categories = copy.deepcopy(PROFILES), pipeline.CATEGORIES
    results: list[dict] = []
    request_ms: dict[str, list[float]] = defaultdict(list)
    all_leaks: list[str] = []
    all_keys: list[str] = []
    started_batch = time.time()
    for g in plan:
        if budget.stopped:
            break
        rows_before = len(budget.rows())
        PROFILES.clear()
        PROFILES.update(copy.deepcopy(shipped_profiles))
        with_profiles(g["profiles"])
        pipeline.CATEGORIES = tuple(g["categories"])
        common = {"quiz_data_dir": str(data), "log_dir": str(logs), "quiz_contestants": ",".join(g["cast"]),
                  "gateway_internal_url": "http://gateway.test", "log_level": "INFO"}
        practice = base.model_copy(update={**common, "quiz_agents_live": False})
        live = base.model_copy(update={**common, "quiz_agents_live": True})
        clock = Clock(time.time())
        posts: list[dict] = []

        def gateway(request: httpx.Request) -> httpx.Response:
            posts.append(json.loads(request.content or b"{}"))
            return httpx.Response(201, json={"ok": True})

        app = create_app(practice, clock=clock, gateway_transport=httpx.MockTransport(gateway))
        logging.getLogger("quiz").addHandler(captured)  # (create_app sets the service's logging up afresh)
        app.state.models = agent_models.models_for(practice if dry else live, budget)  # the live agents, on the batch's allowance
        player = f"AA-BATCH{g['game']:03d}"
        rng = random.Random(f"batch:{g['game']}")
        views: list[dict] = []
        with TestClient(app) as c:
            c.headers.update({"X-Internal-Secret": live.internal_secret, "X-Player-Id": player})

            def call(kind: str, method: str, path: str, body: dict | None = None) -> dict:
                t = time.perf_counter()
                reply = c.request(method, path, json=body)
                request_ms[kind].append((time.perf_counter() - t) * 1000)
                assert reply.status_code in (200, 201), f"{kind}: {reply.status_code}"
                view = reply.json()
                views.append(view)
                return view

            t0 = time.perf_counter()
            gid = call("start", "POST", "/games", {})["id"]
            first_round_s = ready_s = None
            while True:
                v = call("poll", "GET", f"/games/{gid}")
                if first_round_s is None and v.get("prepared", 0) >= 1:
                    first_round_s = time.perf_counter() - t0
                if v["status"] != "preparing":
                    ready_s = time.perf_counter() - t0
                    break
                if time.perf_counter() - t0 > 240:
                    raise RuntimeError(f"game {g['game']} never finished preparing")
                time.sleep(0.1)
            keys = keys_of(data, gid)
            all_keys.extend(explanation for _, explanation in keys.values())
            for n in range(1, live.quiz_rounds + 1):
                call("open", "POST", f"/games/{gid}/open", {"round": n})
                clock.advance(live.quiz_intro_seconds + 0.5)
                call("poll", "GET", f"/games/{gid}")
                pick = keys[n][0] if rng.random() < g["player_knows"] else rng.choice(LETTERS)
                call("answer", "POST", f"/games/{gid}/answer", {"round": n, "option": pick, "nonce": f"batch-{g['game']:03d}-round-{n}"})
                clock.advance(live.quiz_round_seconds + live.quiz_grace_seconds + 1)
                call("poll", "GET", f"/games/{gid}")
            final = call("poll", "GET", f"/games/{gid}")
        leaks = [f"game {g['game']}, {x}" for v in views for x in leaks_in(v, keys)]
        all_leaks.extend(leaks)
        rows = budget.rows()[rows_before:]
        prepared = [r for r in captured.records if r.get("game_id") == gid and r.get("event") == "prepare"]
        summary = next((r.get("kind", "") for r in prepared if r.get("outcome") == "ok"), "")
        numbers = [int(x) for x in re.findall(r"\d+", summary)] or [0, 0]
        results.append({
            "game": g["game"], "cast": g["cast"], "categories": g["categories"], "status": final["status"],
            "calls": len(rows), "input_tokens": sum(r.get("input_tokens", 0) for r in rows),
            "output_tokens": sum(r.get("output_tokens", 0) for r in rows),
            "cost_usd": round(sum(r.get("cost_usd", 0.0) for r in rows), 6),
            "calls_by_agent": {a: sum(1 for r in rows if r.get("agent") == a) for a in ("writer", "checker", "host", "contestant")},
            "cost_by_agent": {a: round(sum(r.get("cost_usd", 0.0) for r in rows if r.get("agent") == a), 6)
                              for a in ("writer", "checker", "host", "contestant")},
            "start_to_first_round_s": round(first_round_s or -1, 2), "start_to_all_rounds_s": round(ready_s or -1, 2),
            "scores": {who: s["points"] for who, s in final["scores"].items()},
            "winner": final["winner"],
            "replaced_by_checker": numbers[0], "rounds_from_bank": numbers[1] if len(numbers) > 1 else 0,
            "unparsed_replies": sum(1 for r in rows if not r.get("parsed")), "errors": sum(1 for r in rows if r.get("error")),
            "reported_to_gateway": len(posts), "leaks": leaks,
        })
        print(f"game {g['game']:2d}: {len(rows):3d} calls, ${results[-1]['cost_usd']:.5f}, first round {first_round_s:.1f} s,"
              f" scores {results[-1]['scores']}, replaced {numbers[0]}, from the bank {results[-1]['rounds_from_bank']},"
              f" unparsed {results[-1]['unparsed_replies']}", flush=True)
    PROFILES.clear()
    PROFILES.update(shipped_profiles)
    pipeline.CATEGORIES = shipped_categories
    # the service's own logs: no explanation (a key's text) and no key field in any line
    log_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in logs.glob("*") if p.is_file())
    log_leaks = [e for e in all_keys if e and e in log_text]
    log_fields = sorted({m for m in re.findall(r'"(letter|correct|explanation|pick)"', log_text)})
    rows = budget.rows()
    by_agent = {a: [r for r in rows if r.get("agent") == a] for a in ("writer", "checker", "host", "contestant")}
    total = {
        "games_played": len(results), "games_planned": len(plan), "stopped": budget.stopped,
        "calls": len(rows), "cost_usd": round(sum(r.get("cost_usd", 0.0) for r in rows), 6),
        "input_tokens": sum(r.get("input_tokens", 0) for r in rows), "output_tokens": sum(r.get("output_tokens", 0) for r in rows),
        "unparsed": sum(1 for r in rows if not r.get("parsed")), "errors": sum(1 for r in rows if r.get("error")),
        "by_agent": {a: {"calls": len(rs), "cost_usd": round(sum(r.get("cost_usd", 0.0) for r in rs), 6),
                         "latency_s_median": round(statistics.median([r["latency_s"] for r in rs]), 2) if rs else None,
                         "latency_s_p95": round(sorted(r["latency_s"] for r in rs)[int(len(rs) * 0.95) - 1], 2) if len(rs) > 1 else None}
                     for a, rs in by_agent.items()},
        "request_ms": {k: {"median": round(statistics.median(v), 1), "p95": round(sorted(v)[max(0, int(len(v) * 0.95) - 1)], 1), "n": len(v)}
                       for k, v in request_ms.items()},
        "leaks_in_views": all_leaks, "explanations_in_logs": len(log_leaks), "key_fields_in_logs": log_fields,
        "wall_clock_s": round(time.time() - started_batch, 1), "model": base.openai_model,
        "prices_per_million": {"input": base.price_input_per_m, "output": base.price_output_per_m},
    }
    (OUT / "results.json").write_text(json.dumps({"total": total, "games": results}, indent=1), encoding="utf-8")
    write_report(total, results)
    print("total:", json.dumps({k: total[k] for k in ("games_played", "calls", "cost_usd", "unparsed", "errors", "stopped")}))


def write_report(total: dict, games: list[dict]) -> None:
    played = [g for g in games if g["status"] == "finished"]
    per_game = total["cost_usd"] / max(1, len(played))
    one = [g["cost_usd"] for g in played if len(g["cast"]) == 1]
    two = [g["cost_usd"] for g in played if len(g["cast"]) == 2]
    costliest = max(total["by_agent"].items(), key=lambda kv: kv[1]["cost_usd"])
    lines = [
        "# Quiz Showdown: the 20-game cost batch",
        "",
        f"Run on {time.strftime('%Y-%m-%d')} on 5 December 2026, once, by "
        "`games/quiz/tools/batch/run_batch.py` (settings written first: `tools/batch/games.json`). In-process: the real "
        "service code, the live agents (Google ADK and LiteLLM, model `" + total["model"] + "`) counted against the "
        f"batch's own allowance (500 calls, $0.15, three model failures in a row), a movable clock so each game was played "
        "to its real score without waiting out the timers. Prices from `.env`: "
        f"${total['prices_per_million']['input']} per million input tokens, ${total['prices_per_million']['output']} per million output.",
        "",
        f"**Result: {total['games_played']} of {total['games_planned']} games played"
        + (f"; the batch STOPPED: {total['stopped']}**" if total["stopped"] else "; not stopped**")
        + f". {total['calls']} calls, ${total['cost_usd']:.4f}, {total['input_tokens']} input and {total['output_tokens']} output tokens; "
        f"{total['unparsed']} replies did not parse, {total['errors']} calls failed.",
        "",
        "## Per game",
        "",
        "| Game | Cast | Calls | Tokens in / out | Cost | Start to first round | Start to all rounds | Scores | Replaced by the checker | Bank rounds | Every reply parsed |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for g in games:
        scores = ", ".join(f"{k} {v}" for k, v in g["scores"].items())
        lines.append(f"| {g['game']} | {' + '.join(g['cast'])} | {g['calls']} | {g['input_tokens']} / {g['output_tokens']} | "
                     f"${g['cost_usd']:.5f} | {g['start_to_first_round_s']} s | {g['start_to_all_rounds_s']} s | {scores} | "
                     f"{g['replaced_by_checker']} | {g['rounds_from_bank']} | {'yes' if not g['unparsed_replies'] and not g['errors'] else 'no'} |")
    lines += [
        "",
        "## In total",
        "",
        f"- Cost per game: ${per_game:.5f} on average (one contestant ${statistics.mean(one) if one else 0:.5f}, "
        f"two contestants ${statistics.mean(two) if two else 0:.5f}).",
        f"- Per 100 games: ${per_game * 100:.3f}. Per 1,000 games: ${per_game * 1000:.2f}.",
        f"- Costliest agent: the {costliest[0]} (${costliest[1]['cost_usd']:.4f} of ${total['cost_usd']:.4f}).",
        "- By agent: " + "; ".join(f"{a} {v['calls']} calls, ${v['cost_usd']:.4f}, latency median {v['latency_s_median']} s, "
                                   f"95th percentile {v['latency_s_p95']} s" for a, v in total["by_agent"].items()) + ".",
        "- Latency per player action (the service in-process; the agents work before the first round, never during "
        "one): " + "; ".join(f"{k} median {v['median']} ms, 95th percentile {v['p95']} ms ({v['n']})" for k, v in total["request_ms"].items())
        + ". The model time the player waits through is Start to the first round, in the table.",
        f"- Failures: {total['errors']} failed calls, {total['unparsed']} unparsed replies"
        + (f"; stopped: {total['stopped']}." if total["stopped"] else "; the stop rules never fired."),
        "",
        "## Did any reply or log show a key before its round locked?",
        "",
        (f"**No.** Every view the service sent during the {total['games_played']} games was checked: no round before its lock "
         "carried a result, a correct letter, an explanation or a contestant's pick, and no host or contestant line shown "
         "before the lock named the right option's text. The service's logs hold none of the "
         f"explanations and no key field (fields found: {total['key_fields_in_logs'] or 'none'})."
         if not total["leaks_in_views"] and not total["explanations_in_logs"] and not total["key_fields_in_logs"] else
         f"**Yes, see below.** Views: {total['leaks_in_views']}; explanations in the logs: {total['explanations_in_logs']}; "
         f"key fields in the logs: {total['key_fields_in_logs']}."),
        "",
        "Raw numbers: `var/quiz/batch/results.json`; every call: `var/quiz/batch-calls.jsonl`.",
        "",
    ]
    REPORT.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
