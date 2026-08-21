"""Nicotine+ Desktop Plugin for MCP integration."""

from pynicotine.pluginsystem import BasePlugin


class Plugin(BasePlugin):
    """Bridge plugin running inside Nicotine+ desktop client."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def init(self):
        """Called when plugin is enabled."""
        pass

    def stop(self):
        """Called when plugin is disabled or application quits."""
        pass
