# Domain Glossary (`CONTEXT.md`)

This document defines the canonical domain vocabulary and conceptual boundaries for `nicotine-plus-mcp`.

---

## Domain Terms

### 1. Peer

A participant on the Soulseek distributed peer-to-peer network who shares files, maintains an upload queue, and responds to distributed search queries.

### 2. Search Query

A textual search token broadcast to the Soulseek network. Can originate from single user input, audio track tags, DJ setlists, or YouTube descriptions.

### 3. Search Candidate

A single file returned by a peer in response to a search query. Contains metadata attributes including filename, virtual path, file size, bitrate, format extension, queue position, free upload slot status, and peer upload speed.

### 4. Ranking & Scoring Heuristic

A pure domain calculation in [`src/scoring.blood`](src/scoring.blood) that assigns a numerical fitness score to each search candidate based on:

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

## Architectural Concepts

### 1. Outbound Port (`service SoulseekClient`)

The compile-time checked Blood effect service ([`src/ports.blood`](src/ports.blood)) representing any backend capable of searching the Soulseek network, enqueuing downloads, cancelling transfers, clearing completed transfers, and reporting transfer statuses.

### 2. Driven Adapter (Blood `layer`)

A concrete Blood `layer` implementing `service SoulseekClient`:

- **Desktop Bridge Layer (`DesktopBridge`)**: Communicates over local HTTP REST (`pkg/http` `Client`) with the Python Nicotine+ GUI bridge plugin.
- **Mock Layer (`MockSoulseek`)**: In-memory, deterministic implementation backed by `MockBackend` (`Shared<Mutex<MockState>>`) for fast offline testing.

> A Headless Adapter (direct embedded daemon, no desktop GUI) is intentionally not implemented;
> `NICOTINE_BACKEND=headless` is rejected by `resolve_backend`.

### 3. Driving Adapter

An inbound interface that accepts commands from clients and invokes the core domain:

- **MCP Server ([`src/server.blood`](src/server.blood))**: Exposes all 8 Model Context Protocol tools via `pkg/mcp` over `stdio`, stateless `streamable-http`, or legacy `sse`.
- **CLI Entrypoint ([`src/main.blood`](src/main.blood))**: Parses subcommands (`install-plugin`, `doctor`, `snippet`) and global flags / `NICOTINE_*` environment variables.
