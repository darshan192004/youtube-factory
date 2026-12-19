"""Verify a GitHub Actions publish run landed on the right channel (read-only).

Lists each uploaded video (id, title, channelId, channelTitle, privacyStatus,
uploadStatus/processingStatus, duration, publishedAt), fetches the
authenticated channel via channels?mine=true, and reports a WARNING per video
whose channelId does not match the expected channel.

Exit codes:
  0 = verified (all videos on the expected channel)
  1 = channel mismatch, or the videos request returned no items
  2 = missing credentials (BLOCKED)

Requires env: YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN_EN.
Secrets are never printed.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import httpx

from youtube_factory.youtube.upload import make_access_token_provider

VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
VIDEO_PARTS = "id,snippet,status,contentDetails"


def _print_video(item: dict) -> None:
    video_id = str(item.get("id") or "")
    snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
    status = item.get("status") if isinstance(item.get("status"), dict) else {}
    content_details = (
        item.get("contentDetails") if isinstance(item.get("contentDetails"), dict) else {}
    )
    print(f"--- video {video_id} ---")
    print(f"title: {snippet.get('title') or ''}")
    print(f"channelId: {snippet.get('channelId') or ''}")
    print(f"channelTitle: {snippet.get('channelTitle') or ''}")
    print(f"privacyStatus: {status.get('privacyStatus') or ''}")
    if status.get("uploadStatus"):
        print(f"uploadStatus: {status['uploadStatus']}")
    if status.get("processingStatus"):
        print(f"processingStatus: {status['processingStatus']}")
    print(f"duration: {content_details.get('duration') or ''}")
    print(f"publishedAt: {snippet.get('publishedAt') or ''}")


def main(argv: list[str] | None = None, client: httpx.Client | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", required=True, help="comma-separated YouTube video ids to verify")
    args = parser.parse_args(argv)

    from youtube_factory.youtube.credentials import missing_secrets, refresh_token_for

    missing = missing_secrets("en")
    if missing:
        print(
            f"BLOCKED (credentials for en): set {', '.join(missing)} "
            "as GitHub Secrets (see docs/SECRETS.md)."
        )
        return 2

    video_ids = [v.strip() for v in args.ids.split(",") if v.strip()]
    if not video_ids:
        print("ERROR: no video ids given.")
        return 1

    owns_client = client is None
    http_client = client or httpx.Client(timeout=60)
    try:
        client_id = os.environ.get("YOUTUBE_CLIENT_ID", "")
        client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
        refresh_token = refresh_token_for("en") or ""
        token_provider = make_access_token_provider(
            http_client, client_id, client_secret, refresh_token
        )
        token = token_provider()

        videos_response = http_client.get(
            VIDEOS_URL,
            params={"part": VIDEO_PARTS, "id": ",".join(video_ids)},
            headers={"Authorization": f"Bearer {token}"},
        )
        if videos_response.status_code != 200:
            print(f"ERROR: videos request failed (HTTP {videos_response.status_code})")
            return 1
        payload = videos_response.json()
        items = payload.get("items") if isinstance(payload, dict) else []
        if not isinstance(items, list):
            items = []

        for item in items:
            if isinstance(item, dict):
                _print_video(item)

        channels_response = http_client.get(
            CHANNELS_URL,
            params={"part": "snippet", "mine": "true"},
            headers={"Authorization": f"Bearer {token}"},
        )
        if channels_response.status_code != 200:
            print(f"ERROR: channels request failed (HTTP {channels_response.status_code})")
            return 1
        channel_payload = channels_response.json()
        channels = channel_payload.get("items") if isinstance(channel_payload, dict) else []
        if not isinstance(channels, list) or not channels:
            print("expected channel: (none found via mine=true)")
            expected_channel_id = ""
        else:
            first = channels[0] if isinstance(channels[0], dict) else {}
            snippet = first.get("snippet") if isinstance(first.get("snippet"), dict) else {}
            expected_channel_id = str(first.get("id") or "")
            expected_channel_title = str(snippet.get("title") or "")
            print(f"expected channel: {expected_channel_id} ({expected_channel_title})")

        mismatches = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
            video_id = str(item.get("id") or "")
            channel_id = str(snippet.get("channelId") or "")
            if channel_id != expected_channel_id:
                mismatches += 1
                print(
                    f"WARNING: video {video_id} is on channel {channel_id}, "
                    f"expected {expected_channel_id}"
                )

        if mismatches or not items:
            return 1
        return 0
    except httpx.HTTPError as e:
        print(f"ERROR: YouTube API request failed ({type(e).__name__})")
        return 1
    finally:
        if owns_client:
            http_client.close()


if __name__ == "__main__":
    raise SystemExit(main())
