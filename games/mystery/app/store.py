"""Small SQLite store next to the checkpoints: which player owns which game, model-call records for the cost
report, finished-game results waiting to be sent to the gateway, and per-player skill profiles.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
  id TEXT PRIMARY KEY, player_id TEXT NOT NULL, difficulty TEXT NOT NULL, created_at REAL NOT NULL,
  status TEXT NOT NULL, finished_at REAL, solved INTEGER, questions_used INTEGER, hints_used INTEGER);
CREATE INDEX IF NOT EXISTS games_player ON games(player_id);
CREATE TABLE IF NOT EXISTS model_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, game_id TEXT, request_id TEXT, step TEXT, started_at REAL, ended_at REAL,
  input_tokens INTEGER, output_tokens INTEGER, model TEXT, outcome TEXT, retries INTEGER);
CREATE TABLE IF NOT EXISTS results_outbox (
  game_id TEXT PRIMARY KEY, payload TEXT NOT NULL, reported INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS player_profiles (
  player_id TEXT PRIMARY KEY, games INTEGER NOT NULL, skill REAL NOT NULL, detail TEXT NOT NULL);
"""


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)

    def _run(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
            self._db.commit()
            return rows

    def add_game(self, game_id: str, player_id: str, difficulty: str) -> None:
        self._run("INSERT INTO games (id, player_id, difficulty, created_at, status) VALUES (?,?,?,?, 'investigating')",
                  (game_id, player_id, difficulty, time.time()))

    def owner_of(self, game_id: str) -> str | None:
        rows = self._run("SELECT player_id FROM games WHERE id = ?", (game_id,))
        return rows[0]["player_id"] if rows else None

    def games_of(self, player_id: str) -> list[str]:
        return [r["id"] for r in self._run("SELECT id FROM games WHERE player_id = ?", (player_id,))]

    def list_games(self, player_id: str, limit: int = 20) -> list[dict]:
        rows = self._run("SELECT id, difficulty, status, created_at, finished_at FROM games WHERE player_id = ? "
                         "ORDER BY created_at DESC LIMIT ?", (player_id, limit))
        return [dict(r) for r in rows]

    def finish(self, game_id: str, verdict: dict) -> None:
        self._run("UPDATE games SET status = ?, finished_at = ?, solved = ?, questions_used = ?, hints_used = ? "
                  "WHERE id = ?", ("solved" if verdict["solved"] else "unsolved", time.time(), int(verdict["solved"]),
                                   verdict["questions_used"], verdict["hints_used"], game_id))

    def delete_player(self, player_id: str) -> list[str]:
        ids = self.games_of(player_id)
        for game_id in ids:
            self._run("DELETE FROM model_calls WHERE game_id = ?", (game_id,))
            self._run("DELETE FROM results_outbox WHERE game_id = ?", (game_id,))
        self._run("DELETE FROM games WHERE player_id = ?", (player_id,))
        self._run("DELETE FROM player_profiles WHERE player_id = ?", (player_id,))
        return ids

    def record_call(self, game_id: str, request_id: str, call: dict) -> None:
        usage = call["usage"]
        self._run("INSERT INTO model_calls (game_id, request_id, step, started_at, ended_at, input_tokens, "
                  "output_tokens, model, outcome, retries) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (game_id, request_id, call["step"], usage.started, usage.ended, usage.input_tokens,
                   usage.output_tokens, usage.model, call["outcome"], call["retries"]))

    def calls_of(self, game_id: str) -> list[dict]:
        return [dict(r) for r in self._run("SELECT * FROM model_calls WHERE game_id = ? ORDER BY id", (game_id,))]

    def queue_result(self, game_id: str, payload: dict) -> None:
        self._run("INSERT OR IGNORE INTO results_outbox (game_id, payload) VALUES (?, ?)", (game_id, json.dumps(payload)))

    def unreported(self) -> list[tuple[str, dict]]:
        rows = self._run("SELECT game_id, payload FROM results_outbox WHERE reported = 0 AND attempts < 50")
        return [(r["game_id"], json.loads(r["payload"])) for r in rows]

    def mark_reported(self, game_id: str, ok: bool) -> None:
        if ok:
            self._run("UPDATE results_outbox SET reported = 1 WHERE game_id = ?", (game_id,))
        else:
            self._run("UPDATE results_outbox SET attempts = attempts + 1 WHERE game_id = ?", (game_id,))

    def profile(self, player_id: str) -> dict:
        rows = self._run("SELECT games, skill, detail FROM player_profiles WHERE player_id = ?", (player_id,))
        if not rows:
            return {"games": 0, "skill": 0.5, "detail": {}}
        return {"games": rows[0]["games"], "skill": rows[0]["skill"], "detail": json.loads(rows[0]["detail"])}

    def save_profile(self, player_id: str, games: int, skill: float, detail: dict) -> None:
        self._run("INSERT INTO player_profiles (player_id, games, skill, detail) VALUES (?,?,?,?) "
                  "ON CONFLICT(player_id) DO UPDATE SET games = excluded.games, skill = excluded.skill, "
                  "detail = excluded.detail", (player_id, games, skill, json.dumps(detail)))
