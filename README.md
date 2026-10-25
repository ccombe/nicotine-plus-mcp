# nicotine-plus-mcp

[![PyPI](https://img.shields.io/pypi/v/nicotine-plus-mcp)](https://pypi.org/project/nicotine-plus-mcp/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Quality Gate](https://sonarcloud.io/api/project_badges/measure?project=ccombe_nicotine-plus-mcp&metric=alert_status)](https://sonarcloud.io/dashboard?id=ccombe_nicotine-plus-mcp)

A [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server and standalone single-binary tool that lets AI assistants search, rank, and download music directly through your running **Nicotine+** Soulseek desktop client.

---

## 🏛️ System Architecture

```mermaid
flowchart LR
    subgraph Host["🖥️ AI Client Environment"]
        AI["🤖 AI Assistant<br/>(Claude Desktop / Cursor / Windsurf)"]
        CLI["💻 CLI / Shell<br/>(nicotine-mcp / doctor / snippet)"]
    end

    subgraph MCP["📦 nicotine-plus-mcp (Server & Tools)"]
        Router["⚡ FastMCP Server & Dispatcher<br/>(src/nicotine_mcp/server.py)"]
        Engine["🧠 NicotineEngine & Heuristic Ranker<br/>(src/nicotine_mcp/engine.py)"]
        Ports["🔌 Ports & Adapters Layer<br/>(src/nicotine_mcp/adapters/)"]
    end

    subgraph Desktop["🎵 Nicotine+ Desktop App (GUI)"]
        Plugin["📦 nicotine_mcp_bridge Plugin<br/>(REST API on 127.0.0.1:8088)"]
        NicoCore["⚙️ Nicotine+ Core Engine<br/>(Transfers, Search Tabs, Downloads)"]
    end

    subgraph Network["🌐 Soulseek P2P Network"]
        SlskNet["Peers & Slsk Server<br/>(server.slsknet.org:2242)"]
    end

    AI -- "MCP Protocol (stdio / SSE)" --> Router
    CLI -- "Subcommands (doctor, install)" --> Engine
    Router --> Engine
    Engine --> Ports
    Ports -- "Loopback HTTP REST IPC<br/>(/status, /search, /download, /downloads)" --> Plugin
    Plugin <--> NicoCore
    NicoCore <--> SlskNet
```

---

## 🧩 Component & Package Overview

```mermaid
classDiagram
    direction TB

    namespace ExternalAI {
        class ClaudeDesktop {
            +stdio transport
            +call_tool()
        }
        class CursorWindsurf {
            +stdio / SSE
            +auto-complete & agent
        }
    }

    namespace NicotineMCPPackage {
        class CLIEntrypoint {
            +main()
            +doctor()
            +install_plugin()
            +snippet()
        }
        class FastMCPServer {
            +search_tracks()
            +auto_find_and_download()
            +queue_download()
            +get_downloads_status()
            +clear_finished_downloads()
            +get_connection_status()
        }
        class NicotineEngine {
            +ensure_connected()
            +search_and_rank()
            +batch_download()
        }
        class SearchHelper {
            +parse_tracklist()
            +filter_and_rank_results()
        }
        class BridgeAdapter {
            +get_status()
            +search()
            +enqueue_download()
        }
    }

    namespace NicotineApp {
        class MCPBridgePlugin {
            +BaseHTTPRequestHandler
            +events.connect('file-search-response')
            +get_downloads()
        }
        class PyNicotineCore {
            +transfers.download()
            +shares & search
        }
    }

    ClaudeDesktop --> FastMCPServer : stdio
    CursorWindsurf --> FastMCPServer : stdio / SSE
    CLIEntrypoint --> FastMCPServer : run
    FastMCPServer --> NicotineEngine : invokes
    NicotineEngine --> SearchHelper : uses
    NicotineEngine --> BridgeAdapter : delegates
    BridgeAdapter --> MCPBridgePlugin : HTTP IPC (8088)
    MCPBridgePlugin --> PyNicotineCore : internal hooks
```

---

## ⚡ Prerequisites

- **Nicotine+** ≥ 3.3 installed, running, and logged in to Soulseek
  - Download: <https://nicotine-plus.org>
- **Zero prerequisites** if using the standalone release executable (`nicotine-mcp.exe` / `nicotine-mcp`), or **Python** ≥ 3.11 if installing via `uvx` / `pip`.

---

## 🚀 Quick Start & Installation

### Option A: Standalone Executable (Recommended, No Python Required)

Download the latest pre-compiled single binary for your operating system from [GitHub Releases](https://github.com/ccombe/nicotine-plus-mcp/releases/latest):

- **Windows**: Download [`nicotine-mcp.exe`](https://github.com/ccombe/nicotine-plus-mcp/releases/latest)
- **Linux (x86_64)**: Download [`nicotine-mcp`](https://github.com/ccombe/nicotine-plus-mcp/releases/latest)
- **macOS**: Download [`nicotine-mcp`](https://github.com/ccombe/nicotine-plus-mcp/releases/latest)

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
.\nicotine-mcp.exe doctor
.\nicotine-mcp.exe install-plugin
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

You can generate the exact JSON configuration for your system anytime by running `nicotine-mcp snippet` (or `.\nicotine-mcp.exe snippet`).

### Claude Desktop (`claude_desktop_config.json`)

#### Windows (Standalone `.exe`)

```json
{
  "mcpServers": {
    "nicotine-plus": {
      "command": "C:\\Users\\<YourUsername>\\Downloads\\nicotine-mcp.exe"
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

*(The bridge automatically resolves the Windows host gateway IP over WSL.)*

#### Bridge network binding

Since v0.7.1 the bridge plugin binds to `127.0.0.1` (loopback) by default —
the REST API is unauthenticated, so a wide bind would let anyone on your LAN
search your shares and enqueue downloads from your account.

If your MCP agent runs somewhere that cannot reach loopback (e.g. an agent in
a container or on another machine), opt in explicitly by setting
`NICOTINE_BRIDGE_HOST` before starting Nicotine+ — for WSL, use the Windows
host's gateway-facing interface:

```
NICOTINE_BRIDGE_HOST=0.0.0.0   # all interfaces (only on trusted networks)
NICOTINE_BRIDGE_HOST=192.168.x.x  # a specific interface
```

The MCP server side needs no change: it already probes `127.0.0.1`, then the
WSL gateway IP, then `localhost` automatically (or set `NICOTINE_BRIDGE_URL`
to pin an exact address).

---

## 🧰 Available MCP Tools

| Tool | Description |
| --- | --- |
| `get_connection_status` | Check client connection, username, speed, download folder, and bridge health diagnostics |
| `search_tracks` | Search Soulseek with bitrate, format, and free upload slot filters (with early-settle) |
| `auto_find_and_download` | Heuristic search and automated multi-pass download for a tracklist or setlist |
| `queue_download` | Enqueue a specific file by username and virtual path |
| `get_downloads_status` | List all active, queued, finished, and failed transfers |
| `clear_finished_downloads` | Remove completed transfers from the transfer queue |
| `install_bridge_plugin` | Auto-detect OS/WSL and install & enable the Nicotine+ MCP Bridge plugin |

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

Results are scored and ranked deterministically:

1. **Free upload slot** (+2000 pts bonus, tried before any queued peer)
2. **Format preference** (+500 pts bonus for exact match, e.g. MP3 or FLAC)
3. **Target Bitrate** (+300 pts for $\ge 320\text{ kbps}$)
4. **Transfer Speed** (up to +500 pts proportionally scaled)
5. **In-Queue Penalty** (heavy penalty for peers with long queues)

---

## 🧪 Development & Quality Standards

See [`AGENTS.md`](AGENTS.md) and [`CHANGELOG.md`](CHANGELOG.md) for architecture boundaries, strict typing (`ty` with 0 `Any`), CRAP score gates, and the automated release workflow.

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
