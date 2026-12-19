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
    from youtube_factory.youtube.credentials import refresh_token_for

    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
    if not (client_id and client_secret):
        print("BLOCKED (credentials): set YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET "
              "as GitHub Secrets (see docs/SECRETS.md).")
        return 2

    store = RecordStore(Path("."))
    publishing = load_publishing_records(store)
    by_lang: dict[str, list[str]] = {}
    for r in publishing:
        if r.get("youtube_video_id"):
            by_lang.setdefault(r.get("language") or "en", []).append(r["youtube_video_id"])
    if not by_lang:
        print("No published videos recorded yet; nothing to analyze.")
        return 0

    http_client = httpx.Client(timeout=60)
    today = datetime.now(UTC).date()
    start = today - timedelta(days=28)
    metrics = []
    for lang, video_ids in sorted(by_lang.items()):
        token = refresh_token_for(lang)
        if not token:
            print(f"{lang}: skipped, no refresh token for this channel (blocked).")
            continue
        token_provider = make_access_token_provider(http_client, client_id, client_secret, token)
        client = YouTubeAnalyticsClient(http_client, token_provider)
        try:
            metrics.extend(client.fetch_video_metrics(video_ids, start.isoformat(), today.isoformat()))
        except Exception as exc:  # noqa: BLE001 - any Analytics API failure falls back to public metrics
            print(f"{lang}: Analytics API unavailable ({exc}); falling back to public metrics.")
            metrics.extend(client.fetch_public_metrics(video_ids))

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
