"""Nicotine+ Desktop MCP Bridge Plugin.

Runs a local REST API inside the running Nicotine+ desktop client, allowing
AI agents and MCP servers to search and queue downloads directly in the GUI.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TypedDict

from pynicotine.events import events
from pynicotine.pluginsystem import BasePlugin
from pynicotine.slskmessages import UserStatus
from pynicotine.transfers import TransferStatus

BRIDGE_PORT = 8088
EARLY_SETTLE_FREE_SLOTS = 5
EARLY_SETTLE_WINDOW_SECONDS = 0.6

HTTPServer = ThreadingHTTPServer


class WireSearchResultItem(TypedDict, total=False):
    user: str
    virtual_path: str
    filename: str
    folder: str
    size_bytes: int
    extension: str
    bitrate_kbps: int | None
    is_vbr: bool | None
    duration_seconds: int | None
    sample_rate_hz: int | None
    bit_depth: int | None
    has_free_slot: bool
    queue_position: int
    upload_speed_bps: int
    is_online: bool


class WireTransferItem(TypedDict):
    id: str
    user: str
    filename: str
    virtual_path: str
    destination_path: str
    size_bytes: int
    current_bytes: int
    progress_percent: float
    speed_bps: int
    queue_position: int
    status: str
    error_message: str | None


class WireStatusPayload(TypedDict):
    connected: bool
    username: str
    server_address: str
    download_folder: str
    active_downloads_count: int
    queued_downloads_count: int


FileAttributesTuple = tuple[str, int, int | None, bool | None, int | None, int | None, int | None]


def _to_int(val: object, default: int = 0) -> int:
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, (int, float, str)):
        return int(val)
    return default


def _opt_int(val: object) -> int | None:
    if val is None:
        return None
    return _to_int(val)


def _opt_bool(val: object) -> bool | None:
    return bool(val) if val is not None else None


def _handle_bridge_post(
    plugin_instance: Plugin, path: str, payload: dict[str, object]
) -> tuple[int, object]:
    if path == "/search":
        timeout_val = payload.get("timeout", 6.0)
        timeout = float(timeout_val) if isinstance(timeout_val, (int, float, str)) else 6.0
        results = plugin_instance.perform_search(
            query=str(payload.get("query", "")),
            timeout=timeout,
        )
        return 200, results
    if path == "/download":
        res = plugin_instance.enqueue_download(
            str(payload.get("user", "")),
            str(payload.get("virtual_path", "")),
            _to_int(payload.get("size", 0)),
        )
        return 200, res
    if path == "/clear_finished":
        count = plugin_instance.clear_finished_downloads()
        return 200, {"success": True, "cleared_count": count}
    if path == "/cancel":
        res = plugin_instance.cancel_download(str(payload.get("transfer_id", "")))
        return 200, res
    return 404, {"error": "Not found"}


def _create_bridge_request_handler(plugin_instance: Plugin) -> type[BaseHTTPRequestHandler]:
    class BridgeHTTPRequestHandler(BaseHTTPRequestHandler):
        def log_message(  # ty: ignore[invalid-method-override,missing-override-decorator]
            self, fmt: str, *args: object
        ) -> None:
            """Suppress default BaseHTTPRequestHandler stderr logging on local IPC requests."""

        def _send_json(self, status_code: int, data: object) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, object]:
            try:
                length = int(self.headers.get("Content-Length", 0))
                if length <= 0:
                    return {}
                parsed = json.loads(self.rfile.read(length).decode("utf-8"))
                return {str(k): v for k, v in parsed.items()} if isinstance(parsed, dict) else {}
            except Exception:
                return {}

        def do_GET(self) -> None:
            routes: dict[str, Callable[[], object]] = {
                "/status": plugin_instance.get_status,
                "/downloads": plugin_instance.get_downloads,
                "/gui_searches": plugin_instance.get_gui_search_results,
            }
            handler = routes.get(self.path)
            if handler is None:
                self._send_json(404, {"error": "Not found"})
                return
            self._send_json(200, handler())

        def do_POST(self) -> None:
            code, data = _handle_bridge_post(plugin_instance, self.path, self._read_json())
            self._send_json(code, data)

    return BridgeHTTPRequestHandler


def _parse_4tuple_attributes(
    vpath: object, size: object, quality: object, duration: object
) -> FileAttributesTuple:
    if not isinstance(quality, (list, tuple)):
        return str(vpath), _to_int(size), None, None, _opt_int(duration), None, None
    return (
        str(vpath),
        _to_int(size),
        _opt_int(quality[0]) if len(quality) > 0 else None,
        _opt_bool(quality[1]) if len(quality) > 1 else None,
        _opt_int(duration),
        _opt_int(quality[2]) if len(quality) > 2 else None,
        _opt_int(quality[3]) if len(quality) > 3 else None,
    )


def _parse_5tuple_attributes(fileinfo: Sequence[object]) -> FileAttributesTuple:
    _code, vpath, size, _ext, attrs = fileinfo[:5]
    if attrs is None:
        return str(vpath), _to_int(size), None, None, None, None, None
    return (
        str(vpath),
        _to_int(size),
        _opt_int(getattr(attrs, "bitrate", None)),
        _opt_bool(getattr(attrs, "vbr", None)),
        _opt_int(getattr(attrs, "length", None)),
        _opt_int(getattr(attrs, "sample_rate", None)),
        _opt_int(getattr(attrs, "bit_depth", None)),
    )


def _parse_file_attributes(fileinfo: object) -> FileAttributesTuple | None:
    if isinstance(fileinfo, (list, tuple)):
        if len(fileinfo) >= 5:
            return _parse_5tuple_attributes(fileinfo)
        if len(fileinfo) == 4:
            return _parse_4tuple_attributes(*fileinfo)
        return None

    vpath = getattr(fileinfo, "path", getattr(fileinfo, "virtual_path", ""))
    size = getattr(fileinfo, "size", 0)
    return str(vpath), _to_int(size), None, None, None, None, None


def _parse_single_file_response(
    fileinfo: object,
    user: str,
    free_slots: bool,
    upload_speed: int,
    queue_pos: int,
) -> WireSearchResultItem | None:
    try:
        attrs = _parse_file_attributes(fileinfo)
        if attrs is None:
            return None
        vpath, size, bitrate, is_vbr, duration, sample_rate, bit_depth = attrs
        norm_vpath = vpath.replace("/", "\\")
        folder, _, filename = norm_vpath.rpartition("\\")
        if not filename:
            filename = norm_vpath
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

        return {
            "user": user,
            "virtual_path": vpath,
            "filename": filename,
            "folder": folder,
            "size_bytes": size,
            "extension": ext,
            "bitrate_kbps": bitrate,
            "is_vbr": is_vbr,
            "duration_seconds": duration,
            "sample_rate_hz": sample_rate,
            "bit_depth": bit_depth,
            "has_free_slot": free_slots,
            "queue_position": queue_pos,
            "upload_speed_bps": upload_speed,
            "is_online": True,
        }
    except Exception:
        return None


def _extract_search_user(msg: object) -> str:
    user = getattr(msg, "username", None) or getattr(msg, "search_username", "")
    return str(user or "")


def _parse_search_response_items(msg: object, user: str) -> list[WireSearchResultItem]:
    file_list = getattr(msg, "list", None)
    if not isinstance(file_list, (list, tuple)) or not file_list:
        return []
    free_slots = bool(getattr(msg, "freeulslots", False))
    upload_speed = _to_int(getattr(msg, "ulspeed", 0))
    in_queue = _to_int(getattr(msg, "inqueue", 0))
    queue_pos = 0 if free_slots else max(1, in_queue)

    items: list[WireSearchResultItem] = []
    for fileinfo in file_list:
        item = _parse_single_file_response(fileinfo, user, free_slots, upload_speed, queue_pos)
        if item is not None:
            items.append(item)
    return items


_STATUS_ATTR_TO_WIRE: tuple[tuple[str, str], ...] = (
    ("TRANSFERRING", "DOWNLOADING"),
    ("DOWNLOADING", "DOWNLOADING"),
    ("QUEUED", "QUEUED"),
    ("FINISHED", "FINISHED"),
    ("PAUSED", "PAUSED"),
    ("GETTING_STATUS", "GETTING_STATUS"),
    ("INITIALIZING", "INITIALIZING"),
    ("WAITING", "WAITING"),
    ("ESTABLISHING", "ESTABLISHING"),
    ("FILTERED", "FILTERED"),
    ("CANCELLED", "CANCELLED"),
    ("FAILED", "FAILED"),
    ("ABORTED", "ABORTED"),
    ("DISCONNECTED", "DISCONNECTED"),
    ("REJECTED", "REJECTED"),
    ("USER_LOGGED_OFF", "DISCONNECTED"),
    ("CONNECTION_CLOSED", "FAILED"),
    ("CONNECTION_TIMEOUT", "FAILED"),
    ("DOWNLOAD_FOLDER_ERROR", "FAILED"),
    ("LOCAL_FILE_ERROR", "FAILED"),
)


def _build_status_mapping(status_cls: object) -> dict[object, str]:
    mapping: dict[object, str] = {}
    for attr_name, wire_status in _STATUS_ATTR_TO_WIRE:
        val = getattr(status_cls, attr_name, None)
        if val is not None:
            mapping[val] = wire_status
    return mapping


_STATUS_MAPPING: dict[object, str] = _build_status_mapping(TransferStatus)

_FAILED_INDICATORS = (
    "not shared",
    "denied",
    "closed",
    "timeout",
    "cancel",
    "error",
    "fail",
    "logged off",
)


def _determine_transfer_status(status_raw: object, reason_str: str) -> str:
    status_str = _STATUS_MAPPING.get(status_raw, "UNKNOWN")
    status_raw_str = str(status_raw).lower() if status_raw else ""
    if any(ind in reason_str or ind in status_raw_str for ind in _FAILED_INDICATORS):
        return "FAILED"
    return status_str


def _first_non_empty_attr(obj: object, names: tuple[str, ...]) -> str:
    for name in names:
        val = getattr(obj, name, None)
        if val:
            return str(val)
    return ""


def _parse_transfer_item(transfer: object) -> WireTransferItem:
    status_raw = getattr(transfer, "status", None)
    reason_str = str(getattr(transfer, "reason", "") or "").lower()
    status_str = _determine_transfer_status(status_raw, reason_str)

    progress_raw = getattr(transfer, "percent", 0.0)
    progress = float(progress_raw) if isinstance(progress_raw, (int, float)) else 0.0
    fn = _first_non_empty_attr(transfer, ("filename",))
    vpath = _first_non_empty_attr(transfer, ("virtual_path",)) or fn
    user = _first_non_empty_attr(transfer, ("username", "user"))
    destination = _first_non_empty_attr(transfer, ("real_path", "path", "destination_path"))
    error_msg = _first_non_empty_attr(transfer, ("error", "reason"))

    return {
        "id": f"{user}:{vpath}",
        "user": user,
        "filename": fn,
        "virtual_path": vpath,
        "destination_path": destination,
        "size_bytes": _to_int(getattr(transfer, "size", 0)),
        "current_bytes": _to_int(getattr(transfer, "current_byte_offset", 0)),
        "progress_percent": round(progress, 2),
        "speed_bps": _to_int(getattr(transfer, "speed", 0)),
        "queue_position": _to_int(getattr(transfer, "queue_position", 0)),
        "status": status_str,
        "error_message": error_msg if error_msg else None,
    }


def _parse_gui_search_row(row: Sequence[object]) -> WireSearchResultItem | None:
    try:
        vpath = str(row[1])
        norm = vpath.replace("/", "\\")
        folder, _, filename = norm.rpartition("\\")
        free_slot = bool(row[5])
        return {
            "user": str(row[0]),
            "virtual_path": vpath,
            "folder": folder,
            "filename": filename,
            "size_bytes": _to_int(row[2]),
            "extension": str(row[3]).lower(),
            "bitrate_kbps": _opt_int(row[4]) if row[4] else None,
            "has_free_slot": free_slot,
            "queue_position": 0 if free_slot else (_to_int(row[6]) or 1),
            "upload_speed_bps": _to_int(row[7]),
        }
    except Exception:
        return None


def _flatten_transfers(value: object) -> list[object]:
    if isinstance(value, dict):
        return [leaf for val in value.values() for leaf in _flatten_transfers(val)]
    if isinstance(value, (list, tuple, set)):
        return [leaf for val in value for leaf in _flatten_transfers(val)]
    return [value]


def _extract_transfers_list(core: object) -> list[object]:
    if core is None:
        return []
    dl_obj = getattr(getattr(core, "transfers", None), "downloads", None) or getattr(
        getattr(core, "downloads", None), "transfers", None
    )
    if dl_obj is None:
        return []
    return _flatten_transfers(dl_obj)


class Plugin(BasePlugin):
    """Nicotine+ Desktop Plugin exposing a local REST API on 127.0.0.1:8088."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self._server: ThreadingHTTPServer | None = None
        self._server_thread: threading.Thread | None = None
        self._search_listeners: list[Callable[[list[WireSearchResultItem]], None]] = []
        self._search_lock = threading.Lock()

    def init(self) -> None:
        events.connect("file-search-response", self._on_file_search_response)
        self._start_server()

    def disable(self) -> None:
        events.disconnect("file-search-response", self._on_file_search_response)
        self._stop_server()

    def _start_server(self) -> None:
        handler_class = _create_bridge_request_handler(self)
        host = os.environ.get("NICOTINE_BRIDGE_HOST", "127.0.0.1")
        try:
            self._server = HTTPServer((host, BRIDGE_PORT), handler_class)
            self._server_thread = threading.Thread(
                target=self._server.serve_forever, name="NicotineMCPBridgeHTTP", daemon=True
            )
            self._server_thread.start()
        except Exception as err:
            self.log(f"Failed to start MCP Bridge HTTP server on {host}:{BRIDGE_PORT}: {err}")

    def _stop_server(self) -> None:
        if self._server is None:
            return
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception:
            pass
        self._server = None

    def _on_file_search_response(self, msg: object) -> None:
        # Fast path: zero CPU when no MCP search is actively listening
        if not self._search_listeners:
            return

        user = _extract_search_user(msg)
        if not user or self.core.users.statuses.get(user) == UserStatus.OFFLINE:
            return

        items = _parse_search_response_items(msg, user)
        if not items:
            return

        with self._search_lock:
            listeners = list(self._search_listeners)

        for listener in listeners:
            try:
                listener(items)
            except Exception:
                pass

    def get_status(self) -> WireStatusPayload:
        is_online = bool(
            self.core.users and getattr(self.core.users, "login_status", None) == UserStatus.ONLINE
        )
        username = str(self.config.sections.get("server", {}).get("login", ""))
        server_info = self.config.sections.get("server", {}).get(
            "server", ("server.slsknet.org", 2242)
        )
        server_str = (
            f"{server_info[0]}:{server_info[1]}"
            if isinstance(server_info, (list, tuple))
            else str(server_info)
        )
        download_folder = str(self.config.sections.get("transfers", {}).get("downloaddir", ""))

        downloads = self.get_downloads()
        active = sum(1 for d in downloads if d.get("status") == "DOWNLOADING")
        queued = sum(1 for d in downloads if d.get("status") in ("QUEUED", "GETTING_STATUS"))

        return {
            "connected": is_online,
            "username": username,
            "server_address": server_str,
            "download_folder": download_folder,
            "active_downloads_count": active,
            "queued_downloads_count": queued,
        }

    def get_downloads(self) -> list[WireTransferItem]:
        results: list[WireTransferItem] = []
        for transfer in _extract_transfers_list(self.core):
            try:
                results.append(_parse_transfer_item(transfer))
            except Exception:
                pass
        return results

    @staticmethod
    def get_gui_search_results() -> list[WireSearchResultItem]:
        try:
            import importlib

            gtk_app_mod = importlib.import_module("pynicotine.gtkgui.application")
            window = getattr(getattr(gtk_app_mod, "application", None), "window", None)
            searches = getattr(getattr(window, "search", None), "searches", None)
            if not isinstance(searches, dict):
                return []

            results: list[WireSearchResultItem] = []
            for tab in searches.values():
                for row in getattr(tab, "model", None) or ():
                    if isinstance(row, Sequence):
                        item = _parse_gui_search_row(row)
                        if item is not None:
                            results.append(item)
            return results
        except Exception:
            return []

    def _dispatch_search(self, query: str) -> None:
        if hasattr(events, "invoke_main_thread"):
            events.invoke_main_thread(
                self.core.search.do_search, query, "global", None, None, False
            )
            return
        self.core.search.do_search(query, mode="global", switch_page=False)

    def perform_search(
        self,
        query: str,
        timeout: float = 6.0,
    ) -> list[WireSearchResultItem]:
        """Broadcasts a search and collects raw results with early-settle when free slots arrive."""
        collected: list[WireSearchResultItem] = []
        free_slot_count = 0
        settled_event = threading.Event()
        threshold_reached_at: float | None = None

        # ponytail: listeners receive every file-search-response regardless of
        # originating query token, so two overlapping searches can
        # cross-contaminate results; fine for single-user local IPC, match on
        # the search token if concurrent tool calls ever matter.

        def on_results(items: list[WireSearchResultItem]) -> None:
            nonlocal free_slot_count, threshold_reached_at
            collected.extend(items)
            free_slot_count += sum(1 for i in items if bool(i.get("has_free_slot")))
            if free_slot_count >= EARLY_SETTLE_FREE_SLOTS and threshold_reached_at is None:
                threshold_reached_at = time.monotonic()
                settled_event.set()

        with self._search_lock:
            self._search_listeners.append(on_results)

        try:
            self._dispatch_search(query)
            deadline = time.monotonic() + timeout
            if settled_event.wait(timeout=max(0.0, timeout)):
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    time.sleep(min(EARLY_SETTLE_WINDOW_SECONDS, remaining))
        finally:
            with self._search_lock:
                if on_results in self._search_listeners:
                    self._search_listeners.remove(on_results)

        return collected if collected else self.get_gui_search_results()

    def enqueue_download(self, user: str, virtual_path: str, size: int = 0) -> dict[str, object]:
        if self.core.users.statuses.get(user) == UserStatus.OFFLINE:
            return {
                "success": False,
                "message": f"User '{user}' is offline; skipping download of '{virtual_path}'",
            }

        if hasattr(events, "invoke_main_thread"):
            events.invoke_main_thread(
                self.core.downloads.enqueue_download,
                username=user,
                virtual_path=virtual_path,
                size=size,
            )
        else:
            self.core.downloads.enqueue_download(
                username=user, virtual_path=virtual_path, size=size
            )
        return {
            "success": True,
            "message": f"Enqueued '{virtual_path}' from user '{user}' into Nicotine+ GUI",
        }

    def clear_finished_downloads(self) -> int:
        if not self.core.downloads or not hasattr(self.core.downloads, "transfers"):
            return 0
        transfers = self.core.downloads.transfers
        values = transfers.values() if isinstance(transfers, dict) else transfers
        finished = [t for t in values if getattr(t, "status", "") == TransferStatus.FINISHED]
        count = len(finished)
        self.core.downloads.clear_downloads(statuses=[TransferStatus.FINISHED])
        return count

    def cancel_download(self, transfer_id: str) -> dict[str, object]:
        """Stop and remove a transfer identified as 'user:virtual_path'."""
        user, separator, virtual_path = transfer_id.partition(":")
        if not separator or not user or not virtual_path:
            return {
                "success": False,
                "transfer_id": transfer_id,
                "message": "transfer_id must be 'user:virtual_path'",
            }

        downloads = self.core.downloads
        transfers = getattr(downloads, "transfers", {})
        transfer = transfers.get(user + virtual_path) if isinstance(transfers, dict) else None
        if transfer is None:
            return {
                "success": False,
                "transfer_id": transfer_id,
                "message": f"No transfer '{transfer_id}' found",
            }

        def abort_and_clear() -> None:
            abort = getattr(downloads, "abort_downloads", None)
            if callable(abort):
                abort({transfer: None})
            clear = getattr(downloads, "clear_downloads", None)
            if callable(clear):
                clear(downloads=[transfer])

        if hasattr(events, "invoke_main_thread"):
            events.invoke_main_thread(abort_and_clear)
        else:
            abort_and_clear()
        return {
            "success": True,
            "transfer_id": transfer_id,
            "message": f"Cancelled '{transfer_id}'",
        }
