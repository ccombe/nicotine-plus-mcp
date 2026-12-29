# ADR 0002: Migrate `nicotine-plus-mcp` from Python to Blood

- **Status**: Accepted
- **Date**: 2026-12-29
- **Deciders**: Engineering

---

## Context and Problem Statement

`nicotine-plus-mcp` originally shipped as a Python MCP server packaged into a standalone binary via PyInstaller, with runtime dependencies on `mcp` and `pydantic` plus a separate static analysis stack (`ruff`, `ty`, `pytest`, `pip-audit`, `scripts/check_quality.py`).

Blood (`v0.0.26`) provides compile-time ownership checking without a GC, typed algebraic effects (`service`/`layer`/`provide`), first-party `mcp`, `mcp.stdio`, `http`, `toml`, and `cache` packages, incremental verification (`blood check`, `blood lint`, `blood test`), and small native executables (~3.4 MB standalone binary).

## Decision

1. **Rewrite the MCP server, CLI, domain engine, scoring, tracklist sanitizer, lexicon loader, rate limiter/cache, adapters, installer, diagnostics, and tests in Blood** under [`src/`](../../src/) (`package.blood`).
2. **Preserve the Hexagonal Architecture (ADR 0001) using Blood's effect system**:
   - `SoulseekClientPort` (`Protocol`) becomes `pub service SoulseekClient` in [`src/ports.blood`](../../src/ports.blood).
   - `DesktopBridgeAdapter` becomes `pub layer DesktopBridge` in [`src/bridge.blood`](../../src/bridge.blood) backed by `http.Client` (configured with `allow_http: true, allow_private_ips: true` for loopback/WSL IPC).
   - `MockSoulseekAdapter` becomes `pub layer MockSoulseek` in [`src/mock.blood`](../../src/mock.blood) backed by `MockBackend`.
3. **Keep only the Nicotine+ desktop bridge plugin in Python**: Nicotine+ dynamically loads Python `BasePlugin` subclasses inside `pynicotine`, so [`plugin/nicotine_mcp_bridge/`](../../plugin/nicotine_mcp_bridge/) remains pure Python. Both `PLUGININFO` and `__init__.py` are embedded verbatim as `const` strings in [`src/plugin_assets.blood`](../../src/plugin_assets.blood) with a byte-for-byte parity test in [`src/install_plugin_tests.blood`](../../src/install_plugin_tests.blood), keeping the native Blood binary 100% self-contained. The bridge plugin is regression-tested with a zero-dependency stdlib `unittest` suite under [`plugin/tests/`](../../plugin/tests/) (including a status-vocabulary contract check against [`src/types.blood`](../../src/types.blood)) and linted/formatted with standalone Ruff via [`plugin/ruff.toml`](../../plugin/ruff.toml), without maintaining `pyproject.toml` or `uv.lock`.
4. **Drop unused dependencies**: Tracklist sanitization uses zero-allocation byte scanning (avoiding lookahead limits in `pkg/regex`), and the burst-window + jitter rate limiter is implemented directly in [`src/rate_limiter.blood`](../../src/rate_limiter.blood) alongside `pkg/cache` for the TTL search cache.

## Consequences

### Positive

- Standalone native binary (~3.4 MB) with zero Python runtime requirement for the MCP server side.
- Compile-time checked effect isolation: every test wires `std.sys.MemFs()`, `std.sys.Env.Test`, `std.sys.Clock.Fixed`, `std.sys.Random.Fixed`, `http.Client.Stub`, and `MockSoulseek` with zero monkeypatching.
- Native dual-era MCP support (`2025-11-25` handshake and stateless `2026-07-28`) via Blood's `pkg/mcp`.

### Trade-offs & Caveats

- **Blood is early pre-alpha (`0.x`)**: There is no backward compatibility guarantee before 1.0; `package.blood` pins `toolchain: "0.0.26"`.
- **Two-language boundary**: Contributors editing `plugin/nicotine_mcp_bridge/` must keep `src/plugin_assets.blood` in sync (enforced by `blood test`).
- **Release binaries**: Building native binaries requires Clang 16+ and Blood `0.0.26` on each target runner.
