"""Loads the contestant personality profiles (`personalities.json`), so that the contestants' own module never
opens a file."""

from __future__ import annotations

import json
from pathlib import Path

PROFILES: dict[str, dict] = {k: v for k, v in json.loads(
    (Path(__file__).resolve().parent / "personalities.json").read_text(encoding="utf-8")).items() if k != "note"}
