"""Writes and deletes the per-game secret file (killer, weapon, seed).

This module can only write and delete. Reading is done in exactly one place: `app.judge`. A test checks that no
other module opens files in the secret folder.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from app.config import get_settings

_GAME_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def secret_dir() -> Path:
    folder = Path(get_settings().mystery_data_dir) / "secrets"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def secret_path(game_id: str) -> Path:
    if not _GAME_ID.fullmatch(game_id):
        raise ValueError("bad game id")
    return secret_dir() / f"{game_id}.json"


def write_secret(game_id: str, secret: dict) -> None:
    path = secret_path(game_id)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"killer": secret["killer"], "weapon": secret["weapon"], "seed": secret["seed"]}),
                   encoding="utf-8")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)  # owner-only where the file system supports it
    except OSError:
        pass


def delete_secret(game_id: str) -> None:
    try:
        secret_path(game_id).unlink()
    except FileNotFoundError:
        pass
