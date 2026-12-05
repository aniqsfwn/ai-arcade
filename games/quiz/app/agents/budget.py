"""The spending limit for real model calls, enforced in code: every real call is counted in a file before it is made
(`var/quiz/real-calls.jsonl`, one line per call), so a restart cannot lose the count, and a call that would pass either
limit is refused before it reaches the network. The limits are constants here, not settings, so they cannot be raised
from the environment (at most 40 single calls and $0.05 in total, to wire the agents).

Each line: call number, agent, input and output tokens, cost (from PRICE_INPUT_PER_M / PRICE_OUTPUT_PER_M in .env),
latency, whether the reply parsed into the agent's schema, and a note. Never a key, a prompt's secret or a reply.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

MAX_CALLS = 40
MAX_COST_USD = 0.05
LEDGER = Path(__file__).resolve().parents[4] / "var" / "quiz" / "real-calls.jsonl"

# The 20-game cost batch (5 December 2026): its own ledger and limits,
# separate from the wiring limit above. It stops at 500 calls, at $0.15, or after three model failures in a row
# (a call that errors or whose reply does not parse); a stopped batch is reported as stopped and never restarted, and
# the batch runs once: tools/batch/run_batch.py refuses to start if this ledger already has a line.
BATCH_MAX_CALLS = 500
BATCH_MAX_COST_USD = 0.15
BATCH_FAILURES_IN_A_ROW = 3
BATCH_LEDGER = Path(__file__).resolve().parents[4] / "var" / "quiz" / "batch-calls.jsonl"


class BudgetExhausted(RuntimeError):
    pass


class Budget:
    def __init__(self, ledger: Path = LEDGER, max_calls: int = MAX_CALLS, max_cost: float = MAX_COST_USD,
                 failures_in_a_row: int | None = None) -> None:
        self.ledger, self.max_calls, self.max_cost = ledger, max_calls, max_cost
        self.failures_in_a_row = failures_in_a_row
        self.stopped: str | None = None  # why the allowance stopped early, if it did
        self._streak = 0
        self._lock = threading.Lock()
        self._reserved = 0

    def rows(self) -> list[dict]:
        if not self.ledger.exists():
            return []
        return [json.loads(line) for line in self.ledger.read_text(encoding="utf-8").splitlines() if line.strip()]

    def spent(self) -> tuple[int, float]:
        rows = self.rows()
        return len(rows), round(sum(r.get("cost_usd", 0.0) for r in rows), 6)

    def reserve(self) -> int:
        """The number of the next call, or BudgetExhausted. Calls in flight count too."""
        with self._lock:
            if self.stopped:
                raise BudgetExhausted(self.stopped)
            calls, cost = self.spent()
            # a call costs well under a cent here; refuse once the next one could pass the cost limit
            if calls + self._reserved >= self.max_calls or cost >= self.max_cost - 0.002:
                raise BudgetExhausted(f"real-call allowance used: {calls} calls, ${cost:.4f}")
            self._reserved += 1
            return calls + self._reserved

    def record(self, row: dict) -> None:
        with self._lock:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            with self.ledger.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **row}) + "\n")
            self._reserved -= 1
            failed = bool(row.get("error")) or not row.get("parsed", True)
            self._streak = self._streak + 1 if failed else 0
            if self.failures_in_a_row and self._streak >= self.failures_in_a_row and not self.stopped:
                self.stopped = f"stopped after {self._streak} model failures in a row"


BUDGET = Budget()
