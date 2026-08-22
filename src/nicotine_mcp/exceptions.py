"""Exceptions for the Nicotine+ MCP server and engine."""

from __future__ import annotations


class NicotineMCPError(Exception):
    """Base exception for all Nicotine+ MCP errors."""


class NicotineBridgeError(NicotineMCPError):
    """Raised when communication with the Nicotine+ bridge fails."""


class SoulseekRateLimitError(NicotineMCPError):
    """Raised when Soulseek server rate limits or flood protections are triggered."""

    def __init__(self, message: str, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
