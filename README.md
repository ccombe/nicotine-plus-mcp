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
- **Python** ≥ 3.11 (if running via `uvx` / `pip`), or **Zero host prerequisites** if using the standalone release binary.

---

## 🚀 Quick Start & Installation

### Option A: Standalone Executable (Recommended, Zero Prerequisites)

Download the standalone single binary from the [GitHub Releases](https://github.com/ccombe/nicotine-plus-mcp/releases) page:

```bash
# 1. Run the built-in diagnostic and auto-installer
./nicotine-mcp doctor
./nicotine-mcp install-plugin

# 2. Get ready-to-paste MCP config snippet for your AI client
./nicotine-mcp snippet
```

### Option B: via `uvx` or `pip`

```bash
# Install tool via uv
uv tool install nicotine-plus-mcp

# Or install via pip
pip install nicotine-plus-mcp

# Run the automatic plugin installer
nicotine-install-plugin
```

---

## 🔌 One-Click Plugin Installation

The plugin installer auto-detects your operating system (including WSL paths to Windows) and configures the Nicotine+ roaming directories:

```bash
nicotine-mcp install-plugin
# or: nicotine-install-plugin
```

| OS / Environment | Plugin Destination Path |
|---|---|
| **Windows (native)** | `%APPDATA%\nicotine\plugins\nicotine_mcp_bridge\` |
| **WSL (Windows subsystem)** | `/mnt/c/Users/<user>/AppData/Roaming/nicotine/plugins/nicotine_mcp_bridge/` |
| **macOS** | `~/Library/Application Support/nicotine/plugins/nicotine_mcp_bridge/` |
| **Linux** | `~/.local/share/nicotine/plugins/nicotine_mcp_bridge/` |

---

## 🛠️ MCP Client Configuration

### Claude Desktop / Claude Code / Cursor

Add to your `claude_desktop_config.json` (or `cursor.json`):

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

Or when using the standalone binary directly:

```json
{
  "mcpServers": {
    "nicotine-plus": {
      "command": "/path/to/nicotine-mcp"
    }
  }
}
```

---

## 🧰 Available MCP Tools

| Tool | Description |
|---|---|
| `get_connection_status` | Check client connection, username, speed, and download folder |
| `search_tracks` | Search Soulseek with bitrate, format, and free upload slot filters |
| `auto_find_and_download` | Heuristic search and automated multi-pass download for a list of tracks |
| `queue_download` | Enqueue a specific file by username and virtual path |
| `get_downloads_status` | List all active, queued, finished, and failed transfers |
| `clear_finished_downloads` | Remove completed transfers from the transfer queue |
| `set_credentials` | Guidance for managing credentials inside the desktop GUI |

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

```bash
git clone https://github.com/ccombe/nicotine-plus-mcp
cd nicotine-plus-mcp
python scripts/ci_run.py sync

# Run linting, strict types, audits & cross-platform test suite
python scripts/ci_run.py lint
python scripts/ci_run.py test
python scripts/ci_run.py build
```

---

## 📄 License

[MIT](LICENSE) © [Chris Combe](https://github.com/ccombe)
