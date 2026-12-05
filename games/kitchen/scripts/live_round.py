"""Developer check: play one Fridge Wars round against the real model (OpenAI, key from the repository .env) without
the web page or the gateway, and print every event and every model call with its token counts.

    .venv\\Scripts\\python scripts\\live_round.py tomatoes onion garlic spaghetti "cheddar cheese" --allergy peanut

Spends real tokens (4 to 10 model calls). Rounds are stored in a throwaway database under var/kitchen/live/.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

for _name, _value in (("CREWAI_DISABLE_TELEMETRY", "true"), ("OTEL_SDK_DISABLED", "true"),
                      ("CREWAI_TRACING_ENABLED", "false"), ("CREWAI_DISABLE_TRACKING", "true")):
    os.environ.setdefault(_name, _value)
for _stream in (sys.stdout, sys.stderr):
    _stream.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cleaning import CookIn, clean_request  # noqa: E402
from app.config import REPO_ROOT, Settings  # noqa: E402
from app.crew import RoundContext, run_round  # noqa: E402
from app.jobs import default_llm_factory  # noqa: E402
from app.llm import KitchenModelError  # noqa: E402
from app.logs import setup_logging  # noqa: E402
from app.store import Store  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("ingredients", nargs="+")
    parser.add_argument("--allergy", action="append", default=[])
    args = parser.parse_args()

    settings = Settings(llm_provider="openai")
    setup_logging("WARNING")
    store = Store(REPO_ROOT / "var" / "kitchen" / "live" / "live.db")
    request = clean_request(CookIn(ingredients=args.ingredients, allergies=args.allergy))
    round_id = store.create_round(f"AA-LIVE{int(time.time()) % 10000:04d}")
    store.submit(round_id, request.as_dict())
    store.set_running(round_id)
    progress = {"attempt": 0}
    started = time.time()

    def sink(kind: str, stage: str, attempt: int, payload: dict) -> None:
        progress["attempt"] = attempt
        store.add_event(round_id, kind, stage, attempt, payload)
        print(f"[{time.time() - started:6.1f}s] {kind:14} {stage:22} attempt {attempt}")
        if kind != "stage":
            print("    " + json.dumps(payload, ensure_ascii=False)[:1500])

    def recorder(row: dict) -> None:
        store.record_call(round_id, "live", progress["attempt"], row)
        thinking = f" (thinking {row['reasoning_tokens']})" if row.get("reasoning_tokens") is not None else ""
        print(f"    CALL {row['step']:17} {row['latency_s']:6.2f}s in={row['input_tokens']:5} "
              f"out={row['output_tokens']:5}{thinking} {row['outcome']} retries={row['retries']} "
              f"model={row['model']} cost=${row['cost_usd']:.6f}")

    ctx = RoundContext(round_id, request, default_llm_factory(settings)(recorder), sink, threading.Event())
    try:
        state = run_round(ctx)
    except KitchenModelError as error:
        # a failed call is a row in the table above and one line here, not a traceback
        state = None
        print(f"\nOUTCOME failed  model error: {error.reason}  attempt {progress['attempt']}  "
              f"wall {time.time() - started:.1f}s")
    if state is not None:
        store.finish(round_id, state.outcome, final_score=state.final_score, redos=state.redos_used,
                     attempts=state.attempts)
        print(f"\nOUTCOME {state.outcome}  final score {state.final_score}  redos {state.redos_used}  "
              f"attempts {state.attempts}  wall {time.time() - started:.1f}s")
    calls = store.calls(round_id)
    print(f"calls {len(calls)}  input tokens {sum(c['input_tokens'] for c in calls)}  "
          f"output tokens {sum(c['output_tokens'] for c in calls)}  "
          f"cost ${sum(c['cost_usd'] or 0 for c in calls):.6f}  "
          f"(prices per million: input {settings.price_input_per_m}, output {settings.price_output_per_m})")


if __name__ == "__main__":
    main()
