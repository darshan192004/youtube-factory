"""Upload one already-rendered MP4 (manual/testing path).

Normal production publishing happens inside run_production.py --publish
(media is deleted with the workspace). This script exists for manual tests
where you point it at an MP4 you rendered yourself. Idempotency: the
publishing record for the production_id prevents duplicate uploads.

Requires env: YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import httpx

from youtube_factory.common.logging import configure_logging
from youtube_factory.scripting.scripts import Script
from youtube_factory.storage.records import RecordStore
from youtube_factory.youtube.metadata import build_upload_metadata
from youtube_factory.youtube.publishing import PublishingStore, production_id_for
from youtube_factory.youtube.upload import YouTubeUploader, make_access_token_provider


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mp4", required=True)
    parser.add_argument("--script-json", required=True)
    parser.add_argument("--privacy", default="private",
                        choices=["private", "unlisted", "public", "scheduled"])
    args = parser.parse_args()
    configure_logging()

    from youtube_factory.youtube.credentials import missing_secrets, refresh_token_for

    script = Script.model_validate(json.loads(Path(args.script_json).read_text(encoding="utf-8")))
    missing = missing_secrets(script.language)
    if missing:
        print(f"BLOCKED (credentials for {script.language}): set {', '.join(missing)} "
              "as GitHub Secrets (see docs/SECRETS.md).")
        return 2
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
    refresh_token = refresh_token_for(script.language) or ""
    mp4 = Path(args.mp4)
    store = RecordStore(Path("."))
    pid = production_id_for(script.topic_slug, script.language, script.fmt, mp4.read_bytes())
    http_client = httpx.Client(timeout=120)
    token_provider = make_access_token_provider(http_client, client_id, client_secret, refresh_token)
    uploader = YouTubeUploader(http_client, token_provider)
    record = uploader.upload(mp4, build_upload_metadata(script, args.privacy), pid,
                             PublishingStore(store), privacy=args.privacy)
    print(f"{record.status}: {record.youtube_url or record.youtube_video_id or record.error}")
    return 0 if record.youtube_video_id else 1


if __name__ == "__main__":
    raise SystemExit(main())
