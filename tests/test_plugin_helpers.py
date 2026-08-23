"""Unit tests for the vendored bridge plugin's module-level helpers.

The plugin normally runs inside Nicotine+; conftest.py installs minimal
pynicotine stubs so these pure functions can be imported and tested directly.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from nicotine_mcp.adapters.bridge import _PLUGIN_STATUS_MAP
from nicotine_mcp.types import SearchResultItem


def _load_plugin_module() -> Any:
    path = (
        Path(__file__).parent.parent
        / "src"
        / "nicotine_plugin"
        / "nicotine_mcp_bridge"
        / "__init__.py"
    )
    spec = importlib.util.spec_from_file_location("nicotine_mcp_bridge", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plugin = _load_plugin_module()
TransferStatus = plugin.TransferStatus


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
    """Contract: every row the parser emits must validate as a SearchResultItem.

    This pins the wire shape to the model shape — the missing required
    `folder` field used to silently kill the entire GUI fallback tier.
    """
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


# ── C5: transfer status vocabulary ──────────────────────────────────────────


def _emitted_statuses() -> set[str]:
    members = {
        name: getattr(TransferStatus, name)
        for name in dir(TransferStatus)
        if not name.startswith("_")
    }
    return {plugin._determine_transfer_status(raw, "") for raw in members.values()}


def test_status_vocabularies_stay_in_sync() -> None:
    """Contract: every status the plugin can emit has a key in the adapter map.

    The adapter lowercases wire statuses before lookup (bridge.py), so compare
    case-insensitively. Without this test the two hand-synced vocabularies can
    drift apart silently.
    """
    emitted = {s.lower() for s in _emitted_statuses()}
    unmapped = emitted - set(_PLUGIN_STATUS_MAP)
    assert not unmapped, f"Plugin emits statuses missing from _PLUGIN_STATUS_MAP: {unmapped}"


def test_determine_transfer_status_known_members_map() -> None:
    assert plugin._determine_transfer_status(TransferStatus.DOWNLOADING, "") == "DOWNLOADING"
    assert plugin._determine_transfer_status(TransferStatus.WAITING, "") == "WAITING"
    assert plugin._determine_transfer_status(TransferStatus.ESTABLISHING, "") == "ESTABLISHING"


def test_determine_transfer_status_unknown_is_not_queued() -> None:
    """Unknown pynicotine statuses surface as UNKNOWN, never masquerade as QUEUED."""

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


# ── C5: HTTP routing table ──────────────────────────────────────────────────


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

    code, data = plugin._handle_bridge_post(fake, "/nope", {})
    assert code == 404


# ── C3: bind host defaults to loopback ──────────────────────────────────────


@pytest.fixture
def plugin_instance(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.delenv("NICOTINE_BRIDGE_HOST", raising=False)
    instance = plugin.Plugin(MagicMock())
    instance.core = MagicMock()
    return instance


@pytest.mark.parametrize(
    ("env_host", "expected_host"),
    [
        (None, "127.0.0.1"),  # default: loopback, never a wide unauthenticated bind
        ("192.168.1.10", "192.168.1.10"),  # explicit opt-in for remote binds
    ],
)
def test_bridge_bind_host(
    plugin_instance: Any, monkeypatch: pytest.MonkeyPatch, env_host: str | None, expected_host: str
) -> None:
    if env_host is None:
        monkeypatch.delenv("NICOTINE_BRIDGE_HOST", raising=False)
    else:
        monkeypatch.setenv("NICOTINE_BRIDGE_HOST", env_host)

    recorded: list[tuple[str, int]] = []

    class FakeHTTPServer:
        def __init__(self, addr: tuple[str, int], handler: type) -> None:
            recorded.append(addr)

        def serve_forever(self) -> None:
            return None

    monkeypatch.setattr(plugin, "HTTPServer", FakeHTTPServer)
    monkeypatch.setattr(plugin.threading, "Thread", lambda **kw: MagicMock())
    plugin_instance._start_server()
    assert recorded == [(expected_host, 8088)]
