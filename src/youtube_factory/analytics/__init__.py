"""YouTube analytics: models, API client, snapshot store, and insights."""

from youtube_factory.analytics.client import YouTubeAnalyticsClient
from youtube_factory.analytics.insights import load_publishing_records, summarize
from youtube_factory.analytics.model import AnalyticsSnapshot, VideoMetrics
from youtube_factory.analytics.store import load_snapshots, save_snapshot

__all__ = [
    "AnalyticsSnapshot",
    "VideoMetrics",
    "YouTubeAnalyticsClient",
    "load_publishing_records",
    "load_snapshots",
    "save_snapshot",
    "summarize",
]
