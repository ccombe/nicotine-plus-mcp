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
    return cleaned.strip(" \t\n\r-_,")


def clean_tracklist(raw_input: str | list[str]) -> list[str]:
    """Parses a tracklist string or list of lines containing timestamps, markdown YouTube links, etc. into individual track names."""
    if not raw_input:
        return []

    if isinstance(raw_input, list):
        combined = "\n".join(str(item) for item in raw_input)
    else:
        combined = str(raw_input)

    # Convert markdown links [0:31](url) -> newline marker \n[0:31]
    cleaned_text = re.sub(r"\[(\d+(?::\d+){1,2})\]\([^\)]*\)", r"\n[\1] ", combined)
    # Strip URLs
    cleaned_text = re.sub(r"https?://\S+", "", cleaned_text)

    # Split by lines or bracketed timestamps [xx:xx] or start-of-line timestamps
    pattern = r"(?:\r?\n|\s+)(?:\[\d+(?::\d+){1,2}\]|\b\d+(?::\d{2}){1,2}\b)|(?:\r?\n)+"
    parts = re.split(pattern, "\n" + cleaned_text)

    tracks: list[str] = []
    for p in parts:
        cleaned = clean_track_query(p)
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


def score_search_result(
    item: SearchResultItem,
    min_bitrate: int | None = None,
    preferred_format: str | None = None,
    query: str | None = None,
) -> float:
    """Calculates a numerical score for ranking search results.

    Higher scores indicate better candidates (keyword relevance, preferred format, free slot, fast speed).
    FLAC is only elevated when it IS the preferred format.
    """
    if item.is_private:
        return -100000.0

    score = 0.0
    ext = item.extension.lower()
    pref = preferred_format.lower().lstrip(".") if preferred_format else None

    # --- Query keyword relevance ---
    if query:
        # Normalize and extract meaningful keywords (length >= 2, skip basic punctuation)
        raw_words = [
            w.strip("-_.,()[]{}'\"").lower()
            for w in query.split()
            if len(w.strip("-_.,()[]{}'\"")) >= 2
        ]
        stop_words = {"the", "and", "feat", "ft", "mp3", "flac"}
        keywords = [w for w in raw_words if w not in stop_words]

        if keywords:
            searchable_text = f"{item.filename} {item.virtual_path}".lower()
            matches = sum(1 for kw in keywords if kw in searchable_text)
            # Heavy bonus per matched keyword
            score += matches * 100.0
            # Small penalty if not a single keyword matched (stale result from another search)
            if matches == 0:
                score -= 300.0

    # --- Format weighting ---
    # Exact match with preferred format gets the large bonus.
    # FLAC only gets elevated when it is explicitly preferred.
    if pref:
        if ext == pref:
            score += 500.0
        elif ext in {"mp3", "flac", "m4a", "aac", "ogg", "opus", "wav"}:
            # Supported but non-preferred: small bonus over garbage
            score += 50.0
    else:
        # No preference: lossless slightly preferred
        if ext == "flac":
            score += 200.0
        elif ext in {"mp3", "m4a", "aac", "ogg", "opus", "wav"}:
            score += 100.0

    # --- Bitrate weighting (lossy only) ---
    if ext != "flac" and item.bitrate_kbps is not None:
        bitrate = item.bitrate_kbps
        if min_bitrate is not None:
            if bitrate >= min_bitrate:
                score += 300.0 + (bitrate * 0.3)
            else:
                score -= (min_bitrate - bitrate) * 4.0
        else:
            score += bitrate * 0.3

    # --- Queue & Free Slot ---
    if item.has_free_slot:
        score += 2000.0
    else:
        # Heavily penalize anyone without a free slot
        score -= 500.0 + (max(item.queue_position, 1) * 50.0)

    # --- Upload speed bonus / zero speed penalty ---
    speed_kbps = item.upload_speed_bps / 1024.0
    if item.upload_speed_bps > 0:
        score += min(speed_kbps, 5000.0) * 0.2
    else:
        # Zero upload speed reported: likely unresponsive or closed
        score -= 300.0

    return round(score, 2)


def filter_and_rank_results(
    results: list[SearchResultItem],
    filter_opts: SearchFilter | None = None,
    exclude_user: str | None = None,
    require_free_slot: bool = False,
    query: str | None = None,
) -> list[SearchResultItem]:
    """Filters search results according to criteria and sorts them by computed score."""
    filtered: list[SearchResultItem] = []

    min_br = filter_opts.min_bitrate if filter_opts else None
    max_br = filter_opts.max_bitrate if filter_opts else None
    pref_fmt = (
        filter_opts.preferred_format.lower().lstrip(".")
        if (filter_opts and filter_opts.preferred_format)
        else None
    )
    max_q = filter_opts.max_queue if filter_opts else None
    req_free = require_free_slot or (filter_opts.require_free_slot if filter_opts else False)

    for item in results:
        if item.is_private:
            continue

        if not item.is_online:
            continue

        if exclude_user and item.user.strip().lower() == exclude_user.strip().lower():
            continue

        ext = item.extension.lower()

        # Hard filter: only recognised audio extensions
        if ext not in {"mp3", "flac", "m4a", "aac", "ogg", "opus", "wav"}:
            continue

        # For mp3/flac preference: only allow those two formats
        if pref_fmt in {"mp3", "flac"} and ext not in {"mp3", "flac"}:
            continue

        # Hard free-slot filter when required: must strictly have free slot and 0 queue
        if req_free and not (item.has_free_slot and item.queue_position == 0):
            continue

        # Max queue filter
        if max_q is not None and item.queue_position > max_q:
            continue

        # Bitrate filters (lossy only)
        if ext != "flac":
            if min_br is not None and item.bitrate_kbps is not None and item.bitrate_kbps < min_br:
                continue
            if max_br is not None and item.bitrate_kbps is not None and item.bitrate_kbps > max_br:
                continue

        item.score = score_search_result(
            item, min_bitrate=min_br, preferred_format=pref_fmt, query=query
        )
        filtered.append(item)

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
