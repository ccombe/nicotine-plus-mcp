"""Unit tests for the Nicotine+ bridge plugin's helpers and runtime behavior.

The plugin normally runs inside Nicotine+. When pynicotine is absent, this module
puts plugin/tests/_stubs on sys.path so the plugin can be imported and tested with
Python stdlib unittest only (zero third-party test dependencies).
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

_TESTS_DIR = Path(__file__).resolve().parent
_PLUGIN_ROOT = _TESTS_DIR.parent
_STUBS_DIR = _TESTS_DIR / "_stubs"
_REPO_ROOT = _PLUGIN_ROOT.parent

if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

try:
    import pynicotine.events  # noqa: F401
except ImportError:
    sys.path.insert(0, str(_STUBS_DIR))

import nicotine_mcp_bridge as plugin  # noqa: E402

TransferStatus = plugin.TransferStatus
UserStatus = plugin.UserStatus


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


def _emitted_statuses() -> set[str]:
    members = {
        name: getattr(TransferStatus, name)
        for name in dir(TransferStatus)
        if not name.startswith("_")
    }
    return {plugin._determine_transfer_status(raw, "") for raw in members.values()}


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


def _make_plugin_instance() -> plugin.Plugin:
    instance = plugin.Plugin(MagicMock())
    instance.core = MagicMock()
    instance.config = MagicMock()
    instance.config.sections = {
        "server": {"login": "dj_test", "server": ("server.slsknet.org", 2242)},
        "transfers": {"downloaddir": "/downloads"},
    }
    return instance


class TestSearchParsing(unittest.TestCase):
    def test_gui_search_row_satisfies_blood_wire_contract(self) -> None:
        """Contract: every row the parser emits satisfies parse_search_item_cursor."""
        parsed = plugin._parse_gui_search_row(_gui_row())
        self.assertIsNotNone(parsed)
        assert parsed is not None

        for key in ("user", "virtual_path", "filename", "folder", "extension"):
            self.assertIn(key, parsed)
            self.assertIsInstance(parsed[key], str)
        self.assertIn("size_bytes", parsed)
        self.assertIsInstance(parsed["size_bytes"], int)
        self.assertNotIsInstance(parsed["size_bytes"], bool)

        self.assertEqual(parsed["folder"], "\\music\\artist")
        self.assertEqual(parsed["filename"], "song.mp3")
        self.assertEqual(parsed["bitrate_kbps"], 320)
        self.assertIs(parsed["has_free_slot"], True)
        self.assertEqual(parsed["queue_position"], 0)
        self.assertEqual(parsed["upload_speed_bps"], 1_000_000)

    def test_gui_search_row_queued_peer_gets_queue_position(self) -> None:
        parsed = plugin._parse_gui_search_row(_gui_row(free_slot=False, queue=4))
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["queue_position"], 4)
        self.assertIs(parsed["has_free_slot"], False)

    def test_gui_search_row_garbage_returns_none(self) -> None:
        self.assertIsNone(plugin._parse_gui_search_row([None, None, "x", [], object(), (), {}, 1]))

    def test_parse_search_response_items_4tuple_and_5tuple(self) -> None:
        attrs_obj = SimpleNamespace(
            bitrate=320, vbr=False, length=240, sample_rate=44100, bit_depth=16
        )
        msg_5tuple = SimpleNamespace(
            username="dj_peer",
            freeulslots=True,
            ulspeed=500_000,
            inqueue=0,
            list=[(1, "Music/Album/01 Song.flac", 25_000_000, "flac", attrs_obj)],
        )
        items5 = plugin._parse_search_response_items(msg_5tuple, "dj_peer")
        self.assertEqual(len(items5), 1)
        self.assertEqual(items5[0]["filename"], "01 Song.flac")
        self.assertEqual(items5[0]["bitrate_kbps"], 320)
        self.assertEqual(items5[0]["sample_rate_hz"], 44100)
        self.assertEqual(items5[0]["queue_position"], 0)

        msg_4tuple = SimpleNamespace(
            search_username="peer_4",
            freeulslots=False,
            ulspeed=120_000,
            inqueue=3,
            list=[("Music/Track.mp3", 8_000_000, (256, True, 48000, 24), 180)],
        )
        user4 = plugin._extract_search_user(msg_4tuple)
        self.assertEqual(user4, "peer_4")
        items4 = plugin._parse_search_response_items(msg_4tuple, user4)
        self.assertEqual(len(items4), 1)
        self.assertEqual(items4[0]["bitrate_kbps"], 256)
        self.assertIs(items4[0]["is_vbr"], True)
        self.assertEqual(items4[0]["queue_position"], 3)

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
        self.assertEqual(len(items_obj), 1)
        self.assertEqual(items_obj[0]["queue_position"], 1)


class TestTransferStatusAndParsing(unittest.TestCase):
    def test_status_vocabularies_stay_in_sync(self) -> None:
        """Contract: every status the plugin emits is mapped in src/types.blood."""
        types_blood = (_REPO_ROOT / "src" / "types.blood").read_text(encoding="utf-8")
        start = types_blood.index("pub fn TransferStatus.from_plugin_wire")
        end = types_blood.index("_ => .Unknown", start)
        blood_statuses = set(re.findall(r'"([^"]+)"', types_blood[start:end]))
        self.assertIn("downloading", blood_statuses)
        self.assertIn("queued", blood_statuses)

        emitted = {s.lower() for s in _emitted_statuses()}
        unmapped = emitted - blood_statuses
        self.assertEqual(
            unmapped,
            set(),
            f"Plugin emits statuses missing from TransferStatus.from_plugin_wire: {unmapped}",
        )

    def test_determine_transfer_status_known_members_map(self) -> None:
        self.assertEqual(
            plugin._determine_transfer_status(TransferStatus.TRANSFERRING, ""), "DOWNLOADING"
        )
        self.assertEqual(
            plugin._determine_transfer_status(TransferStatus.DOWNLOADING, ""), "DOWNLOADING"
        )
        self.assertEqual(plugin._determine_transfer_status(TransferStatus.WAITING, ""), "WAITING")
        self.assertEqual(
            plugin._determine_transfer_status(TransferStatus.ESTABLISHING, ""), "ESTABLISHING"
        )
        self.assertEqual(plugin._determine_transfer_status(TransferStatus.FILTERED, ""), "FILTERED")

    def test_build_status_mapping_tolerates_nicotine_33_transfer_status(self) -> None:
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
        self.assertEqual(mapping[ModernTransferStatus.TRANSFERRING], "DOWNLOADING")
        self.assertEqual(mapping[ModernTransferStatus.QUEUED], "QUEUED")
        self.assertEqual(mapping[ModernTransferStatus.FINISHED], "FINISHED")
        self.assertEqual(mapping[ModernTransferStatus.FILTERED], "FILTERED")

    def test_determine_transfer_status_unknown_is_not_queued(self) -> None:
        class NovelStatus:
            pass

        self.assertEqual(plugin._determine_transfer_status(NovelStatus(), ""), "UNKNOWN")

    def test_determine_transfer_status_reason_indicators_force_failed(self) -> None:
        self.assertEqual(
            plugin._determine_transfer_status(TransferStatus.FINISHED, "File not shared"), "FAILED"
        )
        self.assertEqual(
            plugin._determine_transfer_status(TransferStatus.QUEUED, "User denied request"),
            "FAILED",
        )

    def test_parse_transfer_item_full_payload(self) -> None:
        transfer = _FakeTransfer(virtual_path="Music/song.mp3")
        item = plugin._parse_transfer_item(transfer)
        self.assertEqual(item["id"], "peer1:Music/song.mp3")
        self.assertEqual(item["user"], "peer1")
        self.assertEqual(item["destination_path"], "/downloads/song.mp3")
        self.assertEqual(item["progress_percent"], 50.0)
        self.assertEqual(item["size_bytes"], 1000)
        self.assertIsNone(item["error_message"])

    def test_parse_transfer_item_error_reason_surfaces(self) -> None:
        transfer = _FakeTransfer(status=TransferStatus.REJECTED, reason="File is not shared")
        item = plugin._parse_transfer_item(transfer)
        self.assertEqual(item["status"], "FAILED")
        self.assertEqual(item["error_message"], "File is not shared")

    def test_extract_transfers_list_shapes(self) -> None:
        a, b = object(), object()

        core_dict = MagicMock()
        core_dict.transfers.downloads = {"x": a, "y": b}
        self.assertEqual(plugin._extract_transfers_list(core_dict), [a, b])

        core_nested_dict = MagicMock()
        core_nested_dict.transfers.downloads = {"peer1": {"a.mp3": a}, "peer2": {"b.mp3": b}}
        self.assertEqual(plugin._extract_transfers_list(core_nested_dict), [a, b])

        core_list = MagicMock()
        core_list.transfers.downloads = [a]
        self.assertEqual(plugin._extract_transfers_list(core_list), [a])

        core_nested = MagicMock()
        del core_nested.transfers
        core_nested.downloads.transfers = [b]
        self.assertEqual(plugin._extract_transfers_list(core_nested), [b])

        self.assertEqual(plugin._extract_transfers_list(None), [])
        core_empty = MagicMock()
        del core_empty.transfers
        del core_empty.downloads
        self.assertEqual(plugin._extract_transfers_list(core_empty), [])


class TestPluginRuntime(unittest.TestCase):
    def test_handle_bridge_post_routes(self) -> None:
        fake = MagicMock()
        fake.perform_search.return_value = [{"user": "u"}]
        fake.enqueue_download.return_value = {"success": True}

        code, data = plugin._handle_bridge_post(fake, "/search", {"query": "test", "timeout": 6.0})
        self.assertEqual(code, 200)
        self.assertEqual(data, [{"user": "u"}])

        code, data = plugin._handle_bridge_post(
            fake, "/download", {"user": "u", "virtual_path": "p"}
        )
        self.assertEqual(code, 200)
        self.assertEqual(data, {"success": True})

        fake.clear_finished_downloads.return_value = 2
        code, data = plugin._handle_bridge_post(fake, "/clear_finished", {})
        self.assertEqual(code, 200)
        self.assertEqual(data, {"success": True, "cleared_count": 2})

        fake.cancel_download.return_value = {
            "success": True,
            "transfer_id": "peer:Music/Song.mp3",
            "message": "Cancelled",
        }
        code, data = plugin._handle_bridge_post(
            fake, "/cancel", {"transfer_id": "peer:Music/Song.mp3"}
        )
        self.assertEqual(code, 200)
        self.assertIsInstance(data, dict)
        assert isinstance(data, dict)
        self.assertIs(data["success"], True)

        code, _ = plugin._handle_bridge_post(fake, "/nope", {})
        self.assertEqual(code, 404)

    def test_cancel_download_removes_matching_transfer(self) -> None:
        instance = _make_plugin_instance()
        transfer = _FakeTransfer(status=TransferStatus.DOWNLOADING)
        abort = MagicMock()
        clear = MagicMock()
        instance.core.downloads = SimpleNamespace(
            transfers={"peerMusic/Song.mp3": transfer},
            abort_downloads=abort,
            clear_downloads=clear,
        )

        # The stub's invoke_main_thread is a no-op; strip it to execute directly.
        with patch.object(plugin, "events", SimpleNamespace()):
            res = instance.cancel_download("peer:Music/Song.mp3")
            self.assertIs(res["success"], True)
            abort.assert_called_once_with({transfer: None})
            clear.assert_called_once_with(downloads=[transfer])

            missing = instance.cancel_download("peer:Missing.mp3")
            self.assertIs(missing["success"], False)
            invalid = instance.cancel_download("no-separator")
            self.assertIs(invalid["success"], False)

    def test_bridge_bind_host(self) -> None:
        recorded: list[tuple[str, int]] = []

        class FakeHTTPServer:
            def __init__(self, addr: tuple[str, int], handler: type) -> None:
                recorded.append(addr)

            @staticmethod
            def serve_forever() -> None:
                return None

        cases = (
            (None, "127.0.0.1"),
            ("192.168.1.10", "192.168.1.10"),
        )
        for env_host, expected_host in cases:
            with self.subTest(env_host=env_host):
                recorded.clear()
                instance = _make_plugin_instance()
                env_updates = {} if env_host is None else {"NICOTINE_BRIDGE_HOST": env_host}
                with (
                    patch.dict(os.environ, env_updates, clear=False),
                    patch.object(plugin, "HTTPServer", FakeHTTPServer),
                    patch.object(plugin.threading, "Thread", lambda **kw: MagicMock()),
                ):
                    if env_host is None:
                        os.environ.pop("NICOTINE_BRIDGE_HOST", None)
                    instance._start_server()

                self.assertEqual(recorded, [(expected_host, 8088)])

    def test_plugin_search_response_short_circuits_when_idle(self) -> None:
        """When no MCP search is active, _on_file_search_response returns immediately."""
        instance = _make_plugin_instance()
        self.assertEqual(instance._search_listeners, [])

        class _ExplodingMsg:
            def __getattr__(self, name: str) -> Any:
                raise AssertionError(f"Unexpected attribute access while idle: {name}")

        self.assertIsNone(instance._on_file_search_response(_ExplodingMsg()))

    def test_plugin_perform_search_early_settle(self) -> None:
        """perform_search exits early once enough free-slot results arrive."""
        instance = _make_plugin_instance()
        instance.core.users.statuses = {"peer1": UserStatus.ONLINE}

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
            threading.Timer(0.02, lambda: instance._on_file_search_response(msg)).start()

        with (
            patch.object(plugin, "EARLY_SETTLE_FREE_SLOTS", 2),
            patch.object(plugin, "EARLY_SETTLE_WINDOW_SECONDS", 0.05),
            patch.object(plugin.events, "invoke_main_thread", trigger_search),
        ):
            start = time.monotonic()
            results = instance.perform_search("Track", timeout=5.0)
            elapsed = time.monotonic() - start

        self.assertEqual(len(results), 2)
        self.assertLess(elapsed, 1.0)

    def test_plugin_status_downloads_enqueue_and_clear(self) -> None:
        instance = _make_plugin_instance()
        instance.core.users.login_status = UserStatus.ONLINE
        instance.core.users.statuses = {
            "online_peer": UserStatus.ONLINE,
            "offline_peer": UserStatus.OFFLINE,
        }
        t_dl = _FakeTransfer(status=TransferStatus.DOWNLOADING)
        t_fin = _FakeTransfer(status=TransferStatus.FINISHED)
        instance.core.transfers.downloads = [t_dl, t_fin]
        instance.core.downloads.transfers = {"a": t_dl, "b": t_fin}

        status = instance.get_status()
        self.assertIs(status["connected"], True)
        self.assertEqual(status["username"], "dj_test")
        self.assertEqual(status["active_downloads_count"], 1)

        ok_res = instance.enqueue_download("online_peer", "Music/Song.mp3", 1000)
        self.assertIs(ok_res["success"], True)

        off_res = instance.enqueue_download("offline_peer", "Music/Song.mp3", 1000)
        self.assertIs(off_res["success"], False)

        cleared = instance.clear_finished_downloads()
        self.assertEqual(cleared, 1)

        # Lifecycle start/stop using an ephemeral port
        with patch.object(plugin, "BRIDGE_PORT", 0):
            instance.init()
            try:
                self.assertIsNotNone(instance._server)
            finally:
                instance.disable()
        self.assertIsNone(instance._server)

        fake_row = ["dj_gui", "Music/Folder/GuiSong.mp3", 4_000_000, "mp3", 320, True, 0, 250_000]
        fake_tab = SimpleNamespace(model=[fake_row])
        fake_window = SimpleNamespace(search=SimpleNamespace(searches={"tab1": fake_tab}))
        fake_gtk_mod = SimpleNamespace(application=SimpleNamespace(window=fake_window))

        with patch.dict(
            sys.modules,
            {
                "pynicotine.gtkgui": SimpleNamespace(),
                "pynicotine.gtkgui.application": fake_gtk_mod,
            },
        ):
            gui_items = instance.get_gui_search_results()

        self.assertEqual(len(gui_items), 1)
        self.assertEqual(gui_items[0]["filename"], "GuiSong.mp3")

    def test_plugin_live_http_handler_roundtrip(self) -> None:
        """Start ThreadingHTTPServer on an ephemeral port and verify GET/POST handlers."""
        instance = _make_plugin_instance()
        instance.core.users.login_status = UserStatus.ONLINE
        instance.core.transfers.downloads = []
        handler_cls = plugin._create_bridge_request_handler(instance)
        httpd = plugin.HTTPServer(("127.0.0.1", 0), handler_cls)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=2.0) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertIs(data["connected"], True)

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/clear_finished",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                self.assertEqual(resp.status, 200)
                post_data = json.loads(resp.read().decode("utf-8"))
                self.assertIs(post_data["success"], True)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
