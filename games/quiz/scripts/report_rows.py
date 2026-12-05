"""Cost report rows for Quiz Showdown: plays real games with a fixed script and writes ONE ROW PER MODEL CALL.

A 20-game batch, with the same stop rules as the first one (app/agents/budget.py: at most 500
calls, at most $0.15, and three model failures in a row), counted against its own ledger. One warm-up game is played
first on the same script and is NOT written (it loads LiteLLM's tokenizer and opens the connection, so the first
written call is not slowed by that); it does count towards the stop rules.

Each game runs in-process with the real service code (app.main.create_app), the live agents (Google ADK and LiteLLM on
OpenAI, the model and prices from .env), a movable clock (each game is played to its real score without waiting out
the timers) and a stand-in gateway. The game settings are the first batch's: tools/batch/games.json, game k for run k.

Columns: game,run,step,started_at,ended_at,latency_s,input_tokens,output_tokens,cost_usd,outcome,retries,model
- step: the agent that made the call (writer, checker, host, contestant)
- started_at, ended_at: ISO 8601 UTC, taken around the call; latency_s is their difference
- cost_usd: input_tokens * PRICE_INPUT_PER_M / 1e6 + output_tokens * PRICE_OUTPUT_PER_M / 1e6, from .env
- outcome: ok, or error when the call failed or its reply did not parse into the agent's schema
- retries: how many earlier calls in the same game made the identical request (the contestant asked again)
- model: OPENAI_MODEL from .env

Run from the repository root (about ten minutes; real calls, so it needs --yes):
  games\\quiz\\.venv\\Scripts\\python games\\quiz\\scripts\\report_rows.py --runs 20 --yes --out reports/parts/quiz_calls.csv
A relative --out is taken from the repository root. It never prints or stores a key, a prompt or a reply.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import random
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # games/quiz
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "batch"))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.agents import models as agent_models  # noqa: E402
from app.agents import pipeline  # noqa: E402
from app.agents.budget import BATCH_FAILURES_IN_A_ROW, BATCH_MAX_CALLS, BATCH_MAX_COST_USD, Budget  # noqa: E402
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import LETTERS  # noqa: E402
from app.profiles import PROFILES  # noqa: E402
from run_batch import Clock, keys_of, with_profiles  # noqa: E402

HEADER = ["game", "run", "step", "started_at", "ended_at", "latency_s", "input_tokens", "output_tokens", "cost_usd",
          "outcome", "retries", "model"]
WORK = REPO / "var" / "quiz" / "report-rows"


def play(g: dict, run: int, base: Settings, budget: Budget) -> str:
    """One game on the fixed script: start, wait for the preparation, then every round: open it, wait out the
    introduction, answer (the right letter with the game's player_knows chance, a seeded guess otherwise), wait out the
    timer. Returns the game's final status."""
    PROFILES.clear()
    PROFILES.update(copy.deepcopy(SHIPPED_PROFILES))
    with_profiles(g["profiles"])
    pipeline.CATEGORIES = tuple(g["categories"])
    common = {"quiz_data_dir": str(WORK / "data"), "log_dir": str(WORK / "logs"), "quiz_contestants": ",".join(g["cast"]),
              "gateway_internal_url": "http://gateway.test", "log_level": "INFO"}
    practice = base.model_copy(update={**common, "quiz_agents_live": False})
    live = base.model_copy(update={**common, "quiz_agents_live": True})
    clock = Clock(time.time())
    app = create_app(practice, clock=clock, gateway_transport=httpx.MockTransport(lambda _: httpx.Response(201, json={"ok": True})))
    app.state.models = agent_models.models_for(live, budget)
    rng = random.Random(f"report-rows:{g['game']}")
    with TestClient(app) as c:
        c.headers.update({"X-Internal-Secret": live.internal_secret, "X-Player-Id": f"AA-ROWS{run:04d}"})

        def call(method: str, path: str, body: dict | None = None) -> dict:
            reply = c.request(method, path, json=body)
            if reply.status_code not in (200, 201):
                raise RuntimeError(f"run {run}: {method} {path} answered {reply.status_code}")
            return reply.json()

        gid = call("POST", "/games", {})["id"]
        t0 = time.perf_counter()
        while call("GET", f"/games/{gid}")["status"] == "preparing":
            if time.perf_counter() - t0 > 240:
                raise RuntimeError(f"run {run}: the game never finished preparing")
            time.sleep(0.1)
        keys = keys_of(WORK / "data", gid)
        for n in range(1, live.quiz_rounds + 1):
            call("POST", f"/games/{gid}/open", {"round": n})
            clock.advance(live.quiz_intro_seconds + 0.5)
            call("GET", f"/games/{gid}")
            pick = keys[n][0] if rng.random() < g["player_knows"] else rng.choice(LETTERS)
            call("POST", f"/games/{gid}/answer", {"round": n, "option": pick, "nonce": f"rows-{run:03d}-round-{n}"})
            clock.advance(live.quiz_round_seconds + live.quiz_grace_seconds + 1)
            call("GET", f"/games/{gid}")
        return call("GET", f"/games/{gid}")["status"]


def rows_for(run: int, ledger_rows: list[dict], base: Settings) -> list[list]:
    out, seen = [], {}
    for r in sorted(ledger_rows, key=lambda r: r["started_at"]):
        started = datetime.fromisoformat(r["started_at"].replace("Z", "+00:00"))
        ended = datetime.fromisoformat(r["ended_at"].replace("Z", "+00:00"))
        tokens_in, tokens_out = int(r.get("input_tokens", 0)), int(r.get("output_tokens", 0))
        cost = tokens_in * base.price_input_per_m / 1e6 + tokens_out * base.price_output_per_m / 1e6
        retries = seen.get(r["request"], 0)
        seen[r["request"]] = retries + 1
        outcome = "error" if r.get("error") or not r.get("parsed", False) else "ok"
        out.append(["quiz", run, r["agent"], r["started_at"], r["ended_at"], f"{(ended - started).total_seconds():.3f}",
                    tokens_in, tokens_out, f"{cost:.8f}", outcome, retries, base.openai_model])
    return out


def main() -> int:
    global SHIPPED_PROFILES
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--yes", action="store_true", help="confirm that real, paid model calls may be made")
    parser.add_argument("--out", default="reports/parts/quiz_calls.csv")
    parser.add_argument("--max-calls", type=int, default=BATCH_MAX_CALLS,
                        help="stop rule on model calls; 21 games with three contestants need about 630")
    options = parser.parse_args()
    if not options.yes:
        print("This makes real, paid model calls. Run again with --yes to confirm.")
        return 2
    base = Settings()  # .env: the provider, the model and the prices (the key stays inside the settings object)
    if base.llm_provider != "openai" or not base.price_input_per_m or not base.price_output_per_m:
        print("LLM_PROVIDER is not openai or the prices are not set in .env: nothing run.")
        return 2
    plan = json.loads((ROOT / "tools" / "batch" / "games.json").read_text(encoding="utf-8"))["games"]
    if not 1 <= options.runs <= len(plan):
        print(f"--runs must be 1 to {len(plan)}")
        return 2
    out = Path(options.out)
    out = out if out.is_absolute() else REPO / out
    out.parent.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    ledger = WORK / f"calls-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    budget = Budget(ledger, options.max_calls, BATCH_MAX_COST_USD, BATCH_FAILURES_IN_A_ROW)
    SHIPPED_PROFILES = copy.deepcopy(PROFILES)
    shipped_categories = pipeline.CATEGORIES
    written: list[list] = []
    try:
        print("warm-up game (not written)", flush=True)
        play(plan[0], 0, base, budget)
        for run in range(1, options.runs + 1):
            if budget.stopped:
                break
            before = len(budget.rows())
            status = play(plan[run - 1], run, base, budget)
            rows = rows_for(run, budget.rows()[before:], base)
            written.extend(rows)
            print(f"run {run:2d}: {status}, {len(rows)} calls, ${sum(float(r[8]) for r in rows):.6f}", flush=True)
    finally:
        PROFILES.clear()
        PROFILES.update(SHIPPED_PROFILES)
        pipeline.CATEGORIES = shipped_categories
        with out.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(HEADER)
            writer.writerows(written)
    calls, cost = budget.spent()
    print(f"written: {len(written)} rows to {out}; all calls including the warm-up: {calls}, ${cost:.6f}"
          + (f"; STOPPED: {budget.stopped}" if budget.stopped else ""))
    return 1 if budget.stopped else 0


SHIPPED_PROFILES: dict = {}

if __name__ == "__main__":
    sys.exit(main())
