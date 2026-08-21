"""Unit and lifecycle tests for NicotineEngine async search, download queueing, and status retrieval."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from nicotine_mcp.engine import NicotineEngine
from nicotine_mcp.types import TransferStatusEnum
from pynicotine.core import Core
from pynicotine.transfers import TransferStatus


@pytest.mark.asyncio
async def test_engine_singleton_and_init(tmp_path: Path) -> None:
    with (
        patch("nicotine_mcp.engine.config") as mock_config,
        patch.object(Core, "start"),
        patch.object(Core, "init_components"),
    ):
        mock_config.get_user_folders.return_value = (str(tmp_path), str(tmp_path))
        mock_config.sections = {
            "server": {"login": "env_user", "passw": "env_pass", "server": ("slsknet.org", 2242)},
            "transfers": {
                "downloaddir": str(tmp_path / "downloads"),
                "incompletedir": str(tmp_path / "incomplete"),
                "shared": [],
            },
            "searches": {},
        }
        engine = NicotineEngine.get_instance()
        assert engine is not None


@pytest.mark.asyncio
async def test_engine_ensure_connected_success() -> None:
    engine = NicotineEngine(username="user", password="password")
    engine._is_connected = True
    # Should return immediately without error
    await engine.ensure_connected()


@pytest.mark.asyncio
async def test_engine_ensure_connected_missing_creds(tmp_path: Path) -> None:
    engine = NicotineEngine(download_dir=str(tmp_path))
    engine._is_connected = False
    with (
        patch("nicotine_mcp.engine.config") as mock_config,
        patch.object(Core, "start"),
        patch.object(Core, "init_components"),
    ):
        mock_config.get_user_folders.return_value = (str(tmp_path), str(tmp_path))
        mock_config.sections = {
            "server": {"login": "", "passw": ""},
            "transfers": {
                "downloaddir": str(tmp_path),
                "incompletedir": str(tmp_path),
                "shared": [],
            },
            "searches": {},
        }
        with pytest.raises(ValueError, match="Soulseek credentials are not configured"):
            await engine.ensure_connected()


@pytest.mark.asyncio
async def test_engine_enqueue_download(tmp_path: Path) -> None:
    engine = NicotineEngine(download_dir=str(tmp_path))
    mock_downloads = MagicMock()
    with (
        patch.object(Core, "start"),
        patch.object(Core, "init_components"),
        patch("nicotine_mcp.engine.core.downloads", mock_downloads, create=True),
    ):
        transfer_id = engine.enqueue_download(
            user="uploader",
            virtual_path="Music/Track.mp3",
            size_bytes=5000000,
            bitrate=320,
        )
        assert transfer_id == "uploader:Music/Track.mp3"
        mock_downloads.enqueue_download.assert_called_once()


@pytest.mark.asyncio
async def test_engine_get_downloads_status_and_clear(tmp_path: Path) -> None:
    engine = NicotineEngine(download_dir=str(tmp_path))
    mock_transfer = SimpleNamespace(
        username="uploader",
        virtual_path="Music/Track.mp3",
        size=10000000,
        current_byte_offset=5000000,
        speed=250000,
        queue_position=0,
        status="Transferring",
        folder_path=str(tmp_path),
    )
    mock_finished_transfer = SimpleNamespace(
        username="uploader",
        virtual_path="Music/Track2.mp3",
        size=5000000,
        current_byte_offset=5000000,
        speed=0,
        queue_position=0,
        status=TransferStatus.FINISHED,
        folder_path=str(tmp_path),
    )
    mock_downloads = SimpleNamespace(
        transfers={"t1": mock_transfer, "t2": mock_finished_transfer},
        clear_downloads=MagicMock(),
    )
    with (
        patch.object(Core, "start"),
        patch.object(Core, "init_components"),
        patch("nicotine_mcp.engine.core.downloads", mock_downloads, create=True),
    ):
        statuses = engine.get_downloads_status()
        assert len(statuses) == 2
        assert statuses[0].user == "uploader"
        assert statuses[0].status == TransferStatusEnum.DOWNLOADING
        assert statuses[0].progress_percent == 50.0

        cleared = engine.clear_downloads(clear_finished_only=True)
        assert cleared == 1
        mock_downloads.clear_downloads.assert_called_once()


@pytest.mark.asyncio
async def test_engine_get_connection_status(tmp_path: Path) -> None:
    engine = NicotineEngine(username="user1", download_dir=str(tmp_path))
    engine._is_connected = True
    mock_downloads = SimpleNamespace(transfers={})
    with (
        patch("nicotine_mcp.engine.config") as mock_config,
        patch.object(Core, "start"),
        patch.object(Core, "init_components"),
        patch("nicotine_mcp.engine.core.downloads", mock_downloads, create=True),
    ):
        mock_config.get_user_folders.return_value = (str(tmp_path), str(tmp_path))
        mock_config.sections = {
            "server": {"login": "user1", "passw": "pass1", "server": ("server.slsknet.org", 2242)},
            "transfers": {
                "downloaddir": str(tmp_path),
                "incompletedir": str(tmp_path),
                "shared": [],
            },
            "searches": {},
        }
        status = engine.get_connection_status()
        assert status.connected is True
        assert status.username == "user1"
        assert status.server_address == "server.slsknet.org:2242"
