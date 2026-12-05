"""Structured JSON logs for the Fridge Wars service, one object per line.

Only allow-listed fields are written. Never logged: ingredient names, allergy text, prompts, model replies, tokens of
any session, the internal secret.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

SERVICE = "kitchen"
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
player_id_var: ContextVar[str] = ContextVar("player_id", default="-")
ALLOWED_FIELDS = ("event", "outcome", "method", "path", "status", "latency_ms", "game_id", "step", "attempt",
                  "model", "input_tokens", "output_tokens", "cost", "reason", "kind", "stage", "retries", "field",
                  "count", "score")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {"time": datetime.fromtimestamp(record.created, tz=UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                 "service": SERVICE, "level": record.levelname,
                 "request_id": getattr(record, "request_id", None) or request_id_var.get(),
                 "player_id": getattr(record, "player_id", None) or player_id_var.get(),
                 "game": "kitchen", "message": record.getMessage()}
        for name in ALLOWED_FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                entry[name] = value
        if record.exc_info and record.exc_info[0]:
            entry["error_type"] = record.exc_info[0].__name__
        return json.dumps(entry, ensure_ascii=False)


def setup_logging(level: str = "INFO", log_dir: str = "") -> logging.Logger:
    logger = logging.getLogger(SERVICE)
    logger.setLevel(level.upper())
    logger.handlers.clear()
    logger.propagate = False
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(JsonFormatter())
    logger.addHandler(console)
    if log_dir:
        Path(log_dir).mkdir(parents=True, exist_ok=True)
        rotating = TimedRotatingFileHandler(Path(log_dir) / "kitchen.log", when="midnight", backupCount=14,
                                            encoding="utf-8", utc=True)
        rotating.setFormatter(JsonFormatter())
        logger.addHandler(rotating)
    return logger


log = logging.getLogger(SERVICE)
