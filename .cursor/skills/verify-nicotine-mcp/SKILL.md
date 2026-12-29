---
name: verify-nicotine-mcp
description: Verify the nicotine-plus-mcp MCP server (Soulseek search/download tools) end to end by driving the compiled Blood stdio JSON-RPC binary against a stub Nicotine+ bridge. Use before shipping changes to server tools, engine, adapters, ranking, or the bridge plugin wire protocol.
---

# Verify nicotine-plus-mcp

Drive the real MCP server — `./dist/nicotine-mcp --transport stdio`, the exact
command an AI client runs — and prove tool behavior through the JSON-RPC wire.
Nicotine+ desktop itself is the one external system behind a production
boundary (HTTP on :8088); it is replaced by a protocol-faithful stub bridge so
every other layer (MCP server, adapter, engine, rate limiter, ranking) runs
for real.

## Baseline preconditions

- Run from the repo root; build the binary first with `blood build -o dist/nicotine-mcp`.
- Each run gets a scratch root `/tmp/nicotine-mcp-verify-$RUN_ID/` containing:
  - `bridge-log.jsonl` — stub request log (side-effect evidence)
  - `artifacts/<feature>/` — proof transcripts
- The stub bridge is started by this run, on an ephemeral port it picks, and
  is never shared with another run.

## Launch

```bash
RUN_ID=$(date +%s)
SCRATCH=/tmp/nicotine-mcp-verify-$RUN_ID
mkdir -p "$SCRATCH/artifacts"

PORT=$(python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()")

python3 .cursor/skills/verify-nicotine-mcp/scripts/stub_bridge.py \
  "$PORT" "$SCRATCH/bridge-log.jsonl" > /dev/null 2>&1 &
STUB_PID=$!

export NICOTINE_BRIDGE_URL="http://127.0.0.1:$PORT"
sleep 0.3
```

## Doctor

```bash
./dist/nicotine-mcp doctor
```

Expected with the stub up: `Bridge Responding: ✅ YES` and a recommendation line
containing `online and connected to Soulseek`.
`./dist/nicotine-mcp snippet` (no network) prints an `mcpServers` JSON snippet.

## Drive

```bash
python3 .cursor/skills/verify-nicotine-mcp/scripts/mcp_stdio.py \
  list-tools \
  'call:get_connection_status' \
  'call:search_tracks:{"query":"Nightcall","min_bitrate_kbps":320}' \
  > "$SCRATCH/artifacts/<feature>/transcript.jsonl" 2>"$SCRATCH/artifacts/<feature>/stderr.txt"
```

Request specs: `list-tools` · `call:<tool>[:<json arguments>]`.
The eight real tool names: `search_tracks`, `auto_find_and_download`,
`queue_download`, `get_downloads_status`, `clear_finished_downloads`,
`cancel_download`, `get_connection_status`, `install_bridge_plugin`.

## Cleanup

```bash
kill "$STUB_PID" 2>/dev/null
pgrep -f "verify-nicotine-mcp/scripts/stub_bridge.py.*$SCRATCH" | xargs -r kill
unset NICOTINE_BRIDGE_URL
```
