"""Nicotine+ Desktop Plugin for MCP integration."""

from typing_extensions import override

from pynicotine.pluginsystem import BasePlugin


class Plugin(BasePlugin):
    """Bridge plugin running inside Nicotine+ desktop client."""

    @override
    def init(self) -> None:
        """Called when plugin is enabled."""
        pass

    @override
    def disable(self) -> None:
        """Called when plugin is disabled or application quits."""
        pass
