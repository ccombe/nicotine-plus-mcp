from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from nicotine_mcp.engine import NicotineEngine
from nicotine_mcp.exceptions import NicotineBridgeError
from nicotine_mcp.install_plugin import install_plugin


def test_engine_singleton_and_init() -> None:
    NicotineEngine.reset_instance()
    engine = NicotineEngine.get_instance()
    assert engine is not None
    assert engine._custom_bridge_url is None


@pytest.mark.asyncio
async def test_engine_get_connection_status_bridge_offline() -> None:
    engine = NicotineEngine(bridge_url="http://127.0.0.1:9999")
    status = await engine.get_connection_status()
    assert status.connected is False
    assert status.active_downloads_count == 0


def test_adapter_http_request_error() -> None:
    from nicotine_mcp.adapters import DesktopBridgeAdapter

    adapter = DesktopBridgeAdapter(base_url="http://127.0.0.1:9999")
    with pytest.raises(
        NicotineBridgeError, match="Unable to connect to Nicotine\\+ desktop client"
    ):
        adapter.raw_http_request("status", timeout=0.1)


def test_install_plugin_flow(tmp_path: Path) -> None:
    with (
        patch("nicotine_mcp.install_plugin.get_nicotine_plugins_dir", return_value=tmp_path),
    ):
        installed = install_plugin()
        assert installed.exists()
        assert (installed / "PLUGININFO").exists()
        assert (installed / "__init__.py").exists()


def test_install_plugin_missing_source(tmp_path: Path) -> None:
    with (
        patch("nicotine_mcp.install_plugin.get_nicotine_plugins_dir", return_value=tmp_path),
        patch("nicotine_mcp.install_plugin.Path.exists", return_value=False),
    ):
        with pytest.raises(FileNotFoundError, match="Bundled plugin not found"):
            install_plugin()


def test_get_nicotine_plugins_dir_platforms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nicotine_mcp.install_plugin import (
        get_nicotine_plugins_dir,
    )

    # 1. WSL detection
    monkeypatch.setattr("nicotine_mcp.install_plugin._is_wsl", lambda: True)
    monkeypatch.setattr(
        "nicotine_mcp.install_plugin._wsl_windows_plugins_dir",
        lambda: tmp_path / "wsl_nicotine_plugins",
    )
    wsl_dir = get_nicotine_plugins_dir()
    assert wsl_dir == tmp_path / "wsl_nicotine_plugins"

    # 2. Native Windows
    monkeypatch.setattr("nicotine_mcp.install_plugin._is_wsl", lambda: False)
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    win_dir = get_nicotine_plugins_dir()
    assert "nicotine" in str(win_dir)

    # 3. macOS
    monkeypatch.setattr("sys.platform", "darwin")
    mac_dir = get_nicotine_plugins_dir()
    assert "Application Support" in str(mac_dir)

    # 4. Linux with XDG_DATA_HOME
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    linux_dir = get_nicotine_plugins_dir()
    assert str(tmp_path / "xdg" / "nicotine" / "plugins") == str(linux_dir)

    # 5. Linux default ~/.local/share
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    linux_default = get_nicotine_plugins_dir()
    assert ".local/share/nicotine/plugins" in linux_default.as_posix()


def test_wsl_windows_plugins_dir_detection(tmp_path: Path) -> None:
    from nicotine_mcp.install_plugin import _wsl_windows_plugins_dir

    # Mock /mnt/c/Users structure
    users_dir = tmp_path / "Users"
    user1 = users_dir / "testuser"
    nicotine_plugins = user1 / "AppData" / "Roaming" / "nicotine" / "plugins"
    nicotine_plugins.mkdir(parents=True)

    with patch("nicotine_mcp.install_plugin.Path") as mock_path:

        def path_factory(p: str) -> Path:
            if p == "/mnt/c/Users":
                return users_dir
            return Path(p)

        mock_path.side_effect = path_factory
        detected = _wsl_windows_plugins_dir()
        assert detected is not None
        assert "testuser" in str(detected)


def test_engine_enqueue_download_raises_on_failure(fast_rate_limiter) -> None:
    """enqueue_download must raise NicotineBridgeError when bridge returns success=false."""
    import asyncio

    engine = NicotineEngine(rate_limiter=fast_rate_limiter)
    with patch.object(
        engine.adapter,
        "raw_http_request",
        return_value={"success": False, "message": "User is offline"},
    ):
        with pytest.raises(NicotineBridgeError, match="User is offline"):
            asyncio.run(
                engine.enqueue_download(user="offline_user", virtual_path="Music/Track.mp3")
            )


def test_search_and_rank_forwards_filter_params(fast_rate_limiter) -> None:
    """search_and_rank must include file_type, min_bitrate, free_slot_only in the POST body."""
    import asyncio

    engine = NicotineEngine(rate_limiter=fast_rate_limiter)
    captured: list[dict[str, Any]] = []

    def fake_http(
        endpoint: str, method: str = "GET", data: Any = None, timeout: float = 10.0
    ) -> list[Any] | dict[str, Any]:
        if endpoint == "search":
            captured.append(data or {})
            return []
        if endpoint == "status":
            return {"connected": True, "username": "me"}
        return {}

    with patch.object(engine.adapter, "raw_http_request", side_effect=fake_http):
        from nicotine_mcp.types import SearchFilter

        asyncio.run(
            engine.search_and_rank(
                query="test",
                filter_opts=SearchFilter(
                    preferred_format="mp3", min_bitrate=320, require_free_slot=True
                ),
                timeout_seconds=0.1,
            )
        )

    assert len(captured) == 1
    payload = captured[0]
    assert payload.get("file_type") == "mp3"
    assert payload.get("min_bitrate") == 320
    assert payload.get("free_slot_only") is True


def test_enable_plugin_in_config_flow(tmp_path: Path) -> None:
    from nicotine_mcp.install_plugin import (
        diagnose_bridge,
        enable_plugin_in_config,
        is_plugin_enabled_in_config,
    )

    cfg = tmp_path / "config"
    # Case 1: non-existent file
    assert enable_plugin_in_config(cfg) is False
    assert is_plugin_enabled_in_config(cfg) is False

    # Case 2: existing empty config
    cfg.write_text("[server]\nlogin = test\n", encoding="utf-8")
    assert is_plugin_enabled_in_config(cfg) is False
    assert enable_plugin_in_config(cfg) is True
    assert is_plugin_enabled_in_config(cfg) is True

    # Case 3: existing [plugins] section with other plugin
    cfg.write_text("[plugins]\nenable = False\nenabled = ['other_plugin']\n", encoding="utf-8")
    assert is_plugin_enabled_in_config(cfg) is False
    assert enable_plugin_in_config(cfg) is True
    assert is_plugin_enabled_in_config(cfg) is True
    content = cfg.read_text(encoding="utf-8")
    assert "enable = True" in content
    assert "nicotine_mcp_bridge" in content

    # Case 4: diagnose_bridge function
    diag = diagnose_bridge()
    assert "bridge_responding" in diag
    assert "recommendation" in diag
