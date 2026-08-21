"""Unit tests for the CLI entrypoint."""

from unittest.mock import patch

import pytest

from nicotine_mcp.__main__ import main


def test_main_cli_stdio_invocation() -> None:
    with patch("nicotine_mcp.__main__.server.run") as mock_server_run:
        main()
        mock_server_run.assert_called_once_with(transport="stdio")


def test_main_cli_keyboard_interrupt() -> None:
    with (
        patch("nicotine_mcp.__main__.server.run", side_effect=KeyboardInterrupt),
        pytest.raises(SystemExit) as exc,
    ):
        main()
    assert exc.value.code == 0
