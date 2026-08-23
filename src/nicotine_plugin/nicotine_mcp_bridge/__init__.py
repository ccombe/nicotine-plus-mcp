"""Nicotine+ Desktop MCP Bridge Plugin.

Runs a local REST API inside the running Nicotine+ desktop client, allowing
AI agents and MCP servers to search and queue downloads directly in the GUI.
"""

from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from pynicotine.events import events
from pynicotine.pluginsystem import BasePlugin
from pynicotine.slskmessages import UserStatus
from pynicotine.transfers import TransferStatus

BRIDGE_PORT = 8088


def _handle_bridge_post(
    plugin_instance: Plugin, path: str, payload: dict[str, Any]
) -> tuple[int, Any]:
    if path == "/search":
        min_br = payload.get("min_bitrate")
        ftype = payload.get("file_type")
        results = plugin_instance.perform_search(
            query=payload.get("query", ""),
            timeout=float(payload.get("timeout", 6.0)),
            min_bitrate=int(min_br) if min_br is not None else None,
            file_type=str(ftype).lower().lstrip(".") if ftype else None,
            free_slot_only=bool(payload.get("free_slot_only", False)),
        )
        return 200, results
    if path == "/download":
        res = plugin_instance.enqueue_download(
            payload.get("user", ""),
            payload.get("virtual_path", ""),
            int(payload.get("size", 0)),
        )
        return 200, res
    if path == "/clear_finished":
        count = plugin_instance.clear_finished_downloads()
        return 200, {"success": True, "cleared_count": count}
    return 404, {"error": "Not found"}


def _create_bridge_request_handler(plugin_instance: Plugin) -> type[BaseHTTPRequestHandler]:
    class BridgeHTTPRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            # Suppress default BaseHTTPRequestHandler access logging to stdout
            pass

        def _send_json(self, status_code: int, data: Any) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length", 0))
                if length > 0:
                    return json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                pass
            return {}

        def do_GET(self) -> None:
            routes = {
                "/status": plugin_instance.get_status,
                "/downloads": plugin_instance.get_downloads,
                "/gui_searches": plugin_instance.get_gui_search_results,
                "/debug": plugin_instance.get_debug_info,
            }
            handler = routes.get(self.path)
            if handler:
                self._send_json(200, handler())
            else:
                self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:
            code, data = _handle_bridge_post(plugin_instance, self.path, self._read_json())
            self._send_json(code, data)

    return BridgeHTTPRequestHandler


def _parse_4tuple_attributes(
    vpath: Any, size: Any, quality: Any, duration: Any
) -> tuple[str, int, int | None, bool | None, int | None, int | None, int | None]:
    bitrate = is_vbr = sample_rate = bit_depth = None
    if quality is not None and isinstance(quality, (list, tuple)):
        bitrate = quality[0] if len(quality) > 0 else None
        is_vbr = quality[1] if len(quality) > 1 else None
        sample_rate = quality[2] if len(quality) > 2 else None
        bit_depth = quality[3] if len(quality) > 3 else None
    return (
        str(vpath),
        int(size),
        bitrate,
        is_vbr,
        duration,
        sample_rate,
        bit_depth,
    )


def _parse_5tuple_attributes(
    fileinfo: list[Any] | tuple[Any, ...],
) -> tuple[str, int, int | None, bool | None, int | None, int | None, int | None]:
    _code, vpath, size, _ext, attrs = fileinfo[:5]
    if attrs is not None:
        return (
            str(vpath),
            int(size),
            getattr(attrs, "bitrate", None),
            getattr(attrs, "vbr", None),
            getattr(attrs, "length", None),
            getattr(attrs, "sample_rate", None),
            getattr(attrs, "bit_depth", None),
        )
    return str(vpath), int(size), None, None, None, None, None


def _parse_file_attributes(
    fileinfo: Any,
) -> tuple[str, int, int | None, bool | None, int | None, int | None, int | None] | None:
    if isinstance(fileinfo, (list, tuple)):
        if len(fileinfo) >= 5:
            return _parse_5tuple_attributes(fileinfo)
        if len(fileinfo) == 4:
            return _parse_4tuple_attributes(*fileinfo)
        return None

    vpath = getattr(fileinfo, "path", getattr(fileinfo, "virtual_path", ""))
    size = getattr(fileinfo, "size", 0)
    return str(vpath), int(size), None, None, None, None, None


def _parse_single_file_response(
    fileinfo: Any,
    user: str,
    free_slots: bool,
    upload_speed: int,
    queue_pos: int,
) -> dict[str, Any] | None:
    try:
        attrs = _parse_file_attributes(fileinfo)
        if not attrs:
            return None
        vpath, size, bitrate, is_vbr, duration, sample_rate, bit_depth = attrs
        norm_vpath = str(vpath).replace("/", "\\")
        filename = norm_vpath.rpartition("\\")[2] or norm_vpath
        folder = norm_vpath.rpartition("\\")[0]
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

        return {
            "user": user,
            "virtual_path": str(vpath),
            "filename": filename,
            "folder": folder,
            "size_bytes": int(size),
            "extension": ext,
            "bitrate_kbps": int(bitrate) if bitrate is not None else None,
            "is_vbr": bool(is_vbr) if is_vbr is not None else None,
            "duration_seconds": int(duration) if duration is not None else None,
            "sample_rate_hz": int(sample_rate) if sample_rate is not None else None,
            "bit_depth": int(bit_depth) if bit_depth is not None else None,
            "has_free_slot": free_slots,
            "queue_position": queue_pos,
            "upload_speed_bps": upload_speed,
            "is_online": True,
        }
    except Exception:
        return None


def _extract_search_user(msg: Any) -> str:
    user = getattr(msg, "username", None)
    if not user:
        user = getattr(msg, "search_username", "")
    return str(user or "")


def _parse_search_response_items(msg: Any, user: str) -> list[dict[str, Any]]:
    file_list = getattr(msg, "list", None)
    if not file_list:
        return []
    free_slots = bool(getattr(msg, "freeulslots", False))
    upload_speed = int(getattr(msg, "ulspeed", 0) or 0)
    in_queue = int(getattr(msg, "inqueue", 0) or 0)
    if free_slots:
        queue_pos = 0
    elif in_queue > 0:
        queue_pos = in_queue
    else:
        queue_pos = 1

    items: list[dict[str, Any]] = []
    for fileinfo in file_list:
        item = _parse_single_file_response(fileinfo, user, free_slots, upload_speed, queue_pos)
        if item:
            items.append(item)
    return items


def _determine_transfer_status(status_raw: Any, reason_str: str) -> str:
    status_mapping = {
        TransferStatus.DOWNLOADING: "DOWNLOADING",
        TransferStatus.QUEUED: "QUEUED",
        TransferStatus.FINISHED: "FINISHED",
        TransferStatus.PAUSED: "PAUSED",
        TransferStatus.GETTING_STATUS: "GETTING_STATUS",
        TransferStatus.INITIALIZING: "INITIALIZING",
        TransferStatus.WAITING: "WAITING",
        TransferStatus.ESTABLISHING: "ESTABLISHING",
        TransferStatus.CANCELLED: "CANCELLED",
        TransferStatus.FAILED: "FAILED",
        TransferStatus.ABORTED: "ABORTED",
        TransferStatus.DISCONNECTED: "DISCONNECTED",
        TransferStatus.REJECTED: "REJECTED",
    }
    status_str = status_mapping.get(status_raw, "UNKNOWN")
    status_raw_str = str(status_raw).lower() if status_raw else ""
    failed_indicators = (
        "not shared",
        "denied",
        "closed",
        "timeout",
        "cancel",
        "error",
        "fail",
    )
    if any(ind in reason_str or ind in status_raw_str for ind in failed_indicators):
        return "FAILED"
    return status_str


def _parse_transfer_item(transfer: Any) -> dict[str, Any]:
    status_raw = getattr(transfer, "status", None)
    reason_str = str(getattr(transfer, "reason", "") or "").lower()
    status_str = _determine_transfer_status(status_raw, reason_str)

    progress = getattr(transfer, "percent", 0.0)
    bytes_transferred = getattr(transfer, "current_byte_offset", 0)
    speed = getattr(transfer, "speed", 0)
    queue_pos = getattr(transfer, "queue_position", 0)
    fn = getattr(transfer, "filename", "") or ""
    vpath = getattr(transfer, "virtual_path", "") or fn
    user = getattr(transfer, "username", getattr(transfer, "user", "")) or ""
    destination = (
        getattr(transfer, "real_path", "")
        or getattr(transfer, "path", "")
        or getattr(transfer, "destination_path", "")
        or ""
    )
    error_msg = getattr(transfer, "error", None) or getattr(transfer, "reason", None) or ""

    return {
        "id": f"{user}:{vpath}",
        "user": user,
        "filename": fn,
        "virtual_path": vpath,
        "destination_path": destination,
        "size_bytes": getattr(transfer, "size", 0),
        "current_bytes": bytes_transferred,
        "progress_percent": round(progress, 2) if progress else 0.0,
        "speed_bps": speed,
        "queue_position": queue_pos if queue_pos else 0,
        "status": status_str,
        "error_message": str(error_msg) if error_msg else None,
    }


def _parse_gui_search_row(row: Any) -> dict[str, Any] | None:
    try:
        vpath = str(row[1])
        return {
            "user": str(row[0]),
            "virtual_path": vpath,
            # SearchResultItem requires `folder`; derive it the same way
            # _parse_single_file_response does, or every row fails validation
            # and the whole GUI fallback tier returns nothing.
            "folder": vpath.replace("/", "\\").rpartition("\\")[0],
            "filename": vpath.replace("/", "\\").rpartition("\\")[2],
            "size_bytes": int(row[2]),
            "extension": str(row[3]).lower(),
            "bitrate_kbps": int(row[4]) if row[4] else None,
            "has_free_slot": bool(row[5]),
            "queue_position": 0 if bool(row[5]) else int(row[6] or 1),
            "upload_speed_bps": int(row[7] or 0),
        }
    except Exception:
        return None


def _extract_transfers_list(core: Any) -> list[Any]:
    if not core:
        return []
    dl_obj = getattr(getattr(core, "transfers", None), "downloads", None) or getattr(
        getattr(core, "downloads", None), "transfers", None
    )
    if dl_obj is None:
        return []

    def _flatten(value: Any) -> list[Any]:
        """Flatten nested containers into leaf Transfer objects.

        PyNicotine stores transfers as ``{username: {virtual_path: Transfer}}``
        in some versions and as flat lists/dicts in others, so recurse through
        dicts/lists until only transfer-like leaves remain.
        """
        if isinstance(value, dict):
            items: list[Any] = []
            for val in value.values():
                items.extend(_flatten(val))
            return items
        if isinstance(value, (list, tuple, set)):
            items = []
            for val in value:
                items.extend(_flatten(val))
            return items
        if hasattr(value, "status") or hasattr(value, "virtual_path"):
            return [value]
        # Plain scalar keyed directly in the container: treat as a leaf so we
        # never silently drop entries.
        return [value]

    return _flatten(dl_obj)


class Plugin(BasePlugin):
    """Nicotine+ Desktop Plugin exposing a local REST API on 127.0.0.1:8088."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._server: HTTPServer | None = None
        self._server_thread: threading.Thread | None = None
        self._search_listeners: list[Any] = []
        self._search_lock = threading.Lock()
        self._recent_results: list[dict[str, Any]] = []

    def init(self) -> None:
        events.connect("file-search-response", self._on_file_search_response)
        self._start_server()

    def disable(self) -> None:
        events.disconnect("file-search-response", self._on_file_search_response)
        self._stop_server()

    def _start_server(self) -> None:
        handler_class = _create_bridge_request_handler(self)
        # Bind loopback by default: the REST API is unauthenticated, so a
        # wide bind would let anyone on the LAN search shares and enqueue
        # downloads. Set NICOTINE_BRIDGE_HOST explicitly (e.g. the WSL
        # gateway IP) only when a remote bind is genuinely required.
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
        if self._server:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None

    def _on_file_search_response(self, msg: Any) -> None:
        user = _extract_search_user(msg)
        if not user or self.core.users.statuses.get(user) == UserStatus.OFFLINE:
            return

        items = _parse_search_response_items(msg, user)
        if not items:
            return

        with self._search_lock:
            self._recent_results.extend(items)
            if len(self._recent_results) > 2000:
                self._recent_results = self._recent_results[-2000:]
            listeners = list(self._search_listeners)

        for listener in listeners:
            try:
                listener(items)
            except Exception:
                pass

    def get_status(self) -> dict[str, Any]:
        is_online = bool(
            self.core.users and getattr(self.core.users, "login_status", None) == UserStatus.ONLINE
        )
        username = self.config.sections.get("server", {}).get("login", "")
        server_info = self.config.sections.get("server", {}).get(
            "server", ("server.slsknet.org", 2242)
        )
        server_str = (
            f"{server_info[0]}:{server_info[1]}"
            if isinstance(server_info, (list, tuple))
            else str(server_info)
        )
        download_folder = self.config.sections.get("transfers", {}).get("downloaddir", "")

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

    def get_debug_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "core_attrs": [a for a in dir(self.core) if not a.startswith("_")] if self.core else [],
        }
        if self.core and hasattr(self.core, "downloads"):
            info["downloads_attrs"] = [a for a in dir(self.core.downloads) if not a.startswith("_")]
            dl = self.core.downloads
            info["downloads_repr"] = repr(dl)
            for attr in ("transfers", "queue", "downloads", "files", "active", "file_transfers"):
                if hasattr(dl, attr):
                    val = getattr(dl, attr)
                    info[f"downloads_{attr}_type"] = type(val).__name__
                    try:
                        info[f"downloads_{attr}_len"] = len(val)
                    except Exception:
                        pass
        if self.core and hasattr(self.core, "transfers"):
            info["transfers_attrs"] = [a for a in dir(self.core.transfers) if not a.startswith("_")]
        return info

    def get_downloads(self) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for transfer in _extract_transfers_list(self.core):
            try:
                results.append(_parse_transfer_item(transfer))
            except Exception:
                pass
        return results

    def get_gui_search_results(self) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        try:
            import importlib

            gtk_app_mod = importlib.import_module("pynicotine.gtkgui.application")
            app = getattr(gtk_app_mod, "application", None)
            if not app or not getattr(app, "window", None):
                return results

            search_frame = getattr(app.window, "search", None)
            if not search_frame or not hasattr(search_frame, "searches"):
                return results

            for tab in search_frame.searches.values():
                model = getattr(tab, "model", None)
                if not model:
                    continue
                for row in model:
                    item = _parse_gui_search_row(row)
                    if item:
                        results.append(item)
        except Exception:
            pass
        return results

    def perform_search(
        self,
        query: str,
        timeout: float = 6.0,
        min_bitrate: int | None = None,
        file_type: str | None = None,
        free_slot_only: bool = False,
    ) -> list[dict[str, Any]]:
        """Broadcasts a search and collects raw results until the timeout elapses.

        ``min_bitrate`` / ``file_type`` / ``free_slot_only`` are accepted for
        wire compatibility with the MCP server's HTTP payload but are NOT
        applied here — filtering happens once on the MCP server side
        (nicotine_mcp.search_helper), so this plugin stays a dumb transport.
        """
        del min_bitrate, file_type, free_slot_only
        collected: list[dict[str, Any]] = []

        # ponytail: listeners receive every file-search-response regardless of
        # originating query token, so two overlapping searches can
        # cross-contaminate results; fine for single-user local IPC, match on
        # the search token if concurrent tool calls ever matter.

        def on_results(items: list[dict[str, Any]]) -> None:
            collected.extend(items)

        with self._search_lock:
            self._search_listeners.append(on_results)

        try:
            if hasattr(events, "invoke_main_thread"):
                events.invoke_main_thread(
                    self.core.search.do_search, query, "global", None, None, False
                )
            else:
                self.core.search.do_search(query, mode="global", switch_page=False)

            start = time.time()
            while time.time() - start < timeout:
                time.sleep(0.1)
        finally:
            with self._search_lock:
                if on_results in self._search_listeners:
                    self._search_listeners.remove(on_results)

        if not collected:
            collected = self.get_gui_search_results()

        return collected

    def enqueue_download(self, user: str, virtual_path: str, size: int = 0) -> dict[str, Any]:
        user_status = self.core.users.statuses.get(user)
        if user_status == UserStatus.OFFLINE:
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
        finished = [
            t
            for t in self.core.downloads.transfers.values()
            if getattr(t, "status", "") == TransferStatus.FINISHED
        ]
        count = len(finished)
        self.core.downloads.clear_downloads(statuses=[TransferStatus.FINISHED])
        return count
