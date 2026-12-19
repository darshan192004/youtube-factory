"""Weekly analytics: fetch metrics for published videos, snapshot to Git, write insights.

Requires the same YouTube OAuth secrets as publishing. Without them the
script exits 2 (blocked) — public metrics still need an authorized client.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import httpx

from youtube_factory.analytics.client import YouTubeAnalyticsClient
from youtube_factory.analytics.insights import load_publishing_records, summarize
from youtube_factory.analytics.store import save_snapshot
from youtube_factory.common.logging import configure_logging
from youtube_factory.storage.records import RecordStore
from youtube_factory.youtube.upload import make_access_token_provider


def main() -> int:
    configure_logging()
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "")
    if not (client_id and client_secret and refresh_token):
        print("BLOCKED (credentials): set YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / "
              "YOUTUBE_REFRESH_TOKEN as GitHub Secrets (see docs/SECRETS.md).")
        return 2

    store = RecordStore(Path("."))
    publishing = load_publishing_records(store)
    video_ids = [r["youtube_video_id"] for r in publishing if r.get("youtube_video_id")]
    if not video_ids:
        print("No published videos recorded yet; nothing to analyze.")
        return 0

    http_client = httpx.Client(timeout=60)
    token_provider = make_access_token_provider(http_client, client_id, client_secret, refresh_token)
    client = YouTubeAnalyticsClient(http_client, token_provider)
    today = datetime.now(UTC).date()
    start = today - timedelta(days=28)
    try:
        metrics = client.fetch_video_metrics(video_ids, start.isoformat(), today.isoformat())
    except Exception as exc:  # noqa: BLE001 - any Analytics API failure falls back to public metrics
        print(f"Analytics API unavailable ({exc}); falling back to public metrics.")
        metrics = client.fetch_public_metrics(video_ids)

    from youtube_factory.analytics.model import AnalyticsSnapshot

    snapshot = AnalyticsSnapshot(metrics=metrics)
    path = save_snapshot(store, snapshot)
    insights = summarize(metrics, publishing)
    insights_path = f"records/analytics/insights-{today.isoformat()}.md"
    store.write_text(insights_path, insights)
    print(f"snapshot: {path}")
    print(f"insights: {insights_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
