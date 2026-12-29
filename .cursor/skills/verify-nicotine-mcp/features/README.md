# nicotine-mcp verification map

This directory is the maintained source for verifying the user-facing behavior
of nicotine-plus-mcp: the Blood MCP server binary that lets an AI client search
Soulseek, rank results, and queue downloads through the Python Nicotine+
desktop bridge plugin. Read this index before driving, then use the matching
feature file as the recipe.

## Baseline preconditions

- Run from the repo root; build the binary with `blood build -o dist/nicotine-mcp`.
- Scratch root `/tmp/nicotine-mcp-verify-$RUN_ID/` with `artifacts/` and
  `bridge-log.jsonl`; one stub bridge per run on its own ephemeral port.
- `NICOTINE_BRIDGE_URL` exported before any drive or doctor call (or unset to
  verify WSL/loopback auto-discovery against a live Nicotine+ client).
- The stub serves two canned Search Candidates for query "Nightcall":
  peer_alpha (320 kbps, free slot) and peer_beta (128 kbps, queued).
- Never drive a server or bridge instance not started by this run.

## Driving conventions

- Every drive goes through `scripts/mcp_stdio.py` (real stdio JSON-RPC path);
  in-process imports and unit fixtures are not verification.
- Treat tool names and arguments as literal; they are the user's interface.
- Pair every mutation with a read-back (`get_downloads_status`).
- Cite `bridge-log.jsonl` lines as side-effect evidence alongside transcripts.

## Proof and skip reporting

- Capture request and resulting state, not just the final payload.
- A skipped feature is reported as unverified, with the unmet precondition —
  never re-labeled as verified via a different path.

## Features

- [Connection status & doctor](./connection-status.md) — health visibility,
  doctor diagnostics, snippet output.
- [Search tracks](./search-tracks.md) — ranking, filtering, cache behavior,
  and all 8 MCP tools.
- [Queue download](./queue-download.md) — enqueue by user + virtual path,
  read-back proof.
- [Download status & clearing](./download-status.md) — transfer listing,
  cancel, and clear-finished accounting.
- [Auto find and download](./auto-find.md) — batch end-to-end: search → rank →
  select → enqueue per query.
