"""Adapters package providing pluggable backends for SoulseekClientPort."""

from __future__ import annotations

import os

from nicotine_mcp.adapters.bridge import DesktopBridgeAdapter, NicotineBridgeError
from nicotine_mcp.adapters.headless import HeadlessNicotineAdapter
from nicotine_mcp.adapters.mock import MockSoulseekAdapter
from nicotine_mcp.ports import SoulseekClientPort

__all__ = [
    "DesktopBridgeAdapter",
    "HeadlessNicotineAdapter",
    "MockSoulseekAdapter",
    "NicotineBridgeError",
    "create_adapter",
]


def create_adapter(backend_type: str | None = None) -> SoulseekClientPort:
    """Factory creating the appropriate SoulseekClientPort adapter."""
    backend = (backend_type or os.environ.get("NICOTINE_BACKEND", "bridge")).lower()
    if backend == "mock":
        return MockSoulseekAdapter()
    if backend == "headless":
        return HeadlessNicotineAdapter()
    return DesktopBridgeAdapter()
