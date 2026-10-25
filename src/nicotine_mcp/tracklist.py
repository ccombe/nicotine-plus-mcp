"""Tracklist and DJ setlist parsing, sanitization, and placeholder detection."""

from __future__ import annotations

import re

from nicotine_mcp.config import DEFAULT_LEXICON, SearchLexicon

_RE_MD_TIMESTAMP_LINK = re.compile(r"\[\d+(?::\d+){1,2}\]\([^\)]*\)")
_RE_URL = re.compile(r"https?://\S+")
_RE_BRACKET_TIMESTAMP = re.compile(r"\[\d+(?::\d+){1,2}\]")
_RE_LEADING_TIMESTAMP = re.compile(r"^\s*\d+(?::\d+){1,2}\s*")
_RE_INLINE_TIMESTAMP = re.compile(r"(?:\s|^)\d+(?::\d{2}){1,2}(?=\s|$)")
_RE_LEADING_TRACK_NUM = re.compile(r"^\s*[\d\.\-\)\#]+\s*")
_RE_ID_PREFIX_CHECK = re.compile(
    r"^(?:ID|\[ID\])(?:\s*-\s*(?:ID|\[ID\]))?\s+([a-z0-9])", re.IGNORECASE
)
_RE_ID_PREFIX_STRIP = re.compile(r"^(?:ID|\[ID\])(?:\s*-\s*(?:ID|\[ID\]))?\s*", re.IGNORECASE)


def clean_track_query(raw_query: str) -> str:
    """Cleans a single track query, stripping URLs, timestamps, markdown links, and leading track numbers."""
    if not raw_query:
        return ""
    cleaned = _RE_MD_TIMESTAMP_LINK.sub("", raw_query)
    cleaned = _RE_URL.sub("", cleaned)
    cleaned = _RE_BRACKET_TIMESTAMP.sub("", cleaned)
    cleaned = _RE_LEADING_TIMESTAMP.sub("", cleaned)
    cleaned = _RE_LEADING_TRACK_NUM.sub("", cleaned)
    if _RE_ID_PREFIX_CHECK.search(cleaned):
        cleaned = _RE_ID_PREFIX_STRIP.sub("", cleaned)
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

    cleaned_text = _RE_MD_TIMESTAMP_LINK.sub("\n", combined)
    cleaned_text = _RE_URL.sub("", cleaned_text)
    cleaned_text = _RE_BRACKET_TIMESTAMP.sub("\n", cleaned_text)
    cleaned_text = _RE_INLINE_TIMESTAMP.sub("\n", cleaned_text)

    return [cleaned for line in cleaned_text.splitlines() if (cleaned := clean_track_query(line))]


def is_placeholder_query(query: str, lexicon: SearchLexicon = DEFAULT_LEXICON) -> bool:
    """Detects whether a query is an unidentified setlist placeholder like 'ID - ID', 'ID', 'Unknown - Unknown', '???', etc."""
    cleaned = (query or "").strip().lower()
    if not cleaned or cleaned in lexicon.placeholders:
        return True

    non_empty_parts = [p for raw in cleaned.split("-") if (p := raw.strip(" [](){}-_"))]
    return bool(non_empty_parts) and all(p in lexicon.placeholder_tokens for p in non_empty_parts)
