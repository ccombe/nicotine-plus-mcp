# AGENTS.md

## Invariants

- **Quality gates**: Pass `blood check`, `blood lint`, `blood test`, `blood build -o dist/nicotine-mcp`, `python3 -m py_compile plugin/nicotine_mcp_bridge/__init__.py`, `python3 -m unittest discover -s plugin/tests`, `ruff check plugin`, and `ruff format --check plugin` before committing.
- **Blood conventions**: Annotate exported items/fields `pub` and internal helpers/fields `priv`. Use `//`/`///` comments only (no `/* */`), one statement per line, no trailing `;`, no `let mut`, and never call `str.clear()` in pure code. Keep `service SoulseekClient` effects explicit via `needs { ... }` and `fails { ... }`.
- **Zero-idle bridge & asset parity**: Keep `Plugin._on_file_search_response` short-circuited when `_search_listeners` is empty so background Soulseek traffic costs zero CPU. Whenever [`plugin/nicotine_mcp_bridge/`](plugin/nicotine_mcp_bridge/) changes, regenerate or update [`src/plugin_assets.blood`](src/plugin_assets.blood) so the parity test in [`src/install_plugin_tests.blood`](src/install_plugin_tests.blood) stays green.
- **PRs & releases**: Branch off `master` using Conventional Commits, bump `version` in [`package.blood`](package.blood) and `VERSION` in [`src/types.blood`](src/types.blood), add a matching `## [x.y.z] - YYYY-MM-DD` entry to [`CHANGELOG.md`](CHANGELOG.md), and open a Pull Request.

## Context Pointers

- **Domain vocabulary & hexagonal boundaries**: Read [`CONTEXT.md`](CONTEXT.md), [`docs/adr/0001-ports-and-adapters-architecture.md`](docs/adr/0001-ports-and-adapters-architecture.md), and [`docs/adr/0002-blood-language-migration.md`](docs/adr/0002-blood-language-migration.md) when changing `service SoulseekClient`, adapters (`bridge.blood`, `mock.blood`), scoring, or transfer state models.
- **Search lexicon & DJ tracklist rules**: Read [`lexicon.toml`](lexicon.toml) and [`src/lexicon.blood`](src/lexicon.blood) when modifying extensions, stop-words, or setlist noise patterns; keep tracklist sanitization in [`src/tracklist.blood`](src/tracklist.blood) and candidate scoring in [`src/scoring.blood`](src/scoring.blood).
- **MCP server & transports**: Read [`src/server.blood`](src/server.blood) and [`src/main.blood`](src/main.blood) when modifying tools, `ToolAnnotations`, schemas, CLI flags, or `stdio`/`streamable-http`/`sse` transports.
- **Bridge plugin & embedded assets**: Read [`plugin/nicotine_mcp_bridge/__init__.py`](plugin/nicotine_mcp_bridge/__init__.py), [`plugin/tests/`](plugin/tests/), [`plugin/ruff.toml`](plugin/ruff.toml), [`src/plugin_assets.blood`](src/plugin_assets.blood), and [`src/install_plugin.blood`](src/install_plugin.blood) when changing the Nicotine+ Python bridge plugin or installer diagnostics.
