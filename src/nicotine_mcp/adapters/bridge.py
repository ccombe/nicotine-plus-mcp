"""Desktop Bridge Adapter implementing SoulseekClientPort via local HTTP REST API."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import urllib.error
import urllib.request
from typing import Any

from pydantic import ValidationError

from nicotine_mcp.exceptions import NicotineBridgeError
from nicotine_mcp.types import (
    ConnectionStatus,
    DownloadStatusItem,
    SearchFilter,
    SearchResultItem,
    TransferStatusEnum,
)

logger = logging.getLogger(__name__)


def _get_wsl_gateway_ip() -> str | None:
    try:
        with open("/proc/net/route") as f:
            for line in f:
                fields = line.strip().split()
                if len(fields) >= 3 and fields[1] == "00000000":
                    gateway_hex = fields[2]
                    octets = [str(int(gateway_hex[i : i + 2], 16)) for i in (6, 4, 2, 0)]
                    return ".".join(octets)
    except OSError:
        pass
    return None


def get_candidate_bridge_urls() -> list[str]:
    explicit = os.environ.get("NICOTINE_BRIDGE_URL")
    if explicit:
        return [explicit]

    candidates = ["http://127.0.0.1:8088", "http://localhost:8088"]  # NOSONAR local IPC
    if os.path.exists("/proc/version"):
        wsl_ip = _get_wsl_gateway_ip()
        if wsl_ip:
            candidates.insert(0, f"http://{wsl_ip}:8088")  # NOSONAR local IPC
    return candidates


# Explicit translation of the bridge plugin's wire status vocabulary
# (see nicotine_plugin _determine_transfer_status) onto TransferStatusEnum.
# Keys must cover every string _determine_transfer_status can emit — pinned
# by tests/test_plugin_helpers.py::test_status_vocabularies_stay_in_sync.
# Unmapped statuses become UNKNOWN instead of silently masquerading as QUEUED.
_PLUGIN_STATUS_MAP: dict[str, TransferStatusEnum] = {
    "queued": TransferStatusEnum.QUEUED,
    "waiting": TransferStatusEnum.WAITING_FOR_UPLOAD,
    "initializing": TransferStatusEnum.CONNECTING,
    "establishing": TransferStatusEnum.CONNECTING,
    "getting_status": TransferStatusEnum.GETTING_STATUS,
    "downloading": TransferStatusEnum.DOWNLOADING,
    "finished": TransferStatusEnum.FINISHED,
    "paused": TransferStatusEnum.PAUSED,
    "filtered": TransferStatusEnum.FILTERED,
    "aborted": TransferStatusEnum.ABORTED,
    "failed": TransferStatusEnum.FAILED,
    "cancelled": TransferStatusEnum.FAILED,
    "disconnected": TransferStatusEnum.FAILED,
    "rejected": TransferStatusEnum.FAILED,
    "unknown": TransferStatusEnum.UNKNOWN,
}


class DesktopBridgeAdapter:
    """Adapter communicating with the Nicotine+ Desktop bridge plugin via HTTP."""

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url: str | None = base_url

    def resolve_candidate_urls(self) -> list[str]:
        if self._base_url:
            return [self._base_url]
        return get_candidate_bridge_urls()

    def raw_http_request(
        self,
        path: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> Any:
        candidate_urls = self.resolve_candidate_urls()
        last_err: Exception | None = None
        for base in candidate_urls:
            url = f"{base.rstrip('/')}/{path.lstrip('/')}"
            body = json.dumps(data).encode("utf-8") if data is not None else None
            headers = {"Content-Type": "application/json", "Accept": "application/json"}
            req = urllib.request.Request(url, data=body, headers=headers, method=method)

            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    self._base_url = base
                    raw = resp.read().decode("utf-8")
                    return json.loads(raw) if raw else {}
            except urllib.error.URLError as err:
                last_err = err
                continue
            except (OSError, ValueError) as err:
                raise NicotineBridgeError(f"Desktop client bridge error: {err}") from err

        raise NicotineBridgeError(
            f"Unable to connect to Nicotine+ desktop client (checked {candidate_urls}). "
            "Please make sure the Nicotine+ desktop application is running and the "
            "'Nicotine+ MCP Bridge' plugin is enabled in Preferences -> Plugins."
        ) from last_err

    async def _run_http(
        self,
        path: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> Any:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, lambda: self.raw_http_request(path, method=method, data=data, timeout=timeout)
        )

    def probe_bridge(self, timeout: float = 1.5) -> dict[str, Any]:
        """Synchronously probe the bridge /status endpoint using full URL resolution.

        Returns the status payload as a dict, or an empty dict when the bridge
        is unreachable. Single source of truth for "where is the bridge and is
        it alive" — reuse this instead of hand-rolling urllib calls.
        """
        try:
            res = self.raw_http_request("status", timeout=timeout)
        except NicotineBridgeError:
            return {}
        return res if isinstance(res, dict) else {}

    async def get_connection_status(self) -> ConnectionStatus:
        try:
            res = await self._run_http("status", method="GET", timeout=3.0)
            return ConnectionStatus(
                connected=bool(res.get("connected", False)),
                username=str(res.get("username", "")),
                server_address=str(res.get("server_address", "server.slsknet.org:2242")),
                download_folder=str(res.get("download_folder", "")),
                active_downloads_count=int(res.get("active_downloads_count", 0)),
                queued_downloads_count=int(res.get("queued_downloads_count", 0)),
            )
        except (NicotineBridgeError, KeyError, TypeError, ValueError):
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
        bridge_payload: dict[str, object],
        timeout_seconds: float,
    ) -> list[dict[str, Any]]:
        raw_results = await self._run_http(
            "search",
            method="POST",
            data=bridge_payload,
            timeout=timeout_seconds + 5.0,
        )
        if not raw_results:
            try:
                gui_results = await self._run_http("gui_searches", method="GET", timeout=3.0)
                if isinstance(gui_results, list) and gui_results:
                    return gui_results
            except (NicotineBridgeError, OSError, ValueError):
                pass
        return raw_results if isinstance(raw_results, list) else []

    @staticmethod
    def _parse_search_items(raw_results: list[dict[str, Any]]) -> list[SearchResultItem]:
        items: list[SearchResultItem] = []
        dropped = 0
        sample: Any = None
        for r in raw_results:
            try:
                items.append(SearchResultItem(**r))
            except ValidationError:
                dropped += 1
                if sample is None:
                    sample = r
        if dropped:
            logger.warning(
                "Bridge returned %d malformed search result(s); dropped (sample keys: %s)",
                dropped,
                sorted(sample.keys()) if isinstance(sample, dict) else type(sample).__name__,
            )
        return items

    async def search(
        self,
        query: str,
        filter_opts: SearchFilter | None = None,
        timeout_seconds: float = 6.0,
    ) -> list[SearchResultItem]:
        filter_opts = filter_opts or SearchFilter()

        bridge_payload: dict[str, object] = {"query": query, "timeout": timeout_seconds}
        if filter_opts.preferred_format:
            bridge_payload["file_type"] = filter_opts.preferred_format.lower().lstrip(".")
        if filter_opts.min_bitrate is not None:
            bridge_payload["min_bitrate"] = filter_opts.min_bitrate
        if filter_opts.require_free_slot:
            bridge_payload["free_slot_only"] = True

        raw_results = await self._fetch_raw_search_results(bridge_payload, timeout_seconds)
        return self._parse_search_items(raw_results)

    async def enqueue_download(self, user: str, virtual_path: str, size_bytes: int = 0) -> str:
        res = await self._run_http(
            "download",
            method="POST",
            data={"user": user, "virtual_path": virtual_path, "size": size_bytes},
            timeout=5.0,
        )
        if not isinstance(res, dict) or not res.get("success", False):
            message = (
                res.get("message", "Failed to enqueue download")
                if isinstance(res, dict)
                else "Failed to enqueue download"
            )
            raise NicotineBridgeError(message)
        return f"{user}:{virtual_path}"

    async def get_downloads_status(self) -> list[DownloadStatusItem]:
        raw_list = await self._run_http("downloads", method="GET", timeout=4.0)
        if not isinstance(raw_list, list):
            if isinstance(raw_list, dict) and "error" in raw_list:
                raise NicotineBridgeError(f"Bridge downloads error: {raw_list['error']}")
            return []

        items: list[DownloadStatusItem] = []
        dropped = 0
        for d in raw_list:
            if not isinstance(d, dict):
                continue
            try:
                st = str(d.get("status", "")).lower()
                status_enum = _PLUGIN_STATUS_MAP.get(st, TransferStatusEnum.UNKNOWN)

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
                        error_message=d.get("error_message"),
                    )
                )
            except (KeyError, TypeError, ValueError):
                dropped += 1
                continue
        if dropped:
            logger.warning("Bridge returned %d malformed download status item(s); dropped", dropped)
        return items

    async def clear_downloads(self) -> int:
        res = await self._run_http("clear_finished", method="POST", data={}, timeout=4.0)
        if not isinstance(res, dict):
            raise NicotineBridgeError(f"Unexpected clear_finished response: {type(res).__name__}")
        return int(res.get("cleared_count", 0))
