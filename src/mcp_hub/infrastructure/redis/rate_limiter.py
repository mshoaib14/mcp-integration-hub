"""Per-organization rate limiting.

Redis holds the counters so every API replica shares one limit. Without a
Redis URL (local development, unit tests) an in-process limiter is used, which
is correct only for a single replica.
"""

import logging
import time
from collections import defaultdict
from typing import Protocol

from redis.asyncio import Redis
from redis.exceptions import RedisError

from mcp_hub.core.exceptions import DependencyUnavailableError, RateLimitedError

logger = logging.getLogger(__name__)

WINDOW_SECONDS = 60


class RateLimiter(Protocol):
    async def hit(self, key: str, limit: int) -> bool:
        """Count one request; return False when ``key`` is over ``limit`` in the current window."""
        ...

    async def close(self) -> None: ...


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._counts: dict[tuple[str, int], int] = defaultdict(int)

    async def hit(self, key: str, limit: int) -> bool:
        window = int(time.time()) // WINDOW_SECONDS
        self._counts[(key, window)] += 1
        stale = [entry for entry in self._counts if entry[1] < window]
        for entry in stale:
            del self._counts[entry]
        return self._counts[(key, window)] <= limit

    async def close(self) -> None:
        return None


class RedisRateLimiter:
    def __init__(self, url: str) -> None:
        self._redis: Redis = Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)

    async def hit(self, key: str, limit: int) -> bool:
        window = int(time.time()) // WINDOW_SECONDS
        redis_key = f"mcp_hub:rate:{key}:{window}"
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(redis_key)
                pipe.expire(redis_key, WINDOW_SECONDS * 2)
                count, _ = await pipe.execute()
        except (RedisError, OSError) as exc:
            raise DependencyUnavailableError("rate limiter unavailable") from exc
        return int(count) <= limit

    async def close(self) -> None:
        await self._redis.aclose()


async def enforce_rate_limit(limiter: RateLimiter, key: str, limit: int, *, is_write: bool) -> None:
    """Refuse a call over the limit. If the limiter is down, reads go ahead and writes are refused."""
    try:
        allowed = await limiter.hit(key, limit)
    except DependencyUnavailableError:
        if is_write:
            raise
        logger.warning("rate limiter unavailable; allowing a read-only call")
        return
    if not allowed:
        raise RateLimitedError("rate limit reached for this organization")
