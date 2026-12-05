"""Fridge Wars cost and latency batch against the real model (the assignment brief, section 7).

    .venv\\Scripts\\python scripts\\cost_batch.py            asks "Continue? (y/n)" after showing the expected calls
    .venv\\Scripts\\python scripts\\cost_batch.py --yes      when the go-ahead was already given

One warm-up round (the standard list, not counted), then 20 counted rounds over 20 varied five-item pantries from the
game's own fridge, several with an allergy, so the report also shows how often a dish is served. Every model call is
recorded with its step, times, tokens (from the model's own reply), outcome and retries.

Stop rules, checked before every round and after every call: total cost $0.25, 260 model calls, three failed calls
in a row. Each call and each finished round is appended to a file and flushed to disk at once, so a crash loses at
most the call in flight. Output: var/kitchen/batch/<date>/ (calls.jsonl, rounds.jsonl, calls.csv, report.md).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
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
from app.crew import RoundCancelled, RoundContext, run_round  # noqa: E402
from app.jobs import default_llm_factory  # noqa: E402
from app.llm import KitchenModelError  # noqa: E402
from app.logs import setup_logging  # noqa: E402
from app.store import Store  # noqa: E402

WARMUP = (["tomatoes", "onion", "garlic", "spaghetti", "cheddar cheese"], ["peanut"])
PANTRIES = [   # five items each, all from the game's fridge; an allergy on about half of them
    (["chicken breast", "cooked rice", "broccoli", "garlic", "soy sauce"], []),
    (["salmon fillet", "potatoes", "lemons", "spinach", "butter"], []),
    (["eggs", "mushrooms", "spinach", "cheddar cheese", "sourdough bread"], []),
    (["minced beef", "tomatoes", "onion", "spaghetti", "garlic"], ["milk"]),
    (["firm tofu", "red pepper", "cooked rice", "chilli", "soy sauce"], ["peanut"]),
    (["prawns", "garlic", "chilli", "spaghetti", "lemons"], ["milk"]),
    (["bacon", "eggs", "potatoes", "onion", "parsley"], []),
    (["greek yoghurt", "apples", "peaches", "oranges", "peanut butter"], []),
    (["chicken breast", "sweetcorn", "red pepper", "onion", "cooked rice"], ["gluten"]),
    (["salmon fillet", "cucumber", "cooked rice", "soy sauce", "lemons"], ["eggs"]),
    (["potatoes", "carrots", "onion", "butter", "parsley"], ["milk"]),
    (["tomatoes", "fresh basil", "garlic", "spaghetti", "basil pesto"], ["peanut"]),
    (["minced beef", "potatoes", "carrots", "onion", "mushrooms"], []),
    (["eggs", "tomatoes", "red pepper", "onion", "chilli"], []),
    (["firm tofu", "broccoli", "carrots", "garlic", "cooked rice"], ["soy"]),
    (["chicken breast", "spinach", "mushrooms", "milk", "spaghetti"], ["gluten"]),
    (["sourdough bread", "cheddar cheese", "tomatoes", "bacon", "ketchup"], []),
    (["prawns", "sweetcorn", "cooked rice", "red pepper", "eggs"], ["shellfish"]),
    (["apples", "oranges", "greek yoghurt", "peaches", "lemons"], []),
    (["salmon fillet", "broccoli", "potatoes", "garlic", "lemons"], ["fish"]),
]
FAILED = ("error", "timeout", "empty")


def append(path: Path, row: dict) -> None:
    """One JSON line, flushed and synced at once: a crash loses at most the line being written."""
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


def main() -> int:  # noqa: PLR0915
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="the go-ahead was already given")
    ap.add_argument("--max-cost", type=float, default=0.25)
    ap.add_argument("--max-calls", type=int, default=260)
    ap.add_argument("--max-failures-in-a-row", type=int, default=3)
    ap.add_argument("--practice", action="store_true", help="the free practice model, to check the plumbing")
    ap.add_argument("--out-name", default="", help="output folder name under var/kitchen/batch (default: the date), "
                    "for a second batch on the same day")
    ap.add_argument("--pantry", default="", help="one list (comma-separated) cooked in the warm-up and in all 20 "
                    "counted rounds, with no allergy, instead of the 20 saved pantries (the cost report's scenario)")
    args = ap.parse_args()

    settings = Settings(llm_provider="fake" if args.practice else "openai")
    if args.pantry:
        same = [item.strip() for item in args.pantry.split(",") if item.strip()]
        plan = [("warm-up", same, [])] + [(f"run {i + 1:02d}", same, []) for i in range(len(PANTRIES))]
    else:
        plan = [("warm-up", *WARMUP)] + [(f"run {i + 1:02d}", *p) for i, p in enumerate(PANTRIES)]
    print(f"{len(plan)} rounds (1 warm-up, not counted, and {len(PANTRIES)} counted): 4 to 10 model calls each, "
          f"so {4 * len(plan)} to {10 * len(plan)} calls; about $0.0045 a round at {settings.price_input_per_m} / "
          f"{settings.price_output_per_m} per million tokens, about ${0.0045 * len(plan):.3f} in all. Stops at "
          f"${args.max_cost}, {args.max_calls} calls or {args.max_failures_in_a_row} failed calls in a row.")
    if not args.yes and input("Continue? (y/n) ").strip().lower() != "y":
        return 1

    setup_logging("WARNING")
    out = REPO_ROOT / "var" / "kitchen" / "batch" / (args.out_name or (time.strftime("%Y-%m-%d") +
                                                                     ("-practice" if args.practice else "")))
    if (out / "calls.jsonl").exists():
        # never mix two batches in one folder (it would append to the other's calls and overwrite its report)
        print(f"{out} already holds a batch; give --out-name for a new folder")
        return 1
    out.mkdir(parents=True, exist_ok=True)
    calls_file, rounds_file = out / "calls.jsonl", out / "rounds.jsonl"
    store = Store(out / "batch.db")
    totals = {"calls": 0, "cost": 0.0, "fails_in_a_row": 0, "stop": ""}
    max_round_cost = 0.007

    for label, items, allergies in plan:
        if totals["cost"] + max_round_cost > args.max_cost:
            totals["stop"] = f"cost: ${totals['cost']:.4f} spent, one more round could pass ${args.max_cost}"
        elif totals["calls"] + 10 > args.max_calls:
            totals["stop"] = f"calls: {totals['calls']} made, one more round could pass {args.max_calls}"
        if totals["stop"]:
            break
        request = clean_request(CookIn(ingredients=items, allergies=allergies))
        round_id = store.create_round(f"AA-BATCH{int(time.time()) % 100000:05d}")
        store.submit(round_id, request.as_dict())
        store.set_running(round_id)
        cancel = threading.Event()
        progress = {"attempt": 0, "scores": [], "served": False}
        started = time.time()
        cost_before = totals["cost"]

        def sink(kind: str, stage: str, attempt: int, payload: dict, _rid=round_id, _p=progress) -> None:
            _p["attempt"] = attempt
            store.add_event(_rid, kind, stage, attempt, payload)
            if kind == "verdict":
                _p["scores"].append(payload.get("score"))

        def recorder(row: dict, _rid=round_id, _label=label, _p=progress, _cancel=cancel) -> None:
            store.record_call(_rid, "batch", _p["attempt"], row)
            append(calls_file, {"round": _label, "round_id": _rid, "attempt": _p["attempt"], **row})
            totals["calls"] += 1
            totals["cost"] += row.get("cost_usd") or 0.0
            totals["fails_in_a_row"] = totals["fails_in_a_row"] + 1 if row["outcome"] in FAILED else 0
            if totals["fails_in_a_row"] >= args.max_failures_in_a_row:
                totals["stop"] = f"{totals['fails_in_a_row']} failed calls in a row"
            elif totals["cost"] >= args.max_cost:
                totals["stop"] = f"cost limit ${args.max_cost} reached"
            elif totals["calls"] >= args.max_calls:
                totals["stop"] = f"call limit {args.max_calls} reached"
            if totals["stop"]:
                _cancel.set()

        ctx = RoundContext(round_id, request, default_llm_factory(settings)(recorder), sink, cancel)
        outcome, error = "", ""
        try:
            state = run_round(ctx)
            outcome = state.outcome
            store.finish(round_id, state.outcome, final_score=state.final_score, redos=state.redos_used,
                         attempts=state.attempts)
            final, redos, attempts = state.final_score, state.redos_used, state.attempts
        except KitchenModelError as e:
            outcome, error, final, redos, attempts = "failed", e.reason, None, None, progress["attempt"]
        except RoundCancelled:
            outcome, error, final, redos, attempts = "stopped", totals["stop"], None, None, progress["attempt"]
        calls = store.calls(round_id)
        row = {"round": label, "round_id": round_id, "counted": label != "warm-up", "ingredients": items,
               "allergies": allergies, "outcome": outcome, "error": error, "final_score": final,
               "scores": progress["scores"], "redos": redos, "attempts": attempts, "calls": len(calls),
               "input_tokens": sum(c["input_tokens"] for c in calls),
               "output_tokens": sum(c["output_tokens"] for c in calls),
               "cost_usd": round(totals["cost"] - cost_before, 6), "wall_s": round(time.time() - started, 2),
               "failed_calls": sum(1 for c in calls if c["outcome"] in FAILED),
               "retries": sum(c["retries"] or 0 for c in calls)}
        append(rounds_file, row)
        max_round_cost = max(max_round_cost, row["cost_usd"] * 1.3)
        print(f"{label:8} {outcome:8} score {final!s:4} scores {progress['scores']} calls {len(calls):2} "
              f"cost ${row['cost_usd']:.6f} wall {row['wall_s']:5.1f}s  total {totals['calls']} calls "
              f"${totals['cost']:.6f}", flush=True)
        if totals["stop"]:
            break

    report(out, totals, settings)
    print(f"STOP: {totals['stop'] or 'all rounds played'}; {totals['calls']} calls, ${totals['cost']:.6f}")
    return 0


def report(out: Path, totals: dict, settings: Settings) -> None:
    rounds = [json.loads(line) for line in (out / "rounds.jsonl").read_text(encoding="utf-8").splitlines()]
    calls = [json.loads(line) for line in (out / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    with (out / "calls.csv").open("w", newline="", encoding="utf-8") as f:
        fields = ["round", "round_id", "attempt", "step", "started_at", "ended_at", "latency_s", "input_tokens",
                  "output_tokens", "reasoning_tokens", "cost_usd", "outcome", "retries", "model"]
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(calls)
    counted = [r for r in rounds if r["counted"]]
    ids = {r["round_id"] for r in counted}
    cc = [c for c in calls if c["round_id"] in ids]
    n = max(len(counted), 1)
    lat = [c["latency_s"] for c in cc]
    walls = [r["wall_s"] for r in counted]
    costs = [r["cost_usd"] for r in counted]
    by_step: dict[str, list[float]] = {}
    for c in cc:
        by_step.setdefault(c["step"], []).append(c["cost_usd"] or 0.0)
    served = [r for r in counted if r["outcome"] == "served"]
    judged = [s for r in counted for s in r["scores"] if s is not None]
    avg_cost = statistics.mean(costs) if costs else 0.0
    lines = [
        f"# Fridge Wars cost and latency batch ({out.name})", "",
        f"Model `{settings.openai_model}`, prices ${settings.price_input_per_m} / ${settings.price_output_per_m} per "
        f"million input / output tokens. {len(rounds)} rounds played ({len(counted)} counted, the warm-up not "
        f"counted); stop: {totals['stop'] or 'all rounds played'}. Spent in all: {totals['calls']} calls, "
        f"${totals['cost']:.6f}.", "",
        "| Measure | Value |", "|---|---|",
        f"| Served | {len(served)} of {len(counted)} ({100 * len(served) / n:.0f} %) |",
        f"| Outcomes | " + ", ".join(f"{o} {sum(1 for r in counted if r['outcome'] == o)}"
                                       for o in sorted({r['outcome'] for r in counted})) + " |",
        f"| Judge's scores (every judged attempt) | " + ", ".join(f"{s}: {judged.count(s)}"
                                                               for s in sorted(set(judged))) + " |",
        f"| Model calls per game | average {len(cc) / n:.1f}, maximum {max((r['calls'] for r in counted), default=0)} |",
        f"| Latency per call | average {statistics.mean(lat) if lat else 0:.2f} s, p50 {pct(lat, 0.5):.2f} s, "
        f"p95 {pct(lat, 0.95):.2f} s |",
        f"| Latency per player action (submit to verdict = one round) | p50 {pct(walls, 0.5):.1f} s, "
        f"p95 {pct(walls, 0.95):.1f} s |",
        f"| Latency per whole game | average {statistics.mean(walls) if walls else 0:.1f} s, p95 {pct(walls, 0.95):.1f} s |",
        f"| Tokens per game | input {sum(r['input_tokens'] for r in counted) / n:.0f}, output "
        f"{sum(r['output_tokens'] for r in counted) / n:.0f} (average) |",
        f"| Cost per game | average ${avg_cost:.6f}, most expensive ${max(costs, default=0):.6f} |",
        f"| Error rate / retry rate | {100 * sum(1 for c in cc if c['outcome'] in FAILED) / max(len(cc), 1):.1f} % "
        f"of calls failed, {100 * sum(c['retries'] or 0 for c in cc) / max(len(cc), 1):.1f} % retried |",
        f"| Estimated cost per 100 / 1,000 games | ${100 * avg_cost:.3f} / ${1000 * avg_cost:.2f} |", "",
        "Cost by step (counted rounds): " + ", ".join(
            f"{k} ${sum(v):.6f} ({100 * sum(v) / max(sum(costs), 1e-9):.0f} %)"
            for k, v in sorted(by_step.items(), key=lambda kv: -sum(kv[1]))) + ".", "",
        "| Round | Pantry | Allergy | Outcome | Scores | Calls | Cost | Time |", "|---|---|---|---|---|---|---|---|",
    ]
    for r in rounds:
        lines.append(f"| {r['round']} | {', '.join(r['ingredients'])} | {', '.join(r['allergies']) or '-'} | "
                     f"{r['outcome']}{' (' + r['error'] + ')' if r['error'] else ''} | "
                     f"{', '.join(str(s) for s in r['scores']) or '-'} | {r['calls']} | ${r['cost_usd']:.6f} | "
                     f"{r['wall_s']:.0f} s |")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
