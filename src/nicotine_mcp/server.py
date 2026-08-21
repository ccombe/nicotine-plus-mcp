"""Model Context Protocol (MCP) Server for Nicotine+ Soulseek client."""

from __future__ import annotations

from typing import Any

from mcp.server import MCPServer

from nicotine_mcp.engine import NicotineEngine
from nicotine_mcp.search_helper import (
    filter_and_rank_results,
    select_best_candidate,
)
from nicotine_mcp.types import (
    AutoDownloadSelection,
    SearchFilter,
)

server = MCPServer("nicotine-plus-mcp")


@server.tool(
    description=(
        "Search the Soulseek P2P network via Nicotine+ for tracks or albums. "
        "Results are automatically scored and ranked by audio quality/bitrate, lowest queue, and peer upload speed."
    )
)
async def search_tracks(
    query: str,
    min_bitrate_kbps: int | None = 320,
    preferred_format: str | None = "mp3",
    max_queue: int | None = None,
    require_free_slot: bool = False,
    timeout_seconds: float = 6.0,
    max_results: int = 25,
) -> list[dict[str, Any]]:
    """Searches for music files matching a query with optional quality and queue filters."""
    engine = NicotineEngine.get_instance()
    raw_results = await engine.search(query=query, timeout_seconds=timeout_seconds)

    filter_opts = SearchFilter(
        min_bitrate=min_bitrate_kbps,
        preferred_format=preferred_format,
        max_queue=max_queue,
        require_free_slot=require_free_slot,
    )
    ranked = filter_and_rank_results(raw_results, filter_opts)
    truncated = ranked[:max_results]
    return [item.model_dump() for item in truncated]


@server.tool(
    description=(
        "Automatically find and download a bulk list of songs or albums. "
        "For each query in the list, performs a search, ranks results by bitrate quality, lowest queue (preferring free slots), "
        "and highest speed, selects the best match, and enqueues it for download."
    )
)
async def auto_find_and_download(
    queries: list[str],
    min_bitrate_kbps: int | None = 320,
    preferred_format: str = "mp3",
    auto_queue: bool = True,
    timeout_per_search: float = 6.0,
) -> list[dict[str, Any]]:
    """Processes a bulk list of track queries, selecting and downloading the best candidates."""
    engine = NicotineEngine.get_instance()
    selections: list[AutoDownloadSelection] = []

    for q in queries:
        query_str = q.strip()
        if not query_str:
            continue

        try:
            raw_results = await engine.search(query=query_str, timeout_seconds=timeout_per_search)
            best_match, reason = select_best_candidate(
                raw_results,
                min_bitrate=min_bitrate_kbps,
                preferred_format=preferred_format,
            )

            enqueued = False
            if best_match and auto_queue:
                engine.enqueue_download(
                    user=best_match.user,
                    virtual_path=best_match.virtual_path,
                    size_bytes=best_match.size_bytes,
                    bitrate=best_match.bitrate_kbps,
                )
                enqueued = True

            selections.append(
                AutoDownloadSelection(
                    query=query_str,
                    matched=best_match is not None,
                    selected_file=best_match,
                    selection_reason=reason,
                    download_enqueued=enqueued,
                )
            )
        except Exception as exc:
            selections.append(
                AutoDownloadSelection(
                    query=query_str,
                    matched=False,
                    selected_file=None,
                    selection_reason=f"Search failed: {exc}",
                    download_enqueued=False,
                    error=str(exc),
                )
            )

    return [item.model_dump() for item in selections]


@server.tool(
    description="Enqueue a specific file for download using its username and virtual path from search results."
)
def queue_download(
    user: str,
    virtual_path: str,
    size_bytes: int = 0,
    bitrate: int | None = None,
) -> dict[str, Any]:
    """Triggers download of a selected file."""
    engine = NicotineEngine.get_instance()
    transfer_id = engine.enqueue_download(
        user=user,
        virtual_path=virtual_path,
        size_bytes=size_bytes,
        bitrate=bitrate,
    )
    return {
        "success": True,
        "transfer_id": transfer_id,
        "message": f"Enqueued download for '{virtual_path}' from user '{user}'",
    }


@server.tool(
    description="Get the status of all active, queued, downloading, and finished transfers."
)
def get_downloads_status() -> list[dict[str, Any]]:
    """Returns the real-time status of all downloads."""
    engine = NicotineEngine.get_instance()
    items = engine.get_downloads_status()
    return [item.model_dump() for item in items]


@server.tool(description="Clear finished/completed downloads from the transfer queue.")
def clear_finished_downloads() -> dict[str, Any]:
    """Cleans up completed transfers."""
    engine = NicotineEngine.get_instance()
    cleared_count = engine.clear_downloads(clear_finished_only=True)
    return {"success": True, "cleared_count": cleared_count}


@server.tool(
    description="Get the Soulseek connection status, logged-in username, server address, and download directory."
)
def get_connection_status() -> dict[str, Any]:
    """Returns connection and client state."""
    engine = NicotineEngine.get_instance()
    status = engine.get_connection_status()
    return status.model_dump()


@server.tool(description="Configure or update Soulseek login credentials (username and password).")
def set_credentials(username: str, password: str) -> dict[str, Any]:
    """Sets Soulseek username and password and initiates reconnection."""
    engine = NicotineEngine.get_instance()
    engine.set_credentials(username=username, password=password)
    return {
        "success": True,
        "message": f"Updated Soulseek credentials for user '{username}'. Connecting...",
    }
