# Connection status & doctor

The client can ask whether the Soulseek backend is connected, who it is logged
in as, and how the desktop bridge is wired — plus run a CLI diagnostic without
starting the server.

## Sub-features

- `status-connected` returns connection truth from the live bridge.
- `status-disconnected` degrades to connected=false and injects bridge
  diagnostics instead of erroring.
- `doctor-cli` reports bridge/plugin health without starting the server.
- `snippet` prints MCP client config JSON offline.

## How to get to it (user POV)

- An MCP client calls the `get_connection_status` tool.
- A user runs `nicotine-mcp doctor` in a terminal.
- A user runs `nicotine-mcp snippet --client cursor|claude`.

## Driving it with mcp_stdio.py

Preconditions:

- Stub bridge up; `NICOTINE_BRIDGE_URL` exported.
- Scratch artifacts dir exists.

- **Connected status.** Run
  `uv run python .cursor/skills/verify-nicotine-mcp/scripts/mcp_stdio.py 'call:get_connection_status' > "$SCRATCH/artifacts/connection-status/transcript.jsonl"`.
  The response `content[0].text` parses as JSON with `"connected": true`,
  `"username": "verify_user"`, and no `bridge_diagnostics` key.
- **Bridge seam proof.** Grep `$SCRATCH/bridge-log.jsonl` for
  `"path": "/status"` — at least one entry must postdate the server launch.
- **Disconnected degradation.** Kill the stub, then repeat the drive into
  `transcript-disconnected.jsonl`. `connected` is `false`, and
  `bridge_diagnostics.recommendation` is present. Restart the stub after.

## Driving doctor

Preconditions:

- Stub bridge still running and URL exported.

- Run `uv run nicotine-mcp doctor | tee "$SCRATCH/artifacts/connection-status/doctor.txt"`.
  Output contains `Bridge Responding: YES`.
- Offline check: unset `NICOTINE_BRIDGE_URL`, point it at a dead port
  (e.g. `http://127.0.0.1:1`), rerun — output contains `Bridge Responding:
  NO`. Restore the correct URL afterwards.
- Run `uv run nicotine-mcp snippet --client cursor` — exit code 0, stdout is
  JSON with an `mcpServers` object.

## Gotchas

- The disconnected branch runs real filesystem diagnostics (plugin dir walk)
  inside the server process; keep `VERIFY_TIMEOUT` at its default 30s.
- `get_connection_status` never raises — a wrong bridge URL looks like
  `connected: false`, so always pair it with the bridge-log seam proof.
- Doctor reads the *host's* Nicotine+ plugin directories; `Plugin Installed`
  may legitimately be NO in CI — only `Bridge Responding` matters here.
