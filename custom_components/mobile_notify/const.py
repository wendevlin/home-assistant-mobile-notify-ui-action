"""Constants for Mobile Notify."""

from datetime import timedelta

DOMAIN = "mobile_notify"

SERVICE_SEND = "send"
SERVICE_CLEAR = "clear"

SNAPSHOT_DIR = ".mobile_notify_snapshots"
SNAPSHOT_URL = "/api/mobile_notify/snapshot"
SNAPSHOT_RETENTION = timedelta(days=2)
CLEANUP_INTERVAL = timedelta(hours=1)

PLATFORM_ANDROID = "android"
PLATFORM_IOS = "ios"
PLATFORM_UNKNOWN = "unknown"

PRIORITIES = ["low", "normal", "high", "critical"]
VISIBILITIES = ["public", "private", "secret"]
