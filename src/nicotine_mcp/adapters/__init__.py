"""Adapters package providing pluggable backends for SoulseekClientPort."""

from __future__ import annotations

import os

from nicotine_mcp.adapters.bridge import DesktopBridgeAdapter
from nicotine_mcp.adapters.mock import MockSoulseekAdapter
from nicotine_mcp.exceptions import NicotineBridgeError
from nicotine_mcp.ports import SoulseekClientPort

__all__ = [
    "DesktopBridgeAdapter",
    "MockSoulseekAdapter",
    "NicotineBridgeError",
    "create_adapter",
]

_BACKENDS: dict[str, type[SoulseekClientPort]] = {
    "bridge": DesktopBridgeAdapter,
    "mock": MockSoulseekAdapter,
}


def create_adapter(backend_type: str | None = None) -> SoulseekClientPort:
    """Factory creating the appropriate SoulseekClientPort adapter."""
    backend = (backend_type or os.environ.get("NICOTINE_BACKEND", "bridge")).lower()
    adapter_cls = _BACKENDS.get(backend)
    if adapter_cls is None:
        raise ValueError(
            f"Unknown NICOTINE_BACKEND {backend!r}. Supported backends: {sorted(_BACKENDS)}"
        )
    return adapter_cls()
