"""Tests for pass-2 findings: score immutability, engine lifecycle, adapter observability."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from nicotine_mcp.adapters.bridge import DesktopBridgeAdapter
from nicotine_mcp.engine import NicotineEngine
from nicotine_mcp.search_helper import filter_and_rank_results, select_best_candidate
from nicotine_mcp.types import SearchFilter, SearchResultItem


def _item(
    user: str = "peer1",
    filename: str = "song.mp3",
    bitrate_kbps: int | None = 320,
    has_free_slot: bool = True,
    **overrides: Any,
) -> SearchResultItem:
    base: dict[str, Any] = {
        "user": user,
        "virtual_path": f"Music/{filename}",
        "filename": filename,
        "folder": "Music",
        "size_bytes": 5_000_000,
        "extension": "mp3",
        "bitrate_kbps": bitrate_kbps,
        "has_free_slot": has_free_slot,
        "queue_position": 0 if has_free_slot else 3,
        "upload_speed_bps": 500_000,
    }
    base.update(overrides)
    return SearchResultItem(**base)


# ── C1: ranking never mutates shared instances ──────────────────────────────


def test_filter_and_rank_does_not_mutate_input_scores() -> None:
    items = [_item(), _item(user="peer2", bitrate_kbps=500)]
    originals = [i.model_copy(deep=True) for i in items]

    ranked = filter_and_rank_results(items, SearchFilter(min_bitrate=320), query="song")

    assert len(ranked) == 2
    for before, after in zip(originals, items, strict=True):
        assert after.score == before.score, "ranking leaked a score onto the input instance"
        assert after == before


def test_second_ranking_with_different_filters_is_not_stale() -> None:
    """Regression: each ranking pass computes scores from pristine inputs."""
    items = [_item(bitrate_kbps=320)]
    first = filter_and_rank_results(items, SearchFilter(min_bitrate=None), query="song")
    second = filter_and_rank_results(
        items, SearchFilter(min_bitrate=320, preferred_format="flac"), query="song"
    )
    # Different criteria legitimately produce different scores; the point is
    # that the second pass starts from pristine data (score was not leaked
    # onto the shared instance by the first pass) and returns fresh instances.
    assert first[0].score != second[0].score
    assert first[0] is not second[0]
    assert items[0].score == 0.0


def test_select_best_candidate_reports_score_of_its_own_pass() -> None:
    """The reason string's Score must come from the selecting pass, not a later one."""
    best, reason = select_best_candidate(
        [_item(bitrate_kbps=320)], min_bitrate=320, preferred_format="mp3", query="song"
    )
    assert best is not None
    assert f"Score: {best.score}" in reason


@pytest.mark.asyncio
async def test_engine_cache_hit_rescores_from_pristine_data(fast_rate_limiter) -> None:
    """Integration: two searches sharing a cache entry with different filters
    must produce independently computed scores."""
    raw_item = _item(bitrate_kbps=320)
    mock_adapter = _CountingStatusAdapter(search_results=[raw_item])
    engine = NicotineEngine(adapter=mock_adapter, rate_limiter=fast_rate_limiter)

    first = await engine.search_and_rank("song", filter_opts=SearchFilter(min_bitrate=None))
    second = await engine.search_and_rank(
        "song", filter_opts=SearchFilter(min_bitrate=320, preferred_format="mp3")
    )

    assert len(first) == len(second) == 1
    assert first[0] is not second[0], "cache returned the same mutated instance twice"
    # The cached raw item itself keeps its pristine default score.
    assert raw_item.score == 0.0


# ── C4: singleton semantics + memoized exclude-user ─────────────────────────


class _CountingStatusAdapter:
    """Mock port that counts get_connection_status calls."""

    def __init__(self, search_results: list[SearchResultItem]) -> None:
        self.search_results = search_results
        self.status_calls = 0

    async def get_connection_status(self):
        self.status_calls += 1

        from nicotine_mcp.types import ConnectionStatus

        return ConnectionStatus(
            connected=True,
            username="local_user",
            server_address="server.slsknet.org:2242",
        )

    async def search(self, query: str, timeout_seconds: float = 6.0):
        return list(self.search_results)

    @staticmethod
    async def enqueue_download(user: str, virtual_path: str, size_bytes: int = 0):
        return f"{user}:{virtual_path}"

    @staticmethod
    async def get_downloads_status():
        return []

    @staticmethod
    async def clear_downloads():
        return 0

    @staticmethod
    async def cancel_download(transfer_id: str):
        return {"success": False, "transfer_id": transfer_id, "message": "not supported"}


@pytest.mark.asyncio
async def test_exclude_user_fetched_once_across_searches(fast_rate_limiter) -> None:
    """Memoization: repeated searches reuse the resolved username (one RTT)."""
    adapter = _CountingStatusAdapter([_item()])
    engine = NicotineEngine(adapter=adapter, rate_limiter=fast_rate_limiter)

    await engine.search_and_rank("song one", use_cache=False)
    await engine.search_and_rank("song two", use_cache=False)

    assert adapter.status_calls == 1


@pytest.mark.asyncio
async def test_failed_status_fetch_is_not_memoized(fast_rate_limiter) -> None:
    """A failed username fetch retries on the next search instead of caching None."""

    class FlakyAdapter(_CountingStatusAdapter):
        def __init__(self) -> None:
            super().__init__([])
            self.fails = 2

        async def get_connection_status(self):  # ty: ignore[missing-override-decorator]
            self.status_calls += 1
            if self.fails > 0:
                self.fails -= 1
                raise RuntimeError("bridge down")

            from nicotine_mcp.types import ConnectionStatus

            return ConnectionStatus(
                connected=True, username="late_user", server_address="server.slsknet.org:2242"
            )

    flaky = FlakyAdapter()
    engine = NicotineEngine(adapter=flaky, rate_limiter=fast_rate_limiter)

    await engine.search_and_rank("a", use_cache=False)
    await engine.search_and_rank("b", use_cache=False)
    assert flaky.status_calls == 2  # failed fetch was retried, not cached

    await engine.search_and_rank("c", use_cache=False)
    assert flaky.status_calls == 3  # success memoized; no further calls
    await engine.search_and_rank("d", use_cache=False)
    assert flaky.status_calls == 3


def test_get_instance_bridge_url_replaces_singleton() -> None:
    """Both params now have identical replace-semantics (regression: bridge_url used to be silently ignored)."""
    try:
        first = NicotineEngine.get_instance(bridge_url="http://127.0.0.1:1111")
        second = NicotineEngine.get_instance(bridge_url="http://127.0.0.1:2222")
        # Passing bridge_url constructs a fresh engine that replaces the singleton...
        assert first is not second
        assert NicotineEngine.get_instance() is second
        # ...and the new URL actually took effect.
        assert second.adapter._base_url == "http://127.0.0.1:2222"  # ty: ignore[unresolved-attribute]
    finally:
        NicotineEngine.reset_instance()


# ── C6: silent drops become observable ──────────────────────────────────────


def test_malformed_search_items_are_dropped_with_warning(caplog) -> None:
    good = _item().model_dump()
    bad = {"user": "x"}  # missing required fields

    with caplog.at_level(logging.WARNING, logger="nicotine_mcp.adapters.bridge"):
        parsed = DesktopBridgeAdapter._parse_search_items([good, bad])

    assert len(parsed) == 1
    assert any("1 malformed" in r.getMessage() for r in caplog.records)


def test_malformed_download_rows_are_dropped_with_warning(caplog) -> None:
    adapter = DesktopBridgeAdapter(base_url="http://127.0.0.1:8088")

    def bad_request(path: str, method: str = "GET", data=None, timeout: float = 5.0):
        return [
            {
                "user": "ok",
                "virtual_path": "p",
                "status": "FINISHED",
                "progress_percent": "not-a-float",
            },
            {"user": "also-ok", "virtual_path": "q", "status": "FINISHED"},
        ]

    adapter.raw_http_request = bad_request  # ty: ignore[invalid-assignment]
    with caplog.at_level(logging.WARNING, logger="nicotine_mcp.adapters.bridge"):
        import asyncio

        items = asyncio.run(adapter.get_downloads_status())

    assert len(items) == 1
    assert any("download status item" in r.getMessage() for r in caplog.records)


# ── Mutation-testing kill tests: pin behaviours tests used to leave unpinned ──


def test_ranked_results_sorted_strictly_descending_by_score() -> None:
    """Kills `reverse=True -> reverse=False` on the ranking sort."""
    items = [
        _item(user="weak", bitrate_kbps=128, has_free_slot=False, queue_position=9),
        _item(user="strong", bitrate_kbps=320),
    ]
    ranked = filter_and_rank_results(items, SearchFilter(min_bitrate=None), query="song")
    scores = [r.score for r in ranked]
    assert scores == sorted(scores, reverse=True)
    assert scores[0] > scores[-1]
    assert ranked[0].user == "strong"


def test_bitrate_exactly_at_minimum_passes_filter() -> None:
    """Kills `>=` -> `>` at the min-bitrate boundary: exactly-at-min must survive."""
    at_min = _item(bitrate_kbps=320)
    below_min = _item(user="peer2", bitrate_kbps=319)
    ranked = filter_and_rank_results([at_min, below_min], SearchFilter(min_bitrate=320))
    # 319 kbps is filtered out; the exact boundary is kept.
    assert [r.user for r in ranked] == ["peer1"]
    assert ranked[0].score > 0


@pytest.mark.parametrize("ext", ["mp3", "flac", "m4a", "aac", "ogg", "opus", "wav"])
def test_all_supported_audio_extensions_pass_without_preference(ext: str) -> None:
    """Kills removal of any member from the supported-extension set."""
    item = _item(extension=ext)
    assert filter_and_rank_results([item], SearchFilter(min_bitrate=None)) != []
