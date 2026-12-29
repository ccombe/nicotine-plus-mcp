# ADR 0001: Ports and Adapters (Hexagonal Architecture) for Soulseek Client Backends

- **Status**: Accepted *(superseded in implementation language by [ADR 0002](0002-blood-language-migration.md) — hexagonal port/adapters are now implemented in Blood via `service SoulseekClient` and `layer DesktopBridge` / `layer MockSoulseek`)*
- **Date**: 2026-08-22
- **Deciders**: Engineering / Antigravity

---

## Context and Problem Statement

`nicotine-plus-mcp` originally coupled the Model Context Protocol (MCP) server directly to the desktop Nicotine+ GUI application via a custom local HTTP REST bridge plugin.

As requirements evolve, users need the ability to:

1. Run against the desktop Nicotine+ client on host / WSL.
2. Run against a headless Soulseek daemon (e.g. in containerized or VPS environments without GUI dependencies).
3. Run fast, deterministic offline unit tests without network calls or a running desktop client.
4. Support multiple transport protocols (local STDIO for IDEs, local SSE / Streamable HTTP for desktop app integration).

## Decision Drivers

1. **Decoupling**: Domain logic (scoring heuristics, setlist parsing, auto-download orchestration) must not depend on transport mechanisms.
2. **Extensibility**: Adding new backends (Headless, Docker, Mock) must require zero modifications to domain ranking or MCP tool schemas.
3. **Zero Breaking Changes**: Existing public MCP tools and singleton accessors must remain 100% backward compatible.
4. **Testability**: Unit tests must be fast (<1s), isolated, and runnable in offline CI environments.

## Considered Options

1. **Monolithic HTTP Client**: Retain all HTTP calls and desktop-specific logic directly inside `NicotineEngine`.
2. **Subclassing / Inheritance Hierarchy**: Base `NicotineEngine` subclassed into `DesktopNicotineEngine`, `HeadlessNicotineEngine`.
3. **Ports and Adapters (Hexagonal Architecture)**: Define a clean `SoulseekClientPort` protocol and pluggable adapters (`DesktopBridgeAdapter`, `HeadlessNicotineAdapter`, `MockSoulseekAdapter`).

## Decision Outcome

Chosen option: **Option 3 (Ports and Adapters / Hexagonal Architecture)**.

### Architecture Structure

- **Port (`src/nicotine_mcp/ports.py`)**: `SoulseekClientPort` (`Protocol` with `@runtime_checkable`) defining contracts for `search`, `enqueue_download`, `get_downloads_status`, `clear_downloads`, and `get_connection_status`.
- **Core Domain (`src/nicotine_mcp/engine.py` & `search_helper.py`)**: Pure application orchestrator and domain scoring algorithms. Accepts any `SoulseekClientPort` via dependency injection.
- **Driven Adapters (`src/nicotine_mcp/adapters/`)**:
  - `DesktopBridgeAdapter`: HTTP REST client for Nicotine+ desktop bridge plugin.
  - `HeadlessNicotineAdapter`: Modular foundation for direct embedded headless daemon operation.
  - `MockSoulseekAdapter`: In-memory implementation for offline testing.
- **Driving Adapters**:
  - MCP Server (`src/nicotine_mcp/server.py`): Exposes FastMCP tools.
  - CLI Entrypoint (`src/nicotine_mcp/__main__.py`): Supports `stdio`, `sse`, and `streamable-http`.

## Pros and Cons of the Selected Option

### Pros

- **Pluggable Backends**: Seamless switching between Desktop GUI, Headless Daemon, or Mock via `NICOTINE_BACKEND` env var.
- **Fast Test Execution**: Full test suite runs 74 tests in under 1 second with 93% test coverage.
- **Maintainability & Low Complexity**: Reduced McCabe cyclomatic complexity to $\le 8$ across all functions.
- **Flexible Transports**: Supports both local STDIO and local SSE for desktop AI agents.

### Cons

- Slightly increased number of files/modules, mitigated by standard factory patterns and clean separation of concerns.
