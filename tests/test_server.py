from unittest.mock import patch

import pytest
from mcp.types import CallToolResult

from nicotine_mcp.server import server
from nicotine_mcp.types import ConnectionStatus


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
        connected=False,
        username=None,
        server_address="server.slsknet.org:2242",
        download_folder="/tmp/downloads",
    )
    with patch("nicotine_mcp.server.NicotineEngine.get_instance") as mock_get_instance:
        mock_get_instance.return_value.get_connection_status.return_value = mock_status
        result = await server.call_tool("get_connection_status", {})
        assert isinstance(result, CallToolResult)
        assert not result.is_error
