#!/usr/bin/env python3
"""Drive the real nicotine-mcp MCP server over stdio with JSON-RPC.

Launches `nicotine-mcp --transport stdio` as a subprocess (the exact command
an MCP client runs), performs the MCP initialize handshake, then sends the
requests named on the command line. Prints each JSON-RPC response as one
line to stdout — redirect to an artifact file for proof.

Usage:
  mcp_stdio.py <tool-call> [<tool-call> ...]

  <tool-call> is one of:
    list-tools
    call:<tool_name>[:<json arguments>]

Example:
  mcp_stdio.py list-tools 'call:get_connection_status' \
      'call:search_tracks:{"query":"Nightcall","min_bitrate_kbps":320}'

Environment (read before launch, forwarded to the server):
  NICOTINE_BRIDGE_URL   base URL of the stub bridge (required for live tools)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from typing import IO


def _build_requests(specs: list[str]) -> list[dict[str, object]]:
    """Build the full JSON-RPC conversation: handshake + requested calls."""
    reqs: list[dict[str, object]] = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "verify-nicotine-mcp", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
    ]
    next_id = 2
    for spec in specs:
        if spec == "list-tools":
            reqs.append({"jsonrpc": "2.0", "id": next_id, "method": "tools/list"})
        elif spec.startswith("call:"):
            parts = spec.split(":", 2)
            name = parts[1]
            arguments = json.loads(parts[2]) if len(parts) > 2 and parts[2] else {}
            reqs.append(
                {
                    "jsonrpc": "2.0",
                    "id": next_id,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                }
            )
        else:
            sys.exit(f"unknown request spec: {spec}")
        next_id += 1
    return reqs


def _write_jsonrpc(stdin: IO[str], msg: dict[str, object]) -> None:
    stdin.write(json.dumps(msg) + "\n")
    stdin.flush()


def _exchange_requests(
    stdin: IO[str],
    stdout: IO[str],
    reqs: list[dict[str, object]],
    deadline: float,
) -> tuple[int, int]:
    expected_reqs = [r for r in reqs if r.get("id") is not None]
    total_expected = len(expected_reqs)
    pending = iter(expected_reqs)
    current: dict[str, object] | None = next(pending, None)
    seen = 0

    _write_jsonrpc(stdin, reqs[0])
    _write_jsonrpc(stdin, reqs[1])

    while seen < total_expected and time.time() < deadline and current is not None:
        line = stdout.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue
        try:
            resp = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(resp, dict) and resp.get("id") == current.get("id"):
            seen += 1
            print(json.dumps(resp))
            current = next(pending, None)
            if current is not None:
                _write_jsonrpc(stdin, current)

    return seen, total_expected


def main() -> None:
    specs = sys.argv[1:]
    if not specs:
        sys.exit(__doc__)
    reqs = _build_requests(specs)

    repo_root = os.environ.get("VERIFY_REPO_ROOT", os.getcwd())
    binary = os.environ.get("NICOTINE_MCP_BIN", os.path.join(repo_root, "dist", "nicotine-mcp"))
    if not os.path.exists(binary):
        binary = shutil.which("nicotine-mcp") or binary
    proc = subprocess.Popen(  # skipcq: BAN-B607
        [binary, "--transport", "stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env=dict(os.environ),
        cwd=repo_root,
    )
    if proc.stdin is None or proc.stdout is None:
        proc.kill()
        raise RuntimeError("Failed to open stdio pipes to nicotine-mcp")

    try:
        deadline = time.time() + float(os.environ.get("VERIFY_TIMEOUT", "30"))
        seen, total_expected = _exchange_requests(proc.stdin, proc.stdout, reqs, deadline)
        if seen < total_expected:
            print(
                json.dumps({"error": f"only {seen}/{total_expected} responses in time"}),
                file=sys.stderr,
            )
            sys.exit(1)
    finally:
        proc.kill()
        proc.wait()


if __name__ == "__main__":
    main()
