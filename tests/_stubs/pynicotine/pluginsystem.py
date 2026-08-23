"""Stub of pynicotine.pluginsystem: BasePlugin base class only."""


class BasePlugin:
    def __init__(self, *args: object, **kwargs: object) -> None:
        self.config = getattr(args[0], "config", None) if args else None
        self.core = getattr(args[0], "core", None) if args else None

    def log(self, message: object) -> None:
        print(message)
