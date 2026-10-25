#!/usr/bin/env python3
"""Builds a standalone, single-file executable for nicotine-plus-mcp using PyInstaller."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
PLUGIN_SRC = SRC_DIR / "nicotine_plugin" / "nicotine_mcp_bridge"
PLUGIN_ZIP = SRC_DIR / "nicotine_plugin" / "nicotine_mcp_bridge.zip"
DIST_DIR = ROOT_DIR / "dist"
BUILD_DIR = ROOT_DIR / "build"


def package_plugin_zip() -> None:
    """Ensure the plugin zip archive is freshly built before packaging."""
    import zipfile

    print(f"📦 Packaging bridge plugin archive to {PLUGIN_ZIP}...")
    PLUGIN_ZIP.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(PLUGIN_ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for f in PLUGIN_SRC.rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts and not f.name.endswith(".pyc"):
                arcname = Path("nicotine_mcp_bridge") / f.relative_to(PLUGIN_SRC)
                z.write(f, arcname)
    print(f"✅ Bridge plugin zip created ({PLUGIN_ZIP.stat().st_size} bytes)")


def build_standalone_binary() -> Path:
    """Run PyInstaller to create the standalone single-file binary."""
    package_plugin_zip()

    bin_name = "nicotine-mcp.exe" if sys.platform == "win32" else "nicotine-mcp"
    entrypoint = SRC_DIR / "nicotine_mcp" / "__main__.py"

    # Define data files to bundle inside the binary
    # Format for PyInstaller: <source_path><os.pathsep><destination_dir>
    data_sep = ";" if sys.platform == "win32" else ":"
    add_data_args = [
        f"--add-data={PLUGIN_ZIP}{data_sep}nicotine_plugin",
        f"--add-data={PLUGIN_SRC}{data_sep}nicotine_plugin/nicotine_mcp_bridge",
        f"--add-data={SRC_DIR / 'nicotine_mcp' / 'lexicon.toml'}{data_sep}nicotine_mcp",
    ]

    if shutil.which("uv"):
        pyinstaller_cmd = ["uv", "run", "--locked", "pyinstaller"]
    else:
        pyinstaller_cmd = [sys.executable, "-m", "PyInstaller"]

    cmd = [
        *pyinstaller_cmd,
        "--name=nicotine-mcp",
        "--onefile",
        "--clean",
        "--noconfirm",
        f"--paths={SRC_DIR}",
        *add_data_args,
        "--hidden-import=mcp",
        "--hidden-import=mcp.server",
        "--hidden-import=mcp.server.stdio",
        "--hidden-import=mcp.server.sse",
        "--hidden-import=pydantic",
        str(entrypoint),
    ]

    print(f"🔨 Running PyInstaller command:\n   {' '.join(cmd)}")
    subprocess.run(cmd, cwd=ROOT_DIR, check=True)

    binary_path = DIST_DIR / bin_name
    if not binary_path.exists():
        raise FileNotFoundError(f"Expected built binary not found at {binary_path}")

    print("\n🎉 Standalone binary built successfully:")
    print(f"   Path: {binary_path}")
    print(f"   Size: {binary_path.stat().st_size / (1024 * 1024):.2f} MB")
    return binary_path


if __name__ == "__main__":
    build_standalone_binary()
