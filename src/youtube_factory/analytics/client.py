"""YouTube Analytics API client with a Data API public-metrics fallback.

Tokens come from the injected ``token_provider`` and are sent only in the
``Authorization`` header — never logged and never included in errors.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from youtube_factory.analytics.model import VideoMetrics
from youtube_factory.common.errors import ProviderUnavailable
from youtube_factory.common.logging import redact

ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
DATA_API_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

_METRICS_WITH_IMPRESSIONS = (
    "views,likes,comments,estimatedMinutesWatched,averageViewDuration,impressions,clickThroughRate"
)
_METRICS_WITHOUT_IMPRESSIONS = "views,likes,comments,estimatedMinutesWatched,averageViewDuration"

_SCOPE_MESSAGE = (
    "requires yt-analytics.readonly scope + channel ownership; "
    "metrics may be unavailable for 1-2 days after upload"
)


def _to_int(value: Any) -> int:
    if value is None:
        return 0
    return int(float(value))


def _to_float(value: Any) -> float:
    if value is None:
        return 0.0
    return float(value)


def _mentions_metric(body_text: str) -> bool:
    lowered = body_text.lower()
    return any(marker in lowered for marker in ("metric", "impressions", "clickthroughrate"))


def _parse_analytics_rows(payload: dict[str, Any], video_ids: list[str]) -> list[VideoMetrics]:
    headers = payload.get("columnHeaders") or []
    names: list[str] = [
        str(header.get("name", "")) if isinstance(header, dict) else str(header)
        for header in headers
    ]
    rows = payload.get("rows") or []
    metrics: list[VideoMetrics] = []
    for index, row in enumerate(rows):
        if not isinstance(row, (list, tuple)):
            continue
        if names:
            by_name = dict(zip(names, row, strict=False))
        else:
            # No headers: fall back to the requested metric order.
            fallback = [
                "views",
                "likes",
                "comments",
                "estimatedMinutesWatched",
                "averageViewDuration",
                "impressions",
                "clickThroughRate",
            ]
            by_name = dict(zip(fallback, row, strict=False))

        dimension = by_name.get("video", by_name.get("videoId"))
        if dimension is not None:
            video_id = str(dimension)
        elif index < len(video_ids):
            video_id = video_ids[index]
        else:
            continue

        metrics.append(
            VideoMetrics(
                video_id=video_id,
                views=_to_int(by_name.get("views")),
                likes=_to_int(by_name.get("likes")),
                comments=_to_int(by_name.get("comments")),
                estimated_minutes_watched=_to_float(by_name.get("estimatedMinutesWatched")),
                average_view_duration=_to_float(by_name.get("averageViewDuration")),
                impressions=(
                    _to_int(by_name["impressions"])
                    if by_name.get("impressions") is not None
                    else None
                ),
                ctr=(
                    _to_float(by_name["clickThroughRate"])
                    if by_name.get("clickThroughRate") is not None
                    else None
                ),
            )
        )
    return metrics


class YouTubeAnalyticsClient:
    """Thin client over the Analytics and Data (statistics) APIs."""

    def __init__(self, client: httpx.Client, token_provider: Callable[[], str]) -> None:
        self._client = client
        self._token_provider = token_provider

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token_provider()}"}

    def fetch_video_metrics(
        self, video_ids: list[str], start_date: str, end_date: str
    ) -> list[VideoMetrics]:
        if not video_ids:
            return []
        metrics_param = _METRICS_WITH_IMPRESSIONS
        retried_without_impressions = False
        while True:
            params = {
                "ids": "video_id==" + ",".join(video_ids),
                "startDate": start_date,
                "endDate": end_date,
                "metrics": metrics_param,
                "dimensions": "video",
            }
            try:
                resp = self._client.get(ANALYTICS_URL, params=params, headers=self._headers())
            except httpx.HTTPError as exc:
                raise ProviderUnavailable(
                    f"YouTube Analytics request failed: {redact(str(exc))}"
                ) from exc

            if resp.status_code == 200:
                try:
                    payload = resp.json()
                except ValueError as exc:
                    raise ProviderUnavailable(
                        "YouTube Analytics returned non-JSON response"
                    ) from exc
                if not isinstance(payload, dict):
                    raise ProviderUnavailable("YouTube Analytics returned non-object JSON")
                return _parse_analytics_rows(payload, video_ids)

            if resp.status_code in (401, 403):
                raise ProviderUnavailable(
                    f"YouTube Analytics request failed (HTTP {resp.status_code}): {_SCOPE_MESSAGE}"
                )

            if resp.status_code == 400 and not retried_without_impressions:
                body_text = resp.text or ""
                if _mentions_metric(body_text):
                    # impressions/clickThroughRate 400 on some channels:
                    # retry exactly once without them.
                    retried_without_impressions = True
                    metrics_param = _METRICS_WITHOUT_IMPRESSIONS
                    continue

            raise ProviderUnavailable(
                f"YouTube Analytics request failed (HTTP {resp.status_code}): "
                f"{redact((resp.text or '')[:200])}"
            )

    def fetch_public_metrics(self, video_ids: list[str]) -> list[VideoMetrics]:
        """Fallback via Data API statistics (youtube.readonly only).

        Analytics-only fields are left at their defaults (0 / None). This
        method never falls back automatically; callers choose when to use it.
        """
        if not video_ids:
            return []
        params = {"part": "statistics", "id": ",".join(video_ids)}
        try:
            resp = self._client.get(DATA_API_VIDEOS_URL, params=params, headers=self._headers())
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                f"YouTube Data API request failed: {redact(str(exc))}"
            ) from exc

        if resp.status_code in (401, 403):
            raise ProviderUnavailable(
                f"YouTube Data API request failed (HTTP {resp.status_code}): "
                "requires youtube.readonly scope + channel ownership"
            )
        if resp.status_code != 200:
            raise ProviderUnavailable(
                f"YouTube Data API request failed (HTTP {resp.status_code}): "
                f"{redact((resp.text or '')[:200])}"
            )

        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderUnavailable("YouTube Data API returned non-JSON response") from exc
        if not isinstance(payload, dict):
            raise ProviderUnavailable("YouTube Data API returned non-object JSON")

        by_id: dict[str, VideoMetrics] = {}
        for item in payload.get("items") or []:
            if not isinstance(item, dict):
                continue
            video_id = item.get("id")
            if video_id is None:
                continue
            stats = item.get("statistics") or {}
            if not isinstance(stats, dict):
                stats = {}
            by_id[str(video_id)] = VideoMetrics(
                video_id=str(video_id),
                views=_to_int(stats.get("viewCount")),
                likes=_to_int(stats.get("likeCount")),
                comments=_to_int(stats.get("commentCount")),
            )
        return [by_id[video_id] for video_id in video_ids if video_id in by_id]
