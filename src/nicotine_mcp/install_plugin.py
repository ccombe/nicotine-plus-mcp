"""Install the Nicotine+ MCP Bridge plugin into the Nicotine+ plugins folder.

Supports three environments automatically — no manual configuration required:

- **Windows (native)**: copies to %APPDATA%\\nicotine\\plugins\\
- **WSL**: detects the Windows user and copies to /mnt/c/Users/<name>/AppData/Roaming/nicotine/plugins/
- **Linux / macOS**: copies to the XDG or Application Support path

After installation, enable the plugin in Nicotine+:
  Settings (⚙) → Plugins → "Nicotine+ MCP Bridge" → tick ✅ → Apply
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def _is_wsl() -> bool:
    """Return True when running inside Windows Subsystem for Linux."""
    try:
        with open("/proc/version") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def _wsl_windows_plugins_dir() -> Path | None:
    """Locate the Windows Nicotine+ plugins dir from inside WSL via /mnt/c/."""
    # Try every non-default user dir under /mnt/c/Users/
    users_root = Path("/mnt/c/Users")
    if not users_root.is_dir():
        return None
    skip = {"Default", "Default User", "Public", "All Users", "desktop.ini"}
    for user_dir in sorted(users_root.iterdir()):
        if user_dir.name in skip or not user_dir.is_dir():
            continue
        candidate = user_dir / "AppData" / "Roaming" / "nicotine" / "plugins"
        # Prefer a dir that already has a nicotine data folder
        nicotine_data = user_dir / "AppData" / "Roaming" / "nicotine"
        if nicotine_data.is_dir():
            return candidate
    # Fallback: first non-skipped user dir
    for user_dir in sorted(users_root.iterdir()):
        if user_dir.name in skip or not user_dir.is_dir():
            continue
        return user_dir / "AppData" / "Roaming" / "nicotine" / "plugins"
    return None


def get_nicotine_plugins_dir() -> Path:
    """Return the platform-appropriate Nicotine+ plugins directory."""
    # WSL — install into the Windows host's Nicotine+ folder
    if _is_wsl():
        wsl_path = _wsl_windows_plugins_dir()
        if wsl_path:
            return wsl_path
        # Fall through to Linux path if /mnt/c is not available

    home = Path.home()

    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "nicotine" / "plugins"
        return home / "AppData" / "Roaming" / "nicotine" / "plugins"

    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "nicotine" / "plugins"

    # Linux — XDG_DATA_HOME or ~/.local/share
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        return Path(xdg_data) / "nicotine" / "plugins"
    return home / ".local" / "share" / "nicotine" / "plugins"


def install_plugin() -> Path:
    """Copy the bridge plugin to the Nicotine+ plugins directory.

    Prints clear messaging about what is being installed and where.
    Returns the installed plugin directory path.
    """
    target_plugins_dir = get_nicotine_plugins_dir()
    target_plugin_dir = target_plugins_dir / "nicotine_mcp_bridge"

    # Locate the bundled plugin source (shipped inside this package)
    pkg_dir = Path(__file__).resolve().parent.parent
    src_plugin_dir = pkg_dir / "nicotine_plugin" / "nicotine_mcp_bridge"

    if not src_plugin_dir.exists():
        raise FileNotFoundError(
            f"Bundled plugin not found at: {src_plugin_dir}\n"
            "Please reinstall nicotine-plus-mcp."
        )

    env = "WSL" if _is_wsl() else sys.platform
    print(f"🔍 Detected environment: {env}")
    print(f"📂 Installing Nicotine+ MCP Bridge plugin to:\n   {target_plugin_dir}")

    target_plugins_dir.mkdir(parents=True, exist_ok=True)
    if target_plugin_dir.exists():
        shutil.rmtree(target_plugin_dir)

    shutil.copytree(src_plugin_dir, target_plugin_dir)

    print("✅ Plugin installed successfully!")
    print()
    print("Next step — enable the plugin in Nicotine+:")
    print("  1. Open Nicotine+ on your desktop")
    print("  2. Go to Settings (⚙) → Plugins")
    print("  3. Find 'Nicotine+ MCP Bridge' and tick the checkbox ✅")
    print("  4. Click Apply")
    print()
    print("The bridge will start listening on port 8088. Your MCP client")
    print("will connect to it automatically.")
    return target_plugin_dir


def main() -> None:
    install_plugin()


if __name__ == "__main__":
    main()
