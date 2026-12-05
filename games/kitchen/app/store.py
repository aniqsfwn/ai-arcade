"""Fridge Wars storage (SQLite, WAL): rounds, their progress events, every model call, and the results outbox.

One active round per player is enforced by the database itself: a partial unique index over the player's rounds
that are still a draft, queued or running. A second job for the same player cannot be created, even by two requests
racing each other.
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

ACTIVE = ("draft", "queued", "running")
FINISHED = ("served", "refused", "failed")

SCHEMA = """
CREATE TABLE IF NOT EXISTS rounds (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    status TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'fridge',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    submitted_at REAL,
    finished_at REAL,
    draft TEXT NOT NULL DEFAULT '{}',
    request TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    redos INTEGER NOT NULL DEFAULT 0,
    final_score INTEGER,
    error TEXT
);
CREATE INDEX IF NOT EXISTS rounds_player ON rounds (player_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_round ON rounds (player_id) WHERE status IN ('draft', 'queued', 'running');
CREATE TABLE IF NOT EXISTS round_events (
    round_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    stage TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (round_id, seq)
);
CREATE TABLE IF NOT EXISTS model_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id TEXT NOT NULL,
    player_id TEXT NOT NULL,
    run_label TEXT,
    step TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL NOT NULL,
    latency_s REAL NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    outcome TEXT NOT NULL,
    retries INTEGER NOT NULL,
    model TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS model_calls_round ON model_calls (round_id);
CREATE TABLE IF NOT EXISTS results_outbox (
    round_id TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    reported INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0
);
"""


class DataDirInUse(Exception):
    """Another kitchen service already holds this data folder."""


class DirLock:
    """An exclusive lock on the data folder, held for the service's lifetime, so a second copy started by mistake
    refuses to start instead of failing the first copy's running rounds."""

    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self._file = open(folder / "kitchen.lock", "a+b")  # noqa: SIM115  (kept open while the lock is held)
        try:
            if os.name == "nt":
                import msvcrt

                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._file.close()
            raise DataDirInUse(str(folder)) from None

    def release(self) -> None:
        try:
            if os.name == "nt":
                import msvcrt

                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self._file.close()


class ActiveRoundExists(Exception):
    def __init__(self, round_id: str) -> None:
        super().__init__(round_id)
        self.round_id = round_id


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _run(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    # ------------------------------------------------------------ rounds

    def create_round(self, player_id: str) -> str:
        """A new draft round, or ActiveRoundExists naming the player's current one. Insert and lookup happen under
        one lock, so the active round cannot finish between them."""
        with self._lock:
            for _ in range(3):
                round_id = secrets.token_urlsafe(12)[:16]
                now = time.time()
                try:
                    self._db.execute("INSERT INTO rounds (id, player_id, status, created_at, updated_at) "
                                     "VALUES (?, ?, 'draft', ?, ?)", (round_id, player_id, now, now))
                    return round_id
                except sqlite3.IntegrityError:
                    active = self.active_round(player_id)
                    if active is not None:
                        raise ActiveRoundExists(active["id"]) from None
            raise RuntimeError("could not create a round")

    def active_round(self, player_id: str) -> sqlite3.Row | None:
        rows = self._run("SELECT * FROM rounds WHERE player_id = ? AND status IN ('draft', 'queued', 'running') "
                         "ORDER BY created_at DESC LIMIT 1", (player_id,))
        return rows[0] if rows else None

    def get_round(self, round_id: str, player_id: str | None = None) -> sqlite3.Row | None:
        if player_id is None:
            rows = self._run("SELECT * FROM rounds WHERE id = ?", (round_id,))
        else:
            rows = self._run("SELECT * FROM rounds WHERE id = ? AND player_id = ?", (round_id, player_id))
        return rows[0] if rows else None

    def list_rounds(self, player_id: str, limit: int = 20) -> list[sqlite3.Row]:
        return self._run("SELECT * FROM rounds WHERE player_id = ? ORDER BY created_at DESC LIMIT ?",
                         (player_id, limit))

    def save_draft(self, round_id: str, draft: dict) -> bool:
        with self._lock:
            cursor = self._db.execute("UPDATE rounds SET draft = ?, updated_at = ? WHERE id = ? AND status = 'draft'",
                                      (json.dumps(draft), time.time(), round_id))
            return cursor.rowcount == 1

    def submit(self, round_id: str, request: dict) -> bool:
        """Draft -> queued, exactly once. False if the round was not a draft (already submitted)."""
        now = time.time()
        with self._lock:
            cursor = self._db.execute(
                "UPDATE rounds SET status = 'queued', stage = 'queued', request = ?, submitted_at = ?, updated_at = ? "
                "WHERE id = ? AND status = 'draft'", (json.dumps(request), now, now, round_id))
            return cursor.rowcount == 1

    def set_running(self, round_id: str) -> None:
        self._run("UPDATE rounds SET status = 'running', updated_at = ? WHERE id = ? AND status = 'queued'",
                  (time.time(), round_id))

    def set_stage(self, round_id: str, stage: str, attempt: int) -> None:
        self._run("UPDATE rounds SET stage = ?, attempts = MAX(attempts, ?), updated_at = ? "
                  "WHERE id = ? AND status = 'running'", (stage, attempt, time.time(), round_id))

    def finish(self, round_id: str, outcome: str, *, final_score: int | None, redos: int, attempts: int) -> bool:
        now = time.time()
        with self._lock:
            cursor = self._db.execute(
                "UPDATE rounds SET status = ?, stage = ?, final_score = ?, redos = ?, attempts = ?, finished_at = ?, "
                "updated_at = ? WHERE id = ? AND status IN ('queued', 'running')",
                (outcome, outcome, final_score, redos, attempts, now, now, round_id))
            return cursor.rowcount == 1

    def fail(self, round_id: str, message: str) -> bool:
        now = time.time()
        with self._lock:
            cursor = self._db.execute(
                "UPDATE rounds SET status = 'failed', stage = 'failed', error = ?, finished_at = ?, updated_at = ? "
                "WHERE id = ? AND status IN ('queued', 'running')", (message, now, now, round_id))
            return cursor.rowcount == 1

    def abandon(self, round_id: str) -> bool:
        with self._lock:
            cursor = self._db.execute("DELETE FROM rounds WHERE id = ? AND status = 'draft'", (round_id,))
            return cursor.rowcount == 1

    def fail_unfinished(self, message: str) -> list[str]:
        """At start-up: rounds that were queued or running when the service stopped are failed, never resumed."""
        rows = self._run("SELECT id FROM rounds WHERE status IN ('queued', 'running')")
        for row in rows:
            self.fail(row["id"], message)
            self.add_event(row["id"], "failed", "failed", 0, {"message": message})
        return [row["id"] for row in rows]

    # ------------------------------------------------------------ events

    def add_progress(self, round_id: str, kind: str, stage: str, attempt: int, payload: dict) -> bool:
        """A progress event from the running flow, written only while the round is running (checked and written
        under one lock). False once the round has ended or been deleted: the worker then stops."""
        with self._lock:
            row = self._db.execute("SELECT status FROM rounds WHERE id = ?", (round_id,)).fetchone()
            if row is None or row["status"] != "running":
                return False
            if kind == "stage":
                self._db.execute("UPDATE rounds SET stage = ?, attempts = MAX(attempts, ?), updated_at = ? "
                                 "WHERE id = ?", (stage, attempt, time.time(), round_id))
            self.add_event(round_id, kind, stage, attempt, payload)
            return True

    def add_event(self, round_id: str, kind: str, stage: str, attempt: int, payload: dict) -> int:
        with self._lock:
            seq = self._db.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM round_events WHERE round_id = ?",
                                   (round_id,)).fetchone()[0]
            self._db.execute("INSERT INTO round_events (round_id, seq, at, kind, stage, attempt, payload) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (round_id, seq, time.time(), kind, stage, attempt, json.dumps(payload)))
            return seq

    def events(self, round_id: str, after: int = 0) -> list[dict]:
        rows = self._run("SELECT seq, at, kind, stage, attempt, payload FROM round_events WHERE round_id = ? "
                         "AND seq > ? ORDER BY seq", (round_id, after))
        return [{"seq": r["seq"], "at": r["at"], "kind": r["kind"], "stage": r["stage"], "attempt": r["attempt"],
                 "payload": json.loads(r["payload"])} for r in rows]

    # ------------------------------------------------------------ model calls

    def record_call(self, round_id: str, player_id: str, attempt: int, row: dict, run_label: str | None = None) -> None:
        self._run("INSERT INTO model_calls (round_id, player_id, run_label, step, attempt, started_at, ended_at, "
                  "latency_s, input_tokens, output_tokens, cost_usd, outcome, retries, model) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (round_id, player_id, run_label, row["step"], attempt, row["started_at"], row["ended_at"],
                   row["latency_s"], row["input_tokens"], row["output_tokens"], row["cost_usd"], row["outcome"],
                   row["retries"], row["model"]))

    def calls(self, round_id: str) -> list[dict]:
        return [dict(r) for r in self._run("SELECT * FROM model_calls WHERE round_id = ? ORDER BY id", (round_id,))]

    def tokens_used(self, round_id: str) -> int:
        row = self._run("SELECT COALESCE(SUM(input_tokens + output_tokens), 0) AS n FROM model_calls "
                        "WHERE round_id = ?", (round_id,))[0]
        return int(row["n"])

    # ------------------------------------------------------------ results for the gateway

    def queue_result(self, round_id: str, payload: dict) -> None:
        self._run("INSERT OR IGNORE INTO results_outbox (round_id, payload) VALUES (?, ?)",
                  (round_id, json.dumps(payload)))

    def unreported(self) -> list[tuple[str, dict]]:
        rows = self._run("SELECT round_id, payload FROM results_outbox WHERE reported = 0 AND attempts < 50")
        return [(r["round_id"], json.loads(r["payload"])) for r in rows]

    def mark_reported(self, round_id: str, ok: bool) -> None:
        if ok:
            self._run("UPDATE results_outbox SET reported = 1 WHERE round_id = ?", (round_id,))
        else:
            self._run("UPDATE results_outbox SET attempts = attempts + 1 WHERE round_id = ?", (round_id,))

    # ------------------------------------------------------------ account deletion

    def delete_player(self, player_id: str) -> list[str]:
        """Remove a player's rounds, events and queued results. Model-call rows are kept for the cost report but
        lose the player ID."""
        with self._lock:
            ids = [r["id"] for r in self._db.execute("SELECT id FROM rounds WHERE player_id = ?", (player_id,))]
            for round_id in ids:
                self._db.execute("DELETE FROM round_events WHERE round_id = ?", (round_id,))
                self._db.execute("DELETE FROM results_outbox WHERE round_id = ?", (round_id,))
            self._db.execute("DELETE FROM rounds WHERE player_id = ?", (player_id,))
            self._db.execute("UPDATE model_calls SET player_id = 'deleted' WHERE player_id = ?", (player_id,))
        return ids
