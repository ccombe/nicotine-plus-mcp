from pathlib import Path
from unittest.mock import patch

import pytest

from nicotine_mcp.engine import (
    NicotineBridgeError,
    NicotineEngine,
)
from nicotine_mcp.install_plugin import install_plugin


def test_engine_singleton_and_init() -> None:
    engine = NicotineEngine.get_instance()
    assert engine is not None
    assert engine._custom_bridge_url is None


def test_engine_get_connection_status_bridge_offline() -> None:
    engine = NicotineEngine(bridge_url="http://127.0.0.1:9999")
    status = engine.get_connection_status()
    assert status.connected is False
    assert status.active_downloads_count == 0


def test_engine_http_request_error() -> None:
    engine = NicotineEngine(bridge_url="http://127.0.0.1:9999")
    with pytest.raises(
        NicotineBridgeError, match="Unable to connect to Nicotine\\+ desktop client"
    ):
        engine._http_request("status", timeout=0.1)


def test_install_plugin_flow(tmp_path: Path) -> None:
    with (
        patch("nicotine_mcp.install_plugin.get_nicotine_plugins_dir", return_value=tmp_path),
    ):
        installed = install_plugin()
        assert installed.exists()
        assert (installed / "PLUGININFO").exists()
        assert (installed / "__init__.py").exists()


def test_engine_enqueue_download_raises_on_failure() -> None:
    """enqueue_download must raise NicotineBridgeError when bridge returns success=false."""
    engine = NicotineEngine()
    with patch.object(
        engine,
        "_http_request",
        return_value={"success": False, "message": "User is offline"},
    ):
        with pytest.raises(NicotineBridgeError, match="User is offline"):
            engine.enqueue_download(user="offline_user", virtual_path="Music/Track.mp3")


def test_search_and_rank_forwards_filter_params() -> None:
    """search_and_rank must include file_type, min_bitrate, free_slot_only in the POST body."""
    import asyncio

    engine = NicotineEngine()
    captured: list[dict] = []

    def fake_http(endpoint, method="GET", data=None, timeout=10.0):  # type: ignore[no-untyped-def]
        if endpoint == "search":
            captured.append(data or {})
        return []

    with patch.object(engine, "_http_request", side_effect=fake_http):
        from nicotine_mcp.types import SearchFilter

        asyncio.run(
            engine.search_and_rank(
                query="test",
                filter_opts=SearchFilter(preferred_format="mp3", min_bitrate=320, require_free_slot=True),
                timeout_seconds=0.1,
            )
        )

    assert len(captured) == 1
    payload = captured[0]
    assert payload.get("file_type") == "mp3"
    assert payload.get("min_bitrate") == 320
    assert payload.get("free_slot_only") is True

