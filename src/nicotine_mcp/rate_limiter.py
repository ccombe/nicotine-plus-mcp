"""Soulseek Rate Limiting and Flood Protection Module.

Implements token bucket delay scheduling and jitter to prevent Soulseek
server rate limit penalties, plus a TTL cache for search results.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections import deque
from dataclasses import dataclass
from typing import Any


@dataclass
class SearchCacheEntry:
    """Cached search result entry with expiration timestamp."""

    results: list[Any]
    cached_at: float
    ttl_seconds: float

    @property
    def is_expired(self) -> bool:
        return time.time() > (self.cached_at + self.ttl_seconds)


class SearchResultCache:
    """In-memory TTL cache for Soulseek search query results to avoid redundant network hits."""

    def __init__(self, default_ttl_seconds: float = 120.0, max_entries: int = 200) -> None:
        self._default_ttl = default_ttl_seconds
        self._max_entries = max_entries
        self._cache: dict[str, SearchCacheEntry] = {}

    def get(self, query: str) -> list[Any] | None:
        key = query.strip().lower()
        entry = self._cache.get(key)
        if entry is None:
            return None
        if entry.is_expired:
            self._cache.pop(key, None)
            return None
        return list(entry.results)

    def set(self, query: str, results: list[Any], ttl_seconds: float | None = None) -> None:
        key = query.strip().lower()
        if len(self._cache) >= self._max_entries:
            # Evict oldest expired or first item
            expired_keys = [k for k, v in self._cache.items() if v.is_expired]
            if expired_keys:
                for k in expired_keys:
                    self._cache.pop(k, None)
            else:
                self._cache.pop(next(iter(self._cache)), None)

        self._cache[key] = SearchCacheEntry(
            results=results,
            cached_at=time.time(),
            ttl_seconds=ttl_seconds if ttl_seconds is not None else self._default_ttl,
        )

    def clear(self) -> None:
        self._cache.clear()

    def __len__(self) -> int:
        return len(self._cache)


class SoulseekRateLimiter:
    """Rate limiter designed specifically for Soulseek protocol constraints.

    Enforces minimum intervals between search bursts and applies human-like
    randomized jitter.
    """

    def __init__(
        self,
        min_interval_seconds: float = 3.5,
        burst_limit: int = 4,
        burst_window_seconds: float = 15.0,
        jitter_range: tuple[float, float] = (0.2, 0.8),
    ) -> None:
        self.min_interval_seconds = min_interval_seconds
        self.burst_limit = burst_limit
        self.burst_window_seconds = burst_window_seconds
        self.jitter_range = jitter_range

        self._last_search_time: float = 0.0
        self._recent_searches: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> float:
        """Awaits necessary delays to satisfy Soulseek search rate limits.

        Returns the total seconds delayed.
        """
        async with self._lock:
            now = time.time()

            # Purge timestamps outside burst window
            while (
                self._recent_searches
                and (now - self._recent_searches[0]) > self.burst_window_seconds
            ):
                self._recent_searches.popleft()

            delay = 0.0

            # 1. Enforce burst limit
            if len(self._recent_searches) >= self.burst_limit:
                oldest = self._recent_searches[0]
                burst_delay = (oldest + self.burst_window_seconds) - now
                if burst_delay > delay:
                    delay = burst_delay

            # 2. Enforce minimum interval between consecutive searches
            time_since_last = now - self._last_search_time
            if time_since_last < self.min_interval_seconds:
                interval_delay = self.min_interval_seconds - time_since_last
                if interval_delay > delay:
                    delay = interval_delay

            # 3. Add human-like jitter
            if self.jitter_range[1] > 0:
                jitter = random.uniform(self.jitter_range[0], self.jitter_range[1])
                delay += jitter

            if delay > 0.01:
                await asyncio.sleep(delay)

            executed_at = time.time()
            self._last_search_time = executed_at
            self._recent_searches.append(executed_at)
            return delay
