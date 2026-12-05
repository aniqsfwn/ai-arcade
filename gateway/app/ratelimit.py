"""Server-side rate limits: a sliding-window log per key, plus a daily model-token budget per player.

Two stores share one interface:
- RedisStore: every gateway worker shares the counts (developer build, docker-compose).
- MemoryStore: counts live in this one process only (player build and tests). Not shared between workers.
"""

from __future__ import annotations

import math
import threading
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from app.clock import clock


@dataclass(frozen=True)
class Limit:
    name: str
    max_hits: int
    window_s: int


# Suggested limits from the brief, section 4.2.
LOGIN_FAILURES = Limit("login", 5, 15 * 60)          # key: IP + email; counts failures only
REGISTER = Limit("register", 10, 60 * 60)            # key: IP
FORGOT = Limit("forgot", 3, 60 * 60)                 # key: IP + email
RESET = Limit("reset", 10, 60 * 60)                  # key: IP
REFRESH = Limit("refresh", 60, 60)                   # key: IP
GAME_ACTION = Limit("game_action", 30, 60)           # key: player ID
NEW_GAME = Limit("new_game", 10, 60 * 60)            # key: player ID
GAME_READ = Limit("game_read", 120, 60)              # key: player ID
ACCOUNT_CHANGE = Limit("account_change", 5, 15 * 60)  # key: player ID; wrong current-password tries


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    retry_after: int = 0


class Store(Protocol):
    def hit(self, key: str, limit: Limit, *, record: bool = True) -> Verdict: ...
    def record(self, key: str, limit: Limit) -> None: ...
    def clear(self, key: str, limit: Limit) -> None: ...
    def add_tokens(self, player_id: str, tokens: int) -> int: ...
    def tokens_used(self, player_id: str) -> int: ...


def _retry_after(oldest: float, window_s: int, now: float) -> int:
    return max(1, math.ceil(oldest + window_s - now))


def _day_key(player_id: str) -> str:
    return f"budget:{player_id}:{clock.now().strftime('%Y%m%d')}"


def seconds_until_midnight_utc() -> int:
    now = clock.now()
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, math.ceil((tomorrow - now).total_seconds()))


class MemoryStore:
    """In-memory counters. Correct for one process only; say so wherever it is used."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._tokens: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    def _trim(self, key: str, window_s: int, now: float) -> deque[float]:
        hits = self._hits[key]
        while hits and hits[0] <= now - window_s:
            hits.popleft()
        return hits

    def hit(self, key: str, limit: Limit, *, record: bool = True) -> Verdict:
        now = clock.time()
        with self._lock:
            hits = self._trim(f"{limit.name}:{key}", limit.window_s, now)
            if len(hits) >= limit.max_hits:
                return Verdict(False, _retry_after(hits[0], limit.window_s, now))
            if record:
                hits.append(now)
            return Verdict(True)

    def record(self, key: str, limit: Limit) -> None:
        now = clock.time()
        with self._lock:
            self._trim(f"{limit.name}:{key}", limit.window_s, now).append(now)

    def clear(self, key: str, limit: Limit) -> None:
        with self._lock:
            self._hits.pop(f"{limit.name}:{key}", None)

    def add_tokens(self, player_id: str, tokens: int) -> int:
        with self._lock:
            key = _day_key(player_id)
            self._tokens[key] += tokens
            return self._tokens[key]

    def tokens_used(self, player_id: str) -> int:
        with self._lock:
            return self._tokens.get(_day_key(player_id), 0)


# Atomic check-and-add for the sliding window. Returns {allowed, retry_after_seconds}.
_SLIDING_WINDOW = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local max_hits = tonumber(ARGV[3])
local member = ARGV[4]
local record = tonumber(ARGV[5])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count >= max_hits then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  return {0, tostring(tonumber(oldest[2]) + window - now)}
end
if record == 1 then
  redis.call('ZADD', key, now, member)
  redis.call('EXPIRE', key, math.ceil(window) + 1)
end
return {1, '0'}
"""


class RedisStore:
    """Counters in Redis, shared by every gateway worker."""

    def __init__(self, client) -> None:  # noqa: ANN001  (redis.Redis or fakeredis)
        self._redis = client
        self._script = client.register_script(_SLIDING_WINDOW)

    def hit(self, key: str, limit: Limit, *, record: bool = True) -> Verdict:
        now = clock.time()
        allowed, retry = self._script(
            keys=[f"rl:{limit.name}:{key}"],
            args=[now, limit.window_s, limit.max_hits, f"{now}:{uuid.uuid4().hex}", 1 if record else 0],
        )
        if int(allowed) == 1:
            return Verdict(True)
        return Verdict(False, max(1, math.ceil(float(retry))))

    def record(self, key: str, limit: Limit) -> None:
        now = clock.time()
        redis_key = f"rl:{limit.name}:{key}"
        pipe = self._redis.pipeline()
        pipe.zadd(redis_key, {f"{now}:{uuid.uuid4().hex}": now})
        pipe.expire(redis_key, limit.window_s + 1)
        pipe.execute()

    def clear(self, key: str, limit: Limit) -> None:
        self._redis.delete(f"rl:{limit.name}:{key}")

    def add_tokens(self, player_id: str, tokens: int) -> int:
        key = _day_key(player_id)
        pipe = self._redis.pipeline()
        pipe.incrby(key, tokens)
        pipe.expire(key, 2 * 24 * 3600)
        total, _ = pipe.execute()
        return int(total)

    def tokens_used(self, player_id: str) -> int:
        value = self._redis.get(_day_key(player_id))
        return int(value) if value else 0


def make_store(redis_url: str) -> Store:
    if not redis_url:
        return MemoryStore()
    import redis

    return RedisStore(redis.Redis.from_url(redis_url, decode_responses=True))
