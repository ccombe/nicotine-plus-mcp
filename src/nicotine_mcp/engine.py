"""Nicotine+ Desktop Client Engine Manager and Async Bridge."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import urllib.error
import urllib.request
from typing import Any

from nicotine_mcp.search_helper import (
    clean_track_query,
    clean_tracklist,
    filter_and_rank_results,
    is_placeholder_query,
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

DEFAULT_BRIDGE_URL = "http://127.0.0.1:8088"


def _get_candidate_bridge_urls() -> list[str]:
    urls = []
    env_url = os.environ.get("NICOTINE_BRIDGE_URL")
    if env_url:
        urls.append(env_url)
    urls.append("http://127.0.0.1:8088")
    urls.append("http://localhost:8088")

    # In WSL, resolve Windows host gateway
    try:
        with open("/proc/net/route") as f:
            for line in f:
                fields = line.strip().split()
                if len(fields) >= 3 and fields[1] == "00000000":
                    gateway_hex = fields[2]
                    # hex to ip
                    octets = [str(int(gateway_hex[i : i + 2], 16)) for i in (6, 4, 2, 0)]
                    gw_ip = ".".join(octets)
                    urls.append(f"http://{gw_ip}:8088")
                    break
    except Exception:
        pass
    return list(dict.fromkeys(urls))


class NicotineBridgeError(Exception):
    """Raised when communication with the Nicotine+ Desktop client fails."""


class NicotineEngine:
    """Interfaces with the running Nicotine+ desktop application via the local MCP Bridge plugin."""

    _instance: NicotineEngine | None = None
    _lock = threading.Lock()

    def __init__(self, bridge_url: str | None = None) -> None:
        self._custom_bridge_url = bridge_url
        self._active_bridge_url: str | None = bridge_url

    @classmethod
    def get_instance(cls) -> NicotineEngine:
        with cls._lock:
            if cls._instance is None:
                cls._instance = NicotineEngine()
            return cls._instance

    def _http_request(
        self,
        endpoint: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 10.0,
    ) -> Any:
        candidate_urls = (
            [self._custom_bridge_url]
            if self._custom_bridge_url
            else (
                [self._active_bridge_url]
                if self._active_bridge_url
                else _get_candidate_bridge_urls()
            )
        )

        last_err: Exception | None = None
        for base_url in candidate_urls:
            if not base_url:
                continue
            url = f"{base_url.rstrip('/')}/{endpoint.lstrip('/')}"
            req = urllib.request.Request(url, method=method)
            req.add_header("Content-Type", "application/json")
            req.add_header("Accept", "application/json")

            payload = json.dumps(data).encode("utf-8") if data is not None else None

            try:
                with urllib.request.urlopen(req, data=payload, timeout=timeout) as response:
                    resp_bytes = response.read()
                    self._active_bridge_url = base_url
                    return json.loads(resp_bytes.decode("utf-8"))
            except urllib.error.URLError as err:
                last_err = err
                continue
            except Exception as err:
                raise NicotineBridgeError(f"Desktop client bridge error: {err}") from err

        raise NicotineBridgeError(
            f"Unable to connect to Nicotine+ desktop client (checked {candidate_urls}). "
            "Please make sure the Nicotine+ desktop application is running and the "
            "'Nicotine+ MCP Bridge' plugin is enabled in Preferences -> Plugins."
        ) from last_err

    def get_connection_status(self) -> ConnectionStatus:
        """Returns the current connection information from the running desktop client."""
        try:
            data = self._http_request("status", method="GET", timeout=3.0)
            return ConnectionStatus(
                connected=bool(data.get("connected", False)),
                username=str(data.get("username", "")),
                server_address=str(data.get("server_address", "server.slsknet.org:2242")),
                download_folder=str(data.get("download_folder", "")),
                active_downloads_count=int(data.get("active_downloads_count", 0)),
                queued_downloads_count=int(data.get("queued_downloads_count", 0)),
            )
        except NicotineBridgeError:
            return ConnectionStatus(
                connected=False,
                username="",
                server_address="server.slsknet.org:2242",
                download_folder="",
                active_downloads_count=0,
                queued_downloads_count=0,
            )

    async def _fetch_raw_search_results(
        self,
        loop: asyncio.AbstractEventLoop,
        bridge_payload: dict[str, object],
        timeout_seconds: float,
    ) -> list[dict[str, Any]]:
        raw_results = await loop.run_in_executor(
            None,
            lambda: self._http_request(
                "search",
                method="POST",
                data=bridge_payload,
                timeout=timeout_seconds + 5.0,
            ),
        )
        if not raw_results:
            try:
                gui_results = await loop.run_in_executor(
                    None,
                    lambda: self._http_request("gui_searches", method="GET", timeout=3.0),
                )
                if isinstance(gui_results, list) and gui_results:
                    return gui_results
            except Exception:
                pass
        return raw_results if isinstance(raw_results, list) else []

    @staticmethod
    def _parse_search_items(raw_results: list[dict[str, Any]]) -> list[SearchResultItem]:
        items: list[SearchResultItem] = []
        for r in raw_results:
            try:
                items.append(SearchResultItem(**r))
            except Exception:
                continue
        return items

    async def search_and_rank(
        self,
        query: str,
        filter_opts: SearchFilter | None = None,
        timeout_seconds: float = 6.0,
        max_results: int = 25,
    ) -> list[SearchResultItem]:
        """Performs a search through the desktop client and returns scored results."""
        filter_opts = filter_opts or SearchFilter()
        loop = asyncio.get_running_loop()

        bridge_payload: dict[str, object] = {"query": query, "timeout": timeout_seconds}
        if filter_opts.preferred_format:
            bridge_payload["file_type"] = filter_opts.preferred_format.lower().lstrip(".")
        if filter_opts.min_bitrate is not None:
            bridge_payload["min_bitrate"] = filter_opts.min_bitrate
        if filter_opts.require_free_slot:
            bridge_payload["free_slot_only"] = True

        raw_results = await self._fetch_raw_search_results(loop, bridge_payload, timeout_seconds)
        items = self._parse_search_items(raw_results)

        my_user = None
        try:
            my_user = self.get_connection_status().username
        except Exception:
            pass

        ranked = filter_and_rank_results(items, filter_opts, exclude_user=my_user, query=query)
        return ranked[:max_results]

    def enqueue_download(
        self,
        user: str,
        virtual_path: str,
        size_bytes: int = 0,
        bitrate: int | None = None,
    ) -> str:
        """Enqueues a file directly into the desktop client's transfer queue."""
        res = self._http_request(
            "download",
            method="POST",
            data={"user": user, "virtual_path": virtual_path, "size": size_bytes},
            timeout=5.0,
        )
        if not res.get("success", False):
            raise NicotineBridgeError(res.get("message", "Failed to enqueue download"))
        return f"{user}:{virtual_path}"

    def get_downloads_status(self) -> list[DownloadStatusItem]:
        """Returns the real-time status of all transfers from the desktop client."""
        raw_list = self._http_request("downloads", method="GET", timeout=4.0)
        items: list[DownloadStatusItem] = []
        for d in raw_list:
            try:
                st = str(d.get("status", "QUEUED")).lower()
                status_enum = TransferStatusEnum.QUEUED
                for member in TransferStatusEnum:
                    if member.value == st:
                        status_enum = member
                        break

                items.append(
                    DownloadStatusItem(
                        id=d.get("id", f"{d.get('user', '')}:{d.get('virtual_path', '')}"),
                        user=d.get("user", ""),
                        filename=d.get("filename", ""),
                        virtual_path=d.get("virtual_path", ""),
                        destination_path=d.get("destination_path", ""),
                        size_bytes=int(d.get("size_bytes", 0)),
                        current_bytes=int(d.get("current_bytes", 0)),
                        progress_percent=float(d.get("progress_percent", 0.0)),
                        speed_bps=int(d.get("speed_bps", 0)),
                        queue_position=int(d.get("queue_position", 0)),
                        status=status_enum,
                    )
                )
            except Exception:
                continue
        return items

    def clear_downloads(self, clear_finished_only: bool = True) -> int:
        """Clears completed transfers from the desktop client."""
        res = self._http_request("clear_finished", method="POST", data={}, timeout=4.0)
        return int(res.get("cleared_count", 0))

    @staticmethod
    def _check_skip_query(query: str, cleaned_query: str) -> str | None:
        if not cleaned_query:
            return "Empty or invalid query provided."
        if is_placeholder_query(cleaned_query):
            return f"Placeholder query '{query}' (e.g. unknown track in setlist) skipped."
        return None

    def _try_enqueue_candidate(
        self, best: SearchResultItem, auto_queue: bool
    ) -> tuple[bool, str | None]:
        if not auto_queue:
            return False, None
        try:
            self.enqueue_download(
                user=best.user,
                virtual_path=best.virtual_path,
                size_bytes=best.size_bytes,
                bitrate=best.bitrate_kbps,
            )
            return True, None
        except Exception as err:
            return False, str(err)

    async def _process_single_query(
        self,
        query: str,
        filter_opts: SearchFilter,
        timeout_per_search: float,
        auto_queue: bool,
        min_bitrate_kbps: int | None,
        preferred_format: str,
    ) -> AutoDownloadSelection:
        cleaned_query = (query or "").strip()
        skip_reason = self._check_skip_query(query, cleaned_query)
        if skip_reason:
            return AutoDownloadSelection(
                query=query,
                matched=False,
                selection_reason=skip_reason,
                download_enqueued=False,
            )

        try:
            ranked = await self.search_and_rank(
                query=cleaned_query,
                filter_opts=filter_opts,
                timeout_seconds=timeout_per_search,
                max_results=50,
            )

            my_user = None
            try:
                my_user = self.get_connection_status().username
            except Exception:
                pass

            best, reason = select_best_candidate(
                ranked,
                min_bitrate=min_bitrate_kbps,
                preferred_format=preferred_format,
                exclude_user=my_user,
                query=cleaned_query,
            )
            if best is None:
                return AutoDownloadSelection(
                    query=query,
                    matched=False,
                    selection_reason=reason,
                    download_enqueued=False,
                )

            enqueued, error_msg = self._try_enqueue_candidate(best, auto_queue)
            return AutoDownloadSelection(
                query=query,
                matched=True,
                selected_file=best,
                selection_reason=reason,
                download_enqueued=enqueued,
                error=error_msg,
            )
        except Exception as err:
            return AutoDownloadSelection(
                query=query,
                matched=False,
                selection_reason=f"Search failed: {err}",
                download_enqueued=False,
                error=str(err),
            )

    async def auto_find_and_download(
        self,
        queries: list[str],
        min_bitrate_kbps: int | None = 320,
        preferred_format: str = "mp3",
        auto_queue: bool = True,
        timeout_per_search: float = 6.0,
    ) -> list[AutoDownloadSelection]:
        """Searches for multiple tracks in the desktop client and queues best matches."""
        filter_opts = SearchFilter(
            min_bitrate=min_bitrate_kbps,
            preferred_format=preferred_format,
        )

        if len(queries) == 1 and any(
            marker in queries[0] for marker in ("\n", "](http", "http://", "https://")
        ):
            parsed_queries = clean_tracklist(queries[0])
        else:
            parsed_queries = [clean_track_query(q) if q.strip() else "" for q in queries]

        results: list[AutoDownloadSelection] = []
        for query in parsed_queries:
            sel = await self._process_single_query(
                query=query,
                filter_opts=filter_opts,
                timeout_per_search=timeout_per_search,
                auto_queue=auto_queue,
                min_bitrate_kbps=min_bitrate_kbps,
                preferred_format=preferred_format,
            )
            results.append(sel)

        return results
