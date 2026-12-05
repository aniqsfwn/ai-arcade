"""Fridge Wars cost report rows: one CSV row per real model call of a 20-round batch (the warm-up round is not
written), for the shared cost report. The grader recomputes every number from these rows, so they come from the
batch's own call log, never from estimates.

    python scripts/report_rows.py --standard --runs 20 --yes --out reports/parts/kitchen_calls.csv
        the cost report's scenario (brief section 7): the same standard list of five ingredients, STANDARD below, in
        the warm-up and in every one of the 20 runs; plays it with scripts/cost_batch.py (real model calls, which cost
        money) and converts it
    python scripts/report_rows.py --standard --practice --out var/kitchen/practice_calls.csv
        the same on the free practice model, to check the plumbing (its rows are not the report's)
    python scripts/report_rows.py --runs 20 --yes --out reports/parts/kitchen_calls.csv
        the 20 saved, varied pantries of the cost batches instead
    python scripts/report_rows.py --from-batch var/kitchen/batch/2026-12-05-batch3 --out reports/parts/kitchen_calls.csv
        converts a batch that has already been played (no model call)

Columns: game,run,step,started_at,ended_at,latency_s,input_tokens,output_tokens,cost_usd,outcome,retries,model
- run: 1 to 20 (the counted rounds, in the batch's fixed pantry order); step: the agent's task name;
- times: ISO 8601 UTC; cost_usd: the call's input and output tokens times the prices in .env, recomputed here and
  checked against the batch's own record; outcome: ok or error; model: the model named in .env.
Reads .env through the service's settings; prints no value from it.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402

# The standard list of five for the cost report: plain everyday food, no allergen in any of it, every item on the
# fridge's shelves, cooked with no allergy declared.
STANDARD = ["chicken breast", "potatoes", "carrots", "onion", "garlic"]

HEADER = ["game", "run", "step", "started_at", "ended_at", "latency_s", "input_tokens", "output_tokens", "cost_usd",
          "outcome", "retries", "model"]


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def convert(folder: Path, out: Path, practice: bool = False) -> dict:
    settings = Settings()
    pin, pout = settings.price_input_per_m, settings.price_output_per_m
    rows, mismatched, models = [], 0, set()
    for line in (folder / "calls.jsonl").read_text(encoding="utf-8").splitlines():
        call = json.loads(line)
        if not call["round"].startswith("run "):         # the warm-up is not written
            continue
        tin, tout = int(call["input_tokens"] or 0), int(call["output_tokens"] or 0)
        cost = round(tin * pin / 1e6 + tout * pout / 1e6, 8)
        if abs(cost - float(call.get("cost_usd") or 0.0)) > 1e-6:
            mismatched += 1
        models.add(call["model"])
        rows.append({"game": "kitchen", "run": int(call["round"].split()[1]), "step": call["step"],
                     "started_at": iso(call["started_at"]), "ended_at": iso(call["ended_at"]),
                     "latency_s": round(float(call["latency_s"]), 3), "input_tokens": tin, "output_tokens": tout,
                     "cost_usd": f"{cost:.8f}", "outcome": "ok" if call["outcome"] == "ok" else "error",
                     "retries": int(call.get("retries") or 0), "model": call["model"]})
    if not practice and models != {settings.openai_model}:
        raise SystemExit("the batch's calls were not all made with the model named in .env")
    if not practice and mismatched:
        raise SystemExit(f"{mismatched} recorded costs differ from tokens times the prices in .env")
    runs = sorted({r["run"] for r in rows})
    if runs != list(range(1, 21)):
        raise SystemExit(f"expected runs 1 to 20, found {runs}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(rows)
    return {"rows": len(rows), "runs": len(runs), "cost_usd": round(sum(float(r["cost_usd"]) for r in rows), 6),
            "errors": sum(r["outcome"] == "error" for r in rows), "out": str(out)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--yes", action="store_true", help="the go-ahead for real model calls was already given")
    ap.add_argument("--out", default="reports/parts/kitchen_calls.csv")
    ap.add_argument("--from-batch", default="", help="convert this finished batch folder instead of playing one")
    ap.add_argument("--standard", action="store_true", help="the same standard list of five in every run")
    ap.add_argument("--practice", action="store_true", help="the free practice model (a plumbing check)")
    args = ap.parse_args()
    out = Path(args.out) if Path(args.out).is_absolute() else REPO / args.out
    if args.from_batch:
        folder = Path(args.from_batch) if Path(args.from_batch).is_absolute() else REPO / args.from_batch
    else:
        if args.runs != 20:
            raise SystemExit("the batch plays its 20 fixed pantries: --runs 20")
        name = time.strftime("%Y-%m-%d-rows-%H%M") + ("-practice" if args.practice else "")
        cmd = [sys.executable, str(ROOT / "scripts" / "cost_batch.py"), "--out-name", name]
        cmd += (["--yes"] if args.yes or args.practice else []) + (["--practice"] if args.practice else [])
        cmd += (["--pantry", ", ".join(STANDARD)] if args.standard else [])
        if subprocess.call(cmd, cwd=ROOT) != 0:
            return 1
        folder = REPO / "var" / "kitchen" / "batch" / name
    print(json.dumps(convert(folder, out, practice=args.practice)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
