r"""Writes the real-call ledger (var/quiz/real-calls.jsonl) as a Markdown table to var/quiz/REAL_CALLS.md,
under the notes kept at the top of that file. No model call.  .venv\Scripts\python tools\live\call_table.py"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
rows = [json.loads(line) for line in (ROOT / "var" / "quiz" / "real-calls.jsonl").read_text("utf-8").splitlines() if line]
rows.sort(key=lambda r: r["call"])
doc = ROOT / "var" / "quiz" / "REAL_CALLS.md"
head = doc.read_text("utf-8").split("<!-- table -->")[0] if doc.exists() else "# Real model calls\n\n"
lines = ["<!-- table -->", "", "| Call | Agent | Input tokens | Output tokens | Cost (USD) | Latency (s) | Parsed |",
         "|---:|---|---:|---:|---:|---:|---|"]
for r in rows:
    lines.append(f"| {r['call']} | {r['agent']} | {r['input_tokens']} | {r['output_tokens']} | {r['cost_usd']:.7f} | "
                 f"{r['latency_s']} | {'yes' if r['parsed'] else 'no'}{' (' + r['error'] + ')' if r.get('error') else ''} |")
total = sum(r["cost_usd"] for r in rows)
lines += ["", f"**{len(rows)} calls, ${total:.6f} in total**, {sum(r['parsed'] for r in rows)} parsed first time.", ""]
doc.write_text(head + "\n".join(lines), encoding="utf-8")
print(len(rows), round(total, 6))
