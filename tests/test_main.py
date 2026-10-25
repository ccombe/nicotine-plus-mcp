"""Unit tests for the CLI entrypoint and cross-platform plugin installer."""

from pathlib import Path
from unittest.mock import patch

import pytest

from nicotine_mcp.__main__ import main
from nicotine_mcp.adapters.bridge import (
    _get_wsl_gateway_ip,
    _parse_route_line,
    get_candidate_bridge_urls,
)
from nicotine_mcp.install_plugin import (
    _build_diagnostic_recommendation,
    _resolve_existing_config,
    _wsl_windows_plugins_dir,
    get_nicotine_config_path,
    get_nicotine_plugins_dir,
)


def test_main_cli_stdio_invocation() -> None:
    with patch("nicotine_mcp.__main__.server.run") as mock_server_run:
        main([])
        mock_server_run.assert_called_once_with(transport="stdio")


def test_main_cli_keyboard_interrupt() -> None:
    with (
        patch("nicotine_mcp.__main__.server.run", side_effect=KeyboardInterrupt),
        pytest.raises(SystemExit) as exc,
    ):
        main([])
    assert exc.value.code == 0


def test_main_cli_sse_flags() -> None:
    with patch("nicotine_mcp.__main__.server.run") as mock_server_run:
        main(["--transport", "sse", "--host", "0.0.0.0", "--port", "9090"])
        mock_server_run.assert_called_once_with(
            transport="sse",
            host="0.0.0.0",
            port=9090,
        )


def test_main_cli_env_var_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NICOTINE_MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("NICOTINE_MCP_PORT", "8123")
    with patch("nicotine_mcp.__main__.server.run") as mock_server_run:
        main([])
        mock_server_run.assert_called_once_with(
            transport="streamable-http",
            host="127.0.0.1",
            port=8123,
            stateless_http=True,
            json_response=True,
        )


def test_main_cli_install_plugin_subcommand() -> None:
    with patch("nicotine_mcp.__main__.install_plugin") as mock_install:
        main(["install-plugin"])
        mock_install.assert_called_once()


def test_main_cli_doctor_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    with patch(
        "nicotine_mcp.__main__.diagnose_bridge",
        return_value={
            "bridge_responding": True,
            "plugin_installed": True,
            "plugin_enabled": True,
            "plugins_dir": "/mock/plugins",
            "config_path": "/mock/config",
            "recommendation": "All good",
        },
    ):
        main(["doctor"])
        out = capsys.readouterr().out
        assert "Nicotine+ MCP Bridge Diagnostics" in out
        assert "Bridge Responding: ✅ YES" in out


def test_main_cli_snippet_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    main(["snippet", "--client", "cursor"])
    data = __import__("json").loads(capsys.readouterr().out)
    assert data["mcpServers"]["nicotine-plus"]["args"] == ["--transport", "stdio"]

    main(["snippet", "--client", "claude"])
    claude_data = __import__("json").loads(capsys.readouterr().out)
    assert claude_data["mcpServers"]["nicotine-plus"]["args"] == []


def test_wsl_windows_plugins_dir_resolution(tmp_path: Path) -> None:
    assert _wsl_windows_plugins_dir(tmp_path / "missing") is None
    assert _wsl_windows_plugins_dir(tmp_path) is None

    (tmp_path / "Public").mkdir()
    alice = tmp_path / "alice"
    alice.mkdir()
    assert (
        _wsl_windows_plugins_dir(tmp_path) == alice / "AppData" / "Roaming" / "nicotine" / "plugins"
    )

    bob_nicotine = tmp_path / "bob" / "AppData" / "Roaming" / "nicotine"
    bob_nicotine.mkdir(parents=True)
    assert _wsl_windows_plugins_dir(tmp_path) == bob_nicotine / "plugins"


def test_cross_platform_plugins_and_config_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("nicotine_mcp.install_plugin._is_wsl", lambda: False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    # Linux with and without XDG
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert get_nicotine_plugins_dir() == tmp_path / ".local" / "share" / "nicotine" / "plugins"
    assert get_nicotine_config_path() == tmp_path / ".config" / "nicotine" / "config"

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg_data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg_cfg"))
    assert get_nicotine_plugins_dir() == tmp_path / "xdg_data" / "nicotine" / "plugins"
    assert get_nicotine_config_path() == tmp_path / "xdg_cfg" / "nicotine" / "config"

    # macOS
    monkeypatch.setattr("sys.platform", "darwin")
    assert (
        get_nicotine_plugins_dir()
        == tmp_path / "Library" / "Application Support" / "nicotine" / "plugins"
    )
    assert (
        get_nicotine_config_path()
        == tmp_path / "Library" / "Application Support" / "nicotine" / "config"
    )

    # Windows
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.delenv("APPDATA", raising=False)
    assert get_nicotine_plugins_dir() == tmp_path / "AppData" / "Roaming" / "nicotine" / "plugins"
    assert get_nicotine_config_path() == tmp_path / "AppData" / "Roaming" / "nicotine" / "config"

    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert get_nicotine_plugins_dir() == tmp_path / "Roaming" / "nicotine" / "plugins"


def test_resolve_existing_config_variants(tmp_path: Path) -> None:
    assert _resolve_existing_config(tmp_path) is None

    flat = tmp_path / "config"
    flat.write_text("x", encoding="utf-8")
    assert _resolve_existing_config(tmp_path) == flat
    flat.unlink()

    flat.mkdir()
    assert _resolve_existing_config(tmp_path) == flat / "config"

    nested = flat / "config"
    nested.write_text("y", encoding="utf-8")
    assert _resolve_existing_config(tmp_path) == nested


def test_build_diagnostic_recommendation_branches(tmp_path: Path) -> None:
    assert "NOT installed" in _build_diagnostic_recommendation(False, False, False, tmp_path, {})
    assert "not active in config" in _build_diagnostic_recommendation(
        False, True, False, tmp_path, {}
    )
    assert "not responding on port 8088" in _build_diagnostic_recommendation(
        False, True, True, tmp_path, {}
    )
    assert "currently offline" in _build_diagnostic_recommendation(
        True, True, True, tmp_path, {"connected": False}
    )
    assert "online and connected" in _build_diagnostic_recommendation(
        True, True, True, tmp_path, {"connected": True, "username": "dj"}
    )


def test_bridge_wsl_route_and_candidate_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _parse_route_line("Iface Destination Gateway") is None
    assert _parse_route_line("eth0 00000000 019015AC 0003") == "172.21.144.1"

    monkeypatch.setenv("NICOTINE_BRIDGE_URL", "http://127.0.0.1:9999")
    assert get_candidate_bridge_urls() == ["http://127.0.0.1:9999"]

    monkeypatch.delenv("NICOTINE_BRIDGE_URL", raising=False)
    monkeypatch.setattr("os.path.exists", lambda _p: True)
    monkeypatch.setattr("nicotine_mcp.adapters.bridge._get_wsl_gateway_ip", lambda: "172.21.144.1")
    urls = get_candidate_bridge_urls()
    assert urls[0] == "http://172.21.144.1:8088"
    assert isinstance(_get_wsl_gateway_ip(), (str, type(None)))
