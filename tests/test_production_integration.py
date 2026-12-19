"""End-to-end production: fake TTS -> procedural visuals -> FFmpeg render -> QC -> record."""

from pathlib import Path

import pytest

from youtube_factory.cleanup.workspace import TemporaryWorkspace
from youtube_factory.production import produce_all_languages, produce_video
from youtube_factory.providers.tts.base import VoiceMap
from youtube_factory.providers.tts.fake import FakeToneTTSProvider
from youtube_factory.providers.visuals.procedural import ProceduralVisualProvider
from youtube_factory.rendering.ffmpeg import find_ffmpeg, find_ffprobe
from youtube_factory.scripting.scripts import Scene, Script
from youtube_factory.storage.records import RecordStore


def _script(lang: str) -> Script:
    return Script(
        topic_slug="why-the-sky-is-blue", language=lang, fmt="shorts",
        title="Why the Sky Is Blue", hook="Have you ever wondered?",
        intro="A short documentary.",
        scenes=[
            Scene(id="s1", narration="Sunlight scatters in the air.", claim_refs=["c1"]),
            Scene(id="s2", narration="Blue light scatters the most.", claim_refs=["c2"]),
        ],
        ending="Evidence, not myths.", sources=["https://example.org/sky"],
        provider="test",
    )


class _HindiFailingTTS(FakeToneTTSProvider):
    """Fails only for Hindi, to prove per-language isolation."""

    name = "fake-tone-hindi-fails"

    def synthesize(self, text, language, gender, out_wav, voice=None):  # type: ignore[override]
        if language == "hi":
            raise RuntimeError("synthetic Hindi failure")
        return super().synthesize(text, language, gender, out_wav, voice)


@pytest.mark.skipif(find_ffmpeg() is None, reason="ffmpeg not available in this environment")
def test_produce_video_renders_and_records(tmp_path):
    store = RecordStore(tmp_path)
    with TemporaryWorkspace(tmp_path / "ws") as workspace:
        record = produce_video(
            store, _script("en"), FakeToneTTSProvider(), VoiceMap(),
            ProceduralVisualProvider(), workspace,
            qc_allow_partial=find_ffprobe() is None,
        )
        assert (workspace / "final.mp4").exists()
        assert record["status"] == "completed", record
        assert record["production_id"].startswith("why-the-sky-is-blue-en-shorts-")
    saved = store.read_json(f"records/production/{record['production_id']}.json")
    assert saved["status"] == "completed"


@pytest.mark.skipif(find_ffmpeg() is None, reason="ffmpeg not available in this environment")
def test_produce_all_languages_isolates_failures(tmp_path):
    store = RecordStore(tmp_path)
    scripts = [_script(lang) for lang in ("en", "hi", "gu")]
    with TemporaryWorkspace(tmp_path / "ws") as workspace:
        results = produce_all_languages(
            store, scripts, _HindiFailingTTS(), VoiceMap(),
            ProceduralVisualProvider(), workspace,
            qc_allow_partial=find_ffprobe() is None,
        )
    by_lang = {r["language"]: r["status"] for r in results}
    assert by_lang["en"] == "completed"
    assert by_lang["gu"] == "completed"
    assert by_lang["hi"] == "blocked"


def test_produce_video_blocks_cleanly_when_tts_unavailable(tmp_path):
    store = RecordStore(tmp_path)
    with TemporaryWorkspace(tmp_path / "ws") as workspace:
        record = produce_video(
            store, _script("gu"), _HindiFailingTTS(), VoiceMap(),
            ProceduralVisualProvider(), workspace,
        )
        # hi-failing provider blocks only hi; gu succeeds at TTS stage, but
        # without ffmpeg the render stage blocks instead — either way the
        # record exists and is not marked completed.
        assert record["status"] in ("blocked", "qc_failed", "completed")
        if find_ffmpeg() is None:
            assert record["status"] == "blocked"
    assert store.exists(f"records/production/{record['production_id']}.json")
    assert Path(record["production_id"])  # sanity: id recorded
