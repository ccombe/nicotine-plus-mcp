"""Search filtering, scoring, ranking, and bulk download selection algorithms."""

from __future__ import annotations

import re

from nicotine_mcp.types import (
    SearchFilter,
    SearchResultItem,
)


def clean_track_query(raw_query: str) -> str:
    """Cleans a single track query, stripping URLs, timestamps, markdown links, and leading track numbers."""
    if not raw_query:
        return ""
    # Strip markdown links [0:31](...) -> ""
    cleaned = re.sub(r"\[\d+(?::\d+){1,2}\]\([^\)]*\)", "", raw_query)
    # Strip raw URLs
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    # Strip bracketed timestamps e.g. [0:31] or leading timestamps 0:31
    cleaned = re.sub(r"\[\d+(?::\d+){1,2}\]", "", cleaned)
    cleaned = re.sub(r"^\s*\d+(?::\d+){1,2}\s*", "", cleaned)
    # Strip leading track numbers e.g. 1., 01 -, #1
    cleaned = re.sub(r"^\s*[\d\.\-\)\#]+\s*", "", cleaned)
    # Strip leading placeholder prefixes (e.g. 'ID - ID ', 'ID - ') only when followed by an actual title
    if re.search(
        r"^(?:ID|\[ID\])(?:\s*-\s*(?:ID|\[ID\]))?\s+([A-Za-z0-9])", cleaned, re.IGNORECASE
    ):
        cleaned = re.sub(
            r"^(?:ID|\[ID\])(?:\s*-\s*(?:ID|\[ID\]))?\s*", "", cleaned, flags=re.IGNORECASE
        )
    return cleaned.strip(" \t\n\r-_,")


def clean_tracklist(raw_input: str | list[str]) -> list[str]:
    """Parses a tracklist string or list of lines containing timestamps, markdown YouTube links, etc. into individual track names."""
    if not raw_input:
        return []

    combined = (
        "\n".join(str(item) for item in raw_input)
        if isinstance(raw_input, list)
        else str(raw_input)
    )

    # Convert markdown timestamp links to newlines
    cleaned_text = re.sub(r"\[\d+(?::\d+){1,2}\]\([^\)]*\)", "\n", combined)
    # Strip standalone URLs
    cleaned_text = re.sub(r"https?://\S+", "", cleaned_text)
    # Convert standalone bracketed timestamps to newlines
    cleaned_text = re.sub(r"\[\d+(?::\d+){1,2}\]", "\n", cleaned_text)
    # Convert whitespace-bounded raw timestamps to newlines
    cleaned_text = re.sub(r"(?:\s|^)\d+(?::\d{2}){1,2}(?=\s|$)", "\n", cleaned_text)

    tracks: list[str] = []
    for line in cleaned_text.splitlines():
        cleaned = clean_track_query(line)
        if cleaned:
            tracks.append(cleaned)
    return tracks


def is_placeholder_query(query: str) -> bool:
    """Detects whether a query is an unidentified setlist placeholder like 'ID - ID', 'ID', 'Unknown - Unknown', '???', etc."""
    cleaned = (query or "").strip().lower()
    if not cleaned:
        return True

    placeholders = {
        "id",
        "id - id",
        "id-id",
        "[id]",
        "[id] - [id]",
        "id - [id]",
        "[id] - id",
        "???",
        "??? - ???",
        "unknown",
        "unknown - unknown",
        "unknown - id",
        "id - unknown",
        "tba",
        "tba - tba",
        "n/a",
    }
    if cleaned in placeholders:
        return True

    parts = [p.strip(" [](){}-_") for p in cleaned.split("-")]
    non_empty_parts = [p for p in parts if p]
    if non_empty_parts and all(p in {"id", "unknown", "???", "tba"} for p in non_empty_parts):
        return True

    return False


def _score_keywords(filename: str, virtual_path: str, query: str | None) -> float:
    if not query:
        return 0.0
    raw_words = [
        w.strip("-_.,()[]{}'\"").lower()
        for w in query.split()
        if len(w.strip("-_.,()[]{}'\"")) >= 2
    ]
    stop_words = {"the", "and", "feat", "ft", "mp3", "flac"}
    keywords = [w for w in raw_words if w not in stop_words]
    if not keywords:
        return 0.0

    searchable_text = f"{filename} {virtual_path}".lower()
    matches = sum(1 for kw in keywords if kw in searchable_text)
    if matches > 0:
        return matches * 100.0
    return -300.0


def _score_format(ext: str, pref: str | None) -> float:
    if pref:
        if ext == pref:
            return 500.0
        if ext in {"mp3", "flac", "m4a", "aac", "ogg", "opus", "wav"}:
            return 50.0
        return 0.0
    if ext == "flac":
        return 200.0
    if ext in {"mp3", "m4a", "aac", "ogg", "opus", "wav"}:
        return 100.0
    return 0.0


def _score_bitrate(ext: str, bitrate: int | None, min_bitrate: int | None) -> float:
    if ext == "flac" or bitrate is None:
        return 0.0
    if min_bitrate is not None:
        if bitrate >= min_bitrate:
            return 300.0 + (bitrate * 0.3)
        return -((min_bitrate - bitrate) * 4.0)
    return bitrate * 0.3


def _score_queue_and_speed(
    has_free_slot: bool, queue_position: int, upload_speed_bps: int
) -> float:
    score = 0.0
    if has_free_slot:
        score += 2000.0
    else:
        score -= 500.0 + (max(queue_position, 1) * 50.0)

    speed_kbps = upload_speed_bps / 1024.0
    if upload_speed_bps > 0:
        score += min(speed_kbps, 5000.0) * 0.2
    else:
        score -= 300.0
    return score


def score_search_result(
    item: SearchResultItem,
    min_bitrate: int | None = None,
    preferred_format: str | None = None,
    query: str | None = None,
) -> float:
    """Calculates a numerical score for ranking search results."""
    if item.is_private:
        return -100000.0

    ext = item.extension.lower()
    pref = preferred_format.lower().lstrip(".") if preferred_format else None

    score = (
        _score_keywords(item.filename, item.virtual_path, query)
        + _score_format(ext, pref)
        + _score_bitrate(ext, item.bitrate_kbps, min_bitrate)
        + _score_queue_and_speed(item.has_free_slot, item.queue_position, item.upload_speed_bps)
    )
    return round(score, 2)


def _passes_user_status(item: SearchResultItem, exclude_user: str | None) -> bool:
    if item.is_private or not item.is_online:
        return False
    if exclude_user and item.user.strip().lower() == exclude_user.strip().lower():
        return False
    return True


def _passes_extension(ext: str, pref_fmt: str | None) -> bool:
    if ext not in {"mp3", "flac", "m4a", "aac", "ogg", "opus", "wav"}:
        return False
    if pref_fmt in {"mp3", "flac"} and ext not in {"mp3", "flac"}:
        return False
    return True


def _passes_queue(item: SearchResultItem, max_q: int | None, req_free: bool) -> bool:
    if req_free and not (item.has_free_slot and item.queue_position == 0):
        return False
    if max_q is not None and item.queue_position > max_q:
        return False
    return True


def _passes_bitrate(
    item: SearchResultItem,
    ext: str,
    min_br: int | None,
    max_br: int | None,
) -> bool:
    if ext != "flac" and item.bitrate_kbps is not None:
        if min_br is not None and item.bitrate_kbps < min_br:
            return False
        if max_br is not None and item.bitrate_kbps > max_br:
            return False
    return True


def _item_passes_filters(
    item: SearchResultItem,
    pref_fmt: str | None,
    min_br: int | None,
    max_br: int | None,
    max_q: int | None,
    req_free: bool,
    exclude_user: str | None,
) -> bool:
    if not _passes_user_status(item, exclude_user):
        return False
    ext = item.extension.lower()
    if not _passes_extension(ext, pref_fmt):
        return False
    if not _passes_queue(item, max_q, req_free):
        return False
    return _passes_bitrate(item, ext, min_br, max_br)


def filter_and_rank_results(
    results: list[SearchResultItem],
    filter_opts: SearchFilter | None = None,
    exclude_user: str | None = None,
    require_free_slot: bool = False,
    query: str | None = None,
) -> list[SearchResultItem]:
    """Filters search results according to criteria and sorts them by computed score."""
    min_br = filter_opts.min_bitrate if filter_opts else None
    max_br = filter_opts.max_bitrate if filter_opts else None
    pref_fmt = (
        filter_opts.preferred_format.lower().lstrip(".")
        if (filter_opts and filter_opts.preferred_format)
        else None
    )
    max_q = filter_opts.max_queue if filter_opts else None
    req_free = require_free_slot or (filter_opts.require_free_slot if filter_opts else False)

    filtered: list[SearchResultItem] = []
    for item in results:
        if not _item_passes_filters(item, pref_fmt, min_br, max_br, max_q, req_free, exclude_user):
            continue

        # Score onto a copy: callers (and the search cache) share these
        # instances by reference, so in-place writes would leak stale scores.
        filtered.append(
            item.model_copy(
                update={
                    "score": score_search_result(
                        item, min_bitrate=min_br, preferred_format=pref_fmt, query=query
                    )
                }
            )
        )

    filtered.sort(key=lambda x: x.score, reverse=True)
    return filtered


def select_best_candidate(
    results: list[SearchResultItem],
    min_bitrate: int | None = 320,
    preferred_format: str | None = "mp3",
    exclude_user: str | None = None,
    query: str | None = None,
) -> tuple[SearchResultItem | None, str]:
    """Selects the single optimal search result and provides the rationale.

    Selection priority (free-slot always preferred before any queued peer):
    1. Free-slot peers matching preferred format + min bitrate
    2. Free-slot peers matching preferred format (any bitrate)
    3. Free-slot peers of any format
    4. Queued peers matching preferred format (last resort)
    """
    filter_opts = SearchFilter(min_bitrate=min_bitrate, preferred_format=preferred_format)

    # Pass 1: free slot + preferred format + bitrate
    ranked = filter_and_rank_results(
        results, filter_opts, exclude_user=exclude_user, require_free_slot=True, query=query
    )

    if not ranked:
        # Pass 2: free slot + preferred format, relax bitrate
        ranked = filter_and_rank_results(
            results,
            SearchFilter(preferred_format=preferred_format, min_bitrate=None),
            exclude_user=exclude_user,
            require_free_slot=True,
            query=query,
        )

    if not ranked:
        # Pass 3: free slot, any format
        ranked = filter_and_rank_results(
            results,
            SearchFilter(min_bitrate=None),
            exclude_user=exclude_user,
            require_free_slot=True,
            query=query,
        )

    if not ranked:
        # Pass 4: last resort — queued peers, preferred format
        ranked = filter_and_rank_results(
            results,
            SearchFilter(preferred_format=preferred_format, min_bitrate=None),
            exclude_user=exclude_user,
            require_free_slot=False,
            query=query,
        )

    if not ranked:
        return None, "No suitable search results found matching criteria."

    best = ranked[0]
    speed_kb = round(best.upload_speed_bps / 1024.0, 1)
    queue_desc = (
        "Free upload slot (queue: 0)"
        if (best.has_free_slot or best.queue_position == 0)
        else f"Queue position {best.queue_position}"
    )
    quality_desc = f"{best.bitrate_kbps} kbps" if best.bitrate_kbps else best.extension.upper()

    reason = (
        f"Selected best match '{best.filename}' from user '{best.user}' "
        f"[{quality_desc}, {queue_desc}, Speed: {speed_kb} KB/s, Score: {best.score}]"
    )
    return best, reason
