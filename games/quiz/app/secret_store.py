"""Writes and deletes the answer keys (each round's correct letter and explanation) in their own SQLite file,
`keys.db`, apart from the games.

This module can only write and delete. Reading is done in exactly one place: `app.scoring`. Tests check that no
other module touches the key file, and that the contestants' code cannot reach this module or scoring at all.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

_SCHEMA = ("CREATE TABLE IF NOT EXISTS keys (game_id TEXT NOT NULL, round INTEGER NOT NULL, letter TEXT NOT NULL, "
           "explanation TEXT NOT NULL, PRIMARY KEY (game_id, round))")
_lock = threading.Lock()


def key_file(data_dir: str) -> Path:
    folder = Path(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "keys.db"


def _connect(data_dir: str) -> sqlite3.Connection:
    db = sqlite3.connect(key_file(data_dir))
    db.execute(_SCHEMA)
    return db


def write_keys(data_dir: str, game_id: str, keys: list[tuple[int, str, str]]) -> None:
    """keys: (round, letter, explanation) for every round of the game."""
    with _lock:
        db = _connect(data_dir)
        try:
            db.executemany("INSERT OR REPLACE INTO keys (game_id, round, letter, explanation) VALUES (?, ?, ?, ?)",
                           [(game_id, n, letter, explanation) for n, letter, explanation in keys])
            db.commit()
        finally:
            db.close()


def delete_keys(data_dir: str, game_id: str) -> None:
    with _lock:
        db = _connect(data_dir)
        try:
            db.execute("DELETE FROM keys WHERE game_id = ?", (game_id,))
            db.commit()
        finally:
            db.close()
