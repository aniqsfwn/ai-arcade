"""Background cooking jobs. One asyncio task per round runs the CrewAI flow in a worker thread.

- A round waits as "queued" until a slot is free (at most KITCHEN_MAX_PARALLEL_JOBS rounds cook at once).
- The deadline (KITCHEN_JOB_TIMEOUT_S) counts from submission, queue time included. When it passes, the round is
  marked failed at once; the worker stops at its next step boundary, and nothing it does after that is written as a
  progress event (the store refuses events for a round that has ended). Usage is reported to the gateway only after
  the worker has really stopped, so a model call that was in flight at the deadline is counted too.
- A model error, a malformed reply that survives its one retry, or any unexpected error marks the round failed.
- Deleting a player cancels their running rounds; any call still in flight is recorded without the player's ID and
  no usage is posted for them.
- Progress is written to the store as it happens, so a page refresh reads the same job; nothing is ever restarted.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from app import rules
from app.cleaning import CleanRequest
from app.config import Settings
from app.crew import RoundCancelled, RoundContext, run_round
from app.llm import KitchenModelError, OpenAIChatLLM, PracticeLLM
from app.logs import log, player_id_var
from app.store import Store

TIMEOUT_MESSAGE = "The kitchen ran out of time on this round. Nothing was served; please start a new round."
MODEL_MESSAGE = "One of the cooks could not finish (the AI service failed or answered badly). Nothing was served."
ERROR_MESSAGE = "Something went wrong in the kitchen. Nothing was served; please start a new round."
RESTART_MESSAGE = "The kitchen closed during your round. Nothing was served; please start a new round."
CANCEL_MESSAGE = "This round was cancelled."
DELETED = "deleted"

LlmFactory = Callable[[Callable[[dict], None]], Any]


def load_script(value: str) -> dict:
    """KITCHEN_FAKE_SCRIPT: a JSON object, or a path to a file holding one. Empty means no script."""
    if not value.strip():
        return {}
    text = Path(value).read_text(encoding="utf-8") if not value.strip().startswith("{") else value
    script = json.loads(text)
    if not isinstance(script, dict):
        raise ValueError("KITCHEN_FAKE_SCRIPT must be a JSON object")
    return script


def default_llm_factory(settings: Settings) -> LlmFactory:
    if settings.llm_provider == "openai":
        def make(recorder):  # noqa: ANN001, ANN202
            return OpenAIChatLLM(model=settings.openai_model, api_key=settings.openai_api_key,
                                 timeout_s=settings.llm_timeout_s, price_in=settings.price_input_per_m,
                                 price_out=settings.price_output_per_m, recorder=recorder)
        return make
    script = load_script(settings.kitchen_fake_script)
    return lambda recorder: PracticeLLM(model="fake", recorder=recorder, script=script)


class JobRunner:
    def __init__(self, store: Store, settings: Settings, llm_factory: LlmFactory,
                 on_finished: Callable[[str, str, int], Awaitable[None]]) -> None:
        self.store = store
        self.settings = settings
        self.llm_factory = llm_factory
        self.on_finished = on_finished          # (round_id, player_id, tokens used) once the worker has stopped
        self.slots = asyncio.Semaphore(max(1, settings.kitchen_max_parallel_jobs))
        self.tasks: dict[str, asyncio.Task] = {}
        self.cancels: dict[str, threading.Event] = {}
        self.owners: dict[str, str] = {}
        self.forgotten: set[str] = set()

    def start(self, round_id: str, player_id: str, request: CleanRequest, submitted_at: float) -> None:
        cancelled = threading.Event()
        self.cancels[round_id] = cancelled
        self.owners[round_id] = player_id
        task = asyncio.create_task(self._run(round_id, player_id, request, cancelled, submitted_at))
        self.tasks[round_id] = task

        def done(_task: asyncio.Task) -> None:
            self.tasks.pop(round_id, None)
            self.cancels.pop(round_id, None)
            self.owners.pop(round_id, None)

        task.add_done_callback(done)

    def cancel(self, round_id: str) -> None:
        event = self.cancels.get(round_id)
        if event:
            event.set()

    def forget_player(self, player_id: str) -> None:
        """Account deletion: stop the player's rounds and keep their ID out of anything recorded afterwards."""
        self.forgotten.add(player_id)
        for round_id, owner in list(self.owners.items()):
            if owner == player_id:
                self.cancel(round_id)

    async def wait_all(self) -> None:
        """Tests and shutdown: wait for every running job to end."""
        while self.tasks:
            await asyncio.gather(*list(self.tasks.values()), return_exceptions=True)

    async def _run(self, round_id: str, player_id: str, request: CleanRequest, cancelled: threading.Event,
                   submitted_at: float) -> None:
        player_id_var.set(player_id)
        store = self.store
        progress = {"attempt": 0}

        def sink(kind: str, stage: str, attempt: int, payload: dict) -> None:
            if cancelled.is_set():
                raise RoundCancelled()
            progress["attempt"] = attempt
            if not store.add_progress(round_id, kind, stage, attempt, payload):
                raise RoundCancelled()             # the round has ended (failed or deleted): write nothing more

        def recorder(row: dict) -> None:
            owner = DELETED if player_id in self.forgotten else player_id
            store.record_call(round_id, owner, progress["attempt"], row)
            log.info("model call", extra={"event": "model_call", "game_id": round_id, "step": row["step"],
                                          "attempt": progress["attempt"], "model": row["model"],
                                          "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"],
                                          "latency_ms": round(row["latency_s"] * 1000), "cost": row["cost_usd"],
                                          "retries": row["retries"], "outcome": row["outcome"]})

        deadline = submitted_at + self.settings.kitchen_job_timeout_s
        async with self.slots:
            remaining = deadline - time.time()
            if cancelled.is_set() or remaining <= 0:
                self._fail(round_id, CANCEL_MESSAGE if cancelled.is_set() else TIMEOUT_MESSAGE,
                           "cancelled" if cancelled.is_set() else "timeout")
                return
            store.set_running(round_id)
            ctx = RoundContext(round_id, request, self.llm_factory(recorder), sink, cancelled)
            worker = asyncio.get_running_loop().run_in_executor(None, run_round, ctx)
            try:
                state = await asyncio.wait_for(asyncio.shield(worker), timeout=remaining)
            except TimeoutError:
                cancelled.set()
                self._fail(round_id, TIMEOUT_MESSAGE, "timeout")
            except KitchenModelError as error:
                self._fail(round_id, MODEL_MESSAGE, error.reason[:60])
            except RoundCancelled:
                self._fail(round_id, CANCEL_MESSAGE, "cancelled")
            except Exception:  # noqa: BLE001
                log.exception("round crashed", extra={"event": "round_error", "game_id": round_id,
                                                       "outcome": "error"})
                self._fail(round_id, ERROR_MESSAGE, "error")
            else:
                self._finish(round_id, player_id, state)
            # Wait for the worker to really stop (it stops at the next step boundary after a deadline), so the
            # tokens of a call that was in flight are counted before usage is reported.
            try:
                await worker
            except BaseException:  # noqa: BLE001  its outcome was handled above
                pass
        if player_id in self.forgotten:
            return
        try:
            await self.on_finished(round_id, player_id, store.tokens_used(round_id))
        except Exception:  # noqa: BLE001
            log.exception("after-round work failed", extra={"event": "after_round_failed", "outcome": "error"})

    def _fail(self, round_id: str, message: str, reason: str) -> None:
        if self.store.fail(round_id, message):
            self.store.add_event(round_id, "failed", "failed", 0, {"message": message})
        log.warning("round failed", extra={"event": "round_failed", "game_id": round_id, "reason": reason,
                                           "outcome": "error"})

    def _finish(self, round_id: str, player_id: str, state: Any) -> None:
        outcome = state.outcome
        score = state.final_score if outcome == "served" else state.last_score
        points = rules.leaderboard_points(outcome, state.final_score)
        if not self.store.finish(round_id, outcome, final_score=score, redos=state.redos_used,
                                 attempts=state.attempts):
            return
        self.store.add_event(round_id, "finished", outcome, state.attempts, {
            "outcome": outcome, "final_score": score, "redos": state.redos_used, "attempts": state.attempts,
            "points": points, "steps_cut": state.steps_cut})
        if player_id not in self.forgotten:
            self.store.queue_result(round_id, {"game": "kitchen", "game_id": round_id, "player_id": player_id,
                                               "served": outcome == "served", "score": points,
                                               "redos": state.redos_used, "attempts": state.attempts})
        log.info("round finished", extra={"event": "round_finished", "game_id": round_id, "outcome": outcome,
                                          "score": score, "attempt": state.attempts})
