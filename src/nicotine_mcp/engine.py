"""Nicotine+ Core Engine & Orchestrator (Hexagonal Architecture).

Coordinates domain scoring, tracklist parsing, and batch download operations
by delegating to an interchangeable SoulseekClientPort adapter (Desktop Bridge,
Headless daemon, or Mock test adapter).
"""

from __future__ import annotations

import os
import threading
from typing import Any

from nicotine_mcp.adapters import (
    DesktopBridgeAdapter,
    NicotineBridgeError,
    create_adapter,
)
from nicotine_mcp.adapters.bridge import get_candidate_bridge_urls
from nicotine_mcp.exceptions import SoulseekRateLimitError
from nicotine_mcp.ports import SoulseekClientPort
from nicotine_mcp.rate_limiter import SearchResultCache, SoulseekRateLimiter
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
)

_get_candidate_bridge_urls = get_candidate_bridge_urls

__all__ = [
    "NicotineBridgeError",
    "NicotineEngine",
    "SearchResultCache",
    "SoulseekRateLimitError",
    "SoulseekRateLimiter",
    "_get_candidate_bridge_urls",
]


class NicotineEngine:
    """Core domain orchestrator for search ranking and batch downloads.

    Delegates transport calls to a pluggable SoulseekClientPort adapter.
    """

    _instance: NicotineEngine | None = None
    _lock = threading.Lock()

    def __init__(
        self,
        bridge_url: str | None = None,
        adapter: SoulseekClientPort | None = None,
        rate_limiter: SoulseekRateLimiter | None = None,
        search_cache: SearchResultCache | None = None,
    ) -> None:
        self._custom_bridge_url = bridge_url
        if adapter is not None:
            self._adapter = adapter
        elif bridge_url is not None:
            self._adapter = DesktopBridgeAdapter(base_url=bridge_url)
        else:
            self._adapter = create_adapter()

        if rate_limiter is not None:
            self._rate_limiter = rate_limiter
        elif "PYTEST_CURRENT_TEST" in os.environ:
            self._rate_limiter = SoulseekRateLimiter(
                min_interval_seconds=0.0, jitter_range=(0.0, 0.0)
            )
        else:
            self._rate_limiter = SoulseekRateLimiter(
                min_interval_seconds=3.5, jitter_range=(0.1, 0.5)
            )

        self._search_cache = search_cache or SearchResultCache()

        if isinstance(self._adapter, DesktopBridgeAdapter):
            self._adapter._http_requester = lambda *args, **kwargs: self._http_request(
                *args, **kwargs
            )

    @property
    def adapter(self) -> SoulseekClientPort:
        """Access the underlying SoulseekClientPort adapter."""
        return self._adapter

    @property
    def rate_limiter(self) -> SoulseekRateLimiter:
        """Access the attached SoulseekRateLimiter."""
        return self._rate_limiter

    @property
    def search_cache(self) -> SearchResultCache:
        """Access the search result TTL cache."""
        return self._search_cache

    @classmethod
    def get_instance(
        cls,
        bridge_url: str | None = None,
        adapter: SoulseekClientPort | None = None,
    ) -> NicotineEngine:
        """Returns or instantiates a thread-safe singleton NicotineEngine."""
        with cls._lock:
            if cls._instance is None or adapter is not None:
                cls._instance = cls(bridge_url=bridge_url, adapter=adapter)
            return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Resets the singleton instance (useful for unit testing)."""
        with cls._lock:
            cls._instance = None

    def _raw_http_request(
        self,
        endpoint: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 3.0,
    ) -> dict[str, Any]:
        """Backward-compatibility proxy to _http_request."""
        return self._http_request(endpoint, method=method, data=data, timeout=timeout)

    def _http_request(
        self,
        endpoint: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 10.0,
    ) -> Any:
        """Sends an HTTP request to the bridge client."""
        if isinstance(self._adapter, DesktopBridgeAdapter):
            return self._adapter._raw_http_request(
                endpoint, method=method, data=data, timeout=timeout
            )
        raise NicotineBridgeError("Current adapter does not support raw HTTP requests.")

    def get_connection_status(self) -> ConnectionStatus:
        """Returns the current connection information from the backend."""
        return self._adapter.get_connection_status()

    async def search_and_rank(
        self,
        query: str,
        filter_opts: SearchFilter | None = None,
        timeout_seconds: float = 6.0,
        max_results: int = 25,
        use_cache: bool = True,
    ) -> list[SearchResultItem]:
        """Performs a search through the adapter and returns scored results with rate limiting."""
        filter_opts = filter_opts or SearchFilter()

        # Check in-memory query cache
        raw_items: list[SearchResultItem] | None = None
        if use_cache:
            raw_items = self._search_cache.get(query)

        if raw_items is None:
            # Enforce rate limiter spacing and ban protection
            await self._rate_limiter.acquire()
            raw_items = await self._adapter.search(
                query=query,
                filter_opts=filter_opts,
                timeout_seconds=timeout_seconds,
            )
            if use_cache:
                self._search_cache.set(query, raw_items)

        my_user = None
        try:
            my_user = self.get_connection_status().username
        except Exception:
            pass

        ranked = filter_and_rank_results(raw_items, filter_opts, exclude_user=my_user, query=query)
        return ranked[:max_results]

    def enqueue_download(
        self,
        user: str,
        virtual_path: str,
        size_bytes: int = 0,
        bitrate: int | None = None,
    ) -> str:
        """Enqueues a file directly into the client transfer queue."""
        return self._adapter.enqueue_download(
            user=user,
            virtual_path=virtual_path,
            size_bytes=size_bytes,
            bitrate=bitrate,
        )

    def get_downloads_status(self) -> list[DownloadStatusItem]:
        """Returns the real-time status of all transfers."""
        return self._adapter.get_downloads_status()

    def clear_downloads(self, clear_finished_only: bool = True) -> int:
        """Clears completed transfers."""
        return self._adapter.clear_downloads(clear_finished_only=clear_finished_only)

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
        """Searches for multiple tracks and queues best matches."""
        filter_opts = SearchFilter(
            min_bitrate=min_bitrate_kbps,
            preferred_format=preferred_format,
        )

        if len(queries) == 1 and any(marker in queries[0] for marker in ("\n", "](http", "://")):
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
