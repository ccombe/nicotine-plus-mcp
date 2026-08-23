# Instructions for AI Agents Working on This Repository

## 🛠️ Development & Tooling Standards

- **Package Manager**: Use `uv` for all environment management, dependency resolution, and running commands (`uv run <cmd>`, `uv add <pkg>`).
- **Code Formatting & Linting**: Use `ruff`. Always run:

  ```bash
  uv run ruff check src/nicotine_mcp tests
  uv run ruff format --check src/nicotine_mcp tests
  ```

- **Type Safety**: Use `ty` for strict static type checking:

  ```bash
  uv run ty check src/nicotine_mcp tests
  ```

- **Testing**: Always run `uv run pytest` before submitting changes.
- **Dependency & Security Review**: Run `uv run pip-audit` and `uv lock --check`.

---

## 🚀 Automated Release & PR Process

This repository features **mandatory branch & Pull Request workflows** and **automated release publishing**:

1. **Mandatory Pull Requests (No Direct Pushes to `master`)**:
   - **Never push directly to `master`**.
   - Always create a dedicated branch (e.g. `feat/...` or `fix/...`), verify all tests & builds locally, and open a Pull Request.
   - All CI checks (linting, types, security audit, standalone binary build, and cross-platform matrix tests) must pass on the PR before merging.

2. **Version Bumping in PRs**:
   - Whenever you prepare a Pull Request or make substantive changes, bump the version according to Semantic Versioning (`patch` for bug fixes/small improvements, `minor` for new features, `major` for breaking changes):
     - In [`src/nicotine_mcp/__init__.py`](file:///home/chris/projects/nicotine-plus-mcp/src/nicotine_mcp/__init__.py): `__version__ = "x.y.z"`
   - This is the single source of truth: `pyproject.toml` reads the version dynamically from it via Hatch.

3. **Automated Publishing on Merge**:
   - When the PR is merged into `master`, the `.github/workflows/release.yml` GitHub Actions workflow will automatically:
     - Detect the new version number in `src/nicotine_mcp/__init__.py`.
     - Create and push the corresponding git tag (e.g. `vx.y.z`).
     - Build the distribution wheels, source archives, and standalone executable binaries.
     - Publish a GitHub Release with auto-generated release notes and changelogs.
