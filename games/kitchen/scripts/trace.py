"""One round's trace, in time order, from the kitchen's own store (brief section 6, "trace per job").

    python scripts/trace.py <round_id>                     # the service's database (KITCHEN_DATA_DIR/kitchen.db)
    python scripts/trace.py <round_id> --db var/kitchen/batch/2026-12-05-batch3/batch.db

Prints each stage as it began, each agent call (step, try, input and output tokens, latency, cost, outcome,
retries), each step's result in the kitchen's own words (the pantry gate, the recipe's checked name and size, the
nutrition rating, every dish check with its findings, the critic's score), each redo with its reason, and the final
decision with the round's totals. It never prints a prompt (none is stored) and never the player's own wording: the
order is shown as counts and the allergy labels code wrote, and a set-aside entry by its reason only. Reads the
database only; prints no secret.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _event_line(kind: str, attempt: int, p: dict) -> str | None:  # noqa: PLR0911
    if kind == "stage":
        return None
    if kind == "submitted":
        labels = [a.get("label") or a.get("entry") for a in p.get("allergies", [])] if isinstance(
            p.get("allergies"), list) else []
        return f"order       {len(p.get('ingredients', []))} items; allergies declared: {len(labels)}"
    if kind == "pantry_report":
        reasons = sorted({str(r.get("reason", "?")) for r in p.get("rejected", [])})
        return (f"pantry      {len(p.get('accepted', []))} passed, {len(p.get('rejected', []))} set aside"
                + (f" ({', '.join(reasons)})" if reasons else ""))
    if kind == "recipe":
        r = p.get("recipe", {})
        replaced = " (name or description written by code)" if r.get("text_replaced") else ""
        return (f"recipe      try {attempt}: \"{r.get('name', '?')}\", {len(r.get('ingredients', []))} ingredients, "
                f"{len(r.get('steps', []))} steps{replaced}")
    if kind == "nutrition":
        return f"nutrition   try {attempt}: balance {p.get('review', {}).get('balance', '?')}"
    if kind == "allergy_check":
        found = sorted({f"{f.get('term')} ({f.get('allergen')}, {f.get('where')})" for f in p.get("findings", [])})
        outside = sorted(set(p.get("off_pantry", [])) | set(p.get("rule_breaks", [])))
        result = "safe" if p.get("safe") else "NOT SAFE"
        rules = "kitchen rules kept" if p.get("rules_kept") else "kitchen rules broken"
        detail = (f"; findings: {', '.join(found)}" if found else "") + (
            f"; not in the fridge: {', '.join(outside)}" if outside else "")
        return f"dish check  try {attempt}: {result}, {rules}{detail}"
    if kind == "plating":
        return f"plating     try {attempt}: {p.get('plan', {}).get('vessel', '?')}"
    if kind == "verdict":
        return (f"verdict     try {attempt}: {p.get('score')} out of 10 against the pass mark "
                f"{p.get('pass_score')}: {'passed' if p.get('passed') else 'not passed'}")
    if kind == "redo":
        return f"redo        after try {attempt}: reason {p.get('reason')}, {p.get('redos_left')} left"
    if kind in ("finished", "failed"):
        return f"{kind:<11} {json.dumps({k: v for k, v in p.items() if k in ('outcome', 'points', 'score', 'served')})}"
    return f"{kind:<11} try {attempt}"


def trace(db_path: Path, round_id: str) -> list[str]:
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    row = db.execute("SELECT status, attempts, redos, final_score, error, submitted_at FROM rounds WHERE id = ?",
                     (round_id,)).fetchone()
    if row is None:
        raise SystemExit(f"no round {round_id} in {db_path}")
    status, attempts, redos, final_score, error, submitted = row
    items: list[tuple[float, int, str]] = []
    for at, kind, stage, attempt, payload in db.execute(
            "SELECT at, kind, stage, attempt, payload FROM round_events WHERE round_id = ? ORDER BY seq", (round_id,)):
        if kind == "stage":
            items.append((at, 0, f"stage       {stage}"))
        else:
            line = _event_line(kind, attempt, json.loads(payload))
            if line:
                items.append((at, 1, line))
    calls = db.execute("SELECT step, attempt, started_at, ended_at, latency_s, input_tokens, output_tokens, cost_usd, "
                       "outcome, retries, model FROM model_calls WHERE round_id = ? ORDER BY started_at",
                       (round_id,)).fetchall()
    for step, attempt, started, ended, latency, tin, tout, cost, outcome, retries, model in calls:
        items.append((ended, 2, f"  call      {step} (try {attempt}, {model}): {tin} in / {tout} out tokens, "
                                f"{latency:.2f} s, ${cost:.6f}, {outcome}" + (f", {retries} retries" if retries else "")))
    items.sort(key=lambda x: (x[0], x[1]))
    start = submitted or (items[0][0] if items else 0.0)
    out = [f"round {round_id}"]
    out += [f"{at - start:7.2f} s  {text}" for at, _order, text in items]
    total_in = sum(c[5] for c in calls)
    total_out = sum(c[6] for c in calls)
    out.append(f"decision    {status}; tries {attempts}, redos {redos}, final score {final_score}"
               + (f"; error: {error}" if error else ""))
    out.append(f"totals      {len(calls)} calls, {total_in} in / {total_out} out tokens, "
               f"${sum(c[7] for c in calls):.6f}" + (f"; started {datetime.fromtimestamp(start, tz=UTC).isoformat()}"
                                                     if start else ""))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("round_id")
    ap.add_argument("--db", default="", help="the database (default: the service's, KITCHEN_DATA_DIR/kitchen.db)")
    args = ap.parse_args()
    if args.db:
        db_path = Path(args.db)
    else:
        from app.config import get_settings  # noqa: PLC0415
        db_path = Path(get_settings().kitchen_data_dir) / "kitchen.db"
    for line in trace(db_path, args.round_id):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
