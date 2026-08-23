---
name: verify-nicotine-mcp
description: Verify the nicotine-plus-mcp MCP server (Soulseek search/download tools) end to end by driving the real stdio JSON-RPC server against a stub Nicotine+ bridge. Use before shipping changes to server tools, engine, adapters, ranking, or the bridge plugin wire protocol.
---

# Verify nicotine-plus-mcp

Drive the real MCP server — `uv run nicotine-mcp --transport stdio`, the exact
command an AI client runs — and prove tool behavior through the JSON-RPC wire.
Nicotine+ desktop itself is the one external system behind a production
boundary (HTTP on :8088); it is replaced by a protocol-faithful stub bridge so
every other layer (MCP server, adapter, engine, rate limiter, ranking) runs
for real.

## Baseline preconditions

- Run from the repo root; `uv sync` has completed (the runner invokes `uv run`).
- Each run gets a scratch root `/tmp/nicotine-mcp-verify-$RUN_ID/` (generate
  `RUN_ID` once per run, e.g. epoch seconds) containing:
  - `bridge-log.jsonl` — stub request log (side-effect evidence)
  - `artifacts/<feature>/` — proof transcripts
- The stub bridge is started by this run, on an ephemeral port it picks, and
  is never shared with another run.
- Never drive an instance you did not start: this repo's server is stateless,
  but the singleton engine means two servers in one process share an adapter.

## Launch

One-time per run, from the repo root:

```bash
RUN_ID=$(date +%s)
SCRATCH=/tmp/nicotine-mcp-verify-$RUN_ID
mkdir -p "$SCRATCH/artifacts"

# Pick a free port for the stub bridge.
PORT=$(python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()")

uv run python .cursor/skills/verify-nicotine-mcp/scripts/stub_bridge.py \
  "$PORT" "$SCRATCH/bridge-log.jsonl" > /dev/null 2>&1 &
STUB_PID=$!

export NICOTINE_BRIDGE_URL="http://127.0.0.1:$PORT"
sleep 0.5   # stub prints {"stub_ready": true} on stdout when listening
```

Ready signal: the stub answers `GET /status`; the MCP server itself needs no
warm-up — it starts on first JSON-RPC message. Teardown is in **Cleanup**.

## Doctor

Run first whenever anything looks off:

```bash
uv run nicotine-mcp doctor
```

Expected with the stub up: `Bridge Responding: YES` and a recommendation line
containing `Soulseek online: True`. If it says NO, check `NICOTINE_BRIDGE_URL`
matches the stub port and that `$STUB_PID` is alive (`kill -0 $STUB_PID`).
`uv run nicotine-mcp snippet` (no network) must print an
`mcpServers` JSON snippet regardless of bridge health.

## Drive

All drives go through the stdio harness, which performs the MCP initialize
handshake and prints one JSON-RPC response line per request to stdout:

```bash
uv run python .cursor/skills/verify-nicotine-mcp/scripts/mcp_stdio.py \
  list-tools \
  'call:get_connection_status' \
  'call:search_tracks:{"query":"Nightcall","min_bitrate_kbps":320}' \
  > "$SCRATCH/artifacts/<feature>/transcript.jsonl" 2>"$SCRATCH/artifacts/<feature>/stderr.txt"
```

Request specs: `list-tools` · `call:<tool>[:<json arguments>]`.
The eight real tool names: `search_tracks`, `auto_find_and_download`,
`queue_download`, `get_downloads_status`, `clear_finished_downloads`,
`get_connection_status`, `set_credentials`, `install_bridge_plugin`.

Stable handles: tool names above are the user-visible surface; the stub's
canned data (peer_alpha @320kbps free slot, peer_beta @128kbps queued) makes
ranking observable — `search_tracks` must rank peer_alpha first.

## Evidence

Artifacts go in `$SCRATCH/artifacts/<feature>/`. A proof is:

1. `transcript.jsonl` — the raw JSON-RPC responses (action + result), with
   `content[0].text` parseable as the tool's payload.
2. `bridge-log.jsonl` excerpt — proves requests crossed the real adapter→HTTP
   seam. Grep on JSON fields, e.g. `grep '"path": "/search"'` (the literal
   string "POST /search" never appears — method and path are separate fields).
   Copy relevant lines into the artifact dir; do not cite the live file alone.
3. For mutations (`queue_download`, `clear_finished_downloads`): the
   subsequent read view — `get_downloads_status` output showing the enqueued
   item — not just the success boolean.

Proof standards: exercise the real user path (JSON-RPC over stdio), not
in-process imports; observe side effects via the stub's request log and
read-back queries; never trust a tool name — assert fields
(`connected == true`, top-ranked filename, `cleared_count`).

## Cleanup

```bash
kill "$STUB_PID" 2>/dev/null
pgrep -f "verify-nicotine-mcp/scripts/stub_bridge.py.*$SCRATCH" | xargs -r kill
unset NICOTINE_BRIDGE_URL
```

Kill only PIDs this run captured ($STUB_PID, plus the pgrep scoped to this
run's scratch path). Cleanup removes nothing under `$SCRATCH` — evidence
survives teardown; confirm `ls "$SCRATCH/artifacts"` still lists your proofs
after cleanup.

## Gotchas

- `NICOTINE_BRIDGE_URL` must be exported **before** both doctor and the stdio
  drive; the adapter reads it per-request, but a stale value points at a dead
  stub and every tool degrades to "disconnected".
- The engine caches search results (TTL ~120s, keyed on query text): repeat
  searches with identical query strings within one server process will not
  re-hit the bridge. Use a fresh query string or expect no new POST /search.
- Search results are ranked and filtered server-side: with default filters,
  peer_beta (128 kbps < min_bitrate_kbps 320) is filtered out entirely —
  its absence from results is correct behavior, not a bug.
- `set_credentials` is intentionally a static guidance tool; verifying
  credential arguments against it proves nothing.
- The stub serves search results instantly; real peers take seconds. Do not
  add sleeps based on production timing.
