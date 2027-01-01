# nicotine-plus-mcp

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/ccombe/nicotine-plus-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/ccombe/nicotine-plus-mcp/actions/workflows/ci.yml)
[![Language: Blood](https://img.shields.io/badge/Blood-v0.0.30-crimson.svg)](https://github.com/anomalyco/blood)

A [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server written in **[Blood](https://github.com/anomalyco/blood)** (`v0.0.30`) that compiles to a standalone ~2.2 MB native executable and lets AI assistants search, rank, and download music directly through your running **Nicotine+** Soulseek desktop client.

> [!NOTE]
> Only the tiny Nicotine+ desktop bridge plugin ([`plugin/nicotine_mcp_bridge/`](plugin/nicotine_mcp_bridge/)) remains Python, because Nicotine+ is a Python/GTK application that loads Python `BasePlugin` subclasses. Both plugin files are embedded verbatim inside [`src/plugin_assets.blood`](src/plugin_assets.blood), so the native `nicotine-mcp` binary is completely self-contained.

---

## System Architecture

```mermaid
flowchart LR
    subgraph Host["AI Client Environment"]
        AI["AI Assistant<br/>(Claude Desktop / Cursor / Windsurf / Antigravity)"]
        CLI["CLI / Shell<br/>(nicotine-mcp doctor / install-plugin / snippet)"]
    end

    subgraph MCP["nicotine-plus-mcp (Blood Native Binary)"]
        Router["MCP Session & ToolAnnotations<br/>(src/server.blood via pkg/mcp)"]
        Engine["NicotineEngine & RateLimiter<br/>(src/engine.blood, src/rate_limiter.blood)"]
        Domain["Tracklist Sanitizer, Scorer & Lexicon<br/>(tracklist.blood, scoring.blood, lexicon.blood)"]
        Ports["service SoulseekClient & layers<br/>(ports.blood, bridge.blood, mock.blood)"]
    end

    subgraph Desktop["Nicotine+ Desktop App (GUI)"]
        Plugin["nicotine_mcp_bridge Python Plugin<br/>(ThreadingHTTPServer on 127.0.0.1:8088)"]
        NicoCore["Nicotine+ Core Engine<br/>(Transfers, Search Tabs, Downloads)"]
    end

    subgraph Network["Soulseek P2P Network"]
        SlskNet["Peers & Slsk Server<br/>(server.slsknet.org:2242)"]
    end

    AI -- "MCP JSON-RPC (stdio / streamable-http / sse)" --> Router
    CLI -- "Subcommands (doctor, install-plugin, snippet)" --> Engine
    Router --> Engine
    Engine --> Domain
    Engine --> Ports
    Ports -- "Loopback HTTP REST IPC<br/>(/status, /search, /download, /downloads, /cancel, /clear_finished)" --> Plugin
    Plugin <--> NicoCore
    NicoCore <--> SlskNet
```

---

## Prerequisites

- **Nicotine+** ≥ 3.3 installed, running, and logged in to Soulseek (<https://nicotine-plus.org>)
- **Zero Python prerequisites** to run the MCP server binary.
- To build from source: **Blood `0.0.30`** and **Clang 16+** (**Clang 18+** or **Apple Clang 17+** on non-Windows AArch64).

---

## Quick Start & Build from Source

```sh
# Install Blood (Linux x86-64/arm64, macOS arm64)
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"

# Build the standalone native executable
blood build -o dist/nicotine-mcp

# Check health & install the embedded bridge plugin into Nicotine+
./dist/nicotine-mcp doctor
./dist/nicotine-mcp install-plugin
```

Or download a pre-built executable (`nicotine-mcp-Linux-X64` / `nicotine-mcp-macOS-ARM64` / `nicotine-mcp-Windows-X64.exe`) and [`nicotine_mcp_bridge.zip`](https://github.com/ccombe/nicotine-plus-mcp/releases/latest) from [GitHub Releases](https://github.com/ccombe/nicotine-plus-mcp/releases/latest).

### Target Plugin Directories Detected per OS

| OS / Environment | Auto-Detected Plugin Path |
| --- | --- |
| **Windows (native)** | `%APPDATA%\nicotine\plugins\nicotine_mcp_bridge\` |
| **WSL (Windows subsystem)** | `/mnt/c/Users/<user>/AppData/Roaming/nicotine/plugins/nicotine_mcp_bridge/` |
| **macOS** | `~/Library/Application Support/nicotine/plugins/nicotine_mcp_bridge/` |
| **Linux** | `~/.local/share/nicotine/plugins/nicotine_mcp_bridge/` |

---

## MCP Client Configuration

Generate a snippet anytime with `./dist/nicotine-mcp snippet` (or `--client cursor`).

Supported transports via `--transport` / `-t` (or `NICOTINE_MCP_TRANSPORT`):
- `stdio` *(default)*
- `streamable-http` *(stateless HTTP JSON-RPC on `POST /mcp` and `POST /`, `--host` / `--port`)*
- `sse` *(legacy Server-Sent Events on `GET /sse` + `POST /messages`, `--host` / `--port`)*

```json
{
  "mcpServers": {
    "nicotine-plus": {
      "command": "/usr/local/bin/nicotine-mcp"
    }
  }
}
```

### Bridge Network Binding

The bridge plugin binds to `127.0.0.1:8088` by default. If your MCP client runs somewhere that cannot reach loopback (e.g., WSL or a container), set `NICOTINE_BRIDGE_HOST` before starting Nicotine+:

```sh
NICOTINE_BRIDGE_HOST=0.0.0.0      # all interfaces (only on trusted networks)
NICOTINE_BRIDGE_HOST=192.168.x.x  # a specific interface
```

The MCP server probes `NICOTINE_BRIDGE_URL` (if set), the WSL Windows host gateway IP (when `/proc/version` indicates WSL), `127.0.0.1:8088`, and `localhost:8088`.

---

## Available MCP Tools

Every tool declares MCP `ToolAnnotations` (`title`, `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) and supports both legacy `2025-11-25` handshake and modern stateless `2026-07-28` requests via Blood's `pkg/mcp`:

| Tool | Title | Mode | Description |
| --- | --- | --- | --- |
| `get_connection_status` | Get Connection Status | Read-only | Check client connection, username, server address, download folder, and bridge plugin health diagnostics |
| `search_tracks` | Search Soulseek Tracks | Read-only (Open World) | Search Soulseek with bitrate, format, and free upload slot filters |
| `auto_find_and_download` | Auto Find and Download Tracks | Mutating (Open World) | Heuristic search and 4-pass fallback download selection for a tracklist or DJ setlist |
| `queue_download` | Queue File Download | Idempotent Write | Enqueue a specific file by username and virtual path |
| `get_downloads_status` | Get Downloads Status | Read-only | List all active, queued, finished, and failed transfers |
| `clear_finished_downloads` | Clear Finished Downloads | Idempotent Write | Remove completed transfers from the Nicotine+ transfer queue |
| `cancel_download` | Cancel Download | Destructive / Idempotent | Stop and remove one queued or active transfer by `transfer_id` |
| `install_bridge_plugin` | Install Bridge Plugin | Idempotent Write | Auto-detect OS/WSL and install & enable the embedded Nicotine+ MCP Bridge plugin |

---

## Customizing Search & Tracklist Lexicon (`lexicon.toml`)

Default audio extensions, scoring stop-words, and DJ setlist placeholders live in [`lexicon.toml`](lexicon.toml) (embedded in [`src/lexicon.blood`](src/lexicon.blood)). Override locally via `~/.config/nicotine-mcp/lexicon.toml` (or `NICOTINE_MCP_LEXICON` / `NICOTINE_MCP_CONFIG`).

---

## Search Ranking & Heuristics

Scoring and ranking live in [`src/scoring.blood`](src/scoring.blood):

1. **Free upload slot** (+2000 pts bonus, tried before any queued peer)
2. **Format preference** (+500 pts bonus for exact match, e.g. MP3 or FLAC)
3. **Target bitrate** (+300 pts + `0.3 * bitrate` when `>= min_bitrate`, deficit penalty below)
4. **Transfer speed** (up to +1000 pts proportionally scaled; -300 pts if 0)
5. **In-queue penalty** (`-(500 + max(queue_position, 1) * 50)`)

---

## Development

See [`AGENTS.md`](AGENTS.md), [`CONTEXT.md`](CONTEXT.md), [`docs/adr/0001-ports-and-adapters-architecture.md`](docs/adr/0001-ports-and-adapters-architecture.md), [`docs/adr/0002-blood-language-migration.md`](docs/adr/0002-blood-language-migration.md), and [`CHANGELOG.md`](CHANGELOG.md).

```sh
blood check
blood lint
blood test
blood build -o dist/nicotine-mcp
python3 -m py_compile plugin/nicotine_mcp_bridge/__init__.py
python3 -m unittest discover -s plugin/tests
ruff check plugin
ruff format --check plugin
```

---

## License

[MIT](LICENSE) © [Chris Combe](https://github.com/ccombe)
