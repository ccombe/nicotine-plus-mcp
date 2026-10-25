"""Configurable search and tracklist lexicon loaded from bundled lexicon.toml with optional user overrides.

Default terms live in the bundled ``src/nicotine_mcp/lexicon.toml`` file rather
than hardcoded Python lists. Users can override or extend any section by creating
``~/.config/nicotine-mcp/lexicon.toml`` (or ``config.toml``) or setting the
``NICOTINE_MCP_LEXICON`` / ``NICOTINE_MCP_CONFIG`` environment variable.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

BUNDLED_LEXICON_PATH: Path = Path(__file__).resolve().parent / "lexicon.toml"


@dataclass(frozen=True)
class SearchLexicon:
    """Immutable vocabulary for search ranking and tracklist cleaning."""

    supported_extensions: frozenset[str]
    stop_words: frozenset[str]
    placeholders: frozenset[str]
    placeholder_tokens: frozenset[str]

    @property
    def lossy_extensions(self) -> frozenset[str]:
        return self.supported_extensions - {"flac"}


def _extract_str_set(
    section: object, key: str, fallback: frozenset[str] = frozenset()
) -> frozenset[str]:
    if not isinstance(section, dict):
        return fallback
    raw = section.get(key)
    if not isinstance(raw, list):
        return fallback
    return frozenset(str(item).strip().lower() for item in raw if str(item).strip())


def _parse_toml_file(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        return dict(raw)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def _load_bundled_lexicon() -> SearchLexicon:
    data = _parse_toml_file(BUNDLED_LEXICON_PATH)
    search_sec = data.get("search")
    tracklist_sec = data.get("tracklist")
    return SearchLexicon(
        supported_extensions=_extract_str_set(search_sec, "supported_extensions"),
        stop_words=_extract_str_set(search_sec, "stop_words"),
        placeholders=_extract_str_set(tracklist_sec, "placeholders"),
        placeholder_tokens=_extract_str_set(tracklist_sec, "placeholder_tokens"),
    )


DEFAULT_LEXICON: SearchLexicon = _load_bundled_lexicon()


def _resolve_user_config_path() -> Path:
    for env_key in ("NICOTINE_MCP_LEXICON", "NICOTINE_MCP_CONFIG"):
        explicit = os.environ.get(env_key)
        if explicit is not None and explicit != "":
            return Path(explicit)

    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if (xdg is not None and xdg != "") else (Path.home() / ".config")
    cfg_dir = base / "nicotine-mcp"
    lex_file = cfg_dir / "lexicon.toml"
    return lex_file if lex_file.is_file() else (cfg_dir / "config.toml")


def load_lexicon(config_path: Path | None = None) -> SearchLexicon:
    """Loads SearchLexicon merging user TOML overrides over bundled lexicon.toml."""
    path = config_path if config_path is not None else _resolve_user_config_path()
    data = _parse_toml_file(path)
    if not data:
        return DEFAULT_LEXICON

    search_sec = data.get("search")
    tracklist_sec = data.get("tracklist")
    return SearchLexicon(
        supported_extensions=_extract_str_set(
            search_sec, "supported_extensions", DEFAULT_LEXICON.supported_extensions
        ),
        stop_words=_extract_str_set(search_sec, "stop_words", DEFAULT_LEXICON.stop_words),
        placeholders=_extract_str_set(tracklist_sec, "placeholders", DEFAULT_LEXICON.placeholders),
        placeholder_tokens=_extract_str_set(
            tracklist_sec, "placeholder_tokens", DEFAULT_LEXICON.placeholder_tokens
        ),
    )
