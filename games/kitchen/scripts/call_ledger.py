"""The running table of real model calls for an approved allowance (step 4: at most 40 calls and $0.05), read from the
kitchen's own call log. Only real calls count (the practice model's rows are left out), from a start mark kept in a
file so a restart cannot lose the count. Retries count as calls. Reads the database only; prints no secret.

    python scripts/call_ledger.py --mark          # set the start mark (once, before the first real call)
    python scripts/call_ledger.py                 # rewrite the table and print the totals
"""

from __future__ import annotations

import argparse
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DB = ROOT / "var" / "kitchen" / "kitchen.db"
MARK = ROOT / "var" / "kitchen" / "real-rounds-start.txt"
OUT = ROOT / "var" / "kitchen" / "real-rounds-2026-12-05.md"
LIMIT_CALLS, LIMIT_COST = 40, 0.05


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mark", action="store_true")
    args = ap.parse_args()
    if args.mark:
        if MARK.exists():
            print("mark already set:", MARK.read_text().strip())
            return
        MARK.write_text(f"{time.time():.3f}\n")
        print("mark set")
        return
    since = float(MARK.read_text().strip())
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = db.execute("SELECT round_id, step, attempt, input_tokens, output_tokens, cost_usd, latency_s, outcome, "
                      "retries, model, started_at FROM model_calls WHERE model != 'fake' AND started_at >= ? "
                      "ORDER BY started_at", (since,)).fetchall()
    rounds: list[str] = []
    lines = ["# Real model calls on the game page (step 4; allowance: 40 calls, $0.05)", "",
             "| Round | Call | Agent | Attempt | Input tokens | Output tokens | Cost | Latency | Parsed | Retries | Model |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    calls = cost = 0
    for n, (rid, step, attempt, tin, tout, usd, lat, outcome, retries, model, _at) in enumerate(rows, start=1):
        if rid not in rounds:
            rounds.append(rid)
        calls += 1 + (retries or 0)
        cost += usd or 0.0
        lines.append(f"| {rounds.index(rid) + 1} ({rid[:6]}) | {n} | {step} | {attempt} | {tin} | {tout} | "
                     f"${(usd or 0):.6f} | {lat:.1f} s | {'yes' if outcome == 'ok' else outcome} | {retries} | {model} |")
    lines += ["", f"Total: {calls} calls (rows plus retries) in {len(rounds)} rounds, ${cost:.6f}. "
              f"Left: {LIMIT_CALLS - calls} calls, ${LIMIT_COST - cost:.6f}."]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"calls {calls} rounds {len(rounds)} cost ${cost:.6f} left {LIMIT_CALLS - calls} calls ${LIMIT_COST - cost:.6f}")


if __name__ == "__main__":
    main()
