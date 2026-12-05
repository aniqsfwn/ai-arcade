"""Structured logs: one JSON object per line, with the request ID and player ID of the current click.

Never log passwords, tokens, keys, emails, the secret answer or full prompts. Only the fields below.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

SERVICE = "gateway"

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
player_id_var: ContextVar[str] = ContextVar("player_id", default="-")

# Only these extra fields are written. Anything else passed to the logger is dropped,
# so a careless `extra={"password": ...}` can never reach the log file.
ALLOWED_FIELDS = (
    "event", "outcome", "method", "path", "status", "latency_ms", "game", "game_id", "step",
    "limit", "retry_after", "reason", "upstream_status", "tokens", "model", "input_tokens",
    "output_tokens", "cost", "client_ip",
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, tz=UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "service": SERVICE,
            "level": record.levelname,
            "request_id": request_id_var.get(),
            "player_id": player_id_var.get(),
            "message": record.getMessage(),
        }
        for field in ALLOWED_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                entry[field] = value
        if record.exc_info:
            entry["error_type"] = record.exc_info[0].__name__ if record.exc_info[0] else "Exception"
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
        # Rotate at midnight and keep 14 days; older files are deleted automatically.
        rotating = TimedRotatingFileHandler(Path(log_dir) / "gateway.log", when="midnight", backupCount=14,
                                            encoding="utf-8", utc=True)
        rotating.setFormatter(JsonFormatter())
        logger.addHandler(rotating)
    return logger


log = logging.getLogger(SERVICE)
