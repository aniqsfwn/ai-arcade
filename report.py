"""Cost and latency report for the whole arcade (brief section 7 and 10.1).

    python report.py --runs 20 --yes        # play 20 real games per game, then write the report
    python report.py --merge-only           # rebuild the report from the rows already recorded

What it does:
  1. Shows the expected number of model calls and asks "Continue? (y/n)" (skipped with --yes).
  2. Runs each game's own recorder, games/<game>/scripts/report_rows.py, with that game's virtual environment.
     Each recorder plays one warm-up game that is not recorded, then the fixed scenario N times against the real
     model, and writes one row per model call to reports/parts/<game>_calls.csv. Each recorder has its own
     spending limit and stops early when it is reached.
  3. Merges the three files into reports/cost_report_<date>.csv, computes reports/summary.json from those rows
     and nothing else, and writes the readable reports/cost_report_<date>.md.

Token counts in the rows come from the model's own reply. Prices are read from .env (PRICE_INPUT_PER_M and
PRICE_OUTPUT_PER_M, US dollars per million tokens), so a price change needs no code change. This script reads
only those two names and OPENAI_MODEL from .env and never prints any other value.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"
PARTS = REPORTS / "parts"
GAMES = ["mystery", "kitchen", "quiz"]
TITLES = {"mystery": "Midnight Mansion (LangGraph)", "kitchen": "Fridge Wars (CrewAI)",
          "quiz": "Quiz Showdown (Google ADK)"}
HEADER = ["game", "run", "step", "started_at", "ended_at", "latency_s", "input_tokens", "output_tokens",
          "cost_usd", "outcome", "retries", "model"]
# Used only for the "expected calls" line shown before a run; the report itself is computed from the rows.
EXPECTED_CALLS_PER_GAME = {"mystery": 8, "kitchen": 8, "quiz": 20}


def env_value(name: str) -> str:
    """One named setting: the process environment first, then the .env file. Nothing else is read from it."""
    if os.environ.get(name):
        return os.environ[name]
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def venv_python(game: str) -> str:
    base = ROOT / "games" / game / ".venv"
    for candidate in (base / "Scripts" / "python.exe", base / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def record(game: str, runs: int) -> int:
    script = ROOT / "games" / game / "scripts" / "report_rows.py"
    out = PARTS / f"{game}_calls.csv"
    if not script.exists():
        print(f"[{game}] no recorder at {script.relative_to(ROOT)}; keeping the rows already in {out.name}")
        return 1
    cmd = [venv_python(game), str(script), "--runs", str(runs), "--yes", "--out", str(out)]
    print(f"[{game}] recording {runs} games ...", flush=True)
    return subprocess.run(cmd, cwd=str(ROOT / "games" / game)).returncode


def percentile(values: list[float], p: float) -> float:
    """Linear interpolation between closest ranks (the same rule as numpy's default)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * p / 100.0
    low = int(k)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (k - low)


def parse_time(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def load_rows() -> list[dict]:
    rows: list[dict] = []
    for game in GAMES:
        path = PARTS / f"{game}_calls.csv"
        if not path.exists():
            print(f"[{game}] no rows: {path.relative_to(ROOT)} is missing")
            continue
        with path.open(newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                missing = [name for name in HEADER if name not in row]
                if missing:
                    raise SystemExit(f"{path.name}: missing columns {missing}")
                rows.append({name: row[name] for name in HEADER})
    return rows


def summarise(game_rows: list[dict]) -> dict:
    runs: dict[str, list[dict]] = {}
    for row in game_rows:
        runs.setdefault(row["run"], []).append(row)
    call_latency = [float(r["latency_s"]) for r in game_rows]
    game_latency, game_cost, game_in, game_out, game_calls = [], [], [], [], []
    for calls in runs.values():
        start = min(parse_time(r["started_at"]) for r in calls)
        end = max(parse_time(r["ended_at"]) for r in calls)
        game_latency.append((end - start).total_seconds())
        game_cost.append(sum(float(r["cost_usd"]) for r in calls))
        game_in.append(sum(int(r["input_tokens"]) for r in calls))
        game_out.append(sum(int(r["output_tokens"]) for r in calls))
        game_calls.append(len(calls))
    count = max(len(runs), 1)
    errors = sum(1 for r in game_rows if r["outcome"] != "ok")
    retried = sum(1 for r in game_rows if int(r["retries"] or 0) > 0)
    by_step: dict[str, float] = {}
    for r in game_rows:
        by_step[r["step"]] = by_step.get(r["step"], 0.0) + float(r["cost_usd"])
    return {
        "runs": len(runs),
        "calls_avg": round(sum(game_calls) / count, 3),
        "calls_max": max(game_calls, default=0),
        "latency_call_avg": round(sum(call_latency) / max(len(call_latency), 1), 3),
        "latency_call_p50": round(percentile(call_latency, 50), 3),
        "latency_call_p95": round(percentile(call_latency, 95), 3),
        "latency_game_avg": round(sum(game_latency) / count, 3),
        "latency_game_p95": round(percentile(game_latency, 95), 3),
        "tokens_in_avg": round(sum(game_in) / count, 1),
        "tokens_out_avg": round(sum(game_out) / count, 1),
        "cost_game_avg": round(sum(game_cost) / count, 6),
        "cost_game_max": round(max(game_cost, default=0.0), 6),
        "error_rate": round(errors / max(len(game_rows), 1), 4),
        "retry_rate": round(retried / max(len(game_rows), 1), 4),
        "calls_total": len(game_rows),
        "cost_total": round(sum(game_cost), 6),
        "costliest_step": max(by_step, key=by_step.get) if by_step else "",
        "costliest_step_share": round(max(by_step.values()) / max(sum(by_step.values()), 1e-12), 3) if by_step else 0,
    }


def price_check(rows: list[dict], price_in: float, price_out: float) -> int:
    wrong = 0
    for r in rows:
        expected = int(r["input_tokens"]) * price_in / 1e6 + int(r["output_tokens"]) * price_out / 1e6
        if abs(expected - float(r["cost_usd"])) > 1e-7:
            wrong += 1
    return wrong


def write_report(rows: list[dict], date: str) -> None:
    REPORTS.mkdir(exist_ok=True)
    csv_path = REPORTS / f"cost_report_{date}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(rows)

    price_in = float(env_value("PRICE_INPUT_PER_M") or 0)
    price_out = float(env_value("PRICE_OUTPUT_PER_M") or 0)
    models = sorted({r["model"] for r in rows})
    summary: dict = {"date": date, "model": env_value("OPENAI_MODEL") or (models[0] if models else ""),
                     "price_input_per_m": price_in, "price_output_per_m": price_out, "games": []}
    for game in GAMES:
        game_rows = [r for r in rows if r["game"] == game]
        if game_rows:
            summary[game] = summarise(game_rows)
            summary["games"].append(game)
    if rows:
        per_game = [summary[g] for g in summary["games"]]
        summary["arcade"] = {
            "games_played": sum(s["runs"] for s in per_game),
            "calls_total": len(rows),
            "cost_total": round(sum(s["cost_total"] for s in per_game), 6),
            "cost_game_avg": round(sum(s["cost_total"] for s in per_game) / max(sum(s["runs"] for s in per_game), 1), 6),
            "latency_call_avg": round(sum(float(r["latency_s"]) for r in rows) / len(rows), 3),
            "latency_call_p50": round(percentile([float(r["latency_s"]) for r in rows], 50), 3),
            "latency_call_p95": round(percentile([float(r["latency_s"]) for r in rows], 95), 3),
            "error_rate": round(sum(1 for r in rows if r["outcome"] != "ok") / len(rows), 4),
        }
    (REPORTS / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    lines = [f"# Cost and latency report, {date}", "",
             f"Model: `{summary['model']}`. Prices from `.env`: ${price_in:g} per million input tokens and "
             f"${price_out:g} per million output tokens. Every number below is computed by `report.py` from the "
             f"rows of `cost_report_{date}.csv` (one row per model call; the warm-up game of each batch is not in "
             "the file). Percentiles use linear interpolation between closest ranks. The length of a game is the "
             "time from the start of its first model call to the end of its last.", ""]
    mismatches = price_check(rows, price_in, price_out) if price_in or price_out else None
    if mismatches is not None:
        lines += [f"Check: {len(rows) - mismatches} of {len(rows)} rows have a cost equal to tokens times price.", ""]
    for game in summary["games"]:
        s = summary[game]
        lines += [f"## {TITLES[game]}", "",
                  "| Measure | Value |", "|---|---|",
                  f"| Games counted | {s['runs']} |",
                  f"| Model calls per game | {s['calls_avg']:g} average, {s['calls_max']} maximum |",
                  f"| Latency per call | {s['latency_call_avg']:g} s average, {s['latency_call_p50']:g} s p50, "
                  f"{s['latency_call_p95']:g} s p95 |",
                  f"| Latency per whole game | {s['latency_game_avg']:g} s average, {s['latency_game_p95']:g} s p95 |",
                  f"| Tokens per game | {s['tokens_in_avg']:g} input, {s['tokens_out_avg']:g} output, average |",
                  f"| Cost per game | ${s['cost_game_avg']:.6f} average, ${s['cost_game_max']:.6f} most expensive run |",
                  f"| Error rate | {s['error_rate'] * 100:.1f} percent of calls |",
                  f"| Retry rate | {s['retry_rate'] * 100:.1f} percent of calls |",
                  f"| Estimated cost per 100 games | ${s['cost_game_avg'] * 100:.4f} |",
                  f"| Estimated cost per 1,000 games | ${s['cost_game_avg'] * 1000:.2f} |",
                  f"| Step that costs the most | `{s['costliest_step']}`, {s['costliest_step_share'] * 100:.0f} percent "
                  "of this game's cost |", ""]
        note = PARTS / f"{game}_notes.md"
        if note.exists():
            lines += [note.read_text(encoding="utf-8").strip(), ""]
    if rows:
        a = summary["arcade"]
        lines += ["## Whole arcade", "", "| Measure | Value |", "|---|---|",
                  f"| Games counted | {a['games_played']} |", f"| Model calls | {a['calls_total']} |",
                  f"| Total cost of this report | ${a['cost_total']:.6f} |",
                  f"| Cost per game, all games together | ${a['cost_game_avg']:.6f} |",
                  f"| Latency per call | {a['latency_call_avg']:g} s average, {a['latency_call_p50']:g} s p50, "
                  f"{a['latency_call_p95']:g} s p95 |",
                  f"| Error rate | {a['error_rate'] * 100:.1f} percent of calls |",
                  f"| One game of each, per 100 players | "
                  f"${sum(summary[g]['cost_game_avg'] for g in summary['games']) * 100:.4f} |",
                  f"| One game of each, per 1,000 players | "
                  f"${sum(summary[g]['cost_game_avg'] for g in summary['games']) * 1000:.2f} |", ""]
    (REPORTS / f"cost_report_{date}.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {csv_path.relative_to(ROOT)}, reports/summary.json and reports/cost_report_{date}.md "
          f"({len(rows)} rows)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Cost and latency report from real games.")
    parser.add_argument("--runs", type=int, default=20, help="games per game (the brief asks for 20)")
    parser.add_argument("--yes", action="store_true", help="do not ask before spending")
    parser.add_argument("--games", nargs="*", default=GAMES, choices=GAMES)
    parser.add_argument("--merge-only", action="store_true", help="make no model call; rebuild from recorded rows")
    parser.add_argument("--date", default=dt.date.today().isoformat())
    args = parser.parse_args()

    PARTS.mkdir(parents=True, exist_ok=True)
    if not args.merge_only:
        expected = sum(EXPECTED_CALLS_PER_GAME[g] * (args.runs + 1) for g in args.games)
        print(f"This plays {args.runs} real games (plus one warm-up) of: {', '.join(args.games)}.")
        print(f"Expected model calls: about {expected}. Each game's recorder stops at its own spending limit.")
        if not args.yes and input("Continue? (y/n) ").strip().lower() != "y":
            print("Stopped; nothing was run.")
            return 1
        for game in args.games:
            code = record(game, args.runs)
            if code != 0:
                print(f"[{game}] recorder ended with code {code}; the report uses whatever rows it wrote")
    rows = load_rows()
    if not rows:
        print("No rows to report.")
        return 1
    write_report(rows, args.date)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
