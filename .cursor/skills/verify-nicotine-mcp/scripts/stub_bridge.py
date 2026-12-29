#!/usr/bin/env python3
"""Stub Nicotine+ bridge plugin: emulates the plugin's HTTP wire protocol.

Stands in for the external system (Nicotine+ desktop) across the production
boundary so the real MCP server / adapter / engine can be driven end to end.
Serves the same endpoints as nicotine_plugin/nicotine_mcp_bridge:

    GET  /status         -> connection payload
    GET  /downloads      -> list of transfer dicts
    GET  /gui_searches   -> list (fallback tier; empty here)
    POST /search         -> filtered-by-nothing result list (server ranks)
    POST /download       -> {"success": true, ...}
    POST /clear_finished -> {"success": true, "cleared_count": N}

Every request is appended to a request log file — that log is side-effect
evidence proving the server under test actually reached the bridge.

Usage: stub_bridge.py <port> <request_log.jsonl>
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import TypedDict


class _StubState(TypedDict):
    connected: bool
    username: str
    searches_served: int
    downloads: list[dict[str, object]]
    active: int


STATE: _StubState = {
    "connected": True,
    "username": "verify_user",
    "searches_served": 0,
    "downloads": [],
    "active": 0,
}

SEARCH_RESULTS: list[dict[str, object]] = [
    {
        "user": "peer_alpha",
        "virtual_path": "Music/Kavinsky - Nightcall.mp3",
        "filename": "Kavinsky - Nightcall.mp3",
        "folder": "Music",
        "size_bytes": 8_500_000,
        "extension": "mp3",
        "bitrate_kbps": 320,
        "has_free_slot": True,
        "queue_position": 0,
        "upload_speed_bps": 1_000_000,
    },
    {
        "user": "peer_beta",
        "virtual_path": "Music/Nightcall (low).mp3",
        "filename": "Nightcall (low).mp3",
        "folder": "Music",
        "size_bytes": 4_200_000,
        "extension": "mp3",
        "bitrate_kbps": 128,
        "has_free_slot": False,
        "queue_position": 5,
        "upload_speed_bps": 100_000,
    },
]

_DOWNLOAD_DIR = str(Path(tempfile.gettempdir()) / "verify-downloads")


def _append_log(log_path: str, entry: dict[str, object]) -> None:
    with Path(log_path).open("a", encoding="utf-8") as f:  # skipcq: PTC-W6004
        f.write(json.dumps(entry) + "\n")


def _format_downloads() -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for d in STATE["downloads"]:
        user = str(d.get("user", ""))
        vpath = str(d.get("virtual_path", ""))
        fname = vpath.rsplit("/", 1)[-1]
        items.append(
            {
                "id": f"{user}:{vpath}",
                "user": user,
                "filename": fname,
                "virtual_path": vpath,
                "destination_path": f"{_DOWNLOAD_DIR}/{fname}",
                "size_bytes": d.get("size", 0),
                "current_bytes": 0,
                "progress_percent": 0.0,
                "speed_bps": 0,
                "queue_position": 1,
                "status": "QUEUED",
                "error_message": None,
            }
        )
    return items


def _dispatch_get(path: str) -> tuple[int, object]:
    if path == "/status":
        STATE["active"] = len(STATE["downloads"])
        return 200, {
            "connected": STATE["connected"],
            "username": STATE["username"],
            "server_address": "server.slsknet.org:2242",
            "download_folder": _DOWNLOAD_DIR,
            "active_downloads_count": len(STATE["downloads"]),
            "queued_downloads_count": 0,
        }
    if path == "/downloads":
        return 200, _format_downloads()
    if path == "/gui_searches":
        return 200, []
    return 404, {"error": "Not found"}


def _dispatch_post(path: str, body: dict[str, object]) -> tuple[int, object]:
    if path == "/search":
        STATE["searches_served"] += 1
        return 200, SEARCH_RESULTS
    if path == "/download":
        STATE["downloads"].append(body)
        return 200, {"success": True, "message": "Enqueued"}
    if path == "/clear_finished":
        return 200, {"success": True, "cleared_count": len(STATE["downloads"])}
    if path == "/cancel":
        tid = str(body.get("transfer_id", ""))
        before = len(STATE["downloads"])
        STATE["downloads"] = [
            d
            for d in STATE["downloads"]
            if f"{d.get('user', '')}:{d.get('virtual_path', '')}" != tid
        ]
        ok = len(STATE["downloads"]) != before
        return 200, {
            "success": ok,
            "transfer_id": tid,
            "message": f"Cancelled '{tid}'" if ok else f"No transfer '{tid}' found",
        }
    return 404, {"error": "Not found"}


def _make_handler(log_path: str) -> type[BaseHTTPRequestHandler]:
    class StubBridgeHandler(BaseHTTPRequestHandler):
        def log_message(  # ty: ignore[invalid-method-override,missing-override-decorator]
            self, fmt: str, *args: object
        ) -> None:
            """Suppress default stderr HTTP logging in the verification stub."""

        def _send(self, code: int, payload: object) -> None:
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            _append_log(log_path, {"method": "GET", "path": self.path})
            code, payload = _dispatch_get(self.path)
            self._send(code, payload)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", 0))
            raw_body = json.loads(self.rfile.read(length)) if length else {}
            body: dict[str, object] = (
                {str(k): v for k, v in raw_body.items()} if isinstance(raw_body, dict) else {}
            )
            _append_log(log_path, {"method": "POST", "path": self.path, "body": body})
            code, payload = _dispatch_post(self.path, body)
            self._send(code, payload)

    return StubBridgeHandler


def main() -> None:
    port, log_path = int(sys.argv[1]), sys.argv[2]
    server = HTTPServer(("127.0.0.1", port), _make_handler(log_path))
    print(json.dumps({"stub_ready": True, "port": port}), flush=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        threading.Event().wait()  # run until killed
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
