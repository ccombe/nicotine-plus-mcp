"""Unit tests for the CLI entrypoint."""

from unittest.mock import patch

import pytest

from nicotine_mcp.__main__ import main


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
    out = capsys.readouterr().out
    assert "mcpServers" in out
    assert "cursor" not in out or "nicotine-plus" in out
