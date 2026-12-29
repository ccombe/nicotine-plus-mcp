"""Stub of pynicotine.events: only the surface the plugin touches."""

from __future__ import annotations

from types import SimpleNamespace


def _no_op(*args: object, **kwargs: object) -> None:
    return None


events = SimpleNamespace(connect=_no_op, disconnect=_no_op, invoke_main_thread=_no_op)
