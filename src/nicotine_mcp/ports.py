"""Outbound Ports (Interfaces) for Soulseek Client communication.

Defines the contract that any Soulseek backend (Desktop Bridge or Mock/Test
Harness) must implement. All operations are async so that blocking transports
can be offloaded without stalling the event loop.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from nicotine_mcp.types import (
    ConnectionStatus,
    DownloadStatusItem,
    SearchResultItem,
)


@runtime_checkable
class SoulseekClientPort(Protocol):
    """Secondary (Outbound) Port contract for interacting with a Soulseek client backend."""

    async def get_connection_status(self) -> ConnectionStatus:
        """Returns connection and account status."""
        ...

    async def search(
        self,
        query: str,
        timeout_seconds: float = 6.0,
    ) -> list[SearchResultItem]:
        """Executes a search query and returns raw search results from peers."""
        ...

    async def enqueue_download(self, user: str, virtual_path: str, size_bytes: int = 0) -> str:
        """Enqueues a file transfer into the client queue."""
        ...

    async def get_downloads_status(self) -> list[DownloadStatusItem]:
        """Returns the real-time status of all active and queued transfers."""
        ...

    async def clear_downloads(self) -> int:
        """Clears completed transfers and returns count of cleared items."""
        ...

    async def cancel_download(self, transfer_id: str) -> dict[str, object]:
        """Stops and removes one transfer identified by 'user:virtual_path'."""
        ...
