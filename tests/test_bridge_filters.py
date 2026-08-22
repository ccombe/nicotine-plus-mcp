"""Unit tests for the bridge plugin's inline search filter logic.

These tests mirror the _passes_filters closure inside perform_search,
verifying each filter (file_type, min_bitrate, free_slot_only) independently
and in combination - without needing a live Nicotine+ process.
"""

from __future__ import annotations

import pytest

# ── Helpers ──────────────────────────────────────────────────────────────────


def make_result(
    ext: str = "mp3",
    bitrate_kbps: int | None = 320,
    has_free_slot: bool = True,
    queue_position: int = 0,
) -> dict[str, object]:
    return {
        "user": "testuser",
        "virtual_path": f"Music\\Track.{ext}",
        "filename": f"Track.{ext}",
        "folder": "Music",
        "size_bytes": 10_000_000,
        "extension": ext,
        "bitrate_kbps": bitrate_kbps,
        "has_free_slot": has_free_slot,
        "queue_position": queue_position,
        "upload_speed_bps": 1_000_000,
        "is_online": True,
        "is_private": False,
    }


def passes_filters(
    item: dict[str, object],
    file_type: str | None = None,
    min_bitrate: int | None = None,
    free_slot_only: bool = False,
) -> bool:
    """Mirror of the _passes_filters closure inside perform_search."""
    ext = str(item.get("extension", "")).lower()
    if file_type and ext != file_type.lower():
        return False
    if free_slot_only and not (item.get("has_free_slot") or item.get("queue_position") == 0):
        return False
    if min_bitrate is not None:
        br = item.get("bitrate_kbps")
        if ext != "flac" and br is not None and isinstance(br, (int, float, str)):
            if int(br) < min_bitrate:
                return False
    return True


# ── file_type filter ─────────────────────────────────────────────────────────


def test_file_type_exact_match_passes() -> None:
    assert passes_filters(make_result(ext="mp3"), file_type="mp3") is True


def test_file_type_mismatch_drops() -> None:
    assert passes_filters(make_result(ext="flac"), file_type="mp3") is False


def test_file_type_none_allows_all() -> None:
    for ext in ("mp3", "flac", "m4a", "ogg"):
        assert passes_filters(make_result(ext=ext), file_type=None) is True


def test_file_type_case_insensitive() -> None:
    assert passes_filters(make_result(ext="mp3"), file_type="MP3") is True


# ── min_bitrate filter ───────────────────────────────────────────────────────


def test_min_bitrate_exact_passes() -> None:
    assert passes_filters(make_result(bitrate_kbps=320), min_bitrate=320) is True


def test_min_bitrate_above_passes() -> None:
    assert passes_filters(make_result(bitrate_kbps=320), min_bitrate=128) is True


def test_min_bitrate_below_drops() -> None:
    assert passes_filters(make_result(bitrate_kbps=128), min_bitrate=320) is False


def test_min_bitrate_none_bitrate_passes() -> None:
    """If the peer did not report a bitrate, we do not drop it."""
    assert passes_filters(make_result(bitrate_kbps=None), min_bitrate=320) is True


def test_min_bitrate_not_enforced_for_flac() -> None:
    """FLAC files do not have a meaningful lossy kbps value; never drop for bitrate."""
    flac = make_result(ext="flac", bitrate_kbps=None)
    assert passes_filters(flac, min_bitrate=320) is True


# ── free_slot_only filter ────────────────────────────────────────────────────


def test_free_slot_only_passes_when_free() -> None:
    assert (
        passes_filters(make_result(has_free_slot=True, queue_position=0), free_slot_only=True)
        is True
    )


def test_free_slot_only_drops_when_queued() -> None:
    assert (
        passes_filters(make_result(has_free_slot=False, queue_position=3), free_slot_only=True)
        is False
    )


def test_free_slot_false_allows_queued() -> None:
    assert (
        passes_filters(make_result(has_free_slot=False, queue_position=10), free_slot_only=False)
        is True
    )


# ── combined filters ─────────────────────────────────────────────────────────


def test_combined_all_pass() -> None:
    item = make_result(ext="mp3", bitrate_kbps=320, has_free_slot=True, queue_position=0)
    assert passes_filters(item, file_type="mp3", min_bitrate=320, free_slot_only=True) is True


def test_combined_wrong_type_drops() -> None:
    item = make_result(ext="flac", bitrate_kbps=None, has_free_slot=True, queue_position=0)
    assert passes_filters(item, file_type="mp3", min_bitrate=320, free_slot_only=True) is False


def test_combined_queued_drops_when_free_slot_required() -> None:
    item = make_result(ext="mp3", bitrate_kbps=320, has_free_slot=False, queue_position=1)
    assert passes_filters(item, file_type="mp3", min_bitrate=320, free_slot_only=True) is False


def test_combined_low_bitrate_drops() -> None:
    item = make_result(ext="mp3", bitrate_kbps=128, has_free_slot=True, queue_position=0)
    assert passes_filters(item, file_type="mp3", min_bitrate=320, free_slot_only=True) is False


# ── edge cases ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ext", ["exe", "zip", "txt", "avi"])
def test_non_audio_passes_when_no_file_type_filter(ext: str) -> None:
    """_passes_filters does not enforce audio-only; search_helper handles that."""
    item = make_result(ext=ext, bitrate_kbps=None)
    assert passes_filters(item, file_type=None) is True


def test_queue_position_zero_counts_as_free_slot() -> None:
    """queue_position==0 is treated as free even when has_free_slot flag is False."""
    item = make_result(has_free_slot=False, queue_position=0)
    assert passes_filters(item, free_slot_only=True) is True
