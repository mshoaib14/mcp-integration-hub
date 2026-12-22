"""Rate limits per organization, and what happens when the limiter is down."""

import os
import uuid
from collections.abc import AsyncIterator

import pytest

from mcp_hub.core.exceptions import DependencyUnavailableError, RateLimitedError
from mcp_hub.infrastructure.redis.rate_limiter import (
    InMemoryRateLimiter,
    RateLimiter,
    RedisRateLimiter,
    enforce_rate_limit,
)
from tests.support.servers import free_port

REDIS_URL = os.environ.get("MCP_HUB_TEST_REDIS_URL")


class UnavailableLimiter:
    async def hit(self, key: str, limit: int) -> bool:
        raise DependencyUnavailableError("rate limiter unavailable")

    async def close(self) -> None:
        return None


@pytest.fixture
async def redis_limiters() -> AsyncIterator[tuple[RedisRateLimiter, RedisRateLimiter]]:
    if not REDIS_URL:
        pytest.skip("set MCP_HUB_TEST_REDIS_URL")
    first, second = RedisRateLimiter(REDIS_URL), RedisRateLimiter(REDIS_URL)
    yield first, second
    await first.close()
    await second.close()


async def _hits(limiter: RateLimiter, key: str, count: int, limit: int) -> list[bool]:
    return [await limiter.hit(key, limit) for _ in range(count)]


async def test_in_memory_limit_is_per_key() -> None:
    limiter = InMemoryRateLimiter()
    assert await _hits(limiter, "org-a", 3, limit=2) == [True, True, False]
    assert await limiter.hit("org-b", 2)


@pytest.mark.redis
async def test_redis_limit_is_shared_between_replicas(
    redis_limiters: tuple[RedisRateLimiter, RedisRateLimiter],
) -> None:
    first, second = redis_limiters
    key = f"org-{uuid.uuid4()}"
    assert await _hits(first, key, 2, limit=3) == [True, True]
    assert await _hits(second, key, 2, limit=3) == [True, False]


async def test_unreachable_redis_is_reported_as_unavailable() -> None:
    limiter = RedisRateLimiter(f"redis://127.0.0.1:{free_port()}/0")
    with pytest.raises(DependencyUnavailableError):
        await limiter.hit("org", 5)
    await limiter.close()


async def test_reads_go_ahead_when_the_limiter_is_down() -> None:
    await enforce_rate_limit(UnavailableLimiter(), "org", 5, is_write=False)


async def test_writes_are_refused_when_the_limiter_is_down() -> None:
    with pytest.raises(DependencyUnavailableError):
        await enforce_rate_limit(UnavailableLimiter(), "org", 5, is_write=True)


async def test_call_over_the_limit_is_refused() -> None:
    limiter = InMemoryRateLimiter()
    await enforce_rate_limit(limiter, "org", 1, is_write=False)
    with pytest.raises(RateLimitedError):
        await enforce_rate_limit(limiter, "org", 1, is_write=False)
