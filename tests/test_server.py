"""Integration tests for MCP Server tool registration and signatures."""

import pytest
from mcp.types import CallToolResult

from nicotine_mcp.server import server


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
    result = await server.call_tool("get_connection_status", {})
    assert isinstance(result, CallToolResult)
    assert not result.is_error
