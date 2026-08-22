"""Tests for Ports and Adapters (Hexagonal Architecture) pattern."""

from __future__ import annotations

import pytest

from nicotine_mcp.adapters import (
    DesktopBridgeAdapter,
    HeadlessNicotineAdapter,
    MockSoulseekAdapter,
    create_adapter,
)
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
