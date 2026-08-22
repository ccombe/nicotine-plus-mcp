"""Tests for Ports and Adapters (Hexagonal Architecture) pattern."""

from __future__ import annotations

from typing import Any

import pytest

from nicotine_mcp.adapters import (
    DesktopBridgeAdapter,
    HeadlessNicotineAdapter,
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
    headless_adapter = HeadlessNicotineAdapter()

    assert isinstance(mock_adapter, SoulseekClientPort)
    assert isinstance(bridge_adapter, SoulseekClientPort)
    assert isinstance(headless_adapter, SoulseekClientPort)


def test_create_adapter_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test factory resolution via argument and environment variable."""
    assert isinstance(create_adapter("mock"), MockSoulseekAdapter)
    assert isinstance(create_adapter("headless"), HeadlessNicotineAdapter)
    assert isinstance(create_adapter("bridge"), DesktopBridgeAdapter)

    monkeypatch.setenv("NICOTINE_BACKEND", "mock")
    assert isinstance(create_adapter(), MockSoulseekAdapter)

    monkeypatch.setenv("NICOTINE_BACKEND", "headless")
    assert isinstance(create_adapter(), HeadlessNicotineAdapter)

    monkeypatch.setenv("NICOTINE_BACKEND", "bridge")
    assert isinstance(create_adapter(), DesktopBridgeAdapter)


@pytest.mark.asyncio
async def test_engine_with_mock_adapter_end_to_end() -> None:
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

    engine = NicotineEngine(adapter=mock_adapter)
    assert engine.adapter is mock_adapter

    status = engine.get_connection_status()
    assert status.connected is True
    assert status.username == "test_pro"

    # Test search_and_rank
    results = await engine.search_and_rank("Nightcall")
    assert len(results) == 1
    assert results[0].filename == "Kavinsky - Nightcall.mp3"

    # Test auto_find_and_download with mock
    selections = await engine.auto_find_and_download(
        queries=["Kavinsky - Nightcall", "ID - ID"],
        auto_queue=True,
    )
    assert len(selections) == 2
    assert selections[0].matched is True
    assert selections[0].download_enqueued is True
    assert selections[1].matched is False  # Placeholder skipped

    # Test downloads status and clear
    downloads = engine.get_downloads_status()
    assert len(downloads) == 1
    assert downloads[0].filename == "Kavinsky - Nightcall.mp3"

    cleared = engine.clear_downloads()
    assert cleared == 1
    assert len(engine.get_downloads_status()) == 0


@pytest.mark.asyncio
async def test_headless_adapter_stubs() -> None:
    """Test HeadlessNicotineAdapter stubs."""
    headless = HeadlessNicotineAdapter()
    status = headless.get_connection_status()
    assert status.connected is False

    with pytest.raises(NotImplementedError, match="Headless direct daemon mode"):
        await headless.search("test")

    with pytest.raises(NotImplementedError, match="Headless direct daemon mode"):
        headless.enqueue_download("user", "path")

    assert headless.get_downloads_status() == []
    assert headless.clear_downloads() == 0


@pytest.mark.asyncio
async def test_desktop_bridge_adapter_custom_requester_full_flow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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

    monkeypatch.setattr(adapter, "_raw_http_request", mock_requester)

    status = adapter.get_connection_status()
    assert status.connected is True
    assert status.username == "bridge_user"
    assert status.active_downloads_count == 2

    results = await adapter.search("Track")
    assert len(results) == 1
    assert results[0].filename == "Track.flac"

    transfer_id = adapter.enqueue_download("remote_peer", "Music/Track.flac", size_bytes=35000000)
    assert transfer_id == "remote_peer:Music/Track.flac"

    downloads = adapter.get_downloads_status()
    assert len(downloads) == 1
    assert downloads[0].filename == "Track.flac"
    assert downloads[0].progress_percent == 28.5

    cleared = adapter.clear_downloads()
    assert cleared == 3


def test_desktop_bridge_adapter_error_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test error handling in DesktopBridgeAdapter."""
    adapter = DesktopBridgeAdapter()

    def fail_requester(
        path: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> Any:
        if path == "download":
            return {"success": False, "message": "Disk full"}
        if path == "downloads":
            return {"error": "Internal bridge error"}
        raise RuntimeError("Network down")

    monkeypatch.setattr(adapter, "_raw_http_request", fail_requester)

    status = adapter.get_connection_status()
    assert status.connected is False

    with pytest.raises(NicotineBridgeError, match="Disk full"):
        adapter.enqueue_download("bad_user", "path")

    with pytest.raises(NicotineBridgeError, match="Bridge downloads error"):
        adapter.get_downloads_status()
