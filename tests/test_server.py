"""Integration tests for MCP Server tool registration, signatures, and execution."""

import json
from unittest.mock import AsyncMock, patch

import pytest
from mcp.types import CallToolResult, TextContent

from nicotine_mcp.server import server
from nicotine_mcp.types import (
    AutoDownloadSelection,
    ConnectionStatus,
    DownloadStatusItem,
    SearchResultItem,
    TransferStatusEnum,
)


@pytest.mark.asyncio
async def test_server_tools_registered() -> None:
    tools = await server.list_tools()
    tool_names = {t.name for t in tools}

    expected_tools = {
        "search_tracks",
        "auto_find_and_download",
        "queue_download",
        "get_downloads_status",
        "clear_finished_downloads",
        "get_connection_status",
        "set_credentials",
    }

    assert expected_tools.issubset(tool_names), f"Missing tools. Found: {tool_names}"


@pytest.mark.asyncio
async def test_get_connection_status_tool() -> None:
    mock_status = ConnectionStatus(
        connected=True,
        username="test_user",
        server_address="server.slsknet.org:2242",
        download_folder="/tmp/downloads",
        active_downloads_count=1,
        queued_downloads_count=0,
    )
    with patch("nicotine_mcp.server.NicotineEngine.get_instance") as mock_get_instance:
        mock_get_instance.return_value.get_connection_status = AsyncMock(return_value=mock_status)
        result = await server.call_tool("get_connection_status", {})
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        assert len(result.content) > 0
        content = result.content[0]
        assert isinstance(content, TextContent)
        data = json.loads(content.text)
        assert data["connected"] is True
        assert data["username"] == "test_user"


@pytest.mark.asyncio
async def test_search_tracks_tool() -> None:
    mock_item = SearchResultItem(
        user="peer1",
        virtual_path="Music/Album/01 Track.mp3",
        filename="01 Track.mp3",
        folder="Music/Album",
        size_bytes=10000000,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=500000,
    )

    with patch("nicotine_mcp.server.NicotineEngine.get_instance") as mock_get_instance:
        mock_get_instance.return_value.search_and_rank = AsyncMock(return_value=[mock_item])
        result = await server.call_tool(
            "search_tracks", {"query": "Track", "min_bitrate_kbps": 320}
        )
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        content = result.content[0]
        assert isinstance(content, TextContent)
        data = json.loads(content.text)
        assert data["filename"] == "01 Track.mp3"
        assert data["bitrate_kbps"] == 320


@pytest.mark.asyncio
async def test_queue_download_tool() -> None:
    with patch("nicotine_mcp.server.NicotineEngine.get_instance") as mock_get_instance:
        mock_get_instance.return_value.enqueue_download = AsyncMock(
            return_value="peer1:Music/Track.mp3"
        )
        result = await server.call_tool(
            "queue_download",
            {
                "user": "peer1",
                "virtual_path": "Music/Track.mp3",
                "size_bytes": 10000000,
                "bitrate": 320,
            },
        )
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        content = result.content[0]
        assert isinstance(content, TextContent)
        data = json.loads(content.text)
        assert data["success"] is True
        assert data["transfer_id"] == "peer1:Music/Track.mp3"


@pytest.mark.asyncio
async def test_get_downloads_status_tool() -> None:
    mock_dl = DownloadStatusItem(
        id="peer1:Track.mp3",
        user="peer1",
        filename="Track.mp3",
        virtual_path="Music/Track.mp3",
        destination_path="/downloads/Track.mp3",
        size_bytes=10000000,
        current_bytes=5000000,
        progress_percent=50.0,
        speed_bps=250000,
        queue_position=0,
        status=TransferStatusEnum.DOWNLOADING,
    )
    with patch("nicotine_mcp.server.NicotineEngine.get_instance") as mock_get_instance:
        mock_get_instance.return_value.get_downloads_status = AsyncMock(return_value=[mock_dl])
        result = await server.call_tool("get_downloads_status", {})
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        content = result.content[0]
        assert isinstance(content, TextContent)
        data = json.loads(content.text)
        assert data["filename"] == "Track.mp3"
        assert data["progress_percent"] == 50.0


@pytest.mark.asyncio
async def test_clear_finished_downloads_tool() -> None:
    with patch("nicotine_mcp.server.NicotineEngine.get_instance") as mock_get_instance:
        mock_get_instance.return_value.clear_downloads = AsyncMock(return_value=3)
        result = await server.call_tool("clear_finished_downloads", {})
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        content = result.content[0]
        assert isinstance(content, TextContent)
        data = json.loads(content.text)
        assert data["success"] is True
        assert data["cleared_count"] == 3


@pytest.mark.asyncio
async def test_set_credentials_tool() -> None:
    result = await server.call_tool("set_credentials", {})
    assert isinstance(result, CallToolResult)
    assert not result.is_error
    content = result.content[0]
    assert isinstance(content, TextContent)
    data = json.loads(content.text)
    assert data["success"] is True
    assert "Nicotine+ desktop client" in data["message"]


@pytest.mark.asyncio
async def test_auto_find_and_download_tool() -> None:
    mock_selection = AutoDownloadSelection(
        query="Aphex Twin - Xtal",
        matched=True,
        selected_file=SearchResultItem(
            user="uploader1",
            virtual_path="Music/Aphex Twin/Xtal.mp3",
            filename="Xtal.mp3",
            folder="Music/Aphex Twin",
            size_bytes=9000000,
            extension="mp3",
            bitrate_kbps=320,
            has_free_slot=True,
            queue_position=0,
            upload_speed_bps=800000,
        ),
        selection_reason="Selected best match",
        download_enqueued=True,
    )
    with patch("nicotine_mcp.server.NicotineEngine.get_instance") as mock_get_instance:
        mock_get_instance.return_value.auto_find_and_download = AsyncMock(
            return_value=[mock_selection]
        )

        result = await server.call_tool(
            "auto_find_and_download",
            {"queries": ["Aphex Twin - Xtal"], "min_bitrate_kbps": 320},
        )
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        content = result.content[0]
        assert isinstance(content, TextContent)
        data = json.loads(content.text)
        assert data["matched"] is True
        assert data["selected_file"]["filename"] == "Xtal.mp3"
        assert data["selected_file"]["user"] == "uploader1"
        assert data["download_enqueued"] is True


@pytest.mark.asyncio
async def test_install_bridge_plugin_tool() -> None:
    with patch("nicotine_mcp.server._install_plugin") as mock_install:
        mock_install.return_value = "/tmp/test/nicotine_mcp_bridge"
        result = await server.call_tool("install_bridge_plugin", {})
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        content = result.content[0]
        assert isinstance(content, TextContent)
        data = json.loads(content.text)
        assert data["success"] is True
        assert data["installed_path"] == "/tmp/test/nicotine_mcp_bridge"
        assert len(data["next_steps"]) > 0


@pytest.mark.asyncio
async def test_install_bridge_plugin_tool_error() -> None:
    with patch(
        "nicotine_mcp.server._install_plugin", side_effect=FileNotFoundError("Permission denied")
    ):
        result = await server.call_tool("install_bridge_plugin", {})
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        content = result.content[0]
        assert isinstance(content, TextContent)
        data = json.loads(content.text)
        assert data["success"] is False
        assert "Permission denied" in data["error"]


@pytest.mark.asyncio
async def test_get_connection_status_tool_disconnected_injects_diagnostics() -> None:
    """When disconnected, the tool runs bridge diagnostics off the event loop and injects them."""
    mock_status = ConnectionStatus(
        connected=False,
        username="",
        server_address="server.slsknet.org:2242",
    )
    fake_diag = {"bridge_responding": False, "recommendation": "Start Nicotine+ desktop app"}
    with (
        patch("nicotine_mcp.server.NicotineEngine.get_instance") as mock_get_instance,
        patch("nicotine_mcp.server.diagnose_bridge", return_value=fake_diag) as mock_diag,
    ):
        mock_get_instance.return_value.get_connection_status = AsyncMock(return_value=mock_status)
        result = await server.call_tool("get_connection_status", {})
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        content = result.content[0]
        assert isinstance(content, TextContent)
        data = json.loads(content.text)
        assert data["connected"] is False
        assert data["bridge_diagnostics"] == fake_diag
        assert data["actionable_feedback"] == "Start Nicotine+ desktop app"
        mock_diag.assert_called_once()
