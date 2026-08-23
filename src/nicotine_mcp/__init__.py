"""Nicotine+ Model Context Protocol (MCP) Server."""

from nicotine_mcp.engine import NicotineEngine
from nicotine_mcp.exceptions import NicotineBridgeError, NicotineMCPError
from nicotine_mcp.ports import SoulseekClientPort
from nicotine_mcp.rate_limiter import SearchResultCache, SoulseekRateLimiter
from nicotine_mcp.types import (
    AutoDownloadSelection,
    ConnectionStatus,
    DownloadStatusItem,
    SearchFilter,
    SearchResultItem,
    TransferStatusEnum,
)

__version__ = "0.7.0"

__all__ = [
    "AutoDownloadSelection",
    "ConnectionStatus",
    "DownloadStatusItem",
    "NicotineBridgeError",
    "NicotineEngine",
    "NicotineMCPError",
    "SearchFilter",
    "SearchResultCache",
    "SearchResultItem",
    "SoulseekClientPort",
    "SoulseekRateLimiter",
    "TransferStatusEnum",
    "__version__",
]
