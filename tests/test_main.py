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
