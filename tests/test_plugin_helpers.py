"""Unit tests for the vendored bridge plugin's module-level helpers and runtime behavior.

The plugin normally runs inside Nicotine+; conftest.py installs minimal
pynicotine stubs so these pure functions and plugin methods can be imported and tested directly.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from nicotine_mcp.adapters.bridge import _PLUGIN_STATUS_MAP
from nicotine_mcp.types import SearchResultItem
from nicotine_plugin import nicotine_mcp_bridge as plugin

TransferStatus = plugin.TransferStatus
UserStatus = plugin.UserStatus


# ── C2: GUI fallback rows satisfy SearchResultItem ──────────────────────────


def _gui_row(
    user: str = "peer1",
    vpath: str = "/music/artist/song.mp3",
    size: int = 5_000_000,
    ext: str = "mp3",
    bitrate: int | None = 320,
    free_slot: bool = True,
    queue: int = 0,
    speed: int = 1_000_000,
) -> list[Any]:
    return [user, vpath, size, ext, bitrate, free_slot, queue, speed]


def test_gui_search_row_satisfies_search_result_item() -> None:
    """Contract: every row the parser emits must validate as a SearchResultItem."""
    parsed = plugin._parse_gui_search_row(_gui_row())
    assert parsed is not None
    item = SearchResultItem(**parsed)
    assert item.folder == "\\music\\artist"
    assert item.filename == "song.mp3"


def test_gui_search_row_queued_peer_gets_queue_position() -> None:
    parsed = plugin._parse_gui_search_row(_gui_row(free_slot=False, queue=4))
    assert parsed is not None
    assert SearchResultItem(**parsed).queue_position == 4


def test_gui_search_row_garbage_returns_none() -> None:
    assert plugin._parse_gui_search_row([None, None, "x", [], object(), (), {}, 1]) is None


# ── File attribute parsing across 4-tuple, 5-tuple, and object shapes ───────


def test_parse_search_response_items_4tuple_and_5tuple() -> None:
    attrs_obj = SimpleNamespace(bitrate=320, vbr=False, length=240, sample_rate=44100, bit_depth=16)
    msg_5tuple = SimpleNamespace(
        username="dj_peer",
        freeulslots=True,
        ulspeed=500_000,
        inqueue=0,
        list=[(1, "Music/Album/01 Song.flac", 25_000_000, "flac", attrs_obj)],
    )
    items5 = plugin._parse_search_response_items(msg_5tuple, "dj_peer")
    assert len(items5) == 1
    assert items5[0]["filename"] == "01 Song.flac"
    assert items5[0]["bitrate_kbps"] == 320
    assert items5[0]["sample_rate_hz"] == 44100
    assert items5[0]["queue_position"] == 0

    msg_4tuple = SimpleNamespace(
        search_username="peer_4",
        freeulslots=False,
        ulspeed=120_000,
        inqueue=3,
        list=[("Music/Track.mp3", 8_000_000, (256, True, 48000, 24), 180)],
    )
    user4 = plugin._extract_search_user(msg_4tuple)
    assert user4 == "peer_4"
    items4 = plugin._parse_search_response_items(msg_4tuple, user4)
    assert len(items4) == 1
    assert items4[0]["bitrate_kbps"] == 256
    assert items4[0]["is_vbr"] is True
    assert items4[0]["queue_position"] == 3

    # Object-style fileinfo and invalid tuple length
    obj_file = SimpleNamespace(path=" single_file.mp3", size=1234)
    msg_obj = SimpleNamespace(
        username="u",
        freeulslots=False,
        ulspeed=0,
        inqueue=0,
        list=[obj_file, (1, 2)],
    )
    items_obj = plugin._parse_search_response_items(msg_obj, "u")
    assert len(items_obj) == 1
    assert items_obj[0]["queue_position"] == 1


# ── C5: transfer status vocabulary ──────────────────────────────────────────


def _emitted_statuses() -> set[str]:
    members = {
        name: getattr(TransferStatus, name)
        for name in dir(TransferStatus)
        if not name.startswith("_")
    }
    return {plugin._determine_transfer_status(raw, "") for raw in members.values()}


def test_status_vocabularies_stay_in_sync() -> None:
    """Contract: every status the plugin can emit has a key in the adapter map."""
    emitted = {s.lower() for s in _emitted_statuses()}
    unmapped = emitted - set(_PLUGIN_STATUS_MAP)
    assert not unmapped, f"Plugin emits statuses missing from _PLUGIN_STATUS_MAP: {unmapped}"


def test_determine_transfer_status_known_members_map() -> None:
    assert plugin._determine_transfer_status(TransferStatus.TRANSFERRING, "") == "DOWNLOADING"
    assert plugin._determine_transfer_status(TransferStatus.DOWNLOADING, "") == "DOWNLOADING"
    assert plugin._determine_transfer_status(TransferStatus.WAITING, "") == "WAITING"
    assert plugin._determine_transfer_status(TransferStatus.ESTABLISHING, "") == "ESTABLISHING"
    assert plugin._determine_transfer_status(TransferStatus.FILTERED, "") == "FILTERED"


def test_build_status_mapping_tolerates_nicotine_33_transfer_status() -> None:
    """Nicotine+ 3.3+ defines TRANSFERRING instead of DOWNLOADING on TransferStatus."""

    class ModernTransferStatus:
        QUEUED = "Queued"
        GETTING_STATUS = "Getting status"
        TRANSFERRING = "Transferring"
        PAUSED = "Paused"
        CANCELLED = "Cancelled"
        FILTERED = "Filtered"
        FINISHED = "Finished"
        USER_LOGGED_OFF = "User logged off"
        CONNECTION_CLOSED = "Connection closed"
        CONNECTION_TIMEOUT = "Connection timeout"
        DOWNLOAD_FOLDER_ERROR = "Download folder error"
        LOCAL_FILE_ERROR = "Local file error"

    mapping = plugin._build_status_mapping(ModernTransferStatus)
    assert mapping[ModernTransferStatus.TRANSFERRING] == "DOWNLOADING"
    assert mapping[ModernTransferStatus.QUEUED] == "QUEUED"
    assert mapping[ModernTransferStatus.FINISHED] == "FINISHED"
    assert mapping[ModernTransferStatus.FILTERED] == "FILTERED"


def test_determine_transfer_status_unknown_is_not_queued() -> None:
    class NovelStatus:
        pass

    assert plugin._determine_transfer_status(NovelStatus(), "") == "UNKNOWN"


def test_determine_transfer_status_reason_indicators_force_failed() -> None:
    assert plugin._determine_transfer_status(TransferStatus.FINISHED, "File not shared") == "FAILED"
    assert (
        plugin._determine_transfer_status(TransferStatus.QUEUED, "User denied request") == "FAILED"
    )


# ── C5: transfer parsing ────────────────────────────────────────────────────


class _FakeTransfer:
    def __init__(self, **kwargs: Any) -> None:
        defaults: dict[str, Any] = {
            "status": TransferStatus.DOWNLOADING,
            "reason": "",
            "percent": 50.0,
            "current_byte_offset": 500,
            "speed": 100_000,
            "queue_position": 0,
            "filename": "/music/song.mp3",
            "virtual_path": "",
            "username": "peer1",
            "real_path": "/downloads/song.mp3",
            "size": 1000,
            "error": None,
        }
        defaults.update(kwargs)
        for key, value in defaults.items():
            setattr(self, key, value)


def test_parse_transfer_item_full_payload() -> None:
    t = _FakeTransfer(virtual_path="Music/song.mp3")
    item = plugin._parse_transfer_item(t)
    assert item["id"] == "peer1:Music/song.mp3"
    assert item["user"] == "peer1"
    assert item["destination_path"] == "/downloads/song.mp3"
    assert item["progress_percent"] == 50.0
    assert item["size_bytes"] == 1000
    assert item["error_message"] is None


def test_parse_transfer_item_error_reason_surfaces() -> None:
    t = _FakeTransfer(status=TransferStatus.REJECTED, reason="File is not shared")
    item = plugin._parse_transfer_item(t)
    assert item["status"] == "FAILED"
    assert item["error_message"] == "File is not shared"


# ── C5: transfers-list extraction across pynicotine layout variants ────────


def test_extract_transfers_list_shapes() -> None:
    a, b = object(), object()

    core_dict = MagicMock()
    core_dict.transfers.downloads = {"x": a, "y": b}
    assert plugin._extract_transfers_list(core_dict) == [a, b]

    core_list = MagicMock()
    core_list.transfers.downloads = [a]
    assert plugin._extract_transfers_list(core_list) == [a]

    core_nested = MagicMock()
    del core_nested.transfers
    core_nested.downloads.transfers = [b]
    assert plugin._extract_transfers_list(core_nested) == [b]

    assert plugin._extract_transfers_list(None) == []
    core_empty = MagicMock()
    del core_empty.transfers
    del core_empty.downloads
    assert plugin._extract_transfers_list(core_empty) == []


# ── C5: HTTP routing table & live server ────────────────────────────────────


def test_handle_bridge_post_routes() -> None:
    fake = MagicMock()
    fake.perform_search.return_value = [{"user": "u"}]
    fake.enqueue_download.return_value = {"success": True}

    code, data = plugin._handle_bridge_post(fake, "/search", {"query": "test", "timeout": 6.0})
    assert code == 200 and data == [{"user": "u"}]

    code, data = plugin._handle_bridge_post(fake, "/download", {"user": "u", "virtual_path": "p"})
    assert code == 200 and data == {"success": True}

    fake.clear_finished_downloads.return_value = 2
    code, data = plugin._handle_bridge_post(fake, "/clear_finished", {})
    assert code == 200 and data == {"success": True, "cleared_count": 2}

    fake.cancel_download.return_value = {
        "success": True,
        "transfer_id": "peer:Music/Song.mp3",
        "message": "Cancelled",
    }
    code, data = plugin._handle_bridge_post(fake, "/cancel", {"transfer_id": "peer:Music/Song.mp3"})
    assert code == 200 and isinstance(data, dict) and data["success"] is True

    code, data = plugin._handle_bridge_post(fake, "/nope", {})
    assert code == 404


def test_cancel_download_removes_matching_transfer(
    plugin_instance: plugin.Plugin, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The stub's invoke_main_thread is a no-op; call directly to observe the effect.
    monkeypatch.setattr(plugin, "events", SimpleNamespace())
    transfer = _FakeTransfer(status=TransferStatus.DOWNLOADING)
    abort = MagicMock()
    clear = MagicMock()
    fake_downloads = SimpleNamespace(
        transfers={"peerMusic/Song.mp3": transfer}, abort_downloads=abort, clear_downloads=clear
    )
    plugin_instance.core.downloads = fake_downloads  # ty: ignore[invalid-assignment]

    res = plugin_instance.cancel_download("peer:Music/Song.mp3")
    assert res["success"] is True
    abort.assert_called_once_with({transfer: None})
    clear.assert_called_once_with(downloads=[transfer])

    missing = plugin_instance.cancel_download("peer:Missing.mp3")
    assert missing["success"] is False
    invalid = plugin_instance.cancel_download("no-separator")
    assert invalid["success"] is False


# ── C3: bind host defaults to loopback ──────────────────────────────────────


@pytest.fixture
def plugin_instance(monkeypatch: pytest.MonkeyPatch) -> plugin.Plugin:
    monkeypatch.delenv("NICOTINE_BRIDGE_HOST", raising=False)
    instance = plugin.Plugin(MagicMock())
    instance.core = MagicMock()
    instance.config = MagicMock()
    instance.config.sections = {
        "server": {"login": "dj_test", "server": ("server.slsknet.org", 2242)},
        "transfers": {"downloaddir": "/downloads"},
    }
    return instance


@pytest.mark.parametrize(
    ("env_host", "expected_host"),
    [
        (None, "127.0.0.1"),
        ("192.168.1.10", "192.168.1.10"),
    ],
)
def test_bridge_bind_host(
    plugin_instance: plugin.Plugin,
    monkeypatch: pytest.MonkeyPatch,
    env_host: str | None,
    expected_host: str,
) -> None:
    if env_host is None:
        monkeypatch.delenv("NICOTINE_BRIDGE_HOST", raising=False)
    else:
        monkeypatch.setenv("NICOTINE_BRIDGE_HOST", env_host)

    recorded: list[tuple[str, int]] = []

    class FakeHTTPServer:
        def __init__(self, addr: tuple[str, int], handler: type) -> None:
            recorded.append(addr)

        @staticmethod
        def serve_forever() -> None:
            return None

    monkeypatch.setattr(plugin, "HTTPServer", FakeHTTPServer)
    monkeypatch.setattr(plugin.threading, "Thread", lambda **kw: MagicMock())
    plugin_instance._start_server()
    assert recorded == [(expected_host, 8088)]


# ── Plugin runtime methods: zero-CPU idle, early settle, downloads, HTTP ────


def test_plugin_search_response_short_circuits_when_idle(
    plugin_instance: plugin.Plugin,
) -> None:
    """When no MCP search is active, _on_file_search_response returns immediately."""
    msg = MagicMock()
    plugin_instance._on_file_search_response(msg)
    # _extract_search_user was never even reached because _search_listeners is empty
    assert not msg.username.called


def test_plugin_perform_search_early_settle(
    plugin_instance: plugin.Plugin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """perform_search exits early once enough free-slot results arrive instead of waiting full 6s."""
    monkeypatch.setattr(plugin, "EARLY_SETTLE_FREE_SLOTS", 2)
    monkeypatch.setattr(plugin, "EARLY_SETTLE_WINDOW_SECONDS", 0.05)
    plugin_instance.core.users.statuses = {"peer1": UserStatus.ONLINE}

    def trigger_search(*args: Any, **kwargs: Any) -> None:
        msg = SimpleNamespace(
            username="peer1",
            freeulslots=True,
            ulspeed=500_000,
            inqueue=0,
            list=[
                ("Music/Track1.mp3", 5_000_000, (320, False, 44100, 16), 200),
                ("Music/Track2.mp3", 5_000_000, (320, False, 44100, 16), 200),
            ],
        )
        threading.Timer(0.02, lambda: plugin_instance._on_file_search_response(msg)).start()

    monkeypatch.setattr(plugin.events, "invoke_main_thread", trigger_search)

    start = time.monotonic()
    results = plugin_instance.perform_search("Track", timeout=5.0)
    elapsed = time.monotonic() - start

    assert len(results) == 2
    assert elapsed < 1.0  # Settled early, well under the 5.0s timeout


def test_plugin_status_downloads_enqueue_and_clear(plugin_instance: plugin.Plugin) -> None:
    plugin_instance.core.users.login_status = UserStatus.ONLINE
    plugin_instance.core.users.statuses = {
        "online_peer": UserStatus.ONLINE,
        "offline_peer": UserStatus.OFFLINE,
    }
    t_dl = _FakeTransfer(status=TransferStatus.DOWNLOADING)
    t_fin = _FakeTransfer(status=TransferStatus.FINISHED)
    plugin_instance.core.transfers.downloads = [t_dl, t_fin]
    plugin_instance.core.downloads.transfers = {"a": t_dl, "b": t_fin}

    status = plugin_instance.get_status()
    assert status["connected"] is True
    assert status["username"] == "dj_test"
    assert status["active_downloads_count"] == 1

    ok_res = plugin_instance.enqueue_download("online_peer", "Music/Song.mp3", 1000)
    assert ok_res["success"] is True

    off_res = plugin_instance.enqueue_download("offline_peer", "Music/Song.mp3", 1000)
    assert off_res["success"] is False

    cleared = plugin_instance.clear_finished_downloads()
    assert cleared == 1

    # Lifecycle start/stop and GUI search fallback coverage
    plugin_instance.init()
    plugin_instance.disable()
    assert plugin_instance._server is None

    fake_row = ["dj_gui", "Music/Folder/GuiSong.mp3", 4_000_000, "mp3", 320, True, 0, 250_000]
    fake_tab = SimpleNamespace(model=[fake_row])
    fake_window = SimpleNamespace(search=SimpleNamespace(searches={"tab1": fake_tab}))
    fake_gtk_mod = SimpleNamespace(application=SimpleNamespace(window=fake_window))
    import sys

    sys.modules["pynicotine.gtkgui"] = SimpleNamespace()  # ty: ignore[invalid-assignment]
    sys.modules["pynicotine.gtkgui.application"] = fake_gtk_mod  # ty: ignore[invalid-assignment]
    try:
        gui_items = plugin_instance.get_gui_search_results()
        assert len(gui_items) == 1
        assert gui_items[0]["filename"] == "GuiSong.mp3"
    finally:
        sys.modules.pop("pynicotine.gtkgui.application", None)
        sys.modules.pop("pynicotine.gtkgui", None)


def test_plugin_live_http_handler_roundtrip(
    plugin_instance: plugin.Plugin,
) -> None:
    """Start the ThreadingHTTPServer on an ephemeral port and test GET and POST handlers."""
    plugin_instance.core.users.login_status = UserStatus.ONLINE
    plugin_instance.core.transfers.downloads = []
    handler_cls = plugin._create_bridge_request_handler(plugin_instance)
    httpd = plugin.HTTPServer(("127.0.0.1", 0), handler_cls)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=2.0) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["connected"] is True

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/clear_finished",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            assert resp.status == 200
            post_data = json.loads(resp.read().decode("utf-8"))
            assert post_data["success"] is True
    finally:
        httpd.shutdown()
        httpd.server_close()
