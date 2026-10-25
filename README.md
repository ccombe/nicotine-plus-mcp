# nicotine-plus-mcp

[![PyPI](https://img.shields.io/pypi/v/nicotine-plus-mcp)](https://pypi.org/project/nicotine-plus-mcp/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/ccombe/nicotine-plus-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/ccombe/nicotine-plus-mcp/actions/workflows/ci.yml)
[![DeepSource](https://app.deepsource.com/gh/ccombe/nicotine-plus-mcp.svg/?label=active+issues&show_trend=true)](https://app.deepsource.com/gh/ccombe/nicotine-plus-mcp/)

A [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server (`mcp>=2.3.0`, `2026-07-28` spec) and standalone single-binary tool that lets AI assistants search, rank, and download music directly through your running **Nicotine+** Soulseek desktop client.

---

## 🏛️ System Architecture

```mermaid
flowchart LR
    subgraph Host["🖥️ AI Client Environment"]
        AI["🤖 AI Assistant<br/>(Claude Desktop / Cursor / Windsurf / Antigravity)"]
        CLI["💻 CLI / Shell<br/>(nicotine-mcp doctor / install-plugin / snippet)"]
    end

    subgraph MCP["📦 nicotine-plus-mcp (Server & Domain)"]
        Router["⚡ MCPServer & ToolAnnotations<br/>(src/nicotine_mcp/server.py)"]
        Engine["🧠 NicotineEngine & RateLimiter<br/>(src/nicotine_mcp/engine.py)"]
        Domain["🎯 Tracklist Sanitizer, Ranker & Lexicon<br/>(tracklist.py, search_helper.py, config.py)"]
        Ports["🔌 Ports & Adapters Layer<br/>(ports.py, adapters/bridge.py, adapters/mock.py)"]
    end

    subgraph Desktop["🎵 Nicotine+ Desktop App (GUI)"]
        Plugin["📦 nicotine_mcp_bridge Plugin<br/>(ThreadingHTTPServer on 127.0.0.1:8088)"]
        NicoCore["⚙️ Nicotine+ Core Engine<br/>(Transfers, Search Tabs, Downloads)"]
    end

    subgraph Network["🌐 Soulseek P2P Network"]
        SlskNet["Peers & Slsk Server<br/>(server.slsknet.org:2242)"]
    end

    AI -- "MCP Protocol (stdio / Streamable HTTP / SSE)" --> Router
    CLI -- "Subcommands (doctor, install-plugin)" --> Engine
    Router --> Engine
    Engine --> Domain
    Engine --> Ports
    Ports -- "Loopback HTTP REST IPC<br/>(/status, /search, /download, /downloads, /clear_finished)" --> Plugin
    Plugin <--> NicoCore
    NicoCore <--> SlskNet
```

---

## 🧩 Component & Package Overview

```mermaid
classDiagram
    direction TB

    namespace ExternalAI {
        class MCPClient {
            +stdio / streamable-http / SSE
            +list_tools()
            +call_tool()
        }
    }

    namespace NicotineMCPPackage {
        class CLIEntrypoint {
            +main()
            +run_doctor()
            +install_plugin()
            +print_snippet()
        }
        class MCPServer {
            +search_tracks()
            +auto_find_and_download()
            +queue_download()
            +get_downloads_status()
            +clear_finished_downloads()
            +get_connection_status()
            +install_bridge_plugin()
        }
        class NicotineEngine {
            +get_connection_status()
            +search_and_rank()
            +enqueue_download()
            +auto_select_and_download()
            +clear_finished_downloads()
        }
        class TracklistModule {
            +clean_track_query()
            +clean_tracklist()
            +is_placeholder_query()
        }
        class SearchHelper {
            +score_candidate()
            +filter_and_rank_results()
        }
        class SearchLexicon {
            +supported_extensions
            +stop_words
            +placeholders
            +load_lexicon()
        }
        class SoulseekClientPort {
            <<interface>>
            +get_connection_status()
            +search()
            +enqueue_download()
            +get_downloads_status()
            +clear_downloads()
        }
        class DesktopBridgeAdapter {
            +probe_bridge()
            +raw_http_request()
            +get_connection_status()
            +search()
            +enqueue_download()
            +get_downloads_status()
            +clear_downloads()
        }
        class MockSoulseekAdapter {
            +get_connection_status()
            +search()
            +enqueue_download()
            +get_downloads_status()
            +clear_downloads()
        }
    }

    namespace NicotineApp {
        class MCPBridgePlugin {
            +ThreadingHTTPServer
            +BridgeHTTPRequestHandler
            +file_search_response()
            +perform_search()
            +enqueue_download()
            +get_downloads()
            +clear_finished_downloads()
        }
        class PyNicotineCore {
            +downloads.enqueue_download()
            +search.do_search()
            +users & transfers
        }
    }

    MCPClient --> MCPServer : stdio / streamable-http / SSE
    CLIEntrypoint --> MCPServer : run
    MCPServer --> NicotineEngine : invokes
    NicotineEngine --> TracklistModule : sanitizes queries
    NicotineEngine --> SearchHelper : scores & ranks
    TracklistModule --> SearchLexicon : reads rules
    SearchHelper --> SearchLexicon : reads rules
    NicotineEngine --> SoulseekClientPort : depends on port
    DesktopBridgeAdapter ..|> SoulseekClientPort : implements
    MockSoulseekAdapter ..|> SoulseekClientPort : implements
    DesktopBridgeAdapter --> MCPBridgePlugin : HTTP IPC (8088)
    MCPBridgePlugin --> PyNicotineCore : internal hooks
```

---

## ⚡ Prerequisites

- **Nicotine+** ≥ 3.3 installed, running, and logged in to Soulseek
  - Download: <https://nicotine-plus.org>
- **Zero prerequisites** if using the standalone release executable (`nicotine-mcp-Windows-X64.exe` / `nicotine-mcp-Linux-X64` / `nicotine-mcp-macOS-ARM64`), or **Python** ≥ 3.11 if installing via `uvx` / `pip`.

---

## 🚀 Quick Start & Installation

### Option A: Standalone Executable (Recommended, No Python Required)

Download the latest pre-compiled single binary for your operating system from [GitHub Releases](https://github.com/ccombe/nicotine-plus-mcp/releases/latest):

- **Windows (x64)**: Download [`nicotine-mcp-Windows-X64.exe`](https://github.com/ccombe/nicotine-plus-mcp/releases/latest)
- **Linux (x86_64)**: Download [`nicotine-mcp-Linux-X64`](https://github.com/ccombe/nicotine-plus-mcp/releases/latest)
- **macOS (Apple Silicon / ARM64)**: Download [`nicotine-mcp-macOS-ARM64`](https://github.com/ccombe/nicotine-plus-mcp/releases/latest)
- **Bridge Plugin Archive**: [`nicotine_mcp_bridge.zip`](https://github.com/ccombe/nicotine-plus-mcp/releases/latest) *(also bundled inside the binary and auto-installed via `install-plugin`)*

---

### Option B: via `uvx` or `pip`

```bash
# Run directly without installing (requires uv)
uvx --from nicotine-plus-mcp nicotine-mcp

# Or install globally
pip install nicotine-plus-mcp
# or: uv tool install nicotine-plus-mcp

# Install the bridge plugin into Nicotine+
nicotine-install-plugin
```

---

## 🔌 One-Click Plugin Installation & Diagnostics

The plugin installer automatically discovers your Nicotine+ configuration folder, copies the bridge plugin, and enables it:

### Windows (PowerShell / Command Prompt)

```powershell
.\nicotine-mcp-Windows-X64.exe doctor
.\nicotine-mcp-Windows-X64.exe install-plugin
```

### macOS / Linux / WSL (Terminal)

```bash
./nicotine-mcp doctor
./nicotine-mcp install-plugin
```

### Target Plugin Directories Detected per OS

| OS / Environment | Auto-Detected Plugin Path |
| --- | --- |
| **Windows (native)** | `%APPDATA%\nicotine\plugins\nicotine_mcp_bridge\` |
| **WSL (Windows subsystem)** | `/mnt/c/Users/<user>/AppData/Roaming/nicotine/plugins/nicotine_mcp_bridge/` |
| **macOS** | `~/Library/Application Support/nicotine/plugins/nicotine_mcp_bridge/` |
| **Linux** | `~/.local/share/nicotine/plugins/nicotine_mcp_bridge/` |

---

## 🛠️ MCP Client Configuration

You can generate the exact JSON configuration for your system anytime by running `nicotine-mcp snippet` (or `.\nicotine-mcp-Windows-X64.exe snippet`).

The server supports three MCP transports via `--transport`:
- `stdio` *(default)*
- `streamable-http` *(stateless HTTP with JSON responses, `--host` / `--port`)*
- `sse` *(legacy Server-Sent Events, `--host` / `--port`)*

### Claude Desktop / Cursor / Windsurf / Antigravity (`mcp_config.json`)

#### Windows (Standalone `.exe`)

```json
{
  "mcpServers": {
    "nicotine-plus": {
      "command": "C:\\Users\\<YourUsername>\\Downloads\\nicotine-mcp-Windows-X64.exe"
    }
  }
}
```

#### macOS / Linux (Standalone binary)

```json
{
  "mcpServers": {
    "nicotine-plus": {
      "command": "/usr/local/bin/nicotine-mcp"
    }
  }
}
```

#### Via `uvx` (All Platforms)

```json
{
  "mcpServers": {
    "nicotine-plus": {
      "command": "uvx",
      "args": ["--from", "nicotine-plus-mcp", "nicotine-mcp"]
    }
  }
}
```

#### WSL Environment (Agent running in WSL, Nicotine+ running on Windows Host)

```json
{
  "mcpServers": {
    "nicotine-plus": {
      "command": "/home/<user>/.local/bin/nicotine-mcp"
    }
  }
}
```

*(The bridge adapter statelessly probes `127.0.0.1`, the WSL Windows host gateway IP, and `localhost` on each request.)*

#### Bridge network binding

Since v0.7.1 the bridge plugin binds to `127.0.0.1` (loopback) by default —
the REST API is unauthenticated, so a wide bind would let anyone on your LAN
search your shares and enqueue downloads from your account.

If your MCP agent runs somewhere that cannot reach loopback (e.g. an agent in
a container or on another machine), opt in explicitly by setting
`NICOTINE_BRIDGE_HOST` before starting Nicotine+ — for WSL, use the Windows
host's gateway-facing interface:

```bash
NICOTINE_BRIDGE_HOST=0.0.0.0      # all interfaces (only on trusted networks)
NICOTINE_BRIDGE_HOST=192.168.x.x  # a specific interface
```

The MCP server side needs no change: it probes `127.0.0.1`, then the
WSL gateway IP, then `localhost` automatically (or set `NICOTINE_BRIDGE_URL`
to pin an exact address).

---

## 🧰 Available MCP Tools

Every tool declares MCP 2.3 `ToolAnnotations` (`title`, `read_only_hint`, `destructive_hint`, `idempotent_hint`, `open_world_hint`):

| Tool | Title | Mode | Description |
| --- | --- | --- | --- |
| `get_connection_status` | Get Nicotine+ Connection Status | Read-only | Check client connection, username, server address, download folder, and bridge plugin health diagnostics |
| `search_tracks` | Search Soulseek Tracks | Read-only (Open World) | Search Soulseek with bitrate, format, and free upload slot filters (with `0.6s` early-settle once $\ge 5$ free-slot results arrive) |
| `auto_find_and_download` | Auto-Find & Download Tracklist | Mutating (Open World) | Heuristic search and automated 3-pass fallback download (`320+ kbps` $\rightarrow$ `192+ kbps` $\rightarrow$ any bitrate) for a tracklist or DJ setlist |
| `queue_download` | Queue File Download | Idempotent Write | Enqueue a specific file by username and virtual path |
| `get_downloads_status` | Get Downloads Status | Read-only | List all active, queued, finished, and failed transfers |
| `clear_finished_downloads` | Clear Finished Downloads | Destructive / Idempotent | Remove completed transfers from the Nicotine+ transfer queue |
| `install_bridge_plugin` | Install Nicotine+ Bridge Plugin | Idempotent Write | Auto-detect OS/WSL and install & enable the Nicotine+ MCP Bridge plugin |

---

## ⚙️ Customizing Search & Tracklist Lexicon (`lexicon.toml`)

Default audio extensions, scoring stop-words, and DJ setlist placeholders (`ID - ID`, `TBA`, `Unknown`, etc.) are defined in [`src/nicotine_mcp/lexicon.toml`](src/nicotine_mcp/lexicon.toml).

You can override any list locally without modifying code by creating `~/.config/nicotine-mcp/lexicon.toml` (or setting `NICOTINE_MCP_LEXICON=/path/to/lexicon.toml`):

```toml
[search]
supported_extensions = ["mp3", "flac", "m4a", "aac", "ogg", "opus", "wav", "aiff"]
stop_words = ["the", "and", "feat", "ft", "mp3", "flac", "original", "mix"]

[tracklist]
placeholders = ["id", "id - id", "[id]", "???", "unknown", "tba", "n/a", "unreleased"]
placeholder_tokens = ["id", "unknown", "???", "tba", "unreleased", "wip"]
```

---

## 🏆 Search Ranking & Heuristics

Results are scored and ranked deterministically in [`src/nicotine_mcp/search_helper.py`](src/nicotine_mcp/search_helper.py):

1. **Free upload slot** (+2000 pts bonus, tried before any queued peer)
2. **Format preference** (+500 pts bonus for exact match, e.g. MP3 or FLAC)
3. **Target Bitrate** (+300 pts for $\ge 320\text{ kbps}$)
4. **Transfer Speed** (up to +500 pts proportionally scaled)
5. **In-Queue Penalty** (heavy penalty for peers with long queues)

---

## 🧪 Development & Quality Standards

See [`AGENTS.md`](AGENTS.md), [`CONTEXT.md`](CONTEXT.md), and [`CHANGELOG.md`](CHANGELOG.md) for hexagonal architecture boundaries ([ADR 0001](docs/adr/0001-ports-and-adapters-architecture.md)), strict narrow typing (`ty` with 0 `Any`), CRAP score gates ($\le 15.0$), and the automated immutable release workflow.

```bash
git clone https://github.com/ccombe/nicotine-plus-mcp
cd nicotine-plus-mcp
uv sync --all-groups

# Run tasks declared in pyproject.toml ([tool.poe.tasks])
uv run poe lint
uv run poe test
uv run poe build
```

---

## 📄 License

[MIT](LICENSE) © [Chris Combe](https://github.com/ccombe)
