"""Small SQLite store (`games.db`): which player owns which game, each game's state (public questions, timings,
answers, picks, results; never the key), and finished-game results waiting to be sent to the gateway."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
  id TEXT PRIMARY KEY, player_id TEXT NOT NULL, created_at REAL NOT NULL, status TEXT NOT NULL,
  finished_at REAL, state TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS games_player ON games(player_id);
CREATE TABLE IF NOT EXISTS results_outbox (
  game_id TEXT PRIMARY KEY, payload TEXT NOT NULL, reported INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0);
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

    def add_game(self, state: dict) -> None:
        self._run("INSERT INTO games (id, player_id, created_at, status, state) VALUES (?,?,?,?,?)",
                  (state["id"], state["player_id"], time.time(), state["status"], json.dumps(state)))

    def owner_of(self, game_id: str) -> str | None:
        rows = self._run("SELECT player_id FROM games WHERE id = ?", (game_id,))
        return rows[0]["player_id"] if rows else None

    def load(self, game_id: str) -> dict | None:
        """The game's state, or None once it is gone (its player's account deleted)."""
        rows = self._run("SELECT state FROM games WHERE id = ?", (game_id,))
        return json.loads(rows[0]["state"]) if rows else None

    def save(self, state: dict) -> None:
        self._run("UPDATE games SET status = ?, finished_at = ?, state = ? WHERE id = ?",
                  (state["status"], state.get("finished_at"), json.dumps(state), state["id"]))

    def open_game_of(self, player_id: str) -> str | None:
        rows = self._run("SELECT id FROM games WHERE player_id = ? AND status IN ('preparing', 'playing') "
                         "ORDER BY created_at DESC LIMIT 1", (player_id,))
        return rows[0]["id"] if rows else None

    def preparing_games(self) -> list[str]:
        return [r["id"] for r in self._run("SELECT id FROM games WHERE status = 'preparing'")]

    def list_games(self, player_id: str, limit: int = 20) -> list[dict]:
        rows = self._run("SELECT id, status, created_at, finished_at FROM games WHERE player_id = ? "
                         "ORDER BY created_at DESC LIMIT ?", (player_id, limit))
        return [dict(r) for r in rows]

    def games_of(self, player_id: str) -> list[str]:
        return [r["id"] for r in self._run("SELECT id FROM games WHERE player_id = ?", (player_id,))]

    def delete_player(self, player_id: str) -> list[str]:
        ids = self.games_of(player_id)
        for game_id in ids:
            self._run("DELETE FROM results_outbox WHERE game_id = ?", (game_id,))
        self._run("DELETE FROM games WHERE player_id = ?", (player_id,))
        return ids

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
