"""Mock Soulseek Adapter for deterministic in-memory testing and offline execution."""

from __future__ import annotations

import asyncio

from nicotine_mcp.types import (
    ConnectionStatus,
    DownloadStatusItem,
    SearchResultItem,
    TransferStatusEnum,
)


class MockSoulseekAdapter:
    """In-memory Mock Adapter for tests."""

    def __init__(
        self,
        connected: bool = True,
        username: str = "test_user",
        mock_results: list[SearchResultItem] | None = None,
    ) -> None:
        self.connected = connected
        self.username = username
        self.mock_results = mock_results or []
        self.enqueued_downloads: list[tuple[str, str, int]] = []
        self.downloads_status: list[DownloadStatusItem] = []

    async def get_connection_status(self) -> ConnectionStatus:
        await asyncio.sleep(0)
        return ConnectionStatus(
            connected=self.connected,
            username=self.username,
            server_address="server.slsknet.org:2242",
            download_folder="/mock/downloads",
            active_downloads_count=len(self.downloads_status),
            queued_downloads_count=0,
        )

    async def search(
        self,
        query: str,
        timeout_seconds: float = 6.0,
    ) -> list[SearchResultItem]:
        await asyncio.sleep(0)
        _ = timeout_seconds
        if not self.mock_results:
            return []
        q_lower = query.lower()
        return [
            item
            for item in self.mock_results
            if q_lower in item.filename.lower() or q_lower in item.virtual_path.lower()
        ]

    async def enqueue_download(self, user: str, virtual_path: str, size_bytes: int = 0) -> str:
        await asyncio.sleep(0)
        self.enqueued_downloads.append((user, virtual_path, size_bytes))
        status_item = DownloadStatusItem(
            id=f"{user}:{virtual_path}",
            user=user,
            filename=virtual_path.replace("/", "\\").rpartition("\\")[2] or virtual_path,
            virtual_path=virtual_path,
            destination_path=f"/mock/downloads/{virtual_path}",
            size_bytes=size_bytes,
            current_bytes=0,
            progress_percent=0.0,
            speed_bps=500000,
            queue_position=0,
            status=TransferStatusEnum.DOWNLOADING,
        )
        self.downloads_status.append(status_item)
        return f"{user}:{virtual_path}"

    async def get_downloads_status(self) -> list[DownloadStatusItem]:
        await asyncio.sleep(0)
        return list(self.downloads_status)

    async def clear_downloads(self) -> int:
        await asyncio.sleep(0)
        count = len(self.downloads_status)
        self.downloads_status.clear()
        return count

    async def cancel_download(self, transfer_id: str) -> dict[str, object]:
        await asyncio.sleep(0)
        before = len(self.downloads_status)
        self.downloads_status = [d for d in self.downloads_status if d.id != transfer_id]
        cancelled = before != len(self.downloads_status)
        return {
            "success": cancelled,
            "transfer_id": transfer_id,
            "message": f"Cancelled '{transfer_id}'"
            if cancelled
            else f"No transfer '{transfer_id}' found",
        }
