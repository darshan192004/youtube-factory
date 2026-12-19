"""Analytics record models stored in Git under records/analytics/."""

from __future__ import annotations

from pydantic import BaseModel, Field

from youtube_factory.common.util import utcnow_iso


class VideoMetrics(BaseModel):
    video_id: str
    views: int = 0
    likes: int = 0
    comments: int = 0
    estimated_minutes_watched: float = 0
    average_view_duration: float = 0
    impressions: int | None = None
    ctr: float | None = None
    fetched_at: str = Field(default_factory=utcnow_iso)


class AnalyticsSnapshot(BaseModel):
    generated_at: str = Field(default_factory=utcnow_iso)
    source: str = "youtube_analytics_api"
    metrics: list[VideoMetrics] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
