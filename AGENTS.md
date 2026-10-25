# AGENTS.md

## Invariants

- **Quality gates**: Pass all `[tool.poe.tasks]` checks in [`pyproject.toml`](pyproject.toml) (`lint`, `test`) before committing.
- **Typing & control flow**: Annotate all `src/` signatures with narrow types (`TypedDict`, `Protocol`, `Sequence`, `Mapping`) and flatten conditionals with guard clauses.
- **Zero-idle bridge**: Keep `Plugin.file_search_response` short-circuited when no search token is active so background Soulseek traffic costs zero CPU.
- **PRs & releases**: Branch off `master` using Conventional Commits, bump `__version__` in [`src/nicotine_mcp/__init__.py`](src/nicotine_mcp/__init__.py), add a matching `## [x.y.z] - YYYY-MM-DD` entry to [`CHANGELOG.md`](CHANGELOG.md), and open a Pull Request.

## Context Pointers

- **Domain vocabulary & hexagonal boundaries**: Read [`CONTEXT.md`](CONTEXT.md) and [`docs/adr/0001-ports-and-adapters-architecture.md`](docs/adr/0001-ports-and-adapters-architecture.md) when changing ports, adapters, candidate scoring, or transfer state models.
- **Search lexicon & DJ tracklist rules**: Read [`src/nicotine_mcp/lexicon.toml`](src/nicotine_mcp/lexicon.toml) and [`src/nicotine_mcp/config.py`](src/nicotine_mcp/config.py) when modifying extensions, stop-words, or setlist noise patterns; keep tracklist sanitization in [`src/nicotine_mcp/tracklist.py`](src/nicotine_mcp/tracklist.py) and candidate scoring in [`src/nicotine_mcp/search_helper.py`](src/nicotine_mcp/search_helper.py).
- **CRAP, complexity & type-coverage gates**: Read [`scripts/check_quality.py`](scripts/check_quality.py) and [`pyproject.toml`](pyproject.toml) when diagnosing gate failures or coverage thresholds.
- **CLI entrypoints, plugin packaging & releases**: Read [`pyproject.toml`](pyproject.toml), [`scripts/build_binary.py`](scripts/build_binary.py), and [`.github/workflows/release.yml`](.github/workflows/release.yml) when changing CLI commands, packaging `nicotine_mcp_bridge.zip`, or modifying release artifacts.
