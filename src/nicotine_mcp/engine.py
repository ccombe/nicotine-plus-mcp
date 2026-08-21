"""Nicotine+ Headless Engine Manager and Async Event Bridge."""

from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicotine_mcp.search_helper import (
    filter_and_rank_results,
    select_best_candidate,
)
from nicotine_mcp.types import (
    AutoDownloadSelection,
    ConnectionStatus,
    DownloadStatusItem,
    SearchFilter,
    SearchResultItem,
    TransferStatusEnum,
)
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.slskmessages import UserStatus
from pynicotine.transfers import TransferStatus


def _map_transfer_status(status_str: str | None) -> TransferStatusEnum:
    if not status_str:
        return TransferStatusEnum.QUEUED
    status_lower = status_str.lower()
    if "transferring" in status_lower or "downloading" in status_lower:
        return TransferStatusEnum.DOWNLOADING
    if "finished" in status_lower or "complete" in status_lower:
        return TransferStatusEnum.FINISHED
    if "queued" in status_lower:
        return TransferStatusEnum.QUEUED
    if "getting status" in status_lower:
        return TransferStatusEnum.GETTING_STATUS
    if "connecting" in status_lower:
        return TransferStatusEnum.CONNECTING
    if "paused" in status_lower:
        return TransferStatusEnum.PAUSED
    if "filtered" in status_lower:
        return TransferStatusEnum.FILTERED
    if "cancelled" in status_lower or "aborted" in status_lower:
        return TransferStatusEnum.ABORTED
    if any(term in status_lower for term in ("closed", "timeout", "error", "logged off", "failed")):
        return TransferStatusEnum.FAILED
    return TransferStatusEnum.QUEUED


def _detect_system_nicotine_folders() -> tuple[str, str]:
    """Resolves Nicotine+ config and data folders across Linux, macOS, and Windows."""
    home = Path.home()
    if sys.platform == "darwin":
        mac_app_support = home / "Library" / "Application Support" / "nicotine"
        if (mac_app_support / "config").is_file():
            return str(mac_app_support), str(mac_app_support)
    cfg_dir, data_dir = config.get_user_folders()
    return str(cfg_dir), str(data_dir)


class NicotineEngine:
    """Encapsulates the headless Nicotine+ Soulseek client."""

    _instance: NicotineEngine | None = None
    _lock = threading.Lock()

    def __init__(
        self,
        username: str | None = None,
        password: str | None = None,
        download_dir: str | None = None,
        config_dir: str | None = None,
    ) -> None:
        default_cfg_dir, default_data_dir = _detect_system_nicotine_folders()
        self._config_dir = config_dir or os.environ.get("SOULSEEK_CONFIG_DIR", default_cfg_dir)
        self._data_dir = os.environ.get("SOULSEEK_DATA_DIR", default_data_dir)
        self._custom_username = username or os.environ.get("SOULSEEK_USERNAME")
        self._custom_password = password or os.environ.get("SOULSEEK_PASSWORD")
        self._download_dir = download_dir or os.environ.get("SOULSEEK_DOWNLOAD_DIR")

        self._running = False
        self._thread: threading.Thread | None = None
        self._is_connected = False
        self._login_event = threading.Event()
        self._login_error: str | None = None

        # Search listeners: token -> callback(SearchResultItem)
        self._search_listeners: dict[int, list[Callable[[SearchResultItem], None]]] = defaultdict(
            list
        )
        self._search_token_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> NicotineEngine:
        with cls._lock:
            if cls._instance is None:
                cls._instance = NicotineEngine()
            return cls._instance

    def initialize_and_start(self) -> None:
        """Initializes configuration and starts the engine background thread."""
        with self._lock:
            if self._running:
                return

            Path(self._config_dir).mkdir(parents=True, exist_ok=True)

            config.set_config_file(os.path.join(self._config_dir, "config"))
            config.set_data_folder(self._data_dir)
            config.load_config()

            if self._custom_username:
                config.sections["server"]["login"] = self._custom_username
            if self._custom_password:
                config.sections["server"]["passw"] = self._custom_password

            # Use existing Nicotine+ configured download and incomplete folders
            if self._download_dir:
                config.sections["transfers"]["downloaddir"] = self._download_dir
            else:
                self._download_dir = config.sections["transfers"].get("downloaddir")

            if self._download_dir:
                Path(self._download_dir).mkdir(parents=True, exist_ok=True)

            incomplete_dir = config.sections["transfers"].get("incompletedir")
            if incomplete_dir:
                Path(incomplete_dir).mkdir(parents=True, exist_ok=True)

            # Enable search results reception
            config.sections["searches"]["search_results"] = True
            config.sections["searches"]["max_displayed_results"] = 1000

            # Hook events
            events.connect("server-login", self._on_server_login)
            events.connect("server-disconnect", self._on_server_disconnect)
            events.connect("invalid-password", self._on_invalid_password)
            events.connect("invalid-username", self._on_invalid_username)
            events.connect("file-search-response", self._on_file_search_response)

            # Initialize components
            core.init_components(
                enabled_components={
                    "network_thread",
                    "shares",
                    "users",
                    "network_filter",
                    "search",
                    "downloads",
                    "uploads",
                    "statistics",
                }
            )
            core.start()

            self._running = True
            self._thread = threading.Thread(
                target=self._event_loop, name="NicotineEngineLoop", daemon=True
            )
            self._thread.start()

            # Trigger connection if credentials exist
            if config.sections["server"]["login"] and config.sections["server"]["passw"]:
                core.connect()

    def set_credentials(self, username: str, password: str) -> None:
        """Updates Soulseek credentials and triggers reconnect."""
        self._custom_username = username
        self._custom_password = password
        config.sections["server"]["login"] = username
        config.sections["server"]["passw"] = password
        config.write_configuration()
        if self._running:
            self._login_event.clear()
            self._login_error = None
            core.connect()

    def _event_loop(self) -> None:
        """Background thread processing network events and timers."""
        while self._running:
            try:
                events.process_thread_events()
            except Exception:
                pass
            time.sleep(0.05)

    def _on_server_login(self, msg: Any) -> None:
        if getattr(msg, "success", False):
            self._is_connected = True
            self._login_error = None
        else:
            self._is_connected = False
            self._login_error = getattr(msg, "reason", "Login failed")
        self._login_event.set()

    def _on_server_disconnect(self, _msg: Any) -> None:
        self._is_connected = False
        self._login_event.clear()

    def _record_auth_error(self, reason: str) -> None:
        self._is_connected = False
        self._login_error = reason
        self._login_event.set()

    def _on_invalid_password(self, *_args: Any) -> None:
        self._record_auth_error("Invalid password for user")

    def _on_invalid_username(self, *_args: Any) -> None:
        self._record_auth_error("Invalid username")

    def _on_file_search_response(self, msg: Any) -> None:
        token = getattr(msg, "token", None)
        if token is None or not getattr(msg, "list", None):
            return

        with self._search_token_lock:
            listeners = list(self._search_listeners.get(token, []))

        if not listeners:
            return

        user = getattr(msg, "username", "")
        free_slots = bool(getattr(msg, "freeulslots", False))
        upload_speed = int(getattr(msg, "ulspeed", 0) or 0)
        in_queue = int(getattr(msg, "inqueue", 0) or 0)
        if free_slots:
            queue_position = 0
        else:
            queue_position = in_queue if in_queue > 0 else 1

        for fileinfo in msg.list:
            try:
                virtual_path, size, quality, duration = fileinfo
                bitrate = is_vbr = sample_rate = bit_depth = None
                if quality is not None:
                    bitrate, is_vbr, sample_rate, bit_depth = quality

                # Normalise path separators
                norm_vpath = virtual_path.replace("/", "\\")
                filename = norm_vpath.rpartition("\\")[2] or norm_vpath
                folder = norm_vpath.rpartition("\\")[0]
                ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

                item = SearchResultItem(
                    user=user,
                    virtual_path=virtual_path,
                    filename=filename,
                    folder=folder,
                    size_bytes=int(size),
                    extension=ext,
                    bitrate_kbps=int(bitrate) if bitrate is not None else None,
                    is_vbr=bool(is_vbr) if is_vbr is not None else None,
                    duration_seconds=int(duration) if duration is not None else None,
                    sample_rate_hz=int(sample_rate) if sample_rate is not None else None,
                    bit_depth=int(bit_depth) if bit_depth is not None else None,
                    has_free_slot=free_slots,
                    queue_position=queue_position,
                    upload_speed_bps=upload_speed,
                    is_private=False,
                )

                for listener in listeners:
                    try:
                        listener(item)
                    except Exception:
                        pass
            except Exception:
                continue

    async def ensure_connected(self, timeout_seconds: float = 10.0) -> None:
        """Ensures that the engine is started and logged in."""
        self.initialize_and_start()

        if self._is_connected:
            return

        if not config.sections["server"]["login"] or not config.sections["server"]["passw"]:
            raise ValueError(
                "Soulseek credentials are not configured. Please provide SOULSEEK_USERNAME and "
                "SOULSEEK_PASSWORD environment variables or use the set_credentials tool."
            )

        if not core.users or core.users.login_status != UserStatus.ONLINE:
            core.connect()

        # Wait for connection
        start = time.time()
        while time.time() - start < timeout_seconds:
            if self._is_connected:
                return
            if self._login_error:
                raise ConnectionError(f"Soulseek login failed: {self._login_error}")
            await asyncio.sleep(0.2)

        if not self._is_connected:
            raise TimeoutError("Timed out waiting to connect to Soulseek server.")

    async def search(
        self,
        query: str,
        timeout_seconds: float = 6.0,
    ) -> list[SearchResultItem]:
        """Performs a network search and collects incoming results for the given duration."""
        await self.ensure_connected()

        if not core.search:
            raise RuntimeError("Search component is not initialized.")

        results: list[SearchResultItem] = []
        token_holder: list[int] = []

        def on_item(item: SearchResultItem) -> None:
            results.append(item)

        # Increment token and register listener
        token = core.search._token = core.search._token + 1 if hasattr(core.search, "_token") else 1
        core.search.add_allowed_token(token)
        token_holder.append(token)

        with self._search_token_lock:
            self._search_listeners[token].append(on_item)

        # Trigger search
        core.search.do_search(query, mode="global")

        try:
            await asyncio.sleep(timeout_seconds)
        finally:
            core.search.remove_allowed_token(token)
            with self._search_token_lock:
                self._search_listeners.pop(token, None)

        return results

    async def search_and_rank(
        self,
        query: str,
        filter_opts: SearchFilter | None = None,
        timeout_seconds: float = 6.0,
        max_results: int = 25,
    ) -> list[SearchResultItem]:
        """Performs a network search, applies quality/queue filters, and returns ranked candidates."""
        raw_results = await self.search(query=query, timeout_seconds=timeout_seconds)
        ranked = filter_and_rank_results(raw_results, filter_opts)
        return ranked[:max_results]

    async def auto_find_and_download(
        self,
        queries: list[str],
        min_bitrate_kbps: int | None = 320,
        preferred_format: str = "mp3",
        auto_queue: bool = True,
        timeout_per_search: float = 6.0,
    ) -> list[AutoDownloadSelection]:
        """Processes track queries, selects the optimal candidate for each, and enqueues downloads."""
        selections: list[AutoDownloadSelection] = []

        for q in queries:
            query_str = q.strip()
            if not query_str:
                continue

            try:
                raw_results = await self.search(query=query_str, timeout_seconds=timeout_per_search)
                best_match, reason = select_best_candidate(
                    raw_results,
                    min_bitrate=min_bitrate_kbps,
                    preferred_format=preferred_format,
                )

                enqueued = False
                if best_match and auto_queue:
                    self.enqueue_download(
                        user=best_match.user,
                        virtual_path=best_match.virtual_path,
                        size_bytes=best_match.size_bytes,
                        bitrate=best_match.bitrate_kbps,
                    )
                    enqueued = True

                selections.append(
                    AutoDownloadSelection(
                        query=query_str,
                        matched=best_match is not None,
                        selected_file=best_match,
                        selection_reason=reason,
                        download_enqueued=enqueued,
                    )
                )
            except Exception as exc:
                selections.append(
                    AutoDownloadSelection(
                        query=query_str,
                        matched=False,
                        selected_file=None,
                        selection_reason=f"Search failed: {exc}",
                        download_enqueued=False,
                        error=str(exc),
                    )
                )

        return selections

    def enqueue_download(
        self,
        user: str,
        virtual_path: str,
        size_bytes: int = 0,
        bitrate: int | None = None,
    ) -> str:
        """Enqueues a file for download."""
        self.initialize_and_start()
        if not core.downloads:
            raise RuntimeError("Downloads component is not initialized.")

        file_attrs = None
        if bitrate is not None:
            file_attrs = [bitrate, 0]  # format used by pynicotine transfers

        core.downloads.enqueue_download(
            username=user,
            virtual_path=virtual_path,
            size=size_bytes,
            file_attributes=file_attrs,
            bypass_filter=True,
        )
        return f"{user}:{virtual_path}"

    def get_downloads_status(self) -> list[DownloadStatusItem]:
        """Returns the current state of all active and queued downloads."""
        self.initialize_and_start()
        statuses: list[DownloadStatusItem] = []
        if not core.downloads or not hasattr(core.downloads, "transfers"):
            return statuses

        for _key, transfer in list(core.downloads.transfers.items()):
            try:
                user = getattr(transfer, "username", "")
                virtual_path = getattr(transfer, "virtual_path", "")
                norm_vpath = virtual_path.replace("/", "\\")
                filename = norm_vpath.rpartition("\\")[2] or norm_vpath
                size = int(getattr(transfer, "size", 0) or 0)
                current = int(getattr(transfer, "current_byte_offset", 0) or 0)
                speed = int(getattr(transfer, "speed", 0) or 0)
                queue_pos = int(getattr(transfer, "queue_position", 0) or 0)
                raw_status = str(getattr(transfer, "status", ""))

                status_enum = _map_transfer_status(raw_status)
                pct = (
                    (current / size * 100.0)
                    if size > 0
                    else (100.0 if status_enum == TransferStatusEnum.FINISHED else 0.0)
                )

                dest = str(getattr(transfer, "folder_path", "") or self._download_dir or "")
                full_dest = os.path.join(dest, filename)

                statuses.append(
                    DownloadStatusItem(
                        id=f"{user}:{virtual_path}",
                        user=user,
                        filename=filename,
                        virtual_path=virtual_path,
                        destination_path=full_dest,
                        size_bytes=size,
                        current_bytes=current,
                        progress_percent=round(pct, 1),
                        speed_bps=speed,
                        queue_position=queue_pos,
                        status=status_enum,
                    )
                )
            except Exception:
                continue

        return statuses

    def clear_downloads(self, clear_finished_only: bool = True) -> int:
        """Clears completed or all downloads."""
        self.initialize_and_start()
        if not core.downloads or not hasattr(core.downloads, "transfers"):
            return 0
        count = 0
        if clear_finished_only:
            finished = [
                t
                for t in core.downloads.transfers.values()
                if getattr(t, "status", "") == TransferStatus.FINISHED
            ]
            count = len(finished)
            core.downloads.clear_downloads(statuses=[TransferStatus.FINISHED])
        else:
            count = len(core.downloads.transfers)
            core.downloads.clear_downloads()
        return count

    def get_connection_status(self) -> ConnectionStatus:
        """Returns the current connection information."""
        self.initialize_and_start()
        downloads = self.get_downloads_status()
        active = sum(1 for d in downloads if d.status == TransferStatusEnum.DOWNLOADING)
        queued = sum(
            1
            for d in downloads
            if d.status in (TransferStatusEnum.QUEUED, TransferStatusEnum.GETTING_STATUS)
        )

        server_tuple = config.sections.get("server", {}).get("server", ("server.slsknet.org", 2242))
        server_str = (
            f"{server_tuple[0]}:{server_tuple[1]}"
            if isinstance(server_tuple, (list, tuple))
            else str(server_tuple)
        )

        return ConnectionStatus(
            connected=self._is_connected,
            username=config.sections.get("server", {}).get("login") or self._custom_username,
            server_address=server_str,
            download_folder=config.sections.get("transfers", {}).get(
                "downloaddir", self._download_dir
            ),
            active_downloads_count=active,
            queued_downloads_count=queued,
        )

    def shutdown(self) -> None:
        """Gracefully stops the client."""
        with self._lock:
            if not self._running:
                return
            self._running = False
            try:
                core.quit()
            except Exception:
                pass
