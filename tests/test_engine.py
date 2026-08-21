from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from nicotine_mcp.engine import (
    NicotineEngine,
    _detect_system_nicotine_folders,
    _map_transfer_status,
)
from nicotine_mcp.types import TransferStatusEnum


def test_map_transfer_status_values() -> None:
    assert _map_transfer_status("Finished") == TransferStatusEnum.FINISHED
    assert _map_transfer_status("completed") == TransferStatusEnum.FINISHED
    assert _map_transfer_status("Getting status") == TransferStatusEnum.GETTING_STATUS
    assert _map_transfer_status("Connecting") == TransferStatusEnum.CONNECTING
    assert _map_transfer_status("Transferring") == TransferStatusEnum.DOWNLOADING
    assert _map_transfer_status("Downloading") == TransferStatusEnum.DOWNLOADING
    assert _map_transfer_status("Cancelled") == TransferStatusEnum.ABORTED
    assert _map_transfer_status("Aborted") == TransferStatusEnum.ABORTED
    assert _map_transfer_status("Connection timeout") == TransferStatusEnum.FAILED
    assert _map_transfer_status("User logged off") == TransferStatusEnum.FAILED
    assert _map_transfer_status("Queued, position 3") == TransferStatusEnum.QUEUED


def test_detect_system_nicotine_folders_macos(tmp_path: Path) -> None:
    mac_app_support = tmp_path / "Library" / "Application Support" / "nicotine"
    mac_app_support.mkdir(parents=True, exist_ok=True)
    (mac_app_support / "config").write_text("[server]\n")

    with (
        patch("sys.platform", "darwin"),
        patch("nicotine_mcp.engine.Path.home", return_value=tmp_path),
    ):
        cfg, data = _detect_system_nicotine_folders()
        assert "Library/Application Support/nicotine" in cfg.replace("\\", "/")


def test_engine_login_callbacks() -> None:
    engine = NicotineEngine(username="test_user", password="test_password")

    # Test successful login event
    engine._on_server_login(SimpleNamespace(success=True))
    assert engine._is_connected
    assert engine._login_error is None

    # Test login failure event
    engine._on_server_login(SimpleNamespace(success=False, reason="Invalid login"))
    assert not engine._is_connected
    assert engine._login_error == "Invalid login"

    # Test disconnect event
    engine._on_server_disconnect(SimpleNamespace())
    assert not engine._is_connected

    # Test invalid password event
    engine._on_invalid_password()
    assert engine._login_error == "Invalid password for user"

    # Test invalid username event
    engine._on_invalid_username()
    assert engine._login_error == "Invalid username"


def test_engine_search_response_callback() -> None:
    engine = NicotineEngine()
    results = []

    def listener(item):
        results.append(item)

    token = 999
    engine._search_listeners[token].append(listener)

    # Simulated incoming Soulseek message
    msg = SimpleNamespace(
        token=token,
        username="peer1",
        freeulslots=True,
        ulspeed=250000,
        inqueue=0,
        list=[
            ("Music/Artist - Track.mp3", 10000000, (320, False, 44100, 16), 240),
        ],
    )

    engine._on_file_search_response(msg)

    assert len(results) == 1
    assert results[0].user == "peer1"
    assert results[0].filename == "Artist - Track.mp3"
    assert results[0].bitrate_kbps == 320
    assert results[0].has_free_slot is True
    assert results[0].queue_position == 0
