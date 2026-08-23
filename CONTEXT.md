# Domain Glossary (`CONTEXT.md`)

This document defines the canonical domain vocabulary and conceptual boundaries for `nicotine-plus-mcp`.

---

## 🎵 Domain Terms

### 1. Peer

A participant on the Soulseek distributed peer-to-peer network who shares files, maintains an upload queue, and responds to distributed search queries.

### 2. Search Query

A textual search token broadcast to the Soulseek network. Can originate from single user input, audio track tags, DJ setlists, or YouTube descriptions.

### 3. Search Candidate

A single file returned by a peer in response to a search query. Contains metadata attributes including filename, virtual path, file size, bitrate, format extension, queue position, free upload slot status, and peer upload speed.

### 4. Ranking & Scoring Heuristic

A pure domain calculation that assigns a numerical fitness score to each search candidate based on:

- **Keyword matching**: Exact vs partial track name match against the search tokens.
- **Audio quality**: Bitrate (e.g. 320 kbps MP3 vs lossless FLAC vs low-bitrate rips).
- **Availability**: Free upload slot (`queue_position == 0` and `has_free_slot`) vs congested queue.
- **Speed**: Peer historical upload speed.

### 5. Transfer

An asynchronous file download from a peer to the local filesystem.

- **Queued**: The file is queued remotely in the peer's upload queue awaiting an open slot.
- **Downloading**: Actively receiving bytes over TCP.
- **Finished**: Transfer completed and verified on disk.
- **Failed / Aborted**: Connection dropped or canceled.

### 6. Tracklist / Setlist

A sequence of audio track titles (often formatted with timestamps, e.g. `[12:34](url) Artist - Title`). Contains valid track queries as well as unreleased/placeholder markers (e.g., `ID - ID`, `Unknown Track`) that must be recognized and skipped without aborting the batch.

---

## 🏛️ Architectural Concepts

### 1. Outbound Port (`SoulseekClientPort`)

The abstract contract and boundary protocol representing any backend capable of searching the Soulseek network, enqueuing downloads, and reporting transfer statuses.

### 2. Driven Adapter

A concrete implementation of `SoulseekClientPort`:

- **Desktop Bridge Adapter**: Communicates over local HTTP REST with the Nicotine+ GUI application bridge plugin.
- **Mock Adapter**: In-memory, deterministic implementation used for fast offline unit testing.

> A Headless Adapter (direct embedded daemon, no desktop GUI) is a planned future backend;
> it is intentionally not implemented yet and `NICOTINE_BACKEND=headless` is rejected by the factory.

### 3. Driving Adapter

An inbound interface that accepts commands from clients and invokes the core domain:

- **MCP Server**: Exposes Model Context Protocol tools over STDIO, SSE, or Streamable HTTP.
- **CLI Entrypoint**: Command-line interface with argument and environment variable parsing.
