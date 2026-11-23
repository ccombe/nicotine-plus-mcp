"""Strongly typed data models for the Nicotine+ MCP server."""

from __future__ import annotations

from enum import StrEnum
from typing import TypedDict

from pydantic import BaseModel, Field


class BridgeDiagnostics(TypedDict):
    """Diagnostic status report for the Nicotine+ bridge setup."""

    bridge_responding: bool
    plugin_installed: bool
    plugin_enabled: bool
    plugins_dir: str
    config_path: str
    status_data: dict[str, object]
    recommendation: str


class QueueDownloadResponse(TypedDict):
    """Result returned by queue_download tool."""

    success: bool
    transfer_id: str
    message: str


class ClearDownloadsResponse(TypedDict):
    """Result returned by clear_finished_downloads tool."""

    success: bool
    cleared_count: int


class CancelDownloadResponse(TypedDict):
    """Result returned by cancel_download tool."""

    success: bool
    transfer_id: str
    message: str


class InstallPluginResponse(TypedDict, total=False):
    """Result returned by install_bridge_plugin tool."""

    success: bool
    installed_path: str
    next_steps: list[str]
    error: str


class TransferStatusEnum(StrEnum):
    QUEUED = "queued"
    CONNECTING = "connecting"
    GETTING_STATUS = "getting_status"
    WAITING_FOR_UPLOAD = "waiting_for_upload"
    DOWNLOADING = "downloading"
    FINISHED = "finished"
    FAILED = "failed"
    PAUSED = "paused"
    ABORTED = "aborted"
    FILTERED = "filtered"
    UNKNOWN = "unknown"


class SearchResultItem(BaseModel):
    """Represents a single file search match from a peer."""

    user: str = Field(description="Soulseek username of the peer hosting the file")
    virtual_path: str = Field(description="Full virtual file path on peer's share")
    filename: str = Field(description="Extracted filename")
    folder: str = Field(description="Extracted folder path")
    size_bytes: int = Field(description="File size in bytes")
    extension: str = Field(description="File extension (e.g. mp3, flac)")
    bitrate_kbps: int | None = Field(default=None, description="Audio bitrate in kbps")
    is_vbr: bool | None = Field(default=None, description="True if variable bitrate")
    duration_seconds: int | None = Field(default=None, description="Audio duration in seconds")
    sample_rate_hz: int | None = Field(default=None, description="Sample rate in Hz")
    bit_depth: int | None = Field(default=None, description="Bit depth (e.g. 16, 24)")
    has_free_slot: bool = Field(
        default=False, description="True if peer currently has free upload slots"
    )
    queue_position: int = Field(
        default=0, description="Current queue position (0 if free slot available)"
    )
    upload_speed_bps: int = Field(default=0, description="Peer upload speed in bytes/sec")
    is_private: bool = Field(default=False, description="True if file is in private share")
    is_online: bool = Field(default=True, description="True if peer is currently online")
    score: float = Field(default=0.0, description="Computed ranking score (higher is better)")


class SearchFilter(BaseModel):
    """Filters applied to search results."""

    min_bitrate: int | None = Field(default=320, description="Minimum bitrate in kbps (e.g. 320)")
    max_bitrate: int | None = Field(default=None, description="Maximum bitrate in kbps")
    preferred_format: str | None = Field(
        default=None, description="File extension filter (e.g. 'mp3', 'flac')"
    )
    max_queue: int | None = Field(default=None, description="Maximum queue length acceptable")
    require_free_slot: bool = Field(
        default=False, description="Only return results with free upload slots"
    )


class AutoDownloadSelection(BaseModel):
    """Result of an auto-selection and enqueue operation for a search query."""

    query: str = Field(description="Original search query string")
    matched: bool = Field(description="Whether a suitable file was found")
    selected_file: SearchResultItem | None = Field(
        default=None, description="The chosen file result"
    )
    selection_reason: str = Field(description="Explanation of why this candidate was selected")
    download_enqueued: bool = Field(
        default=False, description="Whether download was automatically enqueued"
    )
    error: str | None = Field(default=None, description="Error message if failed")


class DownloadStatusItem(BaseModel):
    """Status information for an individual download transfer."""

    id: str = Field(description="Unique transfer identifier (user + virtual_path)")
    user: str = Field(description="Soulseek username")
    filename: str = Field(description="Filename being downloaded")
    virtual_path: str = Field(description="Remote virtual path")
    destination_path: str = Field(description="Local file path on disk")
    size_bytes: int = Field(description="Total file size in bytes")
    current_bytes: int = Field(description="Bytes downloaded so far")
    progress_percent: float = Field(description="Download percentage (0.0 - 100.0)")
    speed_bps: int = Field(description="Current download speed in bytes/sec")
    queue_position: int = Field(description="Current queue position")
    status: TransferStatusEnum = Field(description="Current transfer status")
    error_message: str | None = Field(default=None, description="Error details if failed")


class ConnectionStatus(BaseModel):
    """Soulseek client connection details."""

    connected: bool = Field(description="Whether currently connected to Soulseek server")
    username: str | None = Field(default=None, description="Logged in username")
    server_address: str = Field(description="Soulseek server host and port")
    download_folder: str | None = Field(
        default=None, description="Local target folder for finished downloads"
    )
    active_downloads_count: int = Field(
        default=0, description="Number of currently downloading files"
    )
    queued_downloads_count: int = Field(default=0, description="Number of files in queue")
