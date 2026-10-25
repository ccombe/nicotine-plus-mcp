"""Stub of pynicotine.pluginsystem: BasePlugin base class and typed Core/Config protocols."""

from __future__ import annotations

from typing import Protocol


class UsersComponent(Protocol):
    login_status: int | None
    statuses: dict[str, int]


class SearchComponent(Protocol):
    def do_search(self, *args: object, **kwargs: object) -> None: ...


class DownloadsComponent(Protocol):
    transfers: dict[str, object] | list[object]

    def enqueue_download(self, *args: object, **kwargs: object) -> None: ...
    def clear_downloads(self, *args: object, **kwargs: object) -> None: ...


class TransfersComponent(Protocol):
    downloads: dict[str, object] | list[object]


class CoreProtocol(Protocol):
    users: UsersComponent
    search: SearchComponent
    downloads: DownloadsComponent
    transfers: TransfersComponent


class ConfigProtocol(Protocol):
    sections: dict[str, dict[str, object]]


class BasePlugin:
    config: ConfigProtocol
    core: CoreProtocol

    def __init__(self, *args: object, **kwargs: object) -> None:
        if args:
            self.config = getattr(args[0], "config", None)  # ty: ignore[invalid-assignment]
            self.core = getattr(args[0], "core", None)  # ty: ignore[invalid-assignment]

    @staticmethod
    def log(message: object) -> None:
        print(message)
