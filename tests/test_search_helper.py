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


def test_score_free_slot_advantage(sample_results: list[SearchResultItem]) -> None:
    score_slow = score_search_result(sample_results[0], min_bitrate=320, preferred_format="mp3")
    score_fast = score_search_result(sample_results[1], min_bitrate=320, preferred_format="mp3")
    assert score_fast > score_slow, (
        "User with free slot and high speed must score significantly higher"
    )


def test_filter_and_rank_excludes_private(sample_results: list[SearchResultItem]) -> None:
    ranked = filter_and_rank_results(sample_results)
    users = [r.user for r in ranked]
    assert "user_private" not in users, "Private files must be filtered out"


def test_filter_by_bitrate(sample_results: list[SearchResultItem]) -> None:
    filter_opts = SearchFilter(min_bitrate=320, preferred_format="mp3")
    ranked = filter_and_rank_results(sample_results, filter_opts)
    for item in ranked:
        if item.extension == "mp3":
            assert item.bitrate_kbps is not None and item.bitrate_kbps >= 320


def test_select_best_candidate_picks_optimal(sample_results: list[SearchResultItem]) -> None:
    best, reason = select_best_candidate(sample_results, min_bitrate=320, preferred_format="mp3")
    assert best is not None
    assert best.user == "user_fast_free"
    assert "user_fast_free" in reason
    assert "Free upload slot" in reason
