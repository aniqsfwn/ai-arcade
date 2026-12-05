"""Cost report rows for Midnight Mansion: real games played through the service, one CSV row per model call.

Each game plays the brief's cost scenario (section 7): three interrogations (one question each to the butler, the
housemaid and the singer), one room search, one search of the case files and one accusation with its "are you sure"
confirmation, through the service's own endpoints in this process (the same code the web app reaches through the
gateway). The rows are read from the service's own call log (the model_calls table), so they are the calls the
service really made: the step is the graph node that made the call, the tokens are the provider's own usage counts,
and the cost is those tokens times the prices in .env.

One warm-up game is played first and not written. Stop rules, whichever comes first: a cost ceiling, a call ceiling,
three failed calls in a row, or a clock time. A game is written only when it is complete, so the file holds whole
games only. Nothing from .env is printed.

With --times PATH it also writes how long each player action took at the service (in this process, so without the
gateway, the page or a network hop): for a question, the time to the first word and to the whole reply; for the room
search and the file search, the time to the answer. The first word is timed where the model's first chunk arrives.

Run (real model, costs money):
  games/mystery/.venv/Scripts/python games/mystery/scripts/report_rows.py --runs 20 --yes --out reports/parts/mystery_calls.csv
Dry run on the free practice model:
  games/mystery/.venv/Scripts/python games/mystery/scripts/report_rows.py --runs 2 --fake --out var/tmp/mystery_calls_fake.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import secrets
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVICE = HERE.parent
REPO = SERVICE.parents[1]
HEADER = ["game", "run", "step", "started_at", "ended_at", "latency_s", "input_tokens", "output_tokens", "cost_usd",
          "outcome", "retries", "model"]

# The brief's scenario: three interrogations, one room search, one file search, one accusation (with confirmation).
QUESTIONS = [
    ("graves", "Where were you between nine and eleven this evening?"),
    ("ada", "Did you see or hear anything unusual tonight?"),
    ("vivienne", "How did you get on with the victim?"),
]
FILES_QUERY = "who saw the victim last"
FIRST_CHUNK: list[float] = []   # when the model's first chunk of the current reply arrived (perf_counter)


class FirstWord:
    """The service's model, unchanged, with the arrival of each reply's first chunk noted for the timings."""

    def __init__(self, model) -> None:  # noqa: ANN001
        self.model, self.name = model, model.name

    async def stream(self, messages: list[dict], usage):  # noqa: ANN001, ANN201
        first = True
        async for chunk in self.model.stream(messages, usage):
            if first:
                FIRST_CHUNK.append(time.perf_counter())
                first = False
            yield chunk


class PracticeEmbedder:
    """A free stand-in for the embedding model on --fake runs (word counts as tokens), so the dry run makes the same
    consult_files calls as a real run."""

    model = "fake-embedding"

    def __init__(self) -> None:
        self.cache: dict[str, dict[str, list[float]]] = {}

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * 16
        for word in text.lower().split():
            vector[sum(map(ord, word)) % 16] += 1.0
        return vector

    async def vectors(self, game_id: str, chunks: list[dict]) -> tuple[dict, int]:
        known = self.cache.setdefault(game_id, {})
        missing = [c for c in chunks if c["key"] not in known]
        known.update({c["key"]: self._vector(c["title"] + ". " + c["text"]) for c in missing})
        return known, sum(len((c["title"] + ". " + c["text"]).split()) for c in missing)

    async def query(self, text: str) -> tuple[list[float], int]:
        return self._vector(text), len(text.split())


def iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Stop(Exception):
    """A stop rule fired."""


class Batch:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.cost = 0.0
        self.calls = 0
        self.failures_in_a_row = 0
        self.deadline = None
        if args.until:
            hour, minute = (int(p) for p in args.until.split(":"))
            self.deadline = datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)

    def check(self) -> None:
        if self.cost >= self.args.max_cost:
            raise Stop(f"cost ceiling reached (${self.cost:.4f} of ${self.args.max_cost})")
        if self.calls >= self.args.max_calls:
            raise Stop(f"call ceiling reached ({self.calls} of {self.args.max_calls})")
        if self.failures_in_a_row >= 3:
            raise Stop("three failed calls in a row")
        if self.deadline and datetime.now() >= self.deadline:
            raise Stop(f"clock time {self.args.until} reached")

    def count(self, calls: list[dict], settings) -> None:  # noqa: ANN001
        for call in calls:
            self.calls += 1
            self.cost += cost_of(call, settings)
            self.failures_in_a_row = self.failures_in_a_row + 1 if call["outcome"] != "ok" else 0


def cost_of(call: dict, settings) -> float:  # noqa: ANN001
    return (call["input_tokens"] * settings.price_input_per_m + call["output_tokens"] * settings.price_output_per_m) / 1e6


def rows_of(run: int, calls: list[dict], settings) -> list[list]:  # noqa: ANN001
    return [["mystery", run, c["step"], iso(c["started_at"]), iso(c["ended_at"]),
             f"{max(0.0, c['ended_at'] - c['started_at']):.3f}", c["input_tokens"], c["output_tokens"],
             f"{cost_of(c, settings):.10f}", "ok" if c["outcome"] == "ok" else "error", c["retries"], c["model"]]
            for c in calls]


def ask(client, game_id: str, suspect: str, question: str, times: list) -> str:  # noqa: ANN001
    """One question through the streaming endpoint; returns 'ok' or the error text, and notes its timings."""
    FIRST_CHUNK.clear()
    started = time.perf_counter()
    reply = client.post(f"/games/{game_id}/ask", json={"suspect": suspect, "question": question})
    whole = time.perf_counter() - started
    if reply.headers.get("content-type", "").startswith("application/json"):
        return f"http {reply.status_code}"
    for block in reply.text.split("\n\n"):
        if block.startswith("event: error"):
            return "stream error"
        if block.startswith("event: done"):
            outcome = json.loads(block.split("\n", 1)[1].removeprefix("data: "))["result"]["outcome"]
            if outcome == "ok" and FIRST_CHUNK:
                times.append(("question, first word", FIRST_CHUNK[0] - started))
                times.append(("question, whole reply", whole))
            return "ok" if outcome == "ok" else f"model {outcome}"
    return "no reply"


def timed(client, path: str, body: dict, times: list, action: str):  # noqa: ANN001, ANN201
    started = time.perf_counter()
    reply = client.post(path, json=body)
    if reply.status_code == 200:
        times.append((action, time.perf_counter() - started))
    return reply


def play(client, batch: Batch, settings, times: list) -> tuple[str, list[dict], bool]:  # noqa: ANN001
    """One game. Returns (game id, its model calls, solved). Raises Stop if a stop rule fires mid-game."""
    store = client.app.state.store
    reply = client.post("/games", json={"difficulty": "normal"})
    if reply.status_code != 201:
        raise Stop(f"could not open a case (http {reply.status_code})")
    view = reply.json()
    game_id, people = view["id"], [s["id"] for s in view["suspects"]]
    seen = 0

    def counted(outcome: str) -> None:
        nonlocal seen
        calls = store.calls_of(game_id)
        fresh = calls[seen:]
        seen = len(calls)
        batch.count(fresh, settings)   # failed model calls count towards three in a row here
        if outcome != "ok":
            print(f"  action failed: {outcome}", flush=True)
            if not fresh and not outcome.startswith("model"):
                batch.failures_in_a_row += 1   # the request itself failed before any model call

    for person, question in QUESTIONS:                      # three interrogations
        batch.check()
        counted(ask(client, game_id, person if person in people else people[0], question, times))
    batch.check()                                           # one room search: the body, or the library if locked
    rooms = {r["id"]: r for r in view["rooms"]}
    if not rooms.get(view["murder_room"], {}).get("locked"):
        place = {"room": view["murder_room"], "object": "body"}
    else:
        from app.case.layout import load_layout
        place = {"room": "library", "object": load_layout().objects_in("library")[0]}
    searched = timed(client, f"/games/{game_id}/search", place, times, "room search")
    counted("ok" if searched.status_code == 200 else f"http {searched.status_code}")
    batch.check()                                           # one search of the case files
    files = timed(client, f"/games/{game_id}/files", {"query": FILES_QUERY}, times, "file search")
    counted("ok" if files.status_code == 200 else f"http {files.status_code}")
    batch.check()                                           # one accusation, then "are you sure?"
    accused = client.post(f"/games/{game_id}/accuse",
                          json={"suspect": people[0], "weapon": view["weapons"][0]["id"], "evidence_ids": []})
    if accused.status_code != 200:
        raise Stop(f"accusation refused (http {accused.status_code})")
    verdict = client.post(f"/games/{game_id}/accuse/confirm", json={"confirm": True})
    if verdict.status_code != 200:
        raise Stop(f"confirmation refused (http {verdict.status_code})")
    return game_id, store.calls_of(game_id), bool(verdict.json()["result"]["solved"])


def main() -> int:
    options = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    options.add_argument("--runs", type=int, default=20)
    options.add_argument("--out", required=True)
    options.add_argument("--yes", action="store_true", help="confirm real model calls (they cost money)")
    options.add_argument("--fake", action="store_true", help="use the free practice model instead")
    options.add_argument("--max-cost", type=float, default=0.25, help="stop when the batch has cost this much (USD)")
    options.add_argument("--max-calls", type=int, default=500, help="stop after this many model calls")
    options.add_argument("--until", default=None, help="stop at this local clock time, HH:MM")
    options.add_argument("--times", default=None, help="also write each written game's action timings to this CSV")
    args = options.parse_args()
    if not args.fake and not args.yes:
        print("Real model calls cost money: pass --yes to confirm, or --fake for the practice model.")
        return 2

    # An isolated service: its own data folder and logs in a temporary folder, the model from .env (or the practice
    # model), a gateway that is never reached, and a fresh internal secret known only to this process.
    work = Path(tempfile.mkdtemp(prefix="mystery-report-"))
    os.environ.update({"MYSTERY_DATA_DIR": str(work / "data"), "LOG_DIR": str(work / "logs"), "LOG_LEVEL": "WARNING",
                       "INTERNAL_SECRET": secrets.token_urlsafe(48),
                       "LLM_PROVIDER": "fake" if args.fake else "openai"})
    sys.path.insert(0, str(SERVICE))
    import httpx
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app

    settings = get_settings()
    if not args.fake and not settings.openai_model:
        print("OPENAI_MODEL is not set in .env.")
        return 2
    app = create_app(settings, embedder=PracticeEmbedder() if args.fake else None,
                     gateway_transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"ok": True})))
    app.state.model = FirstWord(app.state.model)
    out = Path(args.out) if Path(args.out).is_absolute() else REPO / args.out
    out.parent.mkdir(parents=True, exist_ok=True)

    batch = Batch(args)
    timings: list[tuple] = []
    written = 0
    stopped = None
    with TestClient(app) as client, out.open("w", newline="", encoding="utf-8") as file:
        client.headers.update({"X-Internal-Secret": settings.internal_secret, "X-Player-Id": "AA-REPORT01"})
        writer = csv.writer(file)
        writer.writerow(HEADER)
        file.flush()
        try:
            for run in range(0, args.runs + 1):     # run 0 is the warm-up, not written
                started = time.time()
                times: list = []
                game_id, calls, solved = play(client, batch, settings, times)
                if run == 0:
                    print(f"warm-up: {len(calls)} calls, not written", flush=True)
                    continue
                writer.writerows(rows_of(run, calls, settings))
                file.flush()
                timings.extend((run, action, f"{seconds:.3f}") for action, seconds in times)
                written = run
                print(f"run {run}: {len(calls)} calls, {time.time() - started:.1f} s, solved {solved}; "
                      f"batch so far {batch.calls} calls, ${batch.cost:.4f}", flush=True)
        except Stop as reason:
            stopped = str(reason)
    if args.times:
        with Path(args.times).open("w", newline="", encoding="utf-8") as file:
            csv.writer(file).writerows([("run", "action", "seconds"), *timings])
        for action in dict.fromkeys(a for _, a, _ in timings):
            values = sorted(float(s) for _, a, s in timings if a == action)
            p50, p95 = (values[math.ceil(q * len(values)) - 1] for q in (0.50, 0.95))   # nearest rank
            print(f"{action}: p50 {p50:.3f} s, p95 {p95:.3f} s ({len(values)} samples)", flush=True)
    print(f"done: {written} complete games written to {out}; {batch.calls} calls in all (with the warm-up), "
          f"${batch.cost:.4f}" + (f"; stopped early: {stopped}" if stopped else ""), flush=True)
    return 0 if written == args.runs else 1


if __name__ == "__main__":
    raise SystemExit(main())
