"""Shared test fixtures."""

from __future__ import annotations

import pytest

from nicotine_mcp.rate_limiter import SoulseekRateLimiter


@pytest.fixture
def fast_rate_limiter() -> SoulseekRateLimiter:
    """Rate limiter with zero delay so async engine tests run instantly."""
    return SoulseekRateLimiter(min_interval_seconds=0.0, jitter_range=(0.0, 0.0))
