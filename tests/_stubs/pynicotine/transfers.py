"""Stub of pynicotine.transfers: TransferStatus members the plugin maps.

Values are distinct sentinels; _determine_transfer_status treats them as an
opaque mapping keyed on identity/value, so exact upstream values don't matter.
"""


class TransferStatus:
    DOWNLOADING = "stub-status-downloading"
    QUEUED = "stub-status-queued"
    FINISHED = "stub-status-finished"
    PAUSED = "stub-status-paused"
    GETTING_STATUS = "stub-status-getting-status"
    INITIALIZING = "stub-status-initializing"
    WAITING = "stub-status-waiting"
    ESTABLISHING = "stub-status-establishing"
    CANCELLED = "stub-status-cancelled"
    FAILED = "stub-status-failed"
    ABORTED = "stub-status-aborted"
    DISCONNECTED = "stub-status-disconnected"
    REJECTED = "stub-status-rejected"
