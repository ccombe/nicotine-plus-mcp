"""CLI verification and test script for nicotine-plus-mcp."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def run_client_test(
    search_query: str | None = None,
    username: str | None = None,
    password: str | None = None,
) -> None:
    workspace_root = Path(__file__).resolve().parent.parent
    env_vars: dict[str, str] = {}
    if username:
        env_vars["SOULSEEK_USERNAME"] = username
    if password:
        env_vars["SOULSEEK_PASSWORD"] = password

    server_params = StdioServerParameters(
        command="uv",
        args=["--directory", str(workspace_root), "run", "nicotine-mcp"],
        env=env_vars if env_vars else None,
    )

    print(f"🚀 Launching local MCP server from: {workspace_root}")
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            print("⏳ Initializing MCP session...")
            await session.initialize()
            print("✅ MCP Session Initialized!")

            # 1. List tools
            tools_response = await session.list_tools()
            tool_names = [t.name for t in tools_response.tools]
            print(f"\n📦 Registered Tools ({len(tool_names)}):")
            for name in tool_names:
                print(f"   • {name}")

            # 2. Check connection status
            print("\n🔍 Calling 'get_connection_status'...")
            status_result = await session.call_tool("get_connection_status")
            if status_result.content:
                for c in status_result.content:
                    if hasattr(c, "text"):
                        print(f"   Status Response: {c.text}")

            # 3. Check downloads status
            print("\n📥 Calling 'get_downloads_status'...")
            downloads_result = await session.call_tool("get_downloads_status")
            has_downloads = False
            if downloads_result.content:
                for c in downloads_result.content:
                    if hasattr(c, "text"):
                        has_downloads = True
                        print(f"   Downloads: {c.text}")
            if not has_downloads:
                print("   Downloads: [] (No active or queued transfers)")

            # 4. Optional search
            if search_query:
                print(f"\n🔎 Searching for '{search_query}'...")
                search_result = await session.call_tool(
                    "search_tracks",
                    {"query": search_query, "timeout_seconds": 8.0, "max_results": 10},
                )
                if search_result.content:
                    for c in search_result.content:
                        if hasattr(c, "text"):
                            try:
                                parsed = json.loads(c.text)
                                print(f"   Found {len(parsed)} results:")
                                for i, r in enumerate(parsed[:5], 1):
                                    print(
                                        f"     {i}. {r.get('filename')} (User: {r.get('user')}, Bitrate: {r.get('bitrate_kbps')}kbps, Speed: {r.get('upload_speed_bps', 0) // 1024} KB/s)"
                                    )
                            except Exception:
                                print(f"   Search output: {c.text}")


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
