"""Outbound Ports (Interfaces) for Soulseek Client communication.

Defines the contract that any Soulseek backend (Desktop Bridge, Headless Daemon,
or Mock/Test Harness) must implement.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from nicotine_mcp.types import (
    ConnectionStatus,
    DownloadStatusItem,
    SearchFilter,
    SearchResultItem,
)


@runtime_checkable
class SoulseekClientPort(Protocol):
    """Secondary (Outbound) Port contract for interacting with a Soulseek client backend."""

    def get_connection_status(self) -> ConnectionStatus:
        """Returns connection and account status."""
        ...

    async def search(
        self,
        query: str,
        filter_opts: SearchFilter | None = None,
        timeout_seconds: float = 6.0,
    ) -> list[SearchResultItem]:
        """Executes a search query and returns raw or filtered search results from peers."""
        ...

    def enqueue_download(
        self,
        user: str,
        virtual_path: str,
        size_bytes: int = 0,
        bitrate: int | None = None,
    ) -> str:
        """Enqueues a file transfer into the client queue."""
        ...

    def get_downloads_status(self) -> list[DownloadStatusItem]:
        """Returns the real-time status of all active and queued transfers."""
        ...

    def clear_downloads(self, clear_finished_only: bool = True) -> int:
        """Clears completed or stopped transfers and returns count of cleared items."""
        ...
