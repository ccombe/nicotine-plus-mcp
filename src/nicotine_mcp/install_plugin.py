"""Install the Nicotine+ MCP Bridge plugin into the Nicotine+ plugins folder.

Supports three environments automatically — no manual configuration required:

- **Windows (native)**: copies to %APPDATA%\\nicotine\\plugins\\
- **WSL**: detects the Windows user and copies to /mnt/c/Users/<name>/AppData/Roaming/nicotine/plugins/
- **Linux / macOS**: copies to the XDG or Application Support path

After installation, enable the plugin in Nicotine+:
  Settings (⚙) → Plugins → "Nicotine+ MCP Bridge" → tick ✅ → Apply
"""

from __future__ import annotations

import ast
import os
import shutil
import sys
from pathlib import Path

from nicotine_mcp.adapters.bridge import DesktopBridgeAdapter
from nicotine_mcp.types import BridgeDiagnostics


def _is_wsl() -> bool:
    """Return True when running inside Windows Subsystem for Linux."""
    try:
        with open("/proc/version") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def _wsl_windows_plugins_dir(users_root: Path | None = None) -> Path | None:
    """Locate the Windows Nicotine+ plugins dir from inside WSL via /mnt/c/."""
    root = users_root if users_root is not None else Path("/mnt/c/Users")
    skip = {"Default", "Default User", "Public", "All Users", "desktop.ini"}
    try:
        if not root.is_dir():
            return None
        entries = sorted(root.iterdir())
    except OSError:
        return None

    valid_users: list[Path] = []
    for entry in entries:
        try:
            if entry.is_dir() and entry.name not in skip:
                valid_users.append(entry)
        except OSError:
            continue
    if not valid_users:
        return None

    for user_dir in valid_users:
        try:
            if (user_dir / "AppData" / "Roaming" / "nicotine").is_dir():
                return user_dir / "AppData" / "Roaming" / "nicotine" / "plugins"
        except OSError:
            continue

    return valid_users[0] / "AppData" / "Roaming" / "nicotine" / "plugins"


def _get_windows_plugins_dir(home: Path) -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata is not None and appdata != "":
        return Path(appdata) / "nicotine" / "plugins"
    return home / "AppData" / "Roaming" / "nicotine" / "plugins"


def _get_linux_plugins_dir(home: Path) -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data is not None and xdg_data != "":
        return Path(xdg_data) / "nicotine" / "plugins"
    return home / ".local" / "share" / "nicotine" / "plugins"


def get_nicotine_plugins_dir() -> Path:
    """Return the platform-appropriate Nicotine+ plugins directory."""
    if _is_wsl():
        wsl_path = _wsl_windows_plugins_dir()
        if wsl_path is not None:
            return wsl_path

    home = Path.home()
    if sys.platform == "win32":
        return _get_windows_plugins_dir(home)
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "nicotine" / "plugins"
    return _get_linux_plugins_dir(home)


def _resolve_existing_config(base_dir: Path) -> Path | None:
    nested = base_dir / "config" / "config"
    if nested.is_file():
        return nested
    flat = base_dir / "config"
    if flat.is_file():
        return flat
    if flat.is_dir():
        return nested
    return None


def get_nicotine_config_path() -> Path:
    """Return the platform-appropriate Nicotine+ configuration file path."""
    existing = _resolve_existing_config(get_nicotine_plugins_dir().parent)
    if existing is not None:
        return existing

    home = Path.home()
    if sys.platform == "win32":
        win_base = _get_windows_plugins_dir(home).parent
        return _resolve_existing_config(win_base) or (win_base / "config")
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "nicotine" / "config"
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config is not None and xdg_config != "":
        return Path(xdg_config) / "nicotine" / "config"
    return home / ".config" / "nicotine" / "config"


def _find_section_bounds(lines: list[str], section_name: str) -> tuple[int, int]:
    """Find start and end line indices for a given section name."""
    target = f"[{section_name.lower()}]"
    start_idx = next((i for i, ln in enumerate(lines) if ln.strip().lower() == target), -1)
    if start_idx == -1:
        return -1, -1

    end_idx = next(
        (i for i in range(start_idx + 1, len(lines)) if lines[i].strip().startswith("[")),
        len(lines),
    )
    return start_idx, end_idx


def _update_enabled_plugins_line(line_val: str) -> str:
    """Ensure nicotine_mcp_bridge is in the enabled list."""
    try:
        val_str = line_val.split("=", 1)[1].strip()
        current_list = ast.literal_eval(val_str)
        if isinstance(current_list, list) and "nicotine_mcp_bridge" not in current_list:
            current_list.append("nicotine_mcp_bridge")
            return f"enabled = {repr(current_list)}"
        return line_val
    except (ValueError, SyntaxError):
        return "enabled = ['nicotine_mcp_bridge']"


CONFIG_ENABLE_TRUE = "enable = True"
CONFIG_DEFAULT_ENABLED = "enabled = ['nicotine_mcp_bridge']"


def _inject_or_update_plugins_section(lines: list[str]) -> list[str]:
    """Ensure [plugins] section exists and has enable=True and nicotine_mcp_bridge enabled."""
    start, end = _find_section_bounds(lines, "plugins")
    if start == -1:
        lines.extend(["\n[plugins]", CONFIG_ENABLE_TRUE, CONFIG_DEFAULT_ENABLED])
        return lines

    found_enable = False
    found_enabled = False
    for i in range(start + 1, end):
        line = lines[i].strip()
        if line.startswith("enable") and not line.startswith("enabled"):
            lines[i] = CONFIG_ENABLE_TRUE
            found_enable = True
        elif line.startswith("enabled"):
            lines[i] = _update_enabled_plugins_line(lines[i])
            found_enabled = True

    if not found_enabled:
        lines.insert(start + 1, CONFIG_DEFAULT_ENABLED)
    if not found_enable:
        lines.insert(start + 1, CONFIG_ENABLE_TRUE)
    return lines


def enable_plugin_in_config(config_path: Path | None = None) -> bool:
    """Auto-enable nicotine_mcp_bridge in the Nicotine+ config file."""
    cfg_file = config_path if config_path is not None else get_nicotine_config_path()
    if not cfg_file.exists():
        return False

    try:
        content = cfg_file.read_text(encoding="utf-8")
        updated_lines = _inject_or_update_plugins_section(content.splitlines())
        cfg_file.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")
        return True
    except (OSError, ValueError, SyntaxError):
        return False


def is_plugin_enabled_in_config(config_path: Path | None = None) -> bool:
    """Return True if nicotine_mcp_bridge is enabled in the Nicotine+ config file."""
    cfg_file = config_path if config_path is not None else get_nicotine_config_path()
    if not cfg_file.exists():
        return False
    try:
        content = cfg_file.read_text(encoding="utf-8")
        if "[plugins]" not in content:
            return False
        for line in content.splitlines():
            if not line.strip().startswith("enabled"):
                continue
            val_str = line.split("=", 1)[1].strip()
            current_list = ast.literal_eval(val_str)
            return isinstance(current_list, list) and "nicotine_mcp_bridge" in current_list
        return False
    except (OSError, ValueError, SyntaxError):
        return False


def _build_diagnostic_recommendation(
    bridge_responding: bool,
    plugin_installed: bool,
    plugin_enabled: bool,
    plugins_dir: Path,
    status_data: dict[str, object],
) -> str:
    if not bridge_responding:
        if not plugin_installed:
            return (
                f"⚠️ Bridge plugin is NOT installed in {plugins_dir}. "
                f"Run 'nicotine-mcp install-plugin' to install it automatically."
            )
        if not plugin_enabled:
            return (
                f"⚠️ Bridge plugin is installed in {plugins_dir}, but not active in config. "
                f"Enable 'Nicotine+ MCP Bridge' in Nicotine+ Preferences -> Plugins, or run 'nicotine-mcp install-plugin'."
            )
        return (
            "⚠️ Bridge plugin is installed and enabled, but not responding on port 8088. "
            "Please ensure the Nicotine+ desktop client is open, or restart Nicotine+ to activate the plugin."
        )

    slsk_online = bool(status_data.get("connected", status_data.get("is_online", True)))
    if not slsk_online:
        return (
            "⚠️ Bridge is responding, but Nicotine+ is currently offline from the Soulseek server. "
            "Click 'Connect' inside Nicotine+."
        )
    active_dl = status_data.get("active_downloads_count", status_data.get("queue_length", 0))
    return (
        f"✅ Bridge is online and connected to Soulseek "
        f"(user: {status_data.get('username') or 'unknown'}, active downloads: {active_dl})"
    )


def diagnose_bridge() -> BridgeDiagnostics:
    """Run diagnostic checks on the Nicotine+ bridge setup."""
    plugins_dir = get_nicotine_plugins_dir()
    plugin_installed = (plugins_dir / "nicotine_mcp_bridge").is_dir()
    config_path = get_nicotine_config_path()
    plugin_enabled = is_plugin_enabled_in_config(config_path)

    status_data = DesktopBridgeAdapter().probe_bridge(timeout=1.5)
    bridge_responding = bool(status_data)
    recommendation = _build_diagnostic_recommendation(
        bridge_responding=bridge_responding,
        plugin_installed=plugin_installed,
        plugin_enabled=plugin_enabled,
        plugins_dir=plugins_dir,
        status_data=status_data,
    )

    return {
        "bridge_responding": bridge_responding,
        "plugin_installed": plugin_installed,
        "plugin_enabled": plugin_enabled,
        "plugins_dir": str(plugins_dir),
        "config_path": str(config_path),
        "status_data": status_data,
        "recommendation": recommendation,
    }


def install_plugin() -> Path:
    """Copy the bridge plugin to the Nicotine+ plugins directory and auto-enable it."""
    target_plugins_dir = get_nicotine_plugins_dir()
    target_plugin_dir = target_plugins_dir / "nicotine_mcp_bridge"

    pkg_dir = Path(__file__).resolve().parent.parent
    src_plugin_dir = pkg_dir / "nicotine_plugin" / "nicotine_mcp_bridge"

    if not src_plugin_dir.exists():
        raise FileNotFoundError(
            f"Bundled plugin not found at: {src_plugin_dir}\nPlease reinstall nicotine-plus-mcp."
        )

    env = "WSL" if _is_wsl() else sys.platform
    print(f"🔍 Detected environment: {env}")
    print(f"📂 Installing Nicotine+ MCP Bridge plugin to:\n   {target_plugin_dir}")

    target_plugins_dir.mkdir(parents=True, exist_ok=True)
    if target_plugin_dir.exists():
        shutil.rmtree(target_plugin_dir)

    shutil.copytree(src_plugin_dir, target_plugin_dir)

    cfg_file = get_nicotine_config_path()
    if enable_plugin_in_config(cfg_file):
        print(f"✅ Plugin automatically enabled in config: {cfg_file}")
    print("✅ Plugin files installed successfully!")
    print("The bridge will automatically listen on port 8088 for MCP clients.")
    return target_plugin_dir


def main() -> None:
    install_plugin()


if __name__ == "__main__":
    main()
