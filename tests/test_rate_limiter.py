import asyncio
import time

import pytest

from nicotine_mcp.rate_limiter import SearchResultCache, SoulseekRateLimiter
from nicotine_mcp.types import SearchResultItem


def _item(name: str) -> SearchResultItem:
    return SearchResultItem(
        user="u",
        virtual_path=f"Music/{name}.mp3",
        filename=f"{name}.mp3",
        folder="Music",
        size_bytes=1000,
        extension="mp3",
    )


@pytest.mark.asyncio
async def test_search_result_cache_basic_and_ttl() -> None:
    cache = SearchResultCache(default_ttl_seconds=0.2, max_entries=5)
    r1, r2 = _item("res1"), _item("res2")

    cache.set("Paul Simon - Graceland", [r1, r2])
    assert cache.get("Paul Simon - Graceland") == [r1, r2]
    # Case insensitivity
    assert cache.get("paul simon - graceland") == [r1, r2]

    # Expiry
    await asyncio.sleep(0.25)
    assert cache.get("Paul Simon - Graceland") is None


def test_search_result_cache_eviction() -> None:
    cache = SearchResultCache(default_ttl_seconds=100.0, max_entries=2)
    i1, i2, i3 = _item("1"), _item("2"), _item("3")
    cache.set("q1", [i1])
    cache.set("q2", [i2])
    cache.set("q3", [i3])  # should evict oldest

    assert len(cache) == 2
    assert cache.get("q3") == [i3]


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
