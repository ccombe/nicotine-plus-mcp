# Changelog

All notable changes to `nicotine-plus-mcp` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.10.1] - 2027-01-01

### Changed

- **Upgraded Blood toolchain to `0.0.30`**: Updated `package.blood` (`toolchain: "0.0.30"`, required `source: .Blood` on `Grant` entries, direct `tls` dep) and locked all 10 dependencies in `package.lock` to `v0.0.30` (`c28f09053cb2`).
- **Provided `tls.Disabled` for local IPC**: Wired `tls.Disabled` alongside `http.ClientFetch` in `src/main.blood` (required by Blood `0.0.27+` for `http.ClientFetch`).
- **Updated docs**: Updated `README.md` for Blood `0.0.30`, the Clang 18+ / Apple Clang 17+ requirement on non-Windows AArch64, and the ~2.2 MB standalone binary size.

## [0.10.0] - 2026-12-29

### Changed

- **Converted MCP server & CLI to Blood (`v0.0.26`)**: Rewrote `server`, `engine`, `scoring`, `tracklist`, `lexicon`, `rate_limiter` (using `pkg/cache`), `ports` (`service SoulseekClient`), `bridge` (`layer DesktopBridge` via `pkg/http`), `mock` (`layer MockSoulseek`), `install_plugin`, CLI entrypoint, and test suite in Blood (`package.blood`, `src/*.blood`), compiling to a standalone ~3.4 MB native executable with zero Python runtime dependency on the server side.
- **Embedded Python bridge plugin**: Moved the Nicotine+ desktop plugin verbatim to `plugin/nicotine_mcp_bridge/` (Nicotine+ requires Python `BasePlugin` subclasses), embedded both files into `src/plugin_assets.blood` with a byte-for-byte parity test, and added a zero-dependency stdlib `unittest` suite (`plugin/tests/`) plus standalone Ruff config (`plugin/ruff.toml`).
- **Updated transports & docs**: Implemented `stdio` (`pkg/mcp.stdio`), stateless `streamable-http` (`http.App`), and legacy `sse` (`http.Exchange` + `http.SseHub`); added `docs/adr/0002-blood-language-migration.md`; updated `AGENTS.md`, `CONTEXT.md`, `README.md`, CI/CD workflows, and `.cursor/skills/verify-nicotine-mcp/`.

## [0.9.0] - 2026-11-23

### Added

- `cancel_download(transfer_id)` MCP tool: stop and remove a queued or active transfer by the `user:virtual_path` id returned by `get_downloads_status`. Wired through the port, bridge/mock adapters, engine and the bridge plugin's `/cancel` endpoint; already-downloaded files are left untouched.

### Fixed

- WSL plugin-directory discovery no longer crashes when another user profile under `/mnt/c/Users` is unreadable.

## [0.8.3] - 2026-10-25

### Fixed

- Fixed `AttributeError: type object 'TransferStatus' has no attribute 'DOWNLOADING'` when loading `nicotine_mcp_bridge` in Nicotine+ 3.3+, where `TransferStatus` defines `TRANSFERRING` (`"Transferring"`) instead of `DOWNLOADING` at module import time.

## [0.8.2] - 2026-10-25

### Fixed

- Resolved all 28 repository-wide DeepSource static analysis, security audit, and type-inference findings across `src/`, `tests/`, `scripts/`, and verification utilities, and removed legacy `sonar-project.properties`.

## [0.8.1] - 2026-10-25

### Fixed

- Updated automated GitHub Release workflow (`release.yml`) to stage cross-platform binaries on a draft release before atomically tagging and publishing immutable releases, avoiding GitHub Actions temporary artifact storage quotas.

## [0.8.0] - 2026-10-25

### Added

- **MCP 2.3 (`2026-07-28` Spec) Tool Annotations & Instructions**: Every MCP tool now declares `ToolAnnotations` (`read_only_hint`, `destructive_hint`, `idempotent_hint`, `open_world_hint`, `title`) alongside server-level instructions and version metadata.
- **Stateless Streamable HTTP Transport**: `nicotine-mcp --transport streamable-http` now runs with `stateless_http=True` and `json_response=True` by default.
- **Externalized Search & Tracklist Lexicon (`lexicon.toml`)**: Default supported extensions, stop-words, and DJ setlist placeholders now live in a bundled `src/nicotine_mcp/lexicon.toml` loaded via `tomllib`, with optional user overrides in `~/.config/nicotine-mcp/lexicon.toml` (or `NICOTINE_MCP_LEXICON` / `NICOTINE_MCP_CONFIG`).
- **Dedicated Tracklist Module (`tracklist.py`)**: Separated DJ setlist/timestamp/URL sanitization (`clean_track_query`, `clean_tracklist`, `is_placeholder_query`) from core Soulseek candidate scoring (`search_helper.py`).
- **Automated Quality & CRAP Score Gate (`scripts/check_quality.py`)**: Enforces 100% type annotation coverage, zero explicit `Any` usage, per-function Cyclomatic Complexity ($\le 10$), CRAP score ($\le 15.0$), and max `if` nesting depth ($\le 2$) in CI and GitHub Step Summaries.

### Changed

- **Zero-CPU Idle Bridge & Early-Settle Search**: `nicotine_mcp_bridge` now short-circuits `file-search-response` events immediately when no MCP search is active, runs on `ThreadingHTTPServer` so `/status` and `/downloads` never block behind `/search`, and settles early (`0.6s` window) once $\ge 5$ free-slot results arrive instead of busy-polling `time.sleep(0.1)` for the full 6 seconds.
- **100% Narrow Type Coverage**: Replaced all 61 `Any` usages across `src/nicotine_mcp` and `src/nicotine_plugin` with narrow `TypedDict`s, `Protocol`s, and `Sequence`/`Mapping` contracts; added `src/nicotine_plugin` to `ty check` and `pytest --cov` (93%+ coverage).
- **Stateless Bridge URL Resolution**: `DesktopBridgeAdapter` no longer caches a sticky `_base_url` across requests, recovering automatically if Nicotine+ restarts or WSL gateway IPs change.
- **Security & Dependency Upgrades**: Upgraded `mcp>=2.3.0`, `pydantic>=2.14.1`, `ruff`, `ty`, and transitive dependencies (`pip-audit` reports 0 vulnerabilities); removed unused `cryptography` dependency and dead `set_credentials` tool.

## [0.7.2] - 2026-08-23

### Fixed

- Flattened nested `{username: {virtual_path: Transfer}}` dictionaries in the bridge `/downloads` endpoint so active and queued transfers are never dropped.

## [0.7.1] - 2026-08-23

### Fixed

- Documented `NICOTINE_BRIDGE_HOST` loopback bind behavior, hardened `clear_downloads` response validation, and fixed mock adapter active download count tracking.

## [0.7.0] - 2026-08-23

### Fixed

- Prevented `filter_and_rank_results` from mutating cached `SearchResultItem` scores in place.
- Bound bridge HTTP server to `127.0.0.1` by default for local security.
- Improved `NicotineEngine.get_instance` lifecycle replacement and bridge plugin unit testability.

## [0.6.0] - 2026-08-23

### Changed

- Unified filtering in `search_helper`, simplified `SoulseekClientPort`, added `DesktopBridgeAdapter.probe_bridge`, and added explicit transfer status vocabulary mapping.

## [0.5.0] - 2026-08-23

### Fixed

- Enforced UTF-8 mode in CI workflows for cross-platform build output on Windows runners.

## [0.4.0] - 2026-08-22

### Added

- Soulseek search rate limiting (`SoulseekRateLimiter`), TTL query caching (`SearchResultCache`), and flood protection.

## [0.3.0] - 2026-08-22

### Added

- Desktop bridge plugin, heuristic search ranking, automatic plugin installer (`nicotine-install-plugin`), and DJ tracklist parser.
