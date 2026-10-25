"""Unit tests for search helper, ranking, filtering, and scoring logic."""

import pytest

from nicotine_mcp.search_helper import (
    clean_track_query,
    clean_tracklist,
    filter_and_rank_results,
    is_placeholder_query,
    score_search_result,
    select_best_candidate,
)
from nicotine_mcp.types import (
    SearchFilter,
    SearchResultItem,
)


def test_clean_track_query() -> None:
    assert (
        clean_track_query("[0:31](https://youtube.com/watch?v=123) Midland - Final Credits")
        == "Midland - Final Credits"
    )
    assert clean_track_query("1. Daft Punk - One More Time") == "Daft Punk - One More Time"
    assert clean_track_query("[05:40] Kavinsky - Nightcall") == "Kavinsky - Nightcall"
    assert clean_track_query("14:30 Hardsoul - Back Together") == "Hardsoul - Back Together"
    assert clean_track_query("https://youtube.com/watch?v=xyz") == ""


def test_clean_tracklist_markdown_and_raw_timestamps() -> None:
    raw = "[0:31](https://youtube.com/1) Artist1 - Track1 [5:40](https://youtube.com/2) Artist2 - Track2 10:05 Artist3 - Track3"
    cleaned = clean_tracklist(raw)
    assert len(cleaned) == 3
    assert cleaned[0] == "Artist1 - Track1"
    assert cleaned[1] == "Artist2 - Track2"
    assert cleaned[2] == "Artist3 - Track3"


def test_clean_tracklist_from_list_of_lines() -> None:
    lines = [
        "[0:31](https://youtube.com/watch?v=123) Midland - Final Credits",
        "05:40 Lucas Aoki, sone. - Adagio",
        "10:05 ID - ID",
    ]
    cleaned = clean_tracklist(lines)
    assert len(cleaned) == 3
    assert cleaned[0] == "Midland - Final Credits"
    assert cleaned[1] == "Lucas Aoki, sone. - Adagio"
    assert cleaned[2] == "ID - ID"


def test_is_placeholder_query() -> None:
    assert is_placeholder_query("ID - ID") is True
    assert is_placeholder_query("ID-ID") is True
    assert is_placeholder_query("[ID] - [ID]") is True
    assert is_placeholder_query("??? - ???") is True
    assert is_placeholder_query("Unknown - Unknown") is True
    assert is_placeholder_query("ID") is True
    assert is_placeholder_query("   ") is True
    assert is_placeholder_query("") is True
    assert is_placeholder_query("TBA") is True
    assert is_placeholder_query("TBA - TBA") is True

    # Real queries should not be placeholders
    assert is_placeholder_query("Daft Punk - One More Time") is False
    assert is_placeholder_query("Kavinsky - Nightcall") is False
    assert is_placeholder_query("Justice - Genesis") is False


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
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=1_000_000,
    )
    assert score_search_result(item, preferred_format="flac") > 2000.0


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
    # 128kbps is below 320 min: gets penalty, no free-slot bonus (queue_position defaults to 0 so
    # it receives the free-slot +2000). Test that bitrate deficit actually penalises vs perfect.
    perfect = SearchResultItem(
        user="u",
        virtual_path="a",
        filename="a.mp3",
        folder="",
        size_bytes=100,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=True,
        queue_position=0,
    )
    assert score < score_search_result(perfect, min_bitrate=320)


def test_load_lexicon_and_custom_overrides(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from nicotine_mcp.config import BUNDLED_LEXICON_PATH, DEFAULT_LEXICON, load_lexicon

    # 1. Bundled lexicon.toml exists and missing user file falls back to DEFAULT_LEXICON
    assert BUNDLED_LEXICON_PATH.is_file()
    missing = tmp_path / "missing.toml"
    lex = load_lexicon(missing)
    assert lex == DEFAULT_LEXICON
    assert "flac" not in lex.lossy_extensions
    assert "mp3" in lex.lossy_extensions

    # 2. Custom TOML file overrides extensions, stop_words, and placeholders
    cfg = tmp_path / "custom.toml"
    cfg.write_text(
        '[search]\nsupported_extensions = ["mp3", "aiff"]\nstop_words = ["remix"]\n'
        '[tracklist]\nplaceholders = ["unreleased"]\nplaceholder_tokens = ["wip"]\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("NICOTINE_MCP_LEXICON", str(cfg))
    custom = load_lexicon()
    assert custom.supported_extensions == frozenset({"mp3", "aiff"})
    assert custom.stop_words == frozenset({"remix"})
    assert is_placeholder_query("unreleased", lexicon=custom) is True
    assert is_placeholder_query("WIP - WIP", lexicon=custom) is True
    assert is_placeholder_query("ID - ID", lexicon=custom) is False

    # 3. Invalid TOML falls back safely to DEFAULT_LEXICON
    bad_cfg = tmp_path / "bad.toml"
    bad_cfg.write_text("[[[not valid toml", encoding="utf-8")
    assert load_lexicon(bad_cfg) == DEFAULT_LEXICON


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

    # Test format filtering with non-matching format (wav preference still allows mp3/flac through
    # since only mp3/flac preference enforces a strict two-format restriction)
    res = filter_and_rank_results(sample_results, SearchFilter(preferred_format="wav"))
    # mp3 and flac still included (wav pref not in {mp3, flac} strict pair)
    wav_users = {r.user for r in res}
    assert "user_fast_free" in wav_users  # mp3 user passes through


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
    # FLAC is non-preferred and queued: score is negative (queue penalty dominates)
    # but must be better than a private file (-100000)
    assert score > -100000.0
    assert score < 0  # queued non-preferred FLAC should rank low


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


def test_mp3_scores_higher_than_flac_when_mp3_preferred() -> None:
    """When preferred_format=mp3, a free-slot mp3 must outscore a free-slot flac."""
    mp3_item = SearchResultItem(
        user="u_mp3",
        virtual_path="a.mp3",
        filename="a.mp3",
        folder="",
        size_bytes=10_000_000,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=1_000_000,
    )
    flac_item = SearchResultItem(
        user="u_flac",
        virtual_path="a.flac",
        filename="a.flac",
        folder="",
        size_bytes=35_000_000,
        extension="flac",
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=1_000_000,
    )
    mp3_score = score_search_result(mp3_item, preferred_format="mp3")
    flac_score = score_search_result(flac_item, preferred_format="mp3")
    assert mp3_score > flac_score, (
        f"mp3 ({mp3_score}) should beat flac ({flac_score}) when mp3 preferred"
    )


def test_select_best_candidate_free_slot_beats_queued_higher_quality() -> None:
    """A free-slot mp3 at 128kbps must beat a queued mp3 at 320kbps."""
    queued_320 = SearchResultItem(
        user="queued_user",
        virtual_path="b.mp3",
        filename="b.mp3",
        folder="",
        size_bytes=10_000_000,
        extension="mp3",
        bitrate_kbps=320,
        has_free_slot=False,
        queue_position=5,
        upload_speed_bps=10_000_000,
    )
    free_128 = SearchResultItem(
        user="free_user",
        virtual_path="a.mp3",
        filename="a.mp3",
        folder="",
        size_bytes=4_000_000,
        extension="mp3",
        bitrate_kbps=128,
        has_free_slot=True,
        queue_position=0,
        upload_speed_bps=100_000,
    )
    best, reason = select_best_candidate(
        [queued_320, free_128], preferred_format="mp3", min_bitrate=None
    )
    assert best is not None
    assert best.user == "free_user", f"Expected free-slot user, got '{best.user}'. Reason: {reason}"
