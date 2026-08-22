# nicotine-plus-mcp

[![PyPI](https://img.shields.io/pypi/v/nicotine-plus-mcp)](https://pypi.org/project/nicotine-plus-mcp/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server that lets AI assistants search and download music via your running **Nicotine+** Soulseek desktop client.

---

## How it works

```
AI assistant (Claude / Cursor / Antigravity)
       │  MCP tools
       ▼
nicotine-plus-mcp  ←──HTTP──→  Nicotine+ MCP Bridge plugin  ←──→  Soulseek network
  (this package)                (runs inside Nicotine+ desktop)
```

The MCP server speaks to a lightweight HTTP bridge plugin running inside your Nicotine+ desktop app. The bridge does the actual Soulseek searching and downloading; the MCP server provides the AI-facing tool layer.

---

## Prerequisites

- **Nicotine+** ≥ 3.3 installed, running, and logged in to Soulseek
  - Download: <https://nicotine-plus.org>
- **Python** ≥ 3.11 (for the MCP server)

---

## Installation

### 1 — Install the MCP package

```bash
pip install nicotine-plus-mcp
# or, with uv:
uv tool install nicotine-plus-mcp
```

### 2 — Install the bridge plugin into Nicotine+

Run the bundled installer — it auto-detects your OS (Windows, WSL, macOS, Linux):

```bash
nicotine-install-plugin
```

Example output:

```
🔍 Detected environment: WSL
📂 Installing Nicotine+ MCP Bridge plugin to:
   /mnt/c/Users/chris/AppData/Roaming/nicotine/plugins/nicotine_mcp_bridge

✅ Plugin installed successfully!

Next step — enable the plugin in Nicotine+:
  1. Open Nicotine+ on your desktop
  2. Go to Settings (⚙) → Plugins
  3. Find 'Nicotine+ MCP Bridge' and tick the checkbox ✅
  4. Click Apply

The bridge will start listening on port 8088. Your MCP client
will connect to it automatically.
```

The installer copies the plugin to the right place per OS:

| Environment | Plugin path |
|---|---|
| **Windows (native)** | `%APPDATA%\nicotine\plugins\nicotine_mcp_bridge\` |
| **WSL** | `/mnt/c/Users/<you>/AppData/Roaming/nicotine/plugins/nicotine_mcp_bridge/` |
| **macOS** | `~/Library/Application Support/nicotine/plugins/nicotine_mcp_bridge/` |
| **Linux** | `~/.local/share/nicotine/plugins/nicotine_mcp_bridge/` |

### 3 — Enable the plugin in Nicotine+

1. Open **Nicotine+** on your desktop
2. Open **Settings** (⚙ icon or `Ctrl+P`)
3. Click **Plugins** in the sidebar
4. Find **Nicotine+ MCP Bridge** and tick the checkbox ✅
5. Click **Apply**

The plugin starts an HTTP server on `localhost:8088` (Windows) or the WSL-accessible Windows host IP. Your MCP client detects this automatically.

### 4 — Configure your MCP client

#### Claude Desktop / Cursor

Add to your MCP config (`claude_desktop_config.json` or equivalent):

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

#### WSL users

The bridge IP is auto-detected via your WSL gateway. No extra config is needed. If auto-detection fails, set the env var manually:

```json
{
  "mcpServers": {
    "nicotine-plus": {
      "command": "uvx",
      "args": ["--from", "nicotine-plus-mcp", "nicotine-mcp"],
      "env": {
        "NICOTINE_BRIDGE_URL": "http://172.x.x.x:8088"
      }
    }
  }
}
```

To find your WSL gateway IP:

```bash
cat /proc/net/route | awk '$2 == "00000000" {printf "%d.%d.%d.%d\n", strtonum("0x"substr($3,7,2)), strtonum("0x"substr($3,5,2)), strtonum("0x"substr($3,3,2)), strtonum("0x"substr($3,1,2))}'
```

### 5 — Verify

Ask your AI assistant to run `get_connection_status`. You should see:

```json
{
  "connected": true,
  "username": "your_soulseek_username",
  "server_address": "server.slsknet.org:2242"
}
```

---

## Available MCP tools

| Tool | Description |
|---|---|
| `get_connection_status` | Check connection, username, and download folder |
| `install_bridge_plugin` | Install the bridge plugin from within the AI assistant |
| `search_tracks` | Search Soulseek with format, bitrate, and free-slot filters |
| `auto_find_and_download` | Search for a list of tracks and download the best match for each |
| `queue_download` | Enqueue a specific file by user + virtual path |
| `get_downloads_status` | List all active, queued, and finished transfers |
| `clear_finished_downloads` | Remove completed transfers from the queue |
| `set_credentials` | Credential guidance (managed in Nicotine+ directly) |

### Example: search and download

```python
# Search for mp3s with free upload slot
search_tracks(
    query="Daft Punk One More Time",
    preferred_format="mp3",
    min_bitrate_kbps=320,
    require_free_slot=True,
)

# Download the best match automatically
auto_find_and_download(
    queries=["Daft Punk One More Time", "Boards of Canada Roygbiv"],
    preferred_format="mp3",
    min_bitrate_kbps=320,
)
```

---

## Search ranking

Results are scored and ranked by:

1. **Format match** — exact preferred format gets a large bonus (500 pts); FLAC is only elevated when explicitly preferred
2. **Free upload slot** — free-slot peers score +2000 pts and are tried before any queued peer
3. **Bitrate** — meets/exceeds `min_bitrate_kbps` scores +300 pts; below minimum is penalised
4. **Speed** — upload speed contributes up to +500 pts (capped to avoid overriding format preference)

`auto_find_and_download` uses a 4-pass fallback:
1. Free-slot + preferred format + min bitrate
2. Free-slot + preferred format (any bitrate)
3. Free-slot + any format
4. Queued peers, preferred format (last resort)

---

## Development

```bash
git clone https://github.com/ccombe/nicotine-plus-mcp
cd nicotine-plus-mcp
uv sync

uv run ruff format src tests
uv run ruff check src tests
uv run ty check src/nicotine_mcp tests
uv run pytest --cov=nicotine_mcp --cov-report=term-missing
uv run pip-audit
```

---

## License

MIT
