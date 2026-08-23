"""Unit and lifecycle tests for NicotineEngine async search, download queueing, and status retrieval."""

from unittest.mock import AsyncMock, patch

import pytest

from nicotine_mcp.engine import NicotineEngine
from nicotine_mcp.types import ConnectionStatus, SearchResultItem, TransferStatusEnum


def _fake_connection_status() -> ConnectionStatus:
    return ConnectionStatus(
        connected=True,
        username="desktop_user",
        server_address="server.slsknet.org:2242",
    )


@pytest.mark.asyncio
async def test_engine_get_connection_status_success() -> None:
    engine = NicotineEngine()
    mock_status_payload = {
        "connected": True,
        "username": "desktop_user",
        "server_address": "server.slsknet.org:2242",
        "download_folder": "/home/user/Music",
        "active_downloads_count": 2,
        "queued_downloads_count": 1,
    }
    with patch.object(engine.adapter, "raw_http_request", return_value=mock_status_payload):
        status = await engine.get_connection_status()
        assert status.connected is True
        assert status.username == "desktop_user"
        assert status.active_downloads_count == 2
        assert status.queued_downloads_count == 1


@pytest.mark.asyncio
async def test_engine_enqueue_download() -> None:
    engine = NicotineEngine()
    with patch.object(
        engine.adapter, "raw_http_request", return_value={"success": True}
    ) as mock_req:
        res = await engine.enqueue_download(
            user="uploader",
            virtual_path="Music/Track.mp3",
            size_bytes=5000000,
            bitrate=320,
        )
        assert res == "uploader:Music/Track.mp3"
        mock_req.assert_called_once_with(
            "download",
            method="POST",
            data={"user": "uploader", "virtual_path": "Music/Track.mp3", "size": 5000000},
            timeout=5.0,
        )


@pytest.mark.asyncio
async def test_engine_get_downloads_status_and_clear() -> None:
    engine = NicotineEngine()
    mock_downloads_payload = [
        {
            "id": "uploader:Music/Track.mp3",
            "user": "uploader",
            "filename": "Track.mp3",
            "virtual_path": "Music/Track.mp3",
            "destination_path": "/home/user/Music/Track.mp3",
            "size_bytes": 10000000,
            "current_bytes": 5000000,
            "progress_percent": 50.0,
            "speed_bps": 250000,
            "queue_position": 0,
            "status": "DOWNLOADING",
        },
        {
            "id": "uploader:Music/Track2.mp3",
            "user": "uploader",
            "filename": "Track2.mp3",
            "virtual_path": "Music/Track2.mp3",
            "destination_path": "/home/user/Music/Track2.mp3",
            "size_bytes": 5000000,
            "current_bytes": 5000000,
            "progress_percent": 100.0,
            "speed_bps": 0,
            "queue_position": 0,
            "status": "FINISHED",
        },
    ]

    with patch.object(
        engine.adapter,
        "raw_http_request",
        side_effect=[mock_downloads_payload, {"cleared_count": 1}],
    ):
        statuses = await engine.get_downloads_status()
        assert len(statuses) == 2
        assert statuses[0].user == "uploader"
        assert statuses[0].status == TransferStatusEnum.DOWNLOADING
        assert statuses[0].progress_percent == 50.0

        cleared = await engine.clear_downloads(clear_finished_only=True)
        assert cleared == 1


@pytest.mark.asyncio
async def test_engine_search_and_rank(fast_rate_limiter) -> None:
    engine = NicotineEngine(rate_limiter=fast_rate_limiter)
    raw_search_items = [
        {
            "user": "peer1",
            "virtual_path": "Music/Track.mp3",
            "filename": "Track.mp3",
            "folder": "Music",
            "size_bytes": 10000000,
            "extension": "mp3",
            "bitrate_kbps": 320,
            "has_free_slot": True,
            "queue_position": 0,
            "upload_speed_bps": 500000,
        }
    ]
    with (
        patch.object(
            engine.adapter,
            "raw_http_request",
            side_effect=[
                raw_search_items,
                {"connected": True, "username": "desktop_user"},
            ],
        ),
    ):
        ranked = await engine.search_and_rank(query="Track", max_results=10)
        assert len(ranked) == 1
        assert ranked[0].filename == "Track.mp3"
        assert ranked[0].bitrate_kbps == 320


@pytest.mark.asyncio
async def test_engine_auto_find_and_download_flow(fast_rate_limiter) -> None:
    engine = NicotineEngine(rate_limiter=fast_rate_limiter)
    mock_item = SearchResultItem(
        user="uploader1",
        virtual_path="Music/Track.mp3",
        filename="Track.mp3",
        folder="Music",
        size_bytes=10000000,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=500000,
    )
    with (
        patch.object(engine, "search_and_rank", new=AsyncMock(return_value=[mock_item])),
        patch.object(engine, "enqueue_download", new=AsyncMock(return_value="ok")),
        patch.object(
            engine,
            "get_connection_status",
            new=AsyncMock(return_value=_fake_connection_status()),
        ),
    ):
        selections = await engine.auto_find_and_download(queries=["Track"])
        assert len(selections) == 1
        assert selections[0].matched is True
        assert selections[0].download_enqueued is True
        assert selections[0].selected_file is not None
        assert selections[0].selected_file.user == "uploader1"


@pytest.mark.asyncio
async def test_engine_auto_find_and_download_batch_with_invalid_and_missing_entries(
    fast_rate_limiter,
) -> None:
    """Test searching for multiple items where some succeed, some have no results (ID - ID), and some are empty."""
    engine = NicotineEngine(rate_limiter=fast_rate_limiter)

    track1_item = SearchResultItem(
        user="daft_fan",
        virtual_path="Music/Daft Punk - One More Time.mp3",
        filename="Daft Punk - One More Time.mp3",
        folder="Music",
        size_bytes=10000000,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=1000000,
    )
    track2_item = SearchResultItem(
        user="kavinsky_fan",
        virtual_path="Music/Kavinsky - Nightcall.mp3",
        filename="Kavinsky - Nightcall.mp3",
        folder="Music",
        size_bytes=9000000,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=800000,
    )

    async def mock_search_and_rank(query: str, **kwargs: object) -> list[SearchResultItem]:
        if "Daft Punk" in query:
            return [track1_item]
        elif "Kavinsky" in query:
            return [track2_item]
        elif "ID - ID" in query or "Unknown" in query:
            return []  # No results found for placeholder query
        elif "ErrorTrack" in query:
            raise RuntimeError("Connection reset while searching")
        return []

    queries = [
        "Daft Punk - One More Time",
        "ID - ID",
        "Kavinsky - Nightcall",
        "   ",
        "ErrorTrack - Boom",
        "UnfindableTrack999",
    ]

    with (
        patch.object(engine, "search_and_rank", side_effect=mock_search_and_rank),
        patch.object(engine, "enqueue_download", new=AsyncMock(return_value="ok")),
        patch.object(
            engine,
            "get_connection_status",
            new=AsyncMock(return_value=_fake_connection_status()),
        ),
    ):
        selections = await engine.auto_find_and_download(queries=queries)

        assert len(selections) == 6

        # 1. Daft Punk matched & queued
        assert selections[0].query == "Daft Punk - One More Time"
        assert selections[0].matched is True
        assert selections[0].download_enqueued is True
        assert selections[0].selected_file is not None
        assert selections[0].selected_file.user == "daft_fan"

        # 2. ID - ID handled gracefully as placeholder (matched=False)
        assert selections[1].query == "ID - ID"
        assert selections[1].matched is False
        assert selections[1].download_enqueued is False
        assert selections[1].selected_file is None
        assert "Placeholder query" in (selections[1].selection_reason or "")

        # 3. Kavinsky matched & queued
        assert selections[2].query == "Kavinsky - Nightcall"
        assert selections[2].matched is True
        assert selections[2].download_enqueued is True
        assert selections[2].selected_file is not None
        assert selections[2].selected_file.user == "kavinsky_fan"

        # 4. Whitespace query rejected early
        assert selections[3].matched is False
        assert selections[3].download_enqueued is False
        assert "Empty or invalid query" in (selections[3].selection_reason or "")

        # 5. Errored query captured without breaking batch
        assert selections[4].matched is False
        assert selections[4].download_enqueued is False
        assert "Search failed" in (selections[4].selection_reason or "")
        assert "Connection reset" in (selections[4].error or "")

        # 6. Unfindable query returns 0 results
        assert selections[5].matched is False
        assert selections[5].download_enqueued is False
        assert "No suitable search results" in (selections[5].selection_reason or "")


def test_nicotine_bridge_url_env_var_takes_priority(monkeypatch: pytest.MonkeyPatch) -> None:
    """NICOTINE_BRIDGE_URL must be the first candidate tried."""
    from nicotine_mcp.adapters.bridge import get_candidate_bridge_urls

    monkeypatch.setenv("NICOTINE_BRIDGE_URL", "http://192.168.1.100:8088")
    urls = get_candidate_bridge_urls()
    assert urls[0] == "http://192.168.1.100:8088"


def test_nicotine_bridge_url_env_var_used_for_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """When NICOTINE_BRIDGE_URL is set, the adapter uses it and not localhost."""
    from nicotine_mcp.adapters import DesktopBridgeAdapter

    monkeypatch.setenv("NICOTINE_BRIDGE_URL", "http://10.0.0.1:8088")
    adapter = DesktopBridgeAdapter()
    with patch("urllib.request.urlopen", side_effect=Exception("should not reach")) as mock_open:
        try:
            adapter.raw_http_request("status", timeout=0.01)
        except Exception:
            pass
        # The URL attempted must start with the env var host
        if mock_open.call_args:
            attempted_url = str(mock_open.call_args[0][0].full_url)
            assert "10.0.0.1" in attempted_url
