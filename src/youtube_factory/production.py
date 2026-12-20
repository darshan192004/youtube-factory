"""End-to-end production for one language edition: script -> audio -> visuals -> render -> QC.

Media lives only inside the caller's TemporaryWorkspace. The durable output
is a text record under records/production/ via RecordStore.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

from youtube_factory.audio.concat import concat_wavs
from youtube_factory.audio.validate import validate_wav
from youtube_factory.common.errors import FactoryError
from youtube_factory.common.util import utcnow_iso
from youtube_factory.providers.tts.base import TTSProvider, VoiceMap
from youtube_factory.providers.tts.scene_audio import synthesize_scenes
from youtube_factory.providers.visuals.base import VisualProvider
from youtube_factory.rendering.ffmpeg import render_video
from youtube_factory.rendering.qc import check_thumbnail, probe_video
from youtube_factory.scripting.scripts import Script
from youtube_factory.storage.records import RecordStore
from youtube_factory.subtitles.srt import build_cues, write_srt, write_vtt
from youtube_factory.thumbnails.maker import make_thumbnail

logger = logging.getLogger(__name__)

SIZES: dict[str, tuple[int, int]] = {"shorts": (1080, 1920), "long_form": (1920, 1080)}


def _production_id(script: Script, mp4_bytes: bytes) -> str:
    digest = hashlib.sha256(mp4_bytes).hexdigest()[:12]
    return f"{script.topic_slug}-{script.language}-{script.fmt}-{digest}"


def produce_video(
    store: RecordStore,
    script: Script,
    tts_provider: TTSProvider,
    voice_map: VoiceMap,
    visuals: VisualProvider,
    workspace: Path,
    gender: str = "female",
    qc_allow_partial: bool = False,
    workflow_run_id: str = "",
) -> dict[str, Any]:
    """Render + QC one language edition inside `workspace`; save text record; return it."""
    size = SIZES.get(script.fmt, (1920, 1080))
    ws = Path(workspace)
    ws.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {
        "topic_slug": script.topic_slug,
        "language": script.language,
        "format": script.fmt,
        "title": script.title,
        "gender": gender,
        "tts_provider": getattr(tts_provider, "name", "unknown"),
        "visual_provider": getattr(visuals, "name", "unknown"),
        "status": "running",
        "qc_issues": [],
        "workflow_run_id": workflow_run_id,
        "created_at": utcnow_iso(),
    }
    try:
        audio_dir = ws / "audio"
        scene_wavs = synthesize_scenes(tts_provider, script.scenes, script.language,
                                       gender, voice_map, audio_dir)
        durations = [validate_wav(p).duration_seconds for p in scene_wavs]
        narration = ws / "narration.wav"
        concat_wavs(scene_wavs, narration)

        visuals_dir = ws / "visuals"
        scene_pngs = [
            visuals.render_scene(scene, script.language, visuals_dir / f"{scene.id}.png", size)
            for scene in script.scenes
        ]

        cues = build_cues(script, durations)
        srt_path = write_srt(cues, ws / "subtitles.srt")
        write_vtt(cues, ws / "subtitles.vtt")

        mp4_path = ws / "final.mp4"
        render_video(scene_pngs, durations, narration, mp4_path,
                     size=size, srt_path=srt_path, animated=True)

        qc = probe_video(mp4_path, expected_size=size,
                         allow_partial=qc_allow_partial)
        thumb_path = make_thumbnail(script.title, script.language, ws / "thumbnail.png")
        thumb_qc = check_thumbnail(thumb_path)
        issues = list(qc.issues) + list(thumb_qc.issues)
        record["qc"] = {
            "passed": bool(qc.passed and thumb_qc.passed),
            "duration_seconds": qc.duration_seconds,
            "width": qc.width,
            "height": qc.height,
            "has_audio": qc.has_audio,
        }
        record["qc_issues"] = issues
        record["production_id"] = _production_id(script, mp4_path.read_bytes())
        record["status"] = "completed" if (qc.passed and thumb_qc.passed) else "qc_failed"
    except FactoryError as e:
        record["status"] = "blocked"
        record["error"] = str(e)
        record.setdefault("production_id", f"{script.topic_slug}-{script.language}-{script.fmt}-failed")
    logger.info("production %s -> %s", record.get("production_id"), record["status"])
    store.write_json(f"records/production/{record['production_id']}.json", record)
    return record


def produce_all_languages(
    store: RecordStore,
    scripts: list[Script],
    tts_provider: TTSProvider,
    voice_map: VoiceMap,
    visuals: VisualProvider,
    workspace_root: Path,
    gender: str = "female",
    qc_allow_partial: bool = False,
) -> list[dict[str, Any]]:
    """Produce each language independently; one failure never erases another's record."""
    results: list[dict[str, Any]] = []
    for script in scripts:
        ws = Path(workspace_root) / script.language
        try:
            results.append(produce_video(store, script, tts_provider, voice_map,
                                         visuals, ws, gender=gender,
                                         qc_allow_partial=qc_allow_partial))
        except Exception as e:  # noqa: BLE001 - last-resort isolation per language
            record = {
                "topic_slug": script.topic_slug, "language": script.language,
                "format": script.fmt, "status": "failed", "error": str(e),
                "production_id": f"{script.topic_slug}-{script.language}-{script.fmt}-failed",
                "created_at": utcnow_iso(),
            }
            store.write_json(f"records/production/{record['production_id']}.json", record)
            results.append(record)
    return results
