# Queue download

The client enqueues a specific file for download from a specific peer, given
the `user` and `virtual_path` values it saw in search results.

## Sub-features

- `queue-enqueue` accepts user/path and reports success with a transfer id.
- `queue-readback` shows the queued transfer in `get_downloads_status`.
- `queue-bitrate-compat` tolerates legacy clients still sending `bitrate`.

## How to get to it (user POV)

- An MCP client calls `queue_download` with values copied from a prior
  `search_tracks` result (that copy-paste flow is the contract).

## Driving it with mcp_stdio.py

Preconditions:

- Stub bridge up; URL exported; artifacts dir exists.

- **Enqueue.** Run
  `uv run python .cursor/skills/verify-nicotine-mcp/scripts/mcp_stdio.py 'call:queue_download:{"user":"peer_alpha","virtual_path":"Music/Kavinsky - Nightcall.mp3","size_bytes":8500000}' > "$SCRATCH/artifacts/queue-download/enqueue.jsonl"`.
  `content[0].text` parses as JSON with `"success": true` and
  `"transfer_id": "peer_alpha:Music/Kavinsky - Nightcall.mp3"`.
- **Seam proof.** Grep `$SCRATCH/bridge-log.jsonl` for `"path": "/download"`
  whose body has `"user": "peer_alpha"` and wire key `"size"` (not
  `size_bytes`) — the adapter translates field names at this boundary.
- **Read-back.** In the same drive (or a new one against the same stub), run
  `'call:get_downloads_status'` into `readback.jsonl`. The parsed list
  contains an item with user `peer_alpha`, status `queued`, and the same
  virtual path.
- **Legacy compat.** Call again including `"bitrate": 320` in arguments:
  success is still true and the argument is ignored (accepted for old-client
  compatibility). Assert success, then confirm via read-back that exactly the
  intended file was queued — not that bitrate was stored.

## Gotchas

- `transfer_id` format is `<user>:<virtual_path>`; tests elsewhere depend on
  this shape, so a change here is a breaking wire-contract change.
- The stub logs every download enqueue (`"path": "/download"`); duplicate
  enqueues of the same file
  accumulate as separate entries — count them when asserting read-backs.
- Success booleans come from the bridge response body; a stub outage surfaces
  as an MCP error result, not `success: false`.
