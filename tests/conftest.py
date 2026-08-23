"""Shared test fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from nicotine_mcp.rate_limiter import SoulseekRateLimiter

# The vendored plugin imports pynicotine at module top level. The real package
# needs GTK C extensions that don't build in CI, so fall back to minimal stubs
# (tests/_stubs) — just enough to import the plugin and unit-test its pure
# helper logic.
try:
    import pynicotine.events  # ty: ignore[unresolved-import]  # noqa: F401
except ImportError:
    sys.path.insert(0, str(Path(__file__).parent / "_stubs"))


@pytest.fixture
def fast_rate_limiter() -> SoulseekRateLimiter:
    """Rate limiter with zero delay so async engine tests run instantly."""
    return SoulseekRateLimiter(min_interval_seconds=0.0, jitter_range=(0.0, 0.0))
