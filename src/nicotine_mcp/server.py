"""Model Context Protocol (MCP) Server for Nicotine+ Soulseek client."""

from __future__ import annotations

import asyncio

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from nicotine_mcp import __version__
from nicotine_mcp.engine import NicotineEngine
from nicotine_mcp.exceptions import NicotineMCPError
from nicotine_mcp.install_plugin import diagnose_bridge
from nicotine_mcp.install_plugin import install_plugin as _install_plugin
from nicotine_mcp.types import (
    CancelDownloadResponse,
    ClearDownloadsResponse,
    InstallPluginResponse,
    QueueDownloadResponse,
    SearchFilter,
)

server = MCPServer(
    name="nicotine-plus-mcp",
    version=__version__,
    instructions=(
        "Soulseek P2P music search and download server powered by Nicotine+. "
        "Credentials and shares are managed inside the desktop Nicotine+ application."
    ),
)


@server.tool(
    description=(
        "Search the Soulseek P2P network via Nicotine+ for tracks or albums. "
        "Results are automatically scored and ranked by audio quality/bitrate, lowest queue, and peer upload speed."
    ),
    annotations=ToolAnnotations(
        title="Search Soulseek Tracks",
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=True,
    ),
)
async def search_tracks(
    query: str,
    min_bitrate_kbps: int | None = 320,
    preferred_format: str | None = "mp3",
    max_queue: int | None = None,
    require_free_slot: bool = False,
    timeout_seconds: float = 6.0,
    max_results: int = 25,
) -> list[dict[str, object]]:
    """Searches for music files matching a query with optional quality and queue filters."""
    engine = NicotineEngine.get_instance()
    filter_opts = SearchFilter(
        min_bitrate=min_bitrate_kbps,
        preferred_format=preferred_format,
        max_queue=max_queue,
        require_free_slot=require_free_slot,
    )
    ranked = await engine.search_and_rank(
        query=query,
        filter_opts=filter_opts,
        timeout_seconds=timeout_seconds,
        max_results=max_results,
    )
    return [item.model_dump() for item in ranked]


@server.tool(
    description=(
        "Automatically find and download a bulk list of songs or albums. "
        "For each query in the list, performs a search, ranks results by bitrate quality, lowest queue (preferring free slots), "
        "and highest speed, selects the best match, and enqueues it for download."
    ),
    annotations=ToolAnnotations(
        title="Auto Find and Download Tracks",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=True,
    ),
)
async def auto_find_and_download(
    queries: list[str],
    min_bitrate_kbps: int | None = 320,
    preferred_format: str = "mp3",
    auto_queue: bool = True,
    timeout_per_search: float = 6.0,
) -> list[dict[str, object]]:
    """Processes a bulk list of track queries, selecting and downloading the best candidates."""
    engine = NicotineEngine.get_instance()
    selections = await engine.auto_find_and_download(
        queries=queries,
        min_bitrate_kbps=min_bitrate_kbps,
        preferred_format=preferred_format,
        auto_queue=auto_queue,
        timeout_per_search=timeout_per_search,
    )
    return [item.model_dump() for item in selections]


@server.tool(
    description="Enqueue a specific file for download using its username and virtual path from search results.",
    annotations=ToolAnnotations(
        title="Queue File Download",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=True,
    ),
)
async def queue_download(
    user: str,
    virtual_path: str,
    size_bytes: int = 0,
) -> QueueDownloadResponse:
    """Triggers download of a selected file."""
    engine = NicotineEngine.get_instance()
    transfer_id = await engine.enqueue_download(
        user=user,
        virtual_path=virtual_path,
        size_bytes=size_bytes,
    )
    return {
        "success": True,
        "transfer_id": transfer_id,
        "message": f"Enqueued download for '{virtual_path}' from user '{user}'",
    }


@server.tool(
    description="Get the status of all active, queued, downloading, and finished transfers.",
    annotations=ToolAnnotations(
        title="Get Downloads Status",
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
async def get_downloads_status() -> list[dict[str, object]]:
    """Returns the real-time status of all downloads."""
    engine = NicotineEngine.get_instance()
    items = await engine.get_downloads_status()
    return [item.model_dump() for item in items]


@server.tool(
    description="Clear finished/completed downloads from the transfer queue.",
    annotations=ToolAnnotations(
        title="Clear Finished Downloads",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
async def clear_finished_downloads() -> ClearDownloadsResponse:
    """Cleans up completed transfers."""
    engine = NicotineEngine.get_instance()
    cleared_count = await engine.clear_downloads()
    return {"success": True, "cleared_count": cleared_count}


@server.tool(
    description=(
        "Cancel (stop and remove) a queued or active download by its transfer_id from get_downloads_status. "
        "Already-downloaded files are not deleted."
    ),
    annotations=ToolAnnotations(
        title="Cancel Download",
        read_only_hint=False,
        destructive_hint=True,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
async def cancel_download(transfer_id: str) -> CancelDownloadResponse:
    """Cancels one transfer in the Nicotine+ client."""
    engine = NicotineEngine.get_instance()
    result = await engine.cancel_download(transfer_id)
    return {
        "success": bool(result.get("success", False)),
        "transfer_id": str(result.get("transfer_id", transfer_id)),
        "message": str(result.get("message", "")),
    }


@server.tool(
    description="Get the Soulseek connection status, logged-in username, server address, download directory, and bridge plugin health diagnostics.",
    annotations=ToolAnnotations(
        title="Get Connection Status",
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
async def get_connection_status() -> dict[str, object]:
    """Returns connection, client state, and bridge diagnostics."""
    engine = NicotineEngine.get_instance()
    status = await engine.get_connection_status()
    dump: dict[str, object] = dict(status.model_dump())
    if not status.connected:
        # diagnose_bridge does blocking filesystem + HTTP work — keep it off the event loop.
        diag = await asyncio.to_thread(diagnose_bridge)
        dump["bridge_diagnostics"] = diag
        dump["actionable_feedback"] = diag["recommendation"]
    return dump


@server.tool(
    description=(
        "Install the Nicotine+ MCP Bridge plugin into your desktop Nicotine+ application. "
        "Automatically detects your OS (Windows, WSL, macOS, Linux) and copies the plugin "
        "to the correct plugins directory. After running this tool, enable the plugin inside "
        "Nicotine+ via Settings → Plugins → 'Nicotine+ MCP Bridge' → tick the checkbox → Apply."
    ),
    annotations=ToolAnnotations(
        title="Install Bridge Plugin",
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def install_bridge_plugin() -> InstallPluginResponse:
    """Installs the bridge plugin and returns the install path and enable instructions."""
    try:
        installed_path = _install_plugin()
        return {
            "success": True,
            "installed_path": str(installed_path),
            "next_steps": [
                "1. Open Nicotine+ on your desktop",
                "2. Go to Settings (⚙) → Plugins",
                "3. Find 'Nicotine+ MCP Bridge' and tick the checkbox ✅",
                "4. Click Apply",
                "The bridge starts on port 8088 — your MCP client connects automatically.",
            ],
        }
    except (NicotineMCPError, OSError) as err:
        return {"success": False, "error": str(err)}
