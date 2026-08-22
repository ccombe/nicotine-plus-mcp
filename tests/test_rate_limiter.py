import asyncio
import time

import pytest

from nicotine_mcp.exceptions import SoulseekRateLimitError
from nicotine_mcp.rate_limiter import SearchResultCache, SoulseekRateLimiter


@pytest.mark.asyncio
async def test_search_result_cache_basic_and_ttl():
    cache = SearchResultCache(default_ttl_seconds=0.2, max_entries=5)

    cache.set("Paul Simon - Graceland", ["res1", "res2"])
    assert cache.get("Paul Simon - Graceland") == ["res1", "res2"]
    # Case insensitivity
    assert cache.get("paul simon - graceland") == ["res1", "res2"]

    # Expiry
    await asyncio.sleep(0.25)
    assert cache.get("Paul Simon - Graceland") is None


def test_search_result_cache_eviction():
    cache = SearchResultCache(default_ttl_seconds=100.0, max_entries=2)
    cache.set("q1", ["1"])
    cache.set("q2", ["2"])
    cache.set("q3", ["3"])  # should evict oldest

    assert len(cache) == 2
    assert cache.get("q3") == ["3"]


@pytest.mark.asyncio
async def test_rate_limiter_acquire_interval():
    limiter = SoulseekRateLimiter(
        min_interval_seconds=0.1, burst_limit=5, burst_window_seconds=1.0, jitter_range=(0.01, 0.02)
    )

    start = time.time()
    await limiter.acquire()
    await limiter.acquire()
    elapsed = time.time() - start

    assert elapsed >= 0.1


@pytest.mark.asyncio
async def test_rate_limiter_burst_protection():
    limiter = SoulseekRateLimiter(
        min_interval_seconds=0.01, burst_limit=2, burst_window_seconds=0.2, jitter_range=(0.0, 0.0)
    )

    start = time.time()
    await limiter.acquire()
    await limiter.acquire()
    await limiter.acquire()  # Third search must wait for burst window
    elapsed = time.time() - start

    assert elapsed >= 0.18


@pytest.mark.asyncio
async def test_rate_limiter_ban_handling():
    limiter = SoulseekRateLimiter()

    assert not limiter.is_banned
    assert limiter.remaining_ban_seconds == 0.0

    limiter.record_ban(duration_seconds=1800.0, reason="Flooding search queries")
    assert limiter.is_banned
    assert limiter.remaining_ban_seconds > 1700

    with pytest.raises(SoulseekRateLimitError) as exc_info:
        await limiter.acquire()

    assert "Soulseek server ban active" in str(exc_info.value)
    assert exc_info.value.retry_after_seconds is not None

    limiter.clear_ban()
    assert not limiter.is_banned
