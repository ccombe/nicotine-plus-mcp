"""Search filtering, scoring, ranking, and candidate selection algorithms."""

from __future__ import annotations

from nicotine_mcp.config import DEFAULT_LEXICON, SearchLexicon
from nicotine_mcp.tracklist import clean_track_query, clean_tracklist, is_placeholder_query
from nicotine_mcp.types import SearchFilter, SearchResultItem

__all__ = [
    "clean_track_query",
    "clean_tracklist",
    "filter_and_rank_results",
    "is_placeholder_query",
    "score_search_result",
    "select_best_candidate",
]


def _extract_keywords(query: str | None, lexicon: SearchLexicon = DEFAULT_LEXICON) -> list[str]:
    if query is None or query == "":
        return []
    return [
        w
        for raw in query.split()
        if len(w := raw.strip("-_.,()[]{}'\"").lower()) >= 2 and w not in lexicon.stop_words
    ]


def _score_keywords(filename: str, virtual_path: str, keywords: list[str]) -> float:
    if not keywords:
        return 0.0
    searchable_text = f"{filename} {virtual_path}".lower()
    matches = sum(1 for kw in keywords if kw in searchable_text)
    return matches * 100.0 if matches > 0 else -300.0


def _score_format(ext: str, pref: str | None, lexicon: SearchLexicon = DEFAULT_LEXICON) -> float:
    if pref is not None and pref != "":
        if ext == pref:
            return 500.0
        return 50.0 if ext in lexicon.supported_extensions else 0.0
    if ext == "flac":
        return 200.0
    return 100.0 if ext in lexicon.lossy_extensions else 0.0


def _score_bitrate(ext: str, bitrate: int | None, min_bitrate: int | None) -> float:
    if ext == "flac" or bitrate is None:
        return 0.0
    if min_bitrate is None:
        return bitrate * 0.3
    if bitrate >= min_bitrate:
        return 300.0 + (bitrate * 0.3)
    return -((min_bitrate - bitrate) * 4.0)


def _score_queue_and_speed(
    has_free_slot: bool, queue_position: int, upload_speed_bps: int
) -> float:
    score = 2000.0 if has_free_slot else -(500.0 + (max(queue_position, 1) * 50.0))
    speed_adjustment = (
        min(upload_speed_bps / 1024.0, 5000.0) * 0.2 if upload_speed_bps > 0 else -300.0
    )
    return score + speed_adjustment


def score_search_result(
    item: SearchResultItem,
    min_bitrate: int | None = None,
    preferred_format: str | None = None,
    query: str | None = None,
    lexicon: SearchLexicon = DEFAULT_LEXICON,
) -> float:
    """Calculates a numerical score for ranking search results."""
    if item.is_private:
        return -100000.0

    ext = item.extension.lower()
    pref = preferred_format.lower().lstrip(".") if bool(preferred_format) else None
    keywords = _extract_keywords(query, lexicon)

    score = (
        _score_keywords(item.filename, item.virtual_path, keywords)
        + _score_format(ext, pref, lexicon)
        + _score_bitrate(ext, item.bitrate_kbps, min_bitrate)
        + _score_queue_and_speed(item.has_free_slot, item.queue_position, item.upload_speed_bps)
    )
    return round(score, 2)


def _passes_user_status(item: SearchResultItem, exclude_user_lower: str | None) -> bool:
    if item.is_private or not item.is_online:
        return False
    return not (bool(exclude_user_lower) and item.user.strip().lower() == exclude_user_lower)


def _passes_extension(
    ext: str, pref_fmt: str | None, lexicon: SearchLexicon = DEFAULT_LEXICON
) -> bool:
    if ext not in lexicon.supported_extensions:
        return False
    return not (pref_fmt in {"mp3", "flac"} and ext not in {"mp3", "flac"})


def _passes_queue(item: SearchResultItem, max_q: int | None, req_free: bool) -> bool:
    if req_free and not (item.has_free_slot and item.queue_position == 0):
        return False
    return not (max_q is not None and item.queue_position > max_q)


def _passes_bitrate(
    item: SearchResultItem,
    ext: str,
    min_br: int | None,
    max_br: int | None,
) -> bool:
    if ext == "flac" or item.bitrate_kbps is None:
        return True
    if min_br is not None and item.bitrate_kbps < min_br:
        return False
    return not (max_br is not None and item.bitrate_kbps > max_br)


def _item_passes_filters(
    item: SearchResultItem,
    pref_fmt: str | None,
    min_br: int | None,
    max_br: int | None,
    max_q: int | None,
    req_free: bool,
    exclude_user_lower: str | None,
    lexicon: SearchLexicon = DEFAULT_LEXICON,
) -> bool:
    if not _passes_user_status(item, exclude_user_lower):
        return False
    ext = item.extension.lower()
    if not _passes_extension(ext, pref_fmt, lexicon):
        return False
    if not _passes_queue(item, max_q, req_free):
        return False
    return _passes_bitrate(item, ext, min_br, max_br)


def _normalize_preferred_format(filter_opts: SearchFilter | None) -> str | None:
    if filter_opts is None or not bool(filter_opts.preferred_format):
        return None
    assert filter_opts.preferred_format is not None
    return filter_opts.preferred_format.lower().lstrip(".")


def _result_score(item: SearchResultItem) -> float:
    return item.score


def filter_and_rank_results(
    results: list[SearchResultItem],
    filter_opts: SearchFilter | None = None,
    exclude_user: str | None = None,
    require_free_slot: bool = False,
    query: str | None = None,
    lexicon: SearchLexicon = DEFAULT_LEXICON,
) -> list[SearchResultItem]:
    """Filters search results according to criteria and sorts them by computed score."""
    min_br = filter_opts.min_bitrate if filter_opts is not None else None
    max_br = filter_opts.max_bitrate if filter_opts is not None else None
    pref_fmt = _normalize_preferred_format(filter_opts)
    max_q = filter_opts.max_queue if filter_opts is not None else None
    req_free = require_free_slot or (
        filter_opts.require_free_slot if filter_opts is not None else False
    )
    exclude_user_lower = exclude_user.strip().lower() if bool(exclude_user) else None
    keywords = _extract_keywords(query, lexicon)

    filtered: list[SearchResultItem] = []
    for item in results:
        if not _item_passes_filters(
            item, pref_fmt, min_br, max_br, max_q, req_free, exclude_user_lower, lexicon
        ):
            continue

        ext = item.extension.lower()
        computed_score = round(
            _score_keywords(item.filename, item.virtual_path, keywords)
            + _score_format(ext, pref_fmt, lexicon)
            + _score_bitrate(ext, item.bitrate_kbps, min_br)
            + _score_queue_and_speed(
                item.has_free_slot, item.queue_position, item.upload_speed_bps
            ),
            2,
        )
        filtered.append(item.model_copy(update={"score": computed_score}))

    filtered.sort(key=_result_score, reverse=True)
    return filtered


def _format_candidate_reason(best: SearchResultItem) -> str:
    speed_kb = round(best.upload_speed_bps / 1024.0, 1)
    is_free = best.has_free_slot or best.queue_position == 0
    queue_desc = (
        "Free upload slot (queue: 0)" if is_free else f"Queue position {best.queue_position}"
    )
    has_br = best.bitrate_kbps is not None and best.bitrate_kbps > 0
    quality_desc = f"{best.bitrate_kbps} kbps" if has_br else best.extension.upper()
    return (
        f"Selected best match '{best.filename}' from user '{best.user}' "
        f"[{quality_desc}, {queue_desc}, Speed: {speed_kb} KB/s, Score: {best.score}]"
    )


def select_best_candidate(
    results: list[SearchResultItem],
    min_bitrate: int | None = 320,
    preferred_format: str | None = "mp3",
    exclude_user: str | None = None,
    query: str | None = None,
    lexicon: SearchLexicon = DEFAULT_LEXICON,
) -> tuple[SearchResultItem | None, str]:
    """Selects the single optimal search result and provides the rationale."""
    passes = (
        (SearchFilter(min_bitrate=min_bitrate, preferred_format=preferred_format), True),
        (SearchFilter(preferred_format=preferred_format, min_bitrate=None), True),
        (SearchFilter(min_bitrate=None), True),
        (SearchFilter(preferred_format=preferred_format, min_bitrate=None), False),
    )
    for f_opts, req_free in passes:
        ranked = filter_and_rank_results(
            results,
            f_opts,
            exclude_user=exclude_user,
            require_free_slot=req_free,
            query=query,
            lexicon=lexicon,
        )
        if ranked:
            return ranked[0], _format_candidate_reason(ranked[0])

    return None, "No suitable search results found matching criteria."
