"""Unit tests for search helper, ranking, filtering, and scoring logic."""

import pytest

from nicotine_mcp.search_helper import (
    filter_and_rank_results,
    score_search_result,
    select_best_candidate,
)
from nicotine_mcp.types import (
    SearchFilter,
    SearchResultItem,
)


@pytest.fixture
def sample_results() -> list[SearchResultItem]:
    return [
        SearchResultItem(
            user="user_slow",
            virtual_path="Music\\Rock\\Track1.mp3",
            filename="Track1.mp3",
            folder="Music\\Rock",
            size_bytes=10_000_000,
            extension="mp3",
            bitrate_kbps=320,
            has_free_slot=False,
            queue_position=12,
            upload_speed_bps=50_000,  # 50 KB/s
        ),
        SearchResultItem(
            user="user_fast_free",
            virtual_path="Music\\Rock\\Track1.mp3",
            filename="Track1.mp3",
            folder="Music\\Rock",
            size_bytes=10_000_000,
            extension="mp3",
            bitrate_kbps=320,
            has_free_slot=True,
            queue_position=0,
            upload_speed_bps=5_000_000,  # 5 MB/s
        ),
        SearchResultItem(
            user="user_low_quality",
            virtual_path="Music\\Rock\\Track1.mp3",
            filename="Track1.mp3",
            folder="Music\\Rock",
            size_bytes=4_000_000,
            extension="mp3",
            bitrate_kbps=128,
            has_free_slot=True,
            queue_position=0,
            upload_speed_bps=2_000_000,
        ),
        SearchResultItem(
            user="user_flac",
            virtual_path="Music\\Rock\\Track1.flac",
            filename="Track1.flac",
            folder="Music\\Rock",
            size_bytes=35_000_000,
            extension="flac",
            bitrate_kbps=None,
            sample_rate_hz=44100,
            bit_depth=16,
            has_free_slot=True,
            queue_position=0,
            upload_speed_bps=4_000_000,
        ),
        SearchResultItem(
            user="user_private",
            virtual_path="Private\\Track1.mp3",
            filename="Track1.mp3",
            folder="Private",
            size_bytes=10_000_000,
            extension="mp3",
            bitrate_kbps=320,
            has_free_slot=True,
            queue_position=0,
            upload_speed_bps=5_000_000,
            is_private=True,
        ),
    ]


def test_score_private_file() -> None:
    item = SearchResultItem(
        user="p",
        virtual_path="a",
        filename="a.mp3",
        folder="",
        size_bytes=100,
        extension="mp3",
        is_private=True,
    )
    assert score_search_result(item) == -100000.0


def test_score_flac_24bit() -> None:
    item = SearchResultItem(
        user="u",
        virtual_path="a",
        filename="a.flac",
        folder="",
        size_bytes=100,
        extension="flac",
        bit_depth=24,
    )
    assert score_search_result(item) > 600.0


def test_score_bitrate_penalty() -> None:
    item = SearchResultItem(
        user="u",
        virtual_path="a",
        filename="a.mp3",
        folder="",
        size_bytes=100,
        extension="mp3",
        bitrate_kbps=128,
    )
    score = score_search_result(item, min_bitrate=320)
    assert score < 1000.0


def test_filter_and_rank_advanced_filters(sample_results: list[SearchResultItem]) -> None:
    # Test max_bitrate
    res = filter_and_rank_results(sample_results, SearchFilter(max_bitrate=256))
    assert all(r.bitrate_kbps is None or r.bitrate_kbps <= 256 for r in res)

    # Test require_free_slot
    res = filter_and_rank_results(sample_results, SearchFilter(require_free_slot=True))
    assert all(r.has_free_slot or r.queue_position == 0 for r in res)

    # Test max_queue
    res = filter_and_rank_results(sample_results, SearchFilter(max_queue=5))
    assert all(r.queue_position <= 5 for r in res)

    # Test format filtering with non-matching format
    res = filter_and_rank_results(sample_results, SearchFilter(preferred_format="wav"))
    assert len(res) == 0


def test_select_best_candidate_empty_and_fallbacks() -> None:
    best, reason = select_best_candidate([])
    assert best is None
    assert "No suitable search results" in reason

    # Fallback to lower quality when 320 is requested but only 128 is available
    low_only = [
        SearchResultItem(
            user="low",
            virtual_path="a",
            filename="a.mp3",
            folder="",
            size_bytes=100,
            extension="mp3",
            bitrate_kbps=128,
            has_free_slot=True,
            queue_position=0,
        )
    ]
    best, reason = select_best_candidate(low_only, min_bitrate=320)
    assert best is not None
    assert best.user == "low"


def test_score_flac_when_mp3_preferred() -> None:
    flac_item = SearchResultItem(
        user="u_flac",
        virtual_path="a.flac",
        filename="a.flac",
        folder="",
        size_bytes=30000000,
        extension="flac",
        has_free_slot=False,
        queue_position=2,
    )
    score = score_search_result(flac_item, preferred_format="mp3")
    assert score > 0


def test_filter_and_rank_mp3_and_flac_mix() -> None:
    mix = [
        SearchResultItem(
            user="u1",
            virtual_path="a.mp3",
            filename="a.mp3",
            folder="",
            size_bytes=100,
            extension="mp3",
            bitrate_kbps=320,
        ),
        SearchResultItem(
            user="u2",
            virtual_path="a.flac",
            filename="a.flac",
            folder="",
            size_bytes=100,
            extension="flac",
        ),
    ]
    ranked = filter_and_rank_results(mix, SearchFilter(preferred_format="mp3"))
    assert len(ranked) == 2
