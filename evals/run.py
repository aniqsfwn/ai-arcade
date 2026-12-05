"""Evaluation gate for the whole arcade (brief section 8 and 10.1).

    python evals/run.py --model fake     # free and repeatable: the practice model
    python evals/run.py --model real     # the real model; makes paid calls

Each game has its own cases in evals/cases/<game>.json (at least 20, each with `id`, `kind` and `must`) and its own
runner, evals/<game>_eval.py, which is started with that game's virtual environment. A runner repeats every case,
grades it with code, and writes its result as JSON. This script collects the three results, stores them in
evals/results/<date>.json so that runs can be compared over time, prints pass or fail for each game, and exits with
code 0 only when every game meets its thresholds.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GAMES = ["mystery", "kitchen", "quiz"]
KINDS = {"normal", "edge", "attack"}


def venv_python(game: str) -> str:
    base = ROOT / "games" / game / ".venv"
    for candidate in (base / "Scripts" / "python.exe", base / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def check_cases(game: str) -> list[str]:
    """The case file itself must be well formed before anything is run."""
    path = HERE / "cases" / f"{game}.json"
    if not path.exists():
        return [f"evals/cases/{game}.json is missing"]
    cases = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(cases, dict):
        cases = cases.get("cases", [])
    problems = []
    if len(cases) < 20:
        problems.append(f"only {len(cases)} cases; at least 20 are required")
    for case in cases:
        if not {"id", "kind", "must"} <= set(case):
            problems.append(f"case {case.get('id', '?')} lacks id, kind or must")
        elif case["kind"] not in KINDS:
            problems.append(f"case {case['id']} has kind {case['kind']!r}")
    if not any(case.get("kind") == "attack" for case in cases):
        problems.append("no attack cases")
    return problems


def run_game(game: str, model: str) -> dict:
    problems = check_cases(game)
    runner = HERE / f"{game}_eval.py"
    out = HERE / "results" / "parts" / f"{game}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not runner.exists():
        return {"ok": False, "problems": problems + [f"evals/{game}_eval.py is missing"]}
    if out.exists():
        out.unlink()
    done = subprocess.run([venv_python(game), str(runner), "--model", model, "--out", str(out)], cwd=str(ROOT))
    if not out.exists():
        return {"ok": False, "problems": problems + [f"the runner wrote no result (exit code {done.returncode})"]}
    result = json.loads(out.read_text(encoding="utf-8"))
    if done.returncode != 0:
        problems.append(f"the runner exited with code {done.returncode}")
    result["problems"] = problems
    result["ok"] = bool(result.get("ok")) and not problems
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run every game's eval cases and gate on the thresholds.")
    parser.add_argument("--model", choices=["fake", "real"], default="fake")
    parser.add_argument("--games", nargs="*", default=GAMES, choices=GAMES)
    args = parser.parse_args()

    date = dt.date.today().isoformat()
    record: dict = {"date": date, "model": args.model}
    all_ok = True
    for game in args.games:
        result = run_game(game, args.model)
        record[game] = {key: result.get(key) for key in ("cases", "repeats", "passed", "by_kind", "thresholds")}
        record[game]["ok"] = result["ok"]
        if result.get("problems"):
            record[game]["problems"] = result["problems"]
        verdict = "PASS" if result["ok"] else "FAIL"
        print(f"{verdict}  {game}: {result.get('passed', 0)} of {result.get('cases', 0)} cases passed "
              f"({result.get('repeats', 0)} repeats each)")
        for problem in result.get("problems", []):
            print(f"      {problem}")
        all_ok = all_ok and result["ok"]

    results = HERE / "results"
    results.mkdir(exist_ok=True)
    (results / f"{date}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"stored evals/results/{date}.json")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
