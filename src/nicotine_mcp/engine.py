"""Nicotine+ Core Engine & Orchestrator (Hexagonal Architecture).

Coordinates domain scoring, tracklist parsing, and batch download operations
by delegating to an interchangeable SoulseekClientPort adapter (Desktop Bridge
or Mock test adapter).
"""

from __future__ import annotations

import threading

from nicotine_mcp.adapters import DesktopBridgeAdapter, create_adapter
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

__all__ = ["NicotineEngine"]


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

        self._rate_limiter = rate_limiter or SoulseekRateLimiter(
            min_interval_seconds=3.5, jitter_range=(0.1, 0.5)
        )
        self._search_cache = search_cache or SearchResultCache()
        self._exclude_user: str | None = None
        self._exclude_user_resolved = False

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
        """Returns or instantiates a thread-safe singleton NicotineEngine.

        Passing either ``adapter`` or ``bridge_url`` constructs a fresh engine
        and replaces the singleton; calling with no arguments reuses the
        existing instance.
        """
        with cls._lock:
            if cls._instance is None or adapter is not None or bridge_url is not None:
                cls._instance = cls(bridge_url=bridge_url, adapter=adapter)
            return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Resets the singleton instance (useful for unit testing)."""
        with cls._lock:
            cls._instance = None

    async def get_connection_status(self) -> ConnectionStatus:
        """Returns the current connection information from the backend."""
        return await self._adapter.get_connection_status()

    async def search_and_rank(
        self,
        query: str,
        filter_opts: SearchFilter | None = None,
        timeout_seconds: float = 6.0,
        max_results: int = 25,
        use_cache: bool = True,
        exclude_user: str | None = None,
    ) -> list[SearchResultItem]:
        """Performs a search through the adapter and returns scored results with rate limiting."""
        filter_opts = filter_opts or SearchFilter()

        raw_items: list[SearchResultItem] | None = None
        if use_cache:
            raw_items = self._search_cache.get(query)

        if raw_items is None:
            await self._rate_limiter.acquire()
            raw_items = await self._adapter.search(
                query=query,
                filter_opts=filter_opts,
                timeout_seconds=timeout_seconds,
            )
            if use_cache:
                self._search_cache.set(query, raw_items)

        if exclude_user is None:
            exclude_user = await self._resolve_exclude_user()

        ranked = filter_and_rank_results(
            raw_items, filter_opts, exclude_user=exclude_user, query=query
        )
        return ranked[:max_results]

    async def _resolve_exclude_user(self) -> str | None:
        """Returns the local client's username so its own shares are excluded from results.

        Memoized after the first successful fetch — a username essentially never
        changes mid-session, so repeated searches pay no extra status round-trip.
        Failed fetches are not memoized (they retry next search, returning None).
        """
        if self._exclude_user_resolved:
            return self._exclude_user
        try:
            self._exclude_user = (await self.get_connection_status()).username or None
            self._exclude_user_resolved = True
        except Exception:
            return None
        return self._exclude_user

    async def enqueue_download(self, user: str, virtual_path: str, size_bytes: int = 0) -> str:
        """Enqueues a file directly into the client transfer queue."""
        return await self._adapter.enqueue_download(
            user=user,
            virtual_path=virtual_path,
            size_bytes=size_bytes,
        )

    async def get_downloads_status(self) -> list[DownloadStatusItem]:
        """Returns the real-time status of all transfers."""
        return await self._adapter.get_downloads_status()

    async def clear_downloads(self) -> int:
        """Clears completed transfers."""
        return await self._adapter.clear_downloads()

    @staticmethod
    def _check_skip_query(query: str, cleaned_query: str) -> str | None:
        if not cleaned_query:
            return "Empty or invalid query provided."
        if is_placeholder_query(cleaned_query):
            return f"Placeholder query '{query}' (e.g. unknown track in setlist) skipped."
        return None

    async def _try_enqueue_candidate(
        self, best: SearchResultItem, auto_queue: bool
    ) -> tuple[bool, str | None]:
        if not auto_queue:
            return False, None
        try:
            await self.enqueue_download(
                user=best.user,
                virtual_path=best.virtual_path,
                size_bytes=best.size_bytes,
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
        exclude_user: str | None,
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
                exclude_user=exclude_user,
            )

            best, reason = select_best_candidate(
                ranked,
                min_bitrate=min_bitrate_kbps,
                preferred_format=preferred_format,
                exclude_user=exclude_user,
                query=cleaned_query,
            )
            if best is None:
                return AutoDownloadSelection(
                    query=query,
                    matched=False,
                    selection_reason=reason,
                    download_enqueued=False,
                )

            enqueued, error_msg = await self._try_enqueue_candidate(best, auto_queue)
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

        exclude_user = await self._resolve_exclude_user()

        results: list[AutoDownloadSelection] = []
        for query in parsed_queries:
            sel = await self._process_single_query(
                query=query,
                filter_opts=filter_opts,
                timeout_per_search=timeout_per_search,
                auto_queue=auto_queue,
                min_bitrate_kbps=min_bitrate_kbps,
                preferred_format=preferred_format,
                exclude_user=exclude_user,
            )
            results.append(sel)

        return results
