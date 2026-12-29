# Search tracks

The client searches Soulseek for a query and receives ranked, filtered Search
Candidates: best quality first, own shares and offline/private peers removed.

## Sub-features

- `search-rank` orders results by the ranking heuristic (quality, slots, speed).
- `search-filter` drops candidates failing bitrate/format/queue filters.
- `search-cache` serves repeat queries from cache without a second bridge hit.
- `tools-listed` exposes all eight tools on the MCP surface.

## How to get to it (user POV)

- An MCP client calls `search_tracks` with `query`, optionally
  `min_bitrate_kbps`, `preferred_format`, `max_queue`, `require_free_slot`,
  `timeout_seconds`, `max_results`.
- Any client lists available tools (`tools/list`) and must see all eight.

## Driving it with mcp_stdio.py

Preconditions:

- Stub bridge up; URL exported; artifacts dir exists.
- The stub returns peer_alpha (320 kbps, free slot) and peer_beta
  (128 kbps, queued) for any search.

- **Tool surface.** Run
  `python3 .cursor/skills/verify-nicotine-mcp/scripts/mcp_stdio.py list-tools > "$SCRATCH/artifacts/search-tracks/tools.jsonl"`.
  Parsed response lists eight tools: `search_tracks`,
  `auto_find_and_download`, `queue_download`, `get_downloads_status`,
  `clear_finished_downloads`, `cancel_download`, `get_connection_status`,
  and `install_bridge_plugin`.

- **Ranking.** Run
  `'call:search_tracks:{"query":"Nightcall","min_bitrate_kbps":128}'`
  into `rank.jsonl`. Parse `content[0].text`; results are sorted by `score`
  descending; peer_alpha (320 kbps, free slot) outranks peer_beta (128 kbps,
  queued) despite both matching.

- **Filter.** Repeat with `"min_bitrate_kbps": 320`. peer_beta is absent —
  filtering happens server-side after transport. Assert absence explicitly.

- **Cache seam.** Run the same identical query twice in one drive into
  `cache.jsonl`. The harness sends requests sequentially (like a real client),
  so both responses match and the bridge log gains exactly ONE new search
  entry for that query — the second call was served from the result cache.
  Count entries with `grep -c '"path": "/search"'`. Use a distinct query
  string if you need a fresh hit.

- **Proof.** Keep transcript + the bridge-log excerpt together: ranking claims
  require showing the request crossed the real adapter seam.

## Gotchas

- Cache key is the lowercased query text only — filter changes do NOT bust it;
  results are re-filtered post-cache but scores come from fresh copies. When
  testing filters, vary the query or expect cached raw data.
- The rate limiter inserts ~3.5s + jitter between consecutive uncached
  searches in one server process. Space multi-search drives accordingly or
  reuse one drive's sequential calls and accept the pacing.
- `max_results` truncates AFTER ranking; asserting on truncated output does
  not prove ordering beyond the cut.
