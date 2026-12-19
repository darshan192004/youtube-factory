"""Persist/reload analytics snapshots under records/analytics/."""

from __future__ import annotations

import json
from pathlib import Path

from youtube_factory.analytics.model import AnalyticsSnapshot
from youtube_factory.common.util import utcnow_iso
from youtube_factory.storage.records import RecordStore


def _date_for(when: str | None) -> str:
    if when:
        # Accept "YYYY-MM-DD" or a full ISO timestamp for that date.
        return str(when).strip()[:10]
    return utcnow_iso()[:10]


def save_snapshot(store: RecordStore, snapshot: AnalyticsSnapshot, when: str | None = None) -> Path:
    relative = f"records/analytics/{_date_for(when)}.json"
    return store.write_json(relative, snapshot.model_dump())


def load_snapshots(store: RecordStore) -> list[AnalyticsSnapshot]:
    directory = store.root / "records" / "analytics"
    if not directory.is_dir():
        return []
    snapshots: list[AnalyticsSnapshot] = []
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            snapshots.append(AnalyticsSnapshot.model_validate(data))
        except (OSError, ValueError):
            continue
    return snapshots
