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
import subprocess
import sys
import time


def _build_requests(specs: list[str]) -> list[dict]:
    """Build the full JSON-RPC conversation: handshake + requested calls."""
    reqs = [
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


def main() -> None:
    specs = sys.argv[1:]
    if not specs:
        sys.exit(__doc__)
    reqs = _build_requests(specs)

    env = dict(os.environ)
    proc = subprocess.Popen(
        ["uv", "run", "nicotine-mcp", "--transport", "stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env=env,
        cwd=os.environ.get("VERIFY_REPO_ROOT", os.getcwd()),
    )
    assert proc.stdin is not None and proc.stdout is not None

    expected_ids = [r["id"] for r in reqs if r.get("id") is not None]
    try:
        # Sequential send-and-wait, like a real MCP client: each request is
        # written only after the previous one's response arrived. Pipelining
        # would make the server process tools concurrently and invalidate
        # cache/rate-limit observations.
        deadline = time.time() + float(os.environ.get("VERIFY_TIMEOUT", "30"))
        seen = 0
        pending = iter([r for r in reqs if r.get("id") is not None])
        current = next(pending)

        def write(msg: dict) -> None:
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()

        # handshake
        write(reqs[0])
        write(reqs[1])

        while seen < len(expected_ids) and time.time() < deadline:
            line = proc.stdout.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            try:
                resp = json.loads(line)
            except json.JSONDecodeError:
                continue  # non-protocol noise
            if isinstance(resp, dict) and resp.get("id") == current["id"]:
                seen += 1
                print(json.dumps(resp))
                current = next(pending, None)
                if current is not None:
                    write(current)
        if seen < len(expected_ids):
            print(json.dumps({"error": f"only {seen}/{len(expected_ids)} responses in time"}),
                  file=sys.stderr)
            sys.exit(1)
    finally:
        proc.kill()
        proc.wait()


if __name__ == "__main__":
    main()
