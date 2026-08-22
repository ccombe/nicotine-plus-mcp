"""Entrypoint for running nicotine-plus-mcp server and CLI management commands."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Literal, cast

from nicotine_mcp.install_plugin import diagnose_bridge, install_plugin
from nicotine_mcp.server import server

TransportType = Literal["stdio", "sse", "streamable-http"]


def print_snippet(client: str) -> None:
    """Print configuration snippets for various MCP client applications."""
    c = client.lower()
    if c in ("cursor", "cursor-ide"):
        snippet = {
            "mcpServers": {
                "nicotine-plus": {
                    "command": "nicotine-mcp",
                    "args": ["--transport", "stdio"],
                }
            }
        }
    else:  # default: claude
        snippet = {
            "mcpServers": {
                "nicotine-plus": {
                    "command": "nicotine-mcp",
                    "args": [],
                }
            }
        }
    print(json.dumps(snippet, indent=2))


def run_doctor() -> None:
    """Run diagnostic checks and print health report."""
    diag = diagnose_bridge()
    print("🩺 Nicotine+ MCP Bridge Diagnostics:")
    print(f"   • Bridge Responding: {'✅ YES' if diag['bridge_responding'] else '❌ NO'}")
    print(
        f"   • Plugin Installed:   {'✅ YES' if diag['plugin_installed'] else '❌ NO'} ({diag['plugins_dir']})"
    )
    print(
        f"   • Plugin in Config:   {'✅ YES' if diag['plugin_enabled'] else '⚠️ NO / Not Active'} ({diag['config_path']})"
    )
    print()
    print(f"📢 Recommendation:\n   {diag['recommendation']}")


def parse_args(args: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="nicotine-mcp",
        description="Nicotine+ Soulseek Model Context Protocol (MCP) Server.",
    )
    subparsers = parser.add_subparsers(dest="command", help="Subcommands")

    # install-plugin subcommand
    subparsers.add_parser("install-plugin", help="Install & auto-enable Nicotine+ bridge plugin")

    # doctor subcommand
    subparsers.add_parser("doctor", help="Check bridge connection and plugin health")

    # snippet subcommand
    snippet_parser = subparsers.add_parser("snippet", help="Print MCP client configuration JSON")
    snippet_parser.add_argument(
        "--client",
        "-c",
        choices=["claude", "cursor"],
        default="claude",
        help="Client format (claude, cursor)",
    )

    # Server transport flags (for default run mode)
    parser.add_argument(
        "--transport",
        "-t",
        choices=["stdio", "sse", "streamable-http"],
        default=os.environ.get("NICOTINE_MCP_TRANSPORT", "stdio"),
        help="Transport protocol to use (default: stdio, options: stdio, sse, streamable-http)",
    )
    parser.add_argument(
        "--host",
        "-H",
        default=os.environ.get("NICOTINE_MCP_HOST", "127.0.0.1"),
        help="Host interface to bind for SSE or HTTP servers (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        "-p",
        type=int,
        default=int(os.environ.get("NICOTINE_MCP_PORT", "8000")),
        help="Port number for SSE or HTTP servers (default: 8000)",
    )
    return parser.parse_args(args)


def main(args: list[str] | None = None) -> None:
    """Run the MCP server or execute CLI subcommands."""
    cli_args = sys.argv[1:] if args is None else args
    opts = parse_args(cli_args)

    if opts.command == "install-plugin":
        install_plugin()
        return
    if opts.command == "doctor":
        run_doctor()
        return
    if opts.command == "snippet":
        print_snippet(opts.client)
        return

    transport_choice = cast(TransportType, opts.transport)
    try:
        if transport_choice == "stdio":
            server.run(transport="stdio")
        else:
            server.run(
                transport=transport_choice,
                host=opts.host,
                port=opts.port,
            )
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
