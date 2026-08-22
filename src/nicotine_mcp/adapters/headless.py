"""Headless Soulseek Adapter (Stub for direct embedded pynicotine.core daemon)."""

from __future__ import annotations

import asyncio

from nicotine_mcp.types import (
    ConnectionStatus,
    DownloadStatusItem,
    SearchFilter,
    SearchResultItem,
)


class HeadlessNicotineAdapter:
    """Adapter for running directly against an embedded headless PyNicotine core daemon."""

    def __init__(self, config_dir: str | None = None) -> None:
        self.config_dir = config_dir

    def get_connection_status(self) -> ConnectionStatus:
        return ConnectionStatus(
            connected=False,
            username="",
            server_address="server.slsknet.org:2242",
            download_folder="",
            active_downloads_count=0,
            queued_downloads_count=0,
        )

    async def search(
        self,
        query: str,
        filter_opts: SearchFilter | None = None,
        timeout_seconds: float = 6.0,
    ) -> list[SearchResultItem]:
        await asyncio.sleep(0)
        del query, filter_opts, timeout_seconds
        raise NotImplementedError(
            "Headless direct daemon mode is not yet initialized. "
            "Please run Nicotine+ with the bridge plugin enabled (default) or set NICOTINE_BACKEND=bridge."
        )

    def enqueue_download(
        self,
        user: str,
        virtual_path: str,
        size_bytes: int = 0,
        bitrate: int | None = None,
    ) -> str:
        del user, virtual_path, size_bytes, bitrate
        raise NotImplementedError("Headless direct daemon mode is not yet initialized.")

    def get_downloads_status(self) -> list[DownloadStatusItem]:
        return []

    def clear_downloads(self, clear_finished_only: bool = True) -> int:
        del clear_finished_only
        return 0
