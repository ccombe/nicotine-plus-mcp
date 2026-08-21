"""Unit tests for Pydantic models, default values, and type serializations."""

import json

from nicotine_mcp.types import (
    AutoDownloadSelection,
    ConnectionStatus,
    DownloadStatusItem,
    SearchFilter,
    SearchResultItem,
    TransferStatusEnum,
)


def test_search_filter_defaults() -> None:
    filter_obj = SearchFilter()
    assert filter_obj.min_bitrate == 320
    assert filter_obj.max_bitrate is None
    assert filter_obj.preferred_format is None
    assert filter_obj.require_free_slot is False


def test_search_result_item_serialization() -> None:
    item = SearchResultItem(
        user="test_user",
        virtual_path="Music/Track.mp3",
        filename="Track.mp3",
        folder="Music",
        size_bytes=10485760,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=500000,
        score=1250.0,
    )
    data = json.loads(item.model_dump_json())
    assert data["user"] == "test_user"
    assert data["bitrate_kbps"] == 320
    assert data["has_free_slot"] is True
    assert data["score"] == 1250.0


def test_download_status_item_properties() -> None:
    status = DownloadStatusItem(
        id="user:path",
        user="user",
        filename="song.flac",
        virtual_path="path",
        destination_path="/downloads/song.flac",
        size_bytes=20000000,
        current_bytes=10000000,
        progress_percent=50.0,
        speed_bps=1000000,
        queue_position=0,
        status=TransferStatusEnum.DOWNLOADING,
    )
    assert status.status == TransferStatusEnum.DOWNLOADING
    assert status.progress_percent == 50.0


def test_auto_download_selection_model() -> None:
    item = SearchResultItem(
        user="music_lover",
        virtual_path="Music/Around the World.mp3",
        filename="Around the World.mp3",
        folder="Music",
        size_bytes=10000000,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=100000,
    )
    selection = AutoDownloadSelection(
        query="Daft Punk",
        matched=True,
        selected_file=item,
        selection_reason="Found 320kbps MP3 with free upload slot",
        download_enqueued=True,
    )
    assert selection.matched is True
    assert selection.selected_file is not None
    assert selection.selected_file.user == "music_lover"
    assert selection.selected_file.bitrate_kbps == 320
    assert selection.download_enqueued is True


def test_connection_status_model() -> None:
    conn = ConnectionStatus(
        connected=True,
        username="myuser",
        server_address="server.slsknet.org:2242",
        download_folder="/home/user/Downloads",
        active_downloads_count=2,
        queued_downloads_count=5,
    )
    assert conn.connected is True
    assert conn.username == "myuser"
    assert conn.active_downloads_count == 2
