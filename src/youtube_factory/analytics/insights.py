"""Deterministic Markdown insights joining metrics to publishing records."""

from __future__ import annotations

import json
from typing import Any

from youtube_factory.analytics.model import VideoMetrics
from youtube_factory.storage.records import RecordStore

UNKNOWN = "unknown"
_DIMENSIONS = ("language", "format", "category")
_DIMENSION_PRIORITY = {"language": 0, "format": 1, "category": 2}


def load_publishing_records(store: RecordStore) -> list[dict[str, Any]]:
    directory = store.root / "records" / "publishing"
    if not directory.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            records.append(data)
    return records


def _video_id_of(record: dict[str, Any]) -> str | None:
    for key in ("video_id", "youtube_video_id", "videoId", "id"):
        value = record.get(key)
        if value:
            return str(value)
    return None


def _category_of(record: dict[str, Any]) -> str:
    for key in ("category", "topic_category", "topicCategory"):
        value = record.get(key)
        if value:
            return str(value)
    topic = record.get("topic")
    if isinstance(topic, dict):
        for key in ("category", "name"):
            value = topic.get(key)
            if value:
                return str(value)
    elif isinstance(topic, str) and topic:
        return topic
    return UNKNOWN


def _group_value(record: dict[str, Any], dimension: str) -> str:
    if dimension == "language":
        value = record.get("language") or record.get("language_code") or record.get("lang")
    elif dimension == "format":
        value = record.get("fmt") or record.get("format")
    else:
        return _category_of(record)
    return str(value) if value else UNKNOWN


def _avg_duration(group: list[VideoMetrics]) -> float:
    if not group:
        return 0.0
    return sum(m.average_view_duration for m in group) / len(group)


def summarize(metrics: list[VideoMetrics], publishing: list[dict[str, Any]]) -> str:
    by_video: dict[str, dict[str, Any]] = {}
    for record in publishing:
        if not isinstance(record, dict):
            continue
        video_id = _video_id_of(record)
        if video_id is not None:
            by_video[video_id] = record

    # dimension -> value -> metrics, built in input order but always
    # rendered with sorted keys so output is deterministic.
    groups: dict[str, dict[str, list[VideoMetrics]]] = {d: {} for d in _DIMENSIONS}
    for metric in metrics:
        record = by_video.get(metric.video_id, {})
        for dimension in _DIMENSIONS:
            value = _group_value(record, dimension)
            groups[dimension].setdefault(value, []).append(metric)

    lines: list[str] = ["# YouTube analytics summary", "", "## Totals"]
    lines.append(f"- videos: {len(metrics)}")
    lines.append(f"- views: {sum(m.views for m in metrics)}")
    lines.append(f"- likes: {sum(m.likes for m in metrics)}")
    lines.append(f"- comments: {sum(m.comments for m in metrics)}")
    lines.append(
        f"- estimated_minutes_watched: {sum(m.estimated_minutes_watched for m in metrics):.2f}"
    )
    lines.append(f"- average_view_duration_seconds: {_avg_duration(metrics):.2f}")

    for dimension in _DIMENSIONS:
        lines.extend(["", f"## By {dimension}"])
        dimension_groups = groups[dimension]
        if not dimension_groups:
            lines.append("- no data")
            continue
        lines.append(f"| {dimension} | n | views | avg_view_duration_seconds | note |")
        lines.append("|---|---|---|---|---|")
        for value in sorted(dimension_groups):
            group = dimension_groups[value]
            note = "treat as anecdotal (n<5)" if len(group) < 5 else ""
            lines.append(
                f"| {value} | {len(group)} | {sum(m.views for m in group)} "
                f"| {_avg_duration(group):.2f} | {note} |"
            )

    lines.extend(["", "## Suggested next experiments"])
    candidates: list[tuple[str, str, list[VideoMetrics], float]] = []
    for dimension in _DIMENSIONS:
        for value, group in groups[dimension].items():
            if value == UNKNOWN:
                continue
            candidates.append((dimension, value, group, _avg_duration(group)))

    if not candidates or max(avg for _, _, _, avg in candidates) <= 0:
        lines.append("No view-duration data is available yet, so no experiments are suggested.")
    else:
        candidates.sort(key=lambda c: (-c[3], _DIMENSION_PRIORITY[c[0]], c[0], c[1]))
        dimension, value, group, avg = candidates[0]
        n = len(group)
        small = " and anecdotal while n<5" if n < 5 else ""
        lines.append(
            f"- Hypothesis ({dimension}={value}, avg view duration {avg:.2f}s, n={n}): "
            f"one more {dimension}={value} video could test whether the longer "
            "watch time repeats; change a single variable and compare afterwards."
        )
        lines.append(
            f"- Hypothesis ({dimension}={value}): reuse the opening pattern from "
            f"the strongest {dimension}={value} videos in the next single test; "
            f"treat any result as directional only{small}."
        )
        lines.append(
            f"- Hypothesis ({dimension}={value}): keep producing one "
            f"{dimension}={value} experiment at a time and re-check average view "
            "duration before scaling; no automatic changes are made from "
            "analytics alone."
        )

    return "\n".join(lines) + "\n"
