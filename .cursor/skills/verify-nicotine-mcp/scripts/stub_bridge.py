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
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

STATE = {
    "connected": True,
    "username": "verify_user",
    "searches_served": 0,
    "downloads": [],  # enqueued download payloads
}

SEARCH_RESULTS = [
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


def _make_handler(log_path: str) -> type[BaseHTTPRequestHandler]:
    class StubBridgeHandler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def _send(self, code: int, payload: dict | list) -> None:
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            with open(log_path, "a") as f:
                f.write(json.dumps({"method": "GET", "path": self.path}) + "\n")
            if self.path == "/status":
                STATE["active"] = len(STATE["downloads"])
                self._send(
                    200,
                    {
                        "connected": STATE["connected"],
                        "username": STATE["username"],
                        "server_address": "server.slsknet.org:2242",
                        "download_folder": "/tmp/verify-downloads",
                        "active_downloads_count": len(STATE["downloads"]),
                        "queued_downloads_count": 0,
                    },
                )
            elif self.path == "/downloads":
                items = [
                    {
                        "id": f"{d['user']}:{d['virtual_path']}",
                        "user": d["user"],
                        "filename": d["virtual_path"].rsplit("/", 1)[-1],
                        "virtual_path": d["virtual_path"],
                        "destination_path": f"/tmp/verify-downloads/{d['virtual_path'].rsplit('/', 1)[-1]}",
                        "size_bytes": d.get("size", 0),
                        "current_bytes": 0,
                        "progress_percent": 0.0,
                        "speed_bps": 0,
                        "queue_position": 1,
                        "status": "QUEUED",
                        "error_message": None,
                    }
                    for d in STATE["downloads"]
                ]
                self._send(200, items)
            elif self.path == "/gui_searches":
                self._send(200, [])
            else:
                self._send(404, {"error": "Not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}
            with open(log_path, "a") as f:
                f.write(json.dumps({"method": "POST", "path": self.path, "body": body}) + "\n")
            if self.path == "/search":
                STATE["searches_served"] += 1
                self._send(200, SEARCH_RESULTS)
            elif self.path == "/download":
                STATE["downloads"].append(body)
                self._send(200, {"success": True, "message": "Enqueued"})
            elif self.path == "/clear_finished":
                self._send(200, {"success": True, "cleared_count": len(STATE["downloads"])})
            else:
                self._send(404, {"error": "Not found"})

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
