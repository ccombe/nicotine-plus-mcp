"""Entrypoint for running nicotine-plus-mcp server."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Literal, cast

from nicotine_mcp.server import server

TransportType = Literal["stdio", "sse", "streamable-http"]


def parse_args(args: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="nicotine-mcp",
        description="Nicotine+ Soulseek Model Context Protocol (MCP) Server.",
    )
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
    """Run the MCP server over STDIO, SSE, or Streamable HTTP."""
    cli_args = sys.argv[1:] if args is None else args
    opts = parse_args(cli_args)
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
