"""Entrypoint for running nicotine-plus-mcp server."""

from __future__ import annotations

import sys

from nicotine_mcp.server import server


def main() -> None:
    """Run the MCP server over STDIO."""
    try:
        server.run(transport="stdio")
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
