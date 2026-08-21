"""Nicotine+ Desktop MCP Bridge Plugin.

Runs a local REST API inside the running Nicotine+ desktop client, allowing
AI agents and MCP servers to search and queue downloads directly in the GUI.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from pynicotine.events import events
from pynicotine.pluginsystem import BasePlugin
from pynicotine.slskmessages import UserStatus
from pynicotine.transfers import TransferStatus

BRIDGE_PORT = 8088


class Plugin(BasePlugin):
    """Nicotine+ Desktop Plugin exposing a local REST API on 127.0.0.1:8088."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._server: HTTPServer | None = None
        self._server_thread: threading.Thread | None = None
        self._search_listeners: list[Any] = []
        self._search_lock = threading.Lock()

    def init(self) -> None:
        """Called when plugin is loaded into Nicotine+."""
        events.connect("file-search-response", self._on_file_search_response)
        self._start_server()

    def disable(self) -> None:
        """Called when plugin is unloaded or disabled."""
        events.disconnect("file-search-response", self._on_file_search_response)
        self._stop_server()

    def _start_server(self) -> None:
        plugin_instance = self

        class BridgeHTTPRequestHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass  # Suppress console spam

            def _send_json(self, status_code: int, data: Any) -> None:
                body = json.dumps(data).encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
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
                if self.path == "/status":
                    self._send_json(200, plugin_instance.get_status())
                elif self.path == "/downloads":
                    self._send_json(200, plugin_instance.get_downloads())
                elif self.path == "/gui_searches":
                    self._send_json(200, plugin_instance.get_gui_search_results())
                elif self.path == "/debug":
                    self._send_json(200, plugin_instance.get_debug_info())
                else:
                    self._send_json(404, {"error": "Not found"})

            def do_POST(self) -> None:
                if self.path == "/search":
                    payload = self._read_json()
                    query = payload.get("query", "")
                    timeout = float(payload.get("timeout", 6.0))
                    # Nicotine+-style result filters applied during collection
                    min_bitrate = payload.get("min_bitrate")  # int, kbps, e.g. 320
                    file_type = payload.get("file_type")  # str, e.g. "mp3" or "flac"
                    free_slot_only = bool(payload.get("free_slot_only", False))
                    results = plugin_instance.perform_search(
                        query,
                        timeout=timeout,
                        min_bitrate=int(min_bitrate) if min_bitrate is not None else None,
                        file_type=str(file_type).lower().lstrip(".") if file_type else None,
                        free_slot_only=free_slot_only,
                    )
                    self._send_json(200, results)
                elif self.path == "/download":
                    payload = self._read_json()
                    user = payload.get("user", "")
                    virtual_path = payload.get("virtual_path", "")
                    size = int(payload.get("size", 0))
                    res = plugin_instance.enqueue_download(user, virtual_path, size)
                    self._send_json(200, res)
                elif self.path == "/clear_finished":
                    count = plugin_instance.clear_finished_downloads()
                    self._send_json(200, {"success": True, "cleared_count": count})
                else:
                    self._send_json(404, {"error": "Not found"})

        try:
            self._server = HTTPServer(("0.0.0.0", BRIDGE_PORT), BridgeHTTPRequestHandler)
            self._server_thread = threading.Thread(
                target=self._server.serve_forever, name="NicotineMCPBridgeHTTP", daemon=True
            )
            self._server_thread.start()
        except Exception:
            pass

    def _stop_server(self) -> None:
        if self._server:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None

    def _on_file_search_response(self, msg: Any) -> None:
        file_list = getattr(msg, "list", None)
        if not file_list:
            return

        user = str(getattr(msg, "username", "") or getattr(msg, "search_username", "") or "")
        free_slots = bool(getattr(msg, "freeulslots", False))
        upload_speed = int(getattr(msg, "ulspeed", 0) or 0)
        in_queue = int(getattr(msg, "inqueue", 0) or 0)
        queue_pos = 0 if free_slots else (in_queue if in_queue > 0 else 1)

        items = []
        for fileinfo in file_list:
            try:
                bitrate = is_vbr = sample_rate = bit_depth = duration = None
                if isinstance(fileinfo, (list, tuple)):
                    if len(fileinfo) >= 5:
                        # (code, name, size, ext, attrs)
                        _code, virtual_path, size, ext, attrs = fileinfo[:5]
                        if attrs is not None:
                            bitrate = getattr(attrs, "bitrate", None)
                            duration = getattr(attrs, "length", None)
                            is_vbr = getattr(attrs, "vbr", None)
                            sample_rate = getattr(attrs, "sample_rate", None)
                            bit_depth = getattr(attrs, "bit_depth", None)
                    elif len(fileinfo) == 4:
                        virtual_path, size, quality, duration = fileinfo
                        if quality is not None and isinstance(quality, (list, tuple)):
                            bitrate = quality[0] if len(quality) > 0 else None
                            is_vbr = quality[1] if len(quality) > 1 else None
                            sample_rate = quality[2] if len(quality) > 2 else None
                            bit_depth = quality[3] if len(quality) > 3 else None
                    else:
                        continue
                else:
                    virtual_path = getattr(fileinfo, "path", getattr(fileinfo, "virtual_path", ""))
                    size = getattr(fileinfo, "size", 0)

                norm_vpath = str(virtual_path).replace("/", "\\")
                filename = norm_vpath.rpartition("\\")[2] or norm_vpath
                folder = norm_vpath.rpartition("\\")[0]
                ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

                # Check if user is known to be offline; if offline skip immediately
                user_status = self.core.users.statuses.get(user)
                if user_status == UserStatus.OFFLINE:
                    continue

                item = {
                    "user": user,
                    "virtual_path": str(virtual_path),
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
                items.append(item)
            except Exception:
                continue

        with self._search_lock:
            if not hasattr(self, "_recent_results"):
                self._recent_results = []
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
            "recent_results_count": len(getattr(self, "_recent_results", [])),
            "search_listeners_count": len(getattr(self, "_search_listeners", [])),
            "core_searches": (
                list(self.core.search.searches.keys())
                if self.core
                and hasattr(self.core, "search")
                and hasattr(self.core.search, "searches")
                else []
            ),
        }
        try:
            import importlib

            gtk_app_mod = importlib.import_module("pynicotine.gtkgui.application")
            application = getattr(gtk_app_mod, "application", None)
            if application and hasattr(application, "window"):
                info["has_window"] = True
                if hasattr(application.window, "search"):
                    search_ui = application.window.search
                    searches = getattr(search_ui, "searches", {})
                    info["gui_search_tokens"] = list(searches.keys())
                    tab_info = []
                    for t, tab in searches.items():
                        all_data = getattr(tab, "all_data", None)
                        tab_info.append(
                            {"token": t, "results_count": len(all_data) if all_data else 0}
                        )
                    info["gui_tabs"] = tab_info
        except Exception as e:
            info["gui_error"] = str(e)
        return info

    def get_downloads(self) -> list[dict[str, Any]]:
        if not self.core.downloads or not hasattr(self.core.downloads, "transfers"):
            return []

        results = []
        for transfer in list(self.core.downloads.transfers.values()):
            try:
                user = str(getattr(transfer, "username", getattr(transfer, "user", "")) or "")
                vpath = str(getattr(transfer, "virtual_path", "") or "")
                filename = vpath.replace("/", "\\").rpartition("\\")[2] or vpath
                size = int(getattr(transfer, "size", 0) or 0)
                current = int(getattr(transfer, "current_byte_offset", 0) or 0)
                speed = int(getattr(transfer, "speed", 0) or 0)
                queue_pos = int(getattr(transfer, "queue_position", 0) or 0)
                raw_status = str(getattr(transfer, "status", ""))

                status_lower = raw_status.lower()
                if "transferring" in status_lower or "downloading" in status_lower:
                    st = "DOWNLOADING"
                elif "finished" in status_lower or "complete" in status_lower:
                    st = "FINISHED"
                elif "getting status" in status_lower:
                    st = "GETTING_STATUS"
                elif "paused" in status_lower:
                    st = "PAUSED"
                elif any(
                    term in status_lower
                    for term in (
                        "closed",
                        "timeout",
                        "error",
                        "logged off",
                        "failed",
                        "not shared",
                        "denied",
                        "cancelled",
                        "filtered",
                    )
                ):
                    st = "FAILED"
                else:
                    st = "QUEUED"

                pct = (current / size * 100.0) if size > 0 else (100.0 if st == "FINISHED" else 0.0)

                results.append(
                    {
                        "id": f"{user}:{vpath}",
                        "user": user,
                        "filename": filename,
                        "virtual_path": vpath,
                        "size_bytes": size,
                        "current_bytes": current,
                        "progress_percent": round(pct, 1),
                        "speed_bps": speed,
                        "queue_position": queue_pos,
                        "status": st,
                    }
                )
            except Exception:
                continue
        return results

    def get_gui_search_results(self) -> list[dict[str, Any]]:
        """Extracts search results from all_data in open search tabs in the Nicotine+ GUI."""
        results = []
        try:
            import importlib

            gtk_app_mod = importlib.import_module("pynicotine.gtkgui.application")
            application = getattr(gtk_app_mod, "application", None)
            if (
                application
                and hasattr(application, "window")
                and hasattr(application.window, "search")
            ):
                search_ui = application.window.search
                searches_dict = getattr(search_ui, "searches", {})
                for _token, tab in searches_dict.items():
                    all_data = getattr(tab, "all_data", None)
                    if all_data:
                        for row in all_data:
                            try:
                                # row is typically a list/tuple or object:
                                # [user, vpath, size, ext, bitrate, is_vbr, speed, inqueue, free_slots, ...]
                                if isinstance(row, (list, tuple)):
                                    user = str(row[0]) if len(row) > 0 else ""
                                    vpath = str(row[1]) if len(row) > 1 else ""
                                    size = (
                                        int(row[2])
                                        if len(row) > 2 and isinstance(row[2], (int, float))
                                        else 0
                                    )
                                    ext = str(row[3]) if len(row) > 3 else ""
                                    bitrate = (
                                        int(row[4])
                                        if len(row) > 4 and isinstance(row[4], (int, float))
                                        else None
                                    )
                                    speed = (
                                        int(row[6])
                                        if len(row) > 6 and isinstance(row[6], (int, float))
                                        else 0
                                    )
                                    inqueue = (
                                        int(row[7])
                                        if len(row) > 7 and isinstance(row[7], (int, float))
                                        else 0
                                    )
                                    free_slot = bool(row[8]) if len(row) > 8 else (inqueue == 0)
                                else:
                                    user = str(getattr(row, "user", getattr(row, "username", "")))
                                    vpath = str(
                                        getattr(
                                            row,
                                            "virtual_path",
                                            getattr(row, "path", getattr(row, "file_path", "")),
                                        )
                                    )
                                    size = int(
                                        getattr(row, "size", getattr(row, "size_bytes", 0)) or 0
                                    )
                                    speed = int(
                                        getattr(row, "speed", getattr(row, "ulspeed", 0)) or 0
                                    )
                                    inqueue = int(
                                        getattr(row, "inqueue", getattr(row, "queue_position", 0))
                                        or 0
                                    )
                                    free_slot = bool(
                                        getattr(
                                            row,
                                            "free_slots",
                                            getattr(row, "has_free_slot", inqueue == 0),
                                        )
                                    )
                                    bitrate = getattr(
                                        row, "bitrate", getattr(row, "bitrate_kbps", None)
                                    )

                                norm_vpath = vpath.replace("/", "\\")
                                filename = norm_vpath.rpartition("\\")[2] or norm_vpath
                                folder = norm_vpath.rpartition("\\")[0]
                                ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

                                results.append(
                                    {
                                        "user": user,
                                        "virtual_path": vpath,
                                        "filename": filename,
                                        "folder": folder,
                                        "size_bytes": size,
                                        "extension": ext,
                                        "bitrate_kbps": int(bitrate)
                                        if bitrate is not None
                                        else None,
                                        "has_free_slot": free_slot,
                                        "queue_position": 0
                                        if free_slot
                                        else (inqueue if inqueue > 0 else 1),
                                        "upload_speed_bps": speed,
                                    }
                                )
                            except Exception:
                                continue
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
        """Trigger a Nicotine+ search and collect peer results.

        Inline filters (applied per-result as responses arrive):
        - min_bitrate: drop results with known bitrate below this threshold
        - file_type: restrict to this extension (e.g. "mp3", "flac")
        - free_slot_only: drop results where the peer has no free upload slot
        """
        collected: list[dict[str, Any]] = []

        def _passes_filters(item: dict[str, Any]) -> bool:
            ext = item.get("extension", "").lower()
            if file_type and ext != file_type.lower():
                return False
            if free_slot_only and not (
                item.get("has_free_slot") or item.get("queue_position") == 0
            ):
                return False
            if min_bitrate is not None:
                br = item.get("bitrate_kbps")
                # Only enforce bitrate for lossy; skip for flac (bitrate may be None)
                if ext != "flac" and br is not None and br < min_bitrate:
                    return False
            return True

        def on_results(items: list[dict[str, Any]]) -> None:
            collected.extend(item for item in items if _passes_filters(item))

        with self._search_lock:
            self._search_listeners.append(on_results)

        try:
            # Trigger search in Nicotine+ core safely on main GTK thread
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
            gui_res = self.get_gui_search_results()
            if gui_res:
                collected = [r for r in gui_res if _passes_filters(r)]

        return collected

    def enqueue_download(self, user: str, virtual_path: str, size: int = 0) -> dict[str, Any]:
        # Refuse to enqueue from a known-offline user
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
