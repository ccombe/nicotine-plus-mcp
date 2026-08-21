"""Search filtering, scoring, ranking, and bulk download selection algorithms."""

from __future__ import annotations

from nicotine_mcp.types import (
    SearchFilter,
    SearchResultItem,
)


def score_search_result(
    item: SearchResultItem,
    min_bitrate: int | None = None,
    preferred_format: str | None = None,
) -> float:
    """Calculates a numerical score for ranking search results.

    Higher scores indicate better candidates (high quality, low/zero queue, fast speed).
    """
    if item.is_private:
        return -100000.0

    score = 0.0
    ext = item.extension.lower()

    # Format weighting
    if preferred_format:
        pref = preferred_format.lower().lstrip(".")
        if ext == pref:
            score += 300.0
        elif pref == "mp3" and ext == "flac":
            # If user wanted mp3 but flac is available, give moderate bonus
            score += 150.0

    # Audio quality & bitrate weighting
    if ext == "flac":
        score += 600.0
        if item.bit_depth and item.bit_depth >= 24:
            score += 100.0
    elif item.bitrate_kbps is not None:
        bitrate = item.bitrate_kbps
        if min_bitrate is not None:
            if bitrate >= min_bitrate:
                score += 400.0 + (bitrate * 0.5)
            else:
                # Penalize below minimum requested bitrate
                deficit = min_bitrate - bitrate
                score -= deficit * 5.0
        else:
            score += bitrate * 1.0

    # Queue penalty & Free slot bonus
    if item.has_free_slot or item.queue_position == 0:
        score += 1000.0
    else:
        # Penalize long queues heavily
        score -= item.queue_position * 40.0

    # Speed bonus (upload speed in KB/s)
    speed_kbps = item.upload_speed_bps / 1024.0
    score += min(speed_kbps, 5000.0) * 0.2

    # Favor standard audio files over obscure ones
    if ext in {"mp3", "flac", "m4a", "aac", "ogg", "opus", "wav"}:
        score += 100.0

    return round(score, 2)


def filter_and_rank_results(
    results: list[SearchResultItem],
    filter_opts: SearchFilter | None = None,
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
    req_free = filter_opts.require_free_slot if filter_opts else False

    for item in results:
        if item.is_private:
            continue

        ext = item.extension.lower()

        # Format filter
        if pref_fmt and ext != pref_fmt:
            # If specifically looking for flac or mp3, exclude non-matching extensions
            if pref_fmt in {"mp3", "flac"} and ext in {"mp3", "flac"}:
                pass  # allow fallback consideration with lower score
            else:
                continue

        # Free slot filter
        if req_free and not (item.has_free_slot or item.queue_position == 0):
            continue

        # Max queue filter
        if max_q is not None and item.queue_position > max_q:
            continue

        # Bitrate filters (only for lossy formats or if bitrate is present)
        if ext != "flac":
            if min_br is not None and item.bitrate_kbps is not None and item.bitrate_kbps < min_br:
                continue
            if max_br is not None and item.bitrate_kbps is not None and item.bitrate_kbps > max_br:
                continue

        item.score = score_search_result(item, min_bitrate=min_br, preferred_format=pref_fmt)
        filtered.append(item)

    # Sort descending by score
    filtered.sort(key=lambda x: x.score, reverse=True)
    return filtered


def select_best_candidate(
    results: list[SearchResultItem],
    min_bitrate: int | None = 320,
    preferred_format: str | None = "mp3",
) -> tuple[SearchResultItem | None, str]:
    """Selects the single optimal search result and provides the rationale."""
    filter_opts = SearchFilter(
        min_bitrate=min_bitrate,
        preferred_format=preferred_format,
    )
    ranked = filter_and_rank_results(results, filter_opts)

    if not ranked:
        # Fallback without strict bitrate
        ranked = filter_and_rank_results(
            results, SearchFilter(preferred_format=preferred_format, min_bitrate=None)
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
