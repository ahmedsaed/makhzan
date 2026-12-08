"""Per-visitor limits for the MCP server, counted in Redis.

Anonymous access is the point of the server, so the limits are what keep it
an answer service and not a bulk-export path or a way to starve the site's
search. Each visitor is `client_ip.rate_limit_key` (an IPv6 address counted per
/64), hashed before it is used as a Redis key, so no address is written
anywhere: the counters are fixed windows that expire with their window.

Two layers:

- **Tool calls** (`check_tool`): `MCP_RATE_PER_MINUTE` and `MCP_RATE_PER_DAY`
  per visitor, and `MCP_RATE_GLOBAL_PER_SECOND` over everyone, the circuit
  breaker that protects Meilisearch. Over a limit, the tool answers
  `isError` with when to retry, which an agent can act on. Plus
  `MCP_MAX_CONCURRENT` calls in flight per visitor, per process.
- **Requests** (`check_request`, in app/mcp/main.py): every POST, a
  `tools/list` flood included, at `MCP_RATE_REQUESTS_PER_MINUTE`. Over it the
  HTTP answer is 429 with `Retry-After`: that one is for abuse, not agents.

Redis unreachable: the limits fail open, logged at most once a minute. The
site's search must not go down with the counter. Without `REDIS_URL` (local
development) the counters are this process's own memory.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Protocol

log = logging.getLogger(__name__)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Limits:
    per_minute: int = 30
    per_day: int = 1000
    global_per_second: int = 20
    concurrent: int = 5
    requests_per_minute: int = 120

    @classmethod
    def from_env(cls) -> Limits:
        return cls(
            per_minute=_int("MCP_RATE_PER_MINUTE", cls.per_minute),
            per_day=_int("MCP_RATE_PER_DAY", cls.per_day),
            global_per_second=_int("MCP_RATE_GLOBAL_PER_SECOND", cls.global_per_second),
            concurrent=_int("MCP_MAX_CONCURRENT", cls.concurrent),
            requests_per_minute=_int("MCP_RATE_REQUESTS_PER_MINUTE", cls.requests_per_minute),
        )


class Counter(Protocol):
    async def incr(self, windows: list[tuple[str, int]]) -> list[int]:
        """Add one to each key, which expires `ttl` seconds after it is made;
        the new counts, in order."""


class MemoryCounter:
    """One process's counters: local development and the tests."""

    def __init__(self) -> None:
        self._counts: dict[str, tuple[int, float]] = {}

    async def incr(self, windows: list[tuple[str, int]]) -> list[int]:
        now = time.monotonic()
        out = []
        for key, ttl in windows:
            count, expires = self._counts.get(key, (0, now + ttl))
            if expires <= now:
                count, expires = 0, now + ttl
            self._counts[key] = (count + 1, expires)
            out.append(count + 1)
        if len(self._counts) > 50_000:
            self._counts = {k: v for k, v in self._counts.items() if v[1] > now}
        return out


class RedisCounter:
    def __init__(self, url: str) -> None:
        from redis.asyncio import Redis

        self._redis = Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)

    async def incr(self, windows: list[tuple[str, int]]) -> list[int]:
        pipe = self._redis.pipeline(transaction=False)
        for key, ttl in windows:
            pipe.incr(key)
            pipe.expire(key, ttl, nx=True)
        results = await pipe.execute()
        return [int(n) for n in results[::2]]


class RateLimited(Exception):
    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class Limiter:
    def __init__(self, counter: Counter, limits: Limits, salt: str = "") -> None:
        self.counter = counter
        self.limits = limits
        self._salt = salt.encode()
        self._in_flight: dict[str, int] = defaultdict(int)
        self._last_warning = 0.0

    @classmethod
    def from_env(cls) -> Limiter:
        url = os.environ.get("REDIS_URL", "").strip()
        counter: Counter = RedisCounter(url) if url else MemoryCounter()
        salt = os.environ.get("MCP_RATE_LIMIT_SALT") or os.environ.get("REPORT_IP_SALT", "")
        return cls(counter, Limits.from_env(), salt)

    def _visitor(self, key: str) -> str:
        return hashlib.sha256(self._salt + key.encode()).hexdigest()[:20]

    async def _count(self, windows: list[tuple[str, int]]) -> list[int] | None:
        try:
            return await self.counter.incr(windows)
        except Exception:  # noqa: BLE001 - any counter failure fails open
            now = time.monotonic()
            if now - self._last_warning > 60:
                self._last_warning = now
                log.warning("MCP rate limit counter unavailable; failing open", exc_info=True)
            return None

    async def check_tool(self, key: str | None) -> None:
        """Count one tool call; raises RateLimited over any limit."""
        now = int(time.time())
        windows = [(f"mcp:rl:g:{now}", 2)]
        if key is not None:
            visitor = self._visitor(key)
            windows += [
                (f"mcp:rl:m:{visitor}:{now // 60}", 60),
                (f"mcp:rl:d:{visitor}:{now // 86400}", 86400),
            ]
        counts = await self._count(windows)
        if counts is None:
            return
        if counts[0] > self.limits.global_per_second:
            raise RateLimited("makhzan is busy right now. Retry in a few seconds.", 2)
        if key is None:
            return
        if counts[1] > self.limits.per_minute:
            wait = 60 - now % 60
            raise RateLimited(
                f"Rate limit: {self.limits.per_minute} tool calls a minute per client. "
                f"Retry after {wait} s.",
                wait,
            )
        if counts[2] > self.limits.per_day:
            wait = 86400 - now % 86400
            raise RateLimited(
                f"Daily limit: {self.limits.per_day} tool calls a day per client. "
                f"Retry after {wait // 3600 + 1} h.",
                wait,
            )

    async def check_request(self, key: str | None) -> int | None:
        """Count one HTTP request; seconds to wait when over the limit, else None."""
        if key is None:
            return None
        now = int(time.time())
        counts = await self._count([(f"mcp:rl:r:{self._visitor(key)}:{now // 60}", 60)])
        if counts is not None and counts[0] > self.limits.requests_per_minute:
            return 60 - now % 60
        return None

    def acquire(self, key: str | None) -> None:
        """One more call in flight for this visitor, in this process; raises
        RateLimited at `concurrent`. Pair with `release`."""
        if key is None:
            return
        if self._in_flight[key] >= self.limits.concurrent:
            raise RateLimited(
                f"Too many calls at once: at most {self.limits.concurrent} in flight per client.",
                1,
            )
        self._in_flight[key] += 1

    def release(self, key: str | None) -> None:
        if key is None or key not in self._in_flight:
            return
        self._in_flight[key] -= 1
        if self._in_flight[key] <= 0:
            del self._in_flight[key]
