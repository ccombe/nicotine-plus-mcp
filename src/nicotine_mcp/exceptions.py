"""Exceptions for the Nicotine+ MCP server and engine."""

from __future__ import annotations


class NicotineMCPError(Exception):
    """Base exception for all Nicotine+ MCP errors."""


class NicotineBridgeError(NicotineMCPError):
    """Raised when communication with the Nicotine+ bridge fails."""
