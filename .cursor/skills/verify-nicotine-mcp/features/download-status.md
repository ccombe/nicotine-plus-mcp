# Download status & clearing

The client inspects all transfers (queued, downloading, finished, failed) and
clears finished ones from the queue.

## Sub-features

- `status-list` returns every transfer with wire-status mapped onto the
  domain TransferStatusEnum.
- `clear-finished` clears completed transfers and reports the count.
- `status-vocab` surfaces unknown/failed wire statuses honestly (never as
  queued).

## How to get to it (user POV)

- An MCP client calls `get_downloads_status` or `clear_finished_downloads`.

## Driving it with mcp_stdio.py

Preconditions:

- Stub bridge up; URL exported; artifacts dir exists.
- At least one download enqueued this run (drive `queue-download` first) so
  the listing is non-empty.

- **List.** Run
  `uv run python .cursor/skills/verify-nicotine-mcp/scripts/mcp_stdio.py 'call:get_downloads_status' > "$SCRATCH/artifacts/download-status/list.jsonl"`.
  Parsed content is a JSON array; each item has `status` drawn from the
  domain vocabulary (queued/downloading/finished/...), plus `user`,
  `virtual_path`, `progress_percent`.
- **Clear.** Run
  `'call:clear_finished_downloads'` into `clear.jsonl`. Parse
  `content[0].text`: `"success": true` and integer `"cleared_count" >= 0`
  matching the stub's finished-transfer count for this run.
- **Seam proof.** Grep `$SCRATCH/bridge-log.jsonl` for the `POST
  /clear_finished` entry paired with this drive's timestamp window.

## Gotchas

- The stub reports freshly enqueued items as `QUEUED`; to exercise
  FINISHED/REJECTED mappings you must extend `stub_bridge.py`'s `/downloads`
  payload — extend it in a scratch copy rather than editing the skill script
  mid-run, so evidence stays reproducible.
- `cleared_count` counts what the bridge cleared, not what the client asked
  about; assert consistency against the stub's state, not against a guess.
- Status strings arrive lowercase on the wire and are matched case-insensitively
  by the adapter; unknown values surface as `unknown` — if you see that,
  check which string your stub emitted before blaming the server.
