"""Nicotine+ Model Context Protocol (MCP) Server."""

from nicotine_mcp.config import SearchLexicon, load_lexicon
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

__version__ = "0.8.2"

__all__ = [
    "AutoDownloadSelection",
    "ConnectionStatus",
    "DownloadStatusItem",
    "NicotineBridgeError",
    "NicotineEngine",
    "NicotineMCPError",
    "SearchFilter",
    "SearchLexicon",
    "SearchResultCache",
    "SearchResultItem",
    "SoulseekClientPort",
    "SoulseekRateLimiter",
    "TransferStatusEnum",
    "__version__",
    "load_lexicon",
]
