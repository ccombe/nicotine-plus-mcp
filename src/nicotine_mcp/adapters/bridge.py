"""Desktop Bridge Adapter implementing SoulseekClientPort via local HTTP REST API."""

from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from nicotine_mcp.types import (
    ConnectionStatus,
    DownloadStatusItem,
    SearchFilter,
    SearchResultItem,
    TransferStatusEnum,
)


class NicotineBridgeError(Exception):
    """Raised when communication with the Nicotine+ bridge fails."""


def _get_wsl_gateway_ip() -> str | None:
    try:
        with open("/proc/net/route") as f:
            for line in f:
                fields = line.strip().split()
                if len(fields) >= 3 and fields[1] == "00000000":
                    gateway_hex = fields[2]
                    octets = [str(int(gateway_hex[i : i + 2], 16)) for i in (6, 4, 2, 0)]
                    return ".".join(octets)
    except Exception:
        pass
    return None


def get_candidate_bridge_urls() -> list[str]:
    explicit = os.environ.get("NICOTINE_BRIDGE_URL")
    if explicit:
        return [explicit]

    # Local IPC loopback endpoints for communicating with desktop plugin
    candidates = ["http://127.0.0.1:8088", "http://localhost:8088"]  # NOSONAR
    if os.path.exists("/proc/version"):
        wsl_ip = _get_wsl_gateway_ip()
        if wsl_ip:
            candidates.insert(0, f"http://{wsl_ip}:8088")  # NOSONAR
    return candidates


class DesktopBridgeAdapter:
    """Adapter communicating with the Nicotine+ Desktop bridge plugin via HTTP."""

    def __init__(self, base_url: str | None = None) -> None:
        self._explicit_url = base_url
        self._base_url: str | None = base_url
        self._http_requester: Callable[..., Any] | None = None

    def _http_request(
        self,
        path: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> Any:
        if self._http_requester is not None:
            return self._http_requester(path, method=method, data=data, timeout=timeout)
        return self._raw_http_request(path, method=method, data=data, timeout=timeout)

    def _resolve_candidate_urls(self) -> list[str]:
        if self._explicit_url:
            return [self._explicit_url]
        if self._base_url:
            return [self._base_url]
        return get_candidate_bridge_urls()

    def _raw_http_request(
        self,
        path: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> Any:
        candidate_urls = self._resolve_candidate_urls()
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
            except Exception as err:
                raise NicotineBridgeError(f"Desktop client bridge error: {err}") from err

        raise NicotineBridgeError(
            f"Unable to connect to Nicotine+ desktop client (checked {candidate_urls}). "
            "Please make sure the Nicotine+ desktop application is running and the "
            "'Nicotine+ MCP Bridge' plugin is enabled in Preferences -> Plugins."
        ) from last_err

    def get_connection_status(self) -> ConnectionStatus:
        try:
            res = self._http_request("status", method="GET", timeout=3.0)
            return ConnectionStatus(
                connected=bool(res.get("connected", False)),
                username=str(res.get("username", "")),
                server_address=str(res.get("server_address", "server.slsknet.org:2242")),
                download_folder=str(res.get("download_folder", "")),
                active_downloads_count=int(res.get("active_downloads_count", 0)),
                queued_downloads_count=int(res.get("queued_downloads_count", 0)),
            )
        except Exception:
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

    async def search(
        self,
        query: str,
        filter_opts: SearchFilter | None = None,
        timeout_seconds: float = 6.0,
    ) -> list[SearchResultItem]:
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
        return self._parse_search_items(raw_results)

    def enqueue_download(
        self,
        user: str,
        virtual_path: str,
        size_bytes: int = 0,
        bitrate: int | None = None,
    ) -> str:
        del bitrate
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
        raw_list = self._http_request("downloads", method="GET", timeout=4.0)
        if not isinstance(raw_list, list):
            if isinstance(raw_list, dict) and "error" in raw_list:
                raise NicotineBridgeError(f"Bridge downloads error: {raw_list['error']}")
            return []

        items: list[DownloadStatusItem] = []
        for d in raw_list:
            if not isinstance(d, dict):
                continue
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
                        error_message=d.get("error_message"),
                    )
                )
            except Exception:
                continue
        return items

    def clear_downloads(self, clear_finished_only: bool = True) -> int:
        del clear_finished_only
        res = self._http_request("clear_finished", method="POST", data={}, timeout=4.0)
        return int(res.get("cleared_count", 0))
