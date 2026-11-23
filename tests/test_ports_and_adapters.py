"""Tests for Ports and Adapters (Hexagonal Architecture) pattern."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from nicotine_mcp.adapters import (
    DesktopBridgeAdapter,
    MockSoulseekAdapter,
    create_adapter,
)
from nicotine_mcp.adapters.bridge import NicotineBridgeError
from nicotine_mcp.engine import NicotineEngine
from nicotine_mcp.ports import SoulseekClientPort
from nicotine_mcp.types import SearchResultItem


def test_adapters_implement_soulseek_client_port() -> None:
    """Verify that all adapters satisfy the SoulseekClientPort Protocol."""
    mock_adapter = MockSoulseekAdapter()
    bridge_adapter = DesktopBridgeAdapter()

    assert isinstance(mock_adapter, SoulseekClientPort)
    assert isinstance(bridge_adapter, SoulseekClientPort)


@pytest.mark.asyncio
async def test_cancel_download_via_mock_adapter(fast_rate_limiter) -> None:
    """Engine delegates cancel to the adapter; mock removes the transfer."""
    adapter = MockSoulseekAdapter()
    await adapter.enqueue_download("peer", "Music/Song.mp3", 1000)
    engine = NicotineEngine(adapter=adapter, rate_limiter=fast_rate_limiter)

    res = await engine.cancel_download("peer:Music/Song.mp3")
    assert res["success"] is True
    assert await adapter.get_downloads_status() == []


@pytest.mark.asyncio
async def test_bridge_adapter_cancel_sends_transfer_id() -> None:
    adapter = DesktopBridgeAdapter(base_url="http://127.0.0.1:8088")
    response = {"success": True, "transfer_id": "peer:Music/Song.mp3", "message": "Cancelled"}
    with patch.object(adapter, "raw_http_request", return_value=response) as request:
        result = await adapter.cancel_download("peer:Music/Song.mp3")
    request.assert_called_once_with(
        "cancel", method="POST", data={"transfer_id": "peer:Music/Song.mp3"}, timeout=4.0
    )
    assert result == response


def test_create_adapter_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test factory resolution via argument and environment variable."""
    assert isinstance(create_adapter("mock"), MockSoulseekAdapter)
    assert isinstance(create_adapter("bridge"), DesktopBridgeAdapter)

    monkeypatch.setenv("NICOTINE_BACKEND", "mock")
    assert isinstance(create_adapter(), MockSoulseekAdapter)

    monkeypatch.setenv("NICOTINE_BACKEND", "bridge")
    assert isinstance(create_adapter(), DesktopBridgeAdapter)


def test_create_adapter_factory_rejects_unknown_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NICOTINE_BACKEND", raising=False)
    with pytest.raises(ValueError, match="Unknown NICOTINE_BACKEND"):
        create_adapter("headless")


@pytest.mark.asyncio
async def test_engine_with_mock_adapter_end_to_end(fast_rate_limiter) -> None:
    """Test NicotineEngine orchestrator using MockSoulseekAdapter."""
    mock_item = SearchResultItem(
        user="mock_dj",
        virtual_path="Music/Kavinsky - Nightcall.mp3",
        filename="Kavinsky - Nightcall.mp3",
        folder="Music",
        size_bytes=9000000,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=1000000,
    )

    mock_adapter = MockSoulseekAdapter(
        connected=True,
        username="test_pro",
        mock_results=[mock_item],
    )

    engine = NicotineEngine(adapter=mock_adapter, rate_limiter=fast_rate_limiter)
    assert engine.adapter is mock_adapter

    status = await engine.get_connection_status()
    assert status.connected is True
    assert status.username == "test_pro"

    results = await engine.search_and_rank("Nightcall")
    assert len(results) == 1
    assert results[0].filename == "Kavinsky - Nightcall.mp3"

    selections = await engine.auto_find_and_download(
        queries=["Kavinsky - Nightcall", "ID - ID"],
        auto_queue=True,
    )
    assert len(selections) == 2
    assert selections[0].matched is True
    assert selections[0].download_enqueued is True
    assert selections[1].matched is False  # Placeholder skipped

    downloads = await engine.get_downloads_status()
    assert len(downloads) == 1
    assert downloads[0].filename == "Kavinsky - Nightcall.mp3"

    cleared = await engine.clear_downloads()
    assert cleared == 1
    assert len(await engine.get_downloads_status()) == 0


@pytest.mark.asyncio
async def test_desktop_bridge_adapter_custom_requester_full_flow() -> None:
    """Test DesktopBridgeAdapter operations with a custom mock requester."""
    adapter = DesktopBridgeAdapter(base_url="http://127.0.0.1:8088")

    def mock_requester(
        path: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> Any:
        if path == "status":
            return {
                "connected": True,
                "username": "bridge_user",
                "server_address": "slsk.test:2242",
                "download_folder": "/downloads",
                "active_downloads_count": 2,
                "queued_downloads_count": 5,
            }
        if path == "search":
            return [
                {
                    "user": "remote_peer",
                    "virtual_path": "Music/Track.flac",
                    "filename": "Track.flac",
                    "folder": "Music",
                    "size_bytes": 35000000,
                    "extension": "flac",
                    "bitrate_kbps": 1000,
                    "has_free_slot": True,
                    "queue_position": 0,
                    "upload_speed_bps": 500000,
                }
            ]
        if path == "download":
            return {"success": True, "message": "Enqueued"}
        if path == "downloads":
            return [
                {
                    "id": "remote_peer:Music/Track.flac",
                    "user": "remote_peer",
                    "filename": "Track.flac",
                    "virtual_path": "Music/Track.flac",
                    "destination_path": "/downloads/Track.flac",
                    "size_bytes": 35000000,
                    "current_bytes": 10000000,
                    "progress_percent": 28.5,
                    "speed_bps": 500000,
                    "queue_position": 0,
                    "status": "downloading",
                    "error_message": None,
                }
            ]
        if path == "clear_finished":
            return {"cleared_count": 3}
        return {}

    adapter.raw_http_request = mock_requester  # ty: ignore[invalid-assignment]

    status = await adapter.get_connection_status()
    assert status.connected is True
    assert status.username == "bridge_user"
    assert status.active_downloads_count == 2

    results = await adapter.search("Track")
    assert len(results) == 1
    assert results[0].filename == "Track.flac"

    transfer_id = await adapter.enqueue_download(
        "remote_peer", "Music/Track.flac", size_bytes=35000000
    )
    assert transfer_id == "remote_peer:Music/Track.flac"

    downloads = await adapter.get_downloads_status()
    assert len(downloads) == 1
    assert downloads[0].filename == "Track.flac"
    assert downloads[0].progress_percent == 28.5

    cleared = await adapter.clear_downloads()
    assert cleared == 3


@pytest.mark.asyncio
async def test_desktop_bridge_adapter_error_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test error handling in DesktopBridgeAdapter."""
    adapter = DesktopBridgeAdapter()

    def fail_requester(
        path: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> Any:
        if path == "status":
            raise NicotineBridgeError("Network down")
        if path == "download":
            return {"success": False, "message": "Disk full"}
        if path == "downloads":
            return {"error": "Internal bridge error"}
        raise NicotineBridgeError("Unexpected endpoint")

    monkeypatch.setattr(adapter, "raw_http_request", fail_requester)

    status = await adapter.get_connection_status()
    assert status.connected is False

    with pytest.raises(NicotineBridgeError, match="Disk full"):
        await adapter.enqueue_download("bad_user", "path")

    with pytest.raises(NicotineBridgeError, match="Bridge downloads error"):
        await adapter.get_downloads_status()
