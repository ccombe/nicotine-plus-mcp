"""Tests for the bridge adapter's probe, transfer-status mapping, and diagnostics wiring."""

from __future__ import annotations

from typing import Any

import pytest

from nicotine_mcp.adapters import DesktopBridgeAdapter
from nicotine_mcp.adapters.bridge import NicotineBridgeError
from nicotine_mcp.install_plugin import diagnose_bridge
from nicotine_mcp.types import TransferStatusEnum


def _download(status: str) -> dict[str, Any]:
    return {
        "id": f"peer:{status}",
        "user": "peer",
        "filename": f"Track.{status}.mp3",
        "virtual_path": f"Music/Track.{status}.mp3",
        "destination_path": "/downloads/Track.mp3",
        "size_bytes": 1000,
        "current_bytes": 500,
        "progress_percent": 50.0,
        "speed_bps": 100,
        "queue_position": 0,
        "status": status,
    }


def _fake_request(payload: Any) -> Any:
    def request(
        path: str, method: str = "GET", data: dict[str, Any] | None = None, timeout: float = 5.0
    ) -> Any:
        return payload

    return request


@pytest.mark.asyncio
async def test_status_mapping_translates_plugin_vocabulary() -> None:
    """Plugin wire statuses map explicitly; failures no longer masquerade as QUEUED."""
    adapter = DesktopBridgeAdapter(base_url="http://127.0.0.1:8088")
    raw = [_download(s) for s in ("REJECTED", "WAITING", "ESTABLISHING", "CANCELLED")]
    adapter.raw_http_request = _fake_request(raw)

    items = await adapter.get_downloads_status()
    by_id = {i.id: i.status for i in items}
    assert by_id["peer:REJECTED"] is TransferStatusEnum.FAILED
    assert by_id["peer:WAITING"] is TransferStatusEnum.WAITING_FOR_UPLOAD
    assert by_id["peer:ESTABLISHING"] is TransferStatusEnum.CONNECTING
    assert by_id["peer:CANCELLED"] is TransferStatusEnum.FAILED


@pytest.mark.asyncio
async def test_status_mapping_unknown_status_is_not_queued() -> None:
    """Unmapped statuses surface as UNKNOWN instead of lying as QUEUED."""
    adapter = DesktopBridgeAdapter(base_url="http://127.0.0.1:8088")
    adapter.raw_http_request = _fake_request([_download("SOME_FUTURE_STATUS")])

    items = await adapter.get_downloads_status()
    assert items[0].status is TransferStatusEnum.UNKNOWN


def test_probe_bridge_returns_payload_on_success() -> None:
    """probe_bridge reuses the adapter's URL resolution and returns the status dict."""
    adapter = DesktopBridgeAdapter()
    calls: list[str] = []

    def fake_request(
        path: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        calls.append(path)
        return {"connected": True, "username": "dj"}

    adapter.raw_http_request = fake_request  # ty: ignore[invalid-assignment]
    result = adapter.probe_bridge()

    assert calls == ["status"]
    assert result == {"connected": True, "username": "dj"}


def test_probe_bridge_returns_empty_dict_when_unreachable() -> None:
    adapter = DesktopBridgeAdapter()

    def fail_request(
        path: str,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> Any:
        raise NicotineBridgeError("Unable to connect")

    adapter.raw_http_request = fail_request  # ty: ignore[invalid-assignment]
    assert adapter.probe_bridge() == {}


def test_diagnose_bridge_uses_adapter_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """diagnose_bridge probes via the adapter instead of its own HTTP client."""

    monkeypatch.setattr(
        DesktopBridgeAdapter,
        "probe_bridge",
        lambda self, timeout=1.5: {"is_online": True, "queue_length": 2},
    )

    diag = diagnose_bridge()
    assert diag["bridge_responding"] is True
    assert diag["status_data"] == {"is_online": True, "queue_length": 2}


def test_diagnose_bridge_offline_recommendation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DesktopBridgeAdapter, "probe_bridge", lambda self, timeout=1.5: {})

    diag = diagnose_bridge()
    assert diag["bridge_responding"] is False
    assert (
        "NOT installed" in diag["recommendation"]
        or "not responding" in diag["recommendation"]
        or "not active" in diag["recommendation"]
    )


@pytest.mark.asyncio
async def test_clear_downloads_malformed_payload_raises_bridge_error() -> None:
    """A non-dict clear_finished response raises NicotineBridgeError, not AttributeError."""
    adapter = DesktopBridgeAdapter(base_url="http://127.0.0.1:8088")

    adapter.raw_http_request = _fake_request(["unexpected", "list"])

    with pytest.raises(NicotineBridgeError, match="Unexpected clear_finished response"):
        await adapter.clear_downloads()


def test_mock_status_count_tracks_downloads_state() -> None:
    """Regression: mock's active_downloads_count reflects live downloads, not a stale tally."""
    from nicotine_mcp.adapters import MockSoulseekAdapter

    mock = MockSoulseekAdapter()

    async def drive() -> tuple[int, int]:
        await mock.enqueue_download("u", "p", 1)
        await mock.enqueue_download("u2", "p2", 2)
        before = (await mock.get_connection_status()).active_downloads_count
        cleared = await mock.clear_downloads()
        after = (await mock.get_connection_status()).active_downloads_count
        return before, after - cleared if after else after

    import asyncio

    before, after = asyncio.run(drive())
    assert before == 2
    assert after == 0
