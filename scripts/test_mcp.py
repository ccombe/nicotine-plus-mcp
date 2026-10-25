"""CLI verification and test script for nicotine-plus-mcp."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Sequence
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


def _extract_text_blocks(content: Sequence[object] | None) -> list[str]:
    if content is None:
        return []
    return [str(c.text) for c in content if hasattr(c, "text")]


def _print_search_content(text_blocks: Sequence[str]) -> None:
    for text in text_blocks:
        try:
            parsed = json.loads(text)
            if not isinstance(parsed, list):
                print(f"   Search output: {text}")
                continue
            print(f"   Found {len(parsed)} results:")
            for i, r in enumerate(parsed[:5], 1):
                if isinstance(r, dict):
                    speed_kb = int(r.get("upload_speed_bps", 0) or 0) // 1024
                    print(
                        f"     {i}. {r.get('filename')} (User: {r.get('user')}, "
                        f"Bitrate: {r.get('bitrate_kbps')}kbps, Speed: {speed_kb} KB/s)"
                    )
        except Exception:
            print(f"   Search output: {text}")


async def _exercise_session(session: ClientSession, search_query: str | None) -> None:
    print("⏳ Initializing MCP session...")
    await session.initialize()
    print("✅ MCP Session Initialized!")

    tools_response = await session.list_tools()
    tool_names = [t.name for t in tools_response.tools]
    print(f"\n📦 Registered Tools ({len(tool_names)}):")
    for name in tool_names:
        print(f"   • {name}")

    print("\n🔍 Calling 'get_connection_status'...")
    status_result = await session.call_tool("get_connection_status")
    for text in _extract_text_blocks(status_result.content):
        print(f"   Status Response: {text}")

    print("\n📥 Calling 'get_downloads_status'...")
    downloads_result = await session.call_tool("get_downloads_status")
    download_texts = _extract_text_blocks(downloads_result.content)
    for text in download_texts:
        print(f"   Downloads: {text}")
    if not download_texts:
        print("   Downloads: [] (No active or queued transfers)")

    if search_query is not None and search_query != "":
        print(f"\n🔎 Searching for '{search_query}'...")
        search_result = await session.call_tool(
            "search_tracks",
            {"query": search_query, "timeout_seconds": 8.0, "max_results": 10},
        )
        _print_search_content(_extract_text_blocks(search_result.content))


async def run_client_test(
    search_query: str | None = None,
    username: str | None = None,
    password: str | None = None,
) -> None:
    workspace_root = Path(__file__).resolve().parent.parent
    env_vars: dict[str, str] = {}
    if username is not None and username != "":
        env_vars["SOULSEEK_USERNAME"] = username
    if password is not None and password != "":
        env_vars["SOULSEEK_PASSWORD"] = password

    server_params = StdioServerParameters(
        command="uv",
        args=["--directory", str(workspace_root), "run", "nicotine-mcp"],
        env=env_vars if env_vars else None,
    )

    print(f"🚀 Launching local MCP server from: {workspace_root}")
    async with (
        stdio_client(server_params) as (read, write),
        ClientSession(read, write) as session,
    ):
        await _exercise_session(session, search_query)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify and test the local Nicotine+ MCP server over stdio."
    )
    parser.add_argument(
        "--query", "-q", type=str, default=None, help="Optional search query to test"
    )
    parser.add_argument(
        "--user", "-u", type=str, default=None, help="Soulseek username override for testing"
    )
    parser.add_argument(
        "--password", "-p", type=str, default=None, help="Soulseek password override for testing"
    )

    args = parser.parse_args()
    asyncio.run(
        run_client_test(search_query=args.query, username=args.user, password=args.password)
    )


if __name__ == "__main__":
    main()
