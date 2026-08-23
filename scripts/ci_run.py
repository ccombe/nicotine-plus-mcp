#!/usr/bin/env python3
"""CI/CD orchestration script for linting, type-checking, audits, and testing.

Running through a dedicated runner keeps GitHub Actions workflow YAMLs clean
and compliant with static analysis / SonarQube quality gates.
"""

from __future__ import annotations

import subprocess
import sys


def run_command(cmd: list[str]) -> None:
    print(f"==> Running: {' '.join(cmd)}")
    res = subprocess.run(cmd)
    if res.returncode != 0:
        sys.exit(res.returncode)


def sync() -> None:
    run_command(["uv", "sync", "--locked", "--all-groups"])
    run_command(["uv", "lock", "--check"])


def lint() -> None:
    run_command(
        ["uv", "run", "--locked", "ruff", "check", "src/nicotine_mcp", "src/nicotine_plugin", "tests"]
    )
    run_command(
        [
            "uv",
            "run",
            "--locked",
            "ruff",
            "format",
            "--check",
            "src/nicotine_mcp",
            "src/nicotine_plugin",
            "tests",
        ]
    )
    run_command(["uv", "run", "--locked", "ty", "check", "src/nicotine_mcp", "tests"])
    run_command(["uv", "run", "--locked", "pip-audit"])


def test() -> None:
    run_command(["uv", "run", "--locked", "pytest"])


def build() -> None:
    run_command([sys.executable, "scripts/build_binary.py"])
    run_command(["uv", "build"])


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: ci_run.py [sync|lint|test|build|all]")
        sys.exit(1)

    target = sys.argv[1]
    if target == "sync":
        sync()
    elif target == "lint":
        lint()
    elif target == "test":
        test()
    elif target == "build":
        build()
    elif target == "all":
        sync()
        lint()
        test()
        build()
    elif target == "release":
        sync()
        test()
        build()
    else:
        print(f"Unknown target: {target}")
        sys.exit(1)


if __name__ == "__main__":
    main()
