import json
import re

import httpx
import pytest

from youtube_factory.analytics import (
    AnalyticsSnapshot,
    VideoMetrics,
    YouTubeAnalyticsClient,
    load_publishing_records,
    load_snapshots,
    save_snapshot,
    summarize,
)
from youtube_factory.common.errors import ProviderUnavailable
from youtube_factory.storage.records import RecordStore

TOKEN = "test-token-secret-value"


def _client(handler):
    return YouTubeAnalyticsClient(
        httpx.Client(transport=httpx.MockTransport(handler)), lambda: TOKEN
    )


def _headers(*names):
    return [
        {
            "name": name,
            "columnType": "DIMENSION" if name == "video" else "METRIC",
            "dataType": "STRING" if name == "video" else "INTEGER",
        }
        for name in names
    ]


def test_fetch_video_metrics_parses_column_headers_and_rows():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["params"] = dict(request.url.params)
        return httpx.Response(
            200,
            json={
                "columnHeaders": _headers(
                    "video",
                    "views",
                    "likes",
                    "comments",
                    "estimatedMinutesWatched",
                    "averageViewDuration",
                    "impressions",
                    "clickThroughRate",
                ),
                "rows": [
                    ["vid1", 1000, 40, 12, 500.5, 61.5, 20000, 0.05],
                    ["vid2", 250, 9, 3, 80.0, 19.25, 5000, 0.04],
                ],
            },
        )

    metrics = _client(handler).fetch_video_metrics(["vid1", "vid2"], "2026-01-01", "2026-01-31")

    assert seen["auth"] == f"Bearer {TOKEN}"
    assert seen["url"].startswith("https://youtubeanalytics.googleapis.com/v2/reports")
    assert seen["params"]["ids"] == "video_id==vid1,vid2"
    assert "views" in seen["params"]["metrics"].split(",")
    assert "impressions" in seen["params"]["metrics"].split(",")
    assert "clickThroughRate" in seen["params"]["metrics"].split(",")
    assert seen["params"]["startDate"] == "2026-01-01"
    assert seen["params"]["endDate"] == "2026-01-31"

    assert [m.video_id for m in metrics] == ["vid1", "vid2"]
    first, second = metrics
    assert (first.views, first.likes, first.comments) == (1000, 40, 12)
    assert first.estimated_minutes_watched == 500.5
    assert first.average_view_duration == 61.5
    assert first.impressions == 20000
    assert first.ctr == pytest.approx(0.05)
    assert first.fetched_at  # default utcnow_iso
    assert (second.views, second.impressions) == (250, 5000)


def test_fetch_video_metrics_retries_without_impressions_on_metric_400():
    metrics_seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        metrics_param = request.url.params.get("metrics", "")
        metrics_seen.append(metrics_param)
        if "impressions" in metrics_param:
            return httpx.Response(
                400,
                json={"error": {"message": "Unknown metric impressions"}},
            )
        return httpx.Response(
            200,
            json={
                "columnHeaders": _headers(
                    "video",
                    "views",
                    "likes",
                    "comments",
                    "estimatedMinutesWatched",
                    "averageViewDuration",
                ),
                "rows": [["vid1", 700, 20, 5, 210.0, 42.0]],
            },
        )

    metrics = _client(handler).fetch_video_metrics(["vid1"], "2026-01-01", "2026-01-07")

    assert len(metrics_seen) == 2
    assert "impressions" in metrics_seen[0].split(",")
    assert "impressions" not in metrics_seen[1].split(",")
    assert "clickThroughRate" not in metrics_seen[1].split(",")
    assert metrics[0].views == 700
    assert metrics[0].impressions is None
    assert metrics[0].ctr is None


def test_fetch_video_metrics_403_raises_scope_message_without_token():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": "forbidden"}})

    with pytest.raises(ProviderUnavailable) as excinfo:
        _client(handler).fetch_video_metrics(["vid1"], "2026-01-01", "2026-01-07")

    message = str(excinfo.value)
    assert "yt-analytics" in message
    assert "yt-analytics.readonly" in message
    assert "channel ownership" in message
    assert "1-2 days" in message
    assert TOKEN not in message


def test_fetch_video_metrics_401_raises_scope_message():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "unauthorized"}})

    with pytest.raises(ProviderUnavailable) as excinfo:
        _client(handler).fetch_video_metrics(["vid1"], "2026-01-01", "2026-01-07")

    assert "yt-analytics.readonly" in str(excinfo.value)


def test_fetch_public_metrics_parses_statistics():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["params"] = dict(request.url.params)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "vid1",
                        "statistics": {
                            "viewCount": "12345",
                            "likeCount": "678",
                            "commentCount": "90",
                        },
                    },
                    {
                        "id": "vid2",
                        "statistics": {"viewCount": "10", "commentCount": "1"},
                    },
                ]
            },
        )

    metrics = _client(handler).fetch_public_metrics(["vid1", "vid2"])

    assert seen["url"].startswith("https://www.googleapis.com/youtube/v3/videos")
    assert seen["params"]["part"] == "statistics"
    assert seen["params"]["id"] == "vid1,vid2"
    assert seen["auth"] == f"Bearer {TOKEN}"
    assert [m.video_id for m in metrics] == ["vid1", "vid2"]
    assert (metrics[0].views, metrics[0].likes, metrics[0].comments) == (12345, 678, 90)
    assert (metrics[1].views, metrics[1].likes, metrics[1].comments) == (10, 0, 1)
    # analytics-only fields stay at defaults
    assert metrics[0].estimated_minutes_watched == 0
    assert metrics[0].average_view_duration == 0
    assert metrics[0].impressions is None
    assert metrics[0].ctr is None


def test_snapshot_defaults():
    metric = VideoMetrics(video_id="vid1")
    assert metric.views == 0
    assert metric.impressions is None
    assert metric.ctr is None
    assert metric.fetched_at

    snapshot = AnalyticsSnapshot(generated_at="2026-01-01T00:00:00Z", metrics=[metric])
    assert snapshot.source == "youtube_analytics_api"
    assert snapshot.errors == []


def test_save_and_load_snapshot_roundtrip_sorted(tmp_path):
    store = RecordStore(tmp_path)
    older = AnalyticsSnapshot(
        generated_at="2026-02-03T10:00:00Z",
        metrics=[VideoMetrics(video_id="vid1", views=100)],
    )
    newer = AnalyticsSnapshot(
        generated_at="2026-02-04T10:00:00Z",
        metrics=[VideoMetrics(video_id="vid2", views=200)],
        errors=["partial data"],
    )

    path_newer = save_snapshot(store, newer, when="2026-02-04T10:00:00Z")
    path_older = save_snapshot(store, older, when="2026-02-03")

    assert path_older == tmp_path / "records" / "analytics" / "2026-02-03.json"
    assert path_newer == tmp_path / "records" / "analytics" / "2026-02-04.json"
    stored = json.loads(path_older.read_text(encoding="utf-8"))
    assert stored["metrics"][0]["video_id"] == "vid1"

    loaded = load_snapshots(store)
    assert loaded == [older, newer]


def test_missing_dirs_return_empty_lists(tmp_path):
    store = RecordStore(tmp_path / "does-not-exist")
    assert load_snapshots(store) == []
    assert load_publishing_records(store) == []


def test_load_publishing_records_reads_sorted_json(tmp_path):
    store = RecordStore(tmp_path)
    store.write_json(
        "records/publishing/b.json", {"video_id": "vid2", "language": "hi", "fmt": "long"}
    )
    store.write_json(
        "records/publishing/a.json", {"video_id": "vid1", "language": "en", "fmt": "shorts"}
    )

    records = load_publishing_records(store)

    assert [r["video_id"] for r in records] == ["vid1", "vid2"]


def _sample():
    metrics = [
        VideoMetrics(video_id="vid1", views=1000, likes=10, comments=2, average_view_duration=80.0),
        VideoMetrics(video_id="vid2", views=500, likes=5, comments=1, average_view_duration=80.0),
        VideoMetrics(video_id="vid3", views=100, likes=1, comments=0, average_view_duration=10.0),
    ]
    publishing = [
        {"video_id": "vid1", "language": "en", "fmt": "shorts", "category": "science"},
        {"video_id": "vid2", "language": "en", "fmt": "shorts", "category": "science"},
        {"video_id": "vid3", "language": "hi", "fmt": "long", "category": "history"},
    ]
    return metrics, publishing


def test_summarize_joins_language_format_and_totals():
    metrics, publishing = _sample()

    text = summarize(metrics, publishing)

    assert "1600" in text  # total views
    assert "en" in text
    assert "hi" in text
    assert "shorts" in text
    assert "long" in text
    assert "science" in text
    # en group: n=2, views=1500, avg duration 80
    en_line = next(line for line in text.splitlines() if "en" in line and "1500" in line)
    assert "80" in en_line


def test_summarize_small_sample_warning_present():
    metrics, publishing = _sample()

    text = summarize(metrics, publishing)

    assert "treat as anecdotal" in text


def test_summarize_no_warning_when_groups_large():
    metrics = [
        VideoMetrics(video_id=f"vid{i}", views=10, average_view_duration=30.0) for i in range(5)
    ]
    publishing = [
        {"video_id": f"vid{i}", "language": "en", "fmt": "shorts", "category": "science"}
        for i in range(5)
    ]

    text = summarize(metrics, publishing)

    assert "treat as anecdotal" not in text


def test_summarize_is_deterministic():
    metrics, publishing = _sample()

    assert summarize(metrics, publishing) == summarize(metrics, publishing)
    # input order of publishing records must not change grouped output ordering
    assert summarize(metrics, publishing) == summarize(metrics, list(reversed(publishing)))


def test_summarize_suggestions_only_from_highest_duration_group():
    metrics, publishing = _sample()

    text = summarize(metrics, publishing)

    assert "Suggested next experiments" in text
    section = text.split("Suggested next experiments", 1)[1]
    assert "Hypothesis" in section
    assert re.search(r"\ben\b", section)
    assert not re.search(r"\bhi\b", section)
    hypothesis_lines = [line for line in section.splitlines() if "Hypothesis" in line]
    assert 1 <= len(hypothesis_lines) <= 3


def test_summarize_empty_input_is_deterministic_and_safe():
    text = summarize([], [])
    assert summarize([], []) == text
    assert "Suggested next experiments" in text
