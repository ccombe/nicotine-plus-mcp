# Auto find and download

The client submits a batch of track queries (or a pasted setlist) and gets,
per query, a selection verdict plus automatic enqueue of the best candidate.

## Sub-features

- `auto-select-enqueue` matches a real track, selects the best candidate, and
  enqueues it without further calls.
- `auto-placeholder` recognizes placeholder entries (e.g. `ID - ID`, unknown
  tracks) and skips them without aborting the batch.
- `auto-batch` processes every entry and preserves per-query verdicts.

## How to get to it (user POV)

- An MCP client calls `auto_find_and_download` with `queries` (a list; a
  single string containing newlines/URLs/timestamps is parsed as a setlist),
  optionally `min_bitrate_kbps`, `preferred_format`, `auto_queue`.

## Driving it with mcp_stdio.py

Preconditions:

- Stub bridge up; URL exported; artifacts dir exists.
- The stub answers every search with the two Nightcall candidates.

- **Batch end-to-end.** Run
  `uv run python .cursor/skills/verify-nicotine-mcp/scripts/mcp_stdio.py 'call:auto_find_and_download:{"queries":["Kavinsky - Nightcall","ID - ID"],"auto_queue":true}' > "$SCRATCH/artifacts/auto-find/batch.jsonl"`.
  Parse `content[0].text` as JSON array with TWO selections preserving order:
  - index 0: `matched == true`, `download_enqueued == true`,
    `selected_file.user == "peer_alpha"`, non-empty `selection_reason`;
  - index 1: `matched == false` with a `Placeholder query` reason.
- **Seam proof.** Grep `$SCRATCH/bridge-log.jsonl` for `"path": "/search"` and at least
  one `"path": "/download"` entry whose body has user `peer_alpha`.
- **Read-back.** Follow with `'call:get_downloads_status'`; the enqueued file
  appears with status `queued`.
- **Dry variant.** Rerun with `"auto_queue": false` into `dry.jsonl`:
  verdicts still report `matched == true` and `selected_file`, but
  `download_enqueued == false`. Confirm via bridge log that no NEW POST
  /download arrived after this drive started (observe, don't trust the flag).

## Gotchas

- Placeholder recognition runs before search; `ID - ID` never hits the wire —
  do not expect a search log line for skipped queries.
- Batch searches share the engine's exclude-user resolution and rate limiter;
  a large batch is paced by the limiter (~3.5 s per uncached query). Set
  expectations in the proof notes rather than "fixing" the delay.
- Selection prefers free-slot peers across passes; with only the stub's two
  candidates, peer_alpha winning is invariant — add stub variety before
  testing deeper ranking interactions here.
