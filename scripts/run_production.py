"""Render videos for one topic (all enabled languages) inside a temp workspace.

Usage:
  python scripts/run_production.py --topic why-the-sky-is-blue --provider fake
  python scripts/run_production.py --topic <slug> --provider piper --publish
  python scripts/run_production.py --topic <slug> --generate-scripts --provider piper
  python scripts/run_production.py --topic <slug> --languages en --provider piper

--generate-scripts writes fresh AI scripts from content/research/<topic>.json
(config/ai.yaml + OPENROUTER_API_KEY; free models only) and BLOCKS with exit 2
when the key/report is unavailable — it never silently falls back to mock copy.

Media stays in --workdir (deleted by TemporaryWorkspace on exit); only text
records under records/production/ are kept. --publish uploads completed
renders in the same run (media never survives between runs) and only when
publishing.enabled is true in config plus YouTube secrets are present.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from youtube_factory.cleanup.workspace import TemporaryWorkspace
from youtube_factory.common.errors import ValidationIssue
from youtube_factory.common.logging import configure_logging
from youtube_factory.config.settings import load_settings
from youtube_factory.production import produce_all_languages
from youtube_factory.providers.tts.base import VoiceMap
from youtube_factory.providers.tts.fake import FakeToneTTSProvider
from youtube_factory.providers.tts.piper import PiperTTSProvider
from youtube_factory.providers.visuals.procedural import ProceduralVisualProvider
from youtube_factory.scripting.generate import generate_scripts_for_topic
from youtube_factory.scripting.scripts import Script
from youtube_factory.storage.records import RecordStore


def _load_scripts(root: Path, slug: str, languages: list[str]) -> list[Script]:
    scripts: list[Script] = []
    for lang in languages:
        path = root / "content" / "scripts" / lang / f"{slug}.json"
        if not path.exists():
            raise SystemExit(f"missing script: {path} (run research/scripting first)")
        scripts.append(Script.model_validate(json.loads(path.read_text(encoding="utf-8"))))
    return scripts


def _publish_completed(store: RecordStore, root: Path, workspace: Path, slug: str,
                       privacy: str) -> list[str]:
    """Upload completed renders still present in this run's workspace."""
    import httpx

    from youtube_factory.scripting.scripts import Script as _Script
    from youtube_factory.youtube.credentials import (
        expected_channel_id,
        refresh_token_for,
    )
    from youtube_factory.youtube.metadata import build_upload_metadata
    from youtube_factory.youtube.publishing import PublishingStore, production_id_for
    from youtube_factory.youtube.upload import YouTubeUploader, make_access_token_provider

    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
    if not (client_id and client_secret):
        return ["publish skipped: YOUTUBE_CLIENT_ID/SECRET not configured (blocked)"]
    http_client = httpx.Client(timeout=120)
    uploaders: dict[str, YouTubeUploader] = {}
    pub_store = PublishingStore(store)
    notes: list[str] = []
    for record_path in sorted((root / "records" / "production").glob(f"{slug}-*.json")):
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record.get("status") != "completed":
            continue
        lang = record["language"]
        token = refresh_token_for(lang)
        if not token:
            notes.append(f"{lang}: publish skipped, no refresh token for this channel (blocked)")
            continue
        if lang not in uploaders:
            provider = make_access_token_provider(http_client, client_id, client_secret, token)
            uploaders[lang] = YouTubeUploader(http_client, provider)
        uploader = uploaders[lang]
        mp4 = workspace / lang / "final.mp4"
        if not mp4.exists():
            notes.append(f"{lang}: mp4 not in workspace, cannot publish")
            continue
        script_path = root / "content" / "scripts" / lang / f"{slug}.json"
        script = _Script.model_validate(json.loads(script_path.read_text(encoding="utf-8")))
        pid = production_id_for(slug, lang, script.fmt, mp4.read_bytes())
        result = uploader.upload(mp4, build_upload_metadata(script, privacy), pid,
                                 pub_store, privacy=privacy)
        note = f"{lang}: {result.status} {result.youtube_url or result.youtube_video_id or ''}"
        expected = expected_channel_id(lang)
        if expected and result.channel_id and result.channel_id != expected:
            note += f" WARNING channel mismatch: got {result.channel_id}, expected {expected}"
        notes.append(note)
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", required=True, help="topic slug under content/scripts/<lang>/")
    parser.add_argument("--provider", choices=["fake", "piper"], default="fake",
                        help="fake = offline tone test double (NEVER publishable); piper = real voices from config")
    parser.add_argument("--gender", default="female", choices=["male", "female"])
    parser.add_argument("--piper-voice-dir", default=".tmp-workspace/piper-voices")
    parser.add_argument("--workdir", default=".tmp-workspace/production")
    parser.add_argument("--publish", action="store_true", help="upload completed renders in this run")
    parser.add_argument("--privacy", default="private", choices=["private", "unlisted", "public", "scheduled"])
    parser.add_argument("--generate-scripts", action="store_true",
                        help="write fresh AI scripts from content/research/<topic>.json "
                             "(requires OPENROUTER_API_KEY; blocks with exit 2 when unavailable)")
    parser.add_argument("--ai-config", default="config/ai.yaml",
                        help="path to config/ai.yaml (free OpenRouter models)")
    parser.add_argument("--languages", default="",
                        help="comma-separated subset of enabled languages to run "
                             "(e.g. 'en'); empty = all enabled languages")
    args = parser.parse_args()

    configure_logging()
    root = Path(".")
    settings = load_settings("config")
    store = RecordStore(root)
    requested = [c.strip() for c in args.languages.split(",") if c.strip()]
    try:
        languages = settings.languages.select(requested)
    except ValueError as exc:
        print(f"BLOCKED: {exc}")
        return 2
    if args.generate_scripts:
        try:
            scripts = generate_scripts_for_topic(
                store, root, args.topic, languages, config_path=Path(args.ai_config)
            )
            print(f"generated {len(scripts)} script(s) for {args.topic} "
                  f"({', '.join(s.language for s in scripts)})")
        except ValidationIssue as exc:
            print(f"BLOCKED: {exc}")
            return 2
    else:
        scripts = _load_scripts(root, args.topic, languages)
    voice_map = VoiceMap.from_config_tts_yaml(Path("config/tts.yaml"))
    provider = (FakeToneTTSProvider() if args.provider == "fake"
                else PiperTTSProvider(Path(args.piper_voice_dir)))

    with TemporaryWorkspace(args.workdir) as workspace:
        results = produce_all_languages(store, scripts, provider, voice_map,
                                        ProceduralVisualProvider(), workspace,
                                        gender=args.gender)
        for record in results:
            print(f"{record['language']}: {record['status']} "
                  f"({record.get('production_id', '')})"
                  + (f" qc={record['qc_issues']}" if record.get("qc_issues") else "")
                  + (f" error={record['error']}" if record.get("error") else ""))
        if args.publish:
            if not settings.publishing.enabled:
                print("publish skipped: publishing.enabled=false in config (blocked)")
            else:
                for note in _publish_completed(store, root, workspace, args.topic, args.privacy):
                    print(note)
    failed = [r for r in results if r["status"] != "completed"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
