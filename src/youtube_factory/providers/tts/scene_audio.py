"""Per-scene TTS synthesis with exactly one retry per failed chunk."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from youtube_factory.common.errors import ProviderUnavailable
from youtube_factory.providers.tts.base import VoiceMap

if TYPE_CHECKING:
    from youtube_factory.providers.tts.base import TTSProvider
    from youtube_factory.scripting.scripts import Scene


def _voice_for(voice_map: object, language: str, gender: str) -> str | None:
    voice_for = getattr(voice_map, "voice_for", None)
    if callable(voice_for):
        voice = voice_for(language, gender)
        return str(voice) if voice is not None else None
    if isinstance(voice_map, dict):
        by_gender = voice_map.get(language) or {}
        if isinstance(by_gender, dict):
            voice = by_gender.get(gender)
            return str(voice) if voice is not None else None
    return None


def _scene_out_path(out_dir: Path, scene_id: str) -> Path:
    safe = str(scene_id).replace("/", "_").replace("\\", "_")
    return out_dir / f"{safe}.wav"


def synthesize_scenes(
    provider: TTSProvider,
    scenes: list[Scene],
    language: str,
    gender: str,
    voice_map: VoiceMap,
    out_dir: Path,
) -> list[Path]:
    """Synthesize one WAV per scene, retrying a failed chunk exactly once.

    A chunk fails when the provider raises, reports invalid audio, or the
    written WAV fails independent validation. Scenes still failing after
    the retry are collected and reported together in one
    :class:`ProviderUnavailable` listing every failed scene id.
    """
    from youtube_factory.audio.validate import validate_wav

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    voice = _voice_for(voice_map, language, gender)

    paths: list[Path] = []
    failed_ids: list[str] = []
    failure_details: list[str] = []

    for scene in scenes:
        out_wav = _scene_out_path(out_dir, str(scene.id))
        scene_ok = False
        last_error = "unknown failure"

        for attempt in range(2):  # initial attempt + exactly one retry
            try:
                info = provider.synthesize(
                    scene.narration, language, gender, out_wav, voice=voice
                )
            except Exception as exc:  # noqa: BLE001 - retry/failure is per-chunk contract
                last_error = str(exc) or exc.__class__.__name__
                continue

            if info is not None and not getattr(info, "valid", True):
                info_errors = getattr(info, "errors", None) or []
                last_error = "; ".join(str(e) for e in info_errors) or "invalid audio"
                # Still fall through to the independent file check so a
                # retry decision is based on evidence, not only the claim.
                checked = validate_wav(out_wav)
                if checked.valid and not info_errors:
                    scene_ok = True
                    break
                if checked.valid and info_errors:
                    last_error = "; ".join(str(e) for e in info_errors)
                else:
                    last_error = "; ".join(checked.errors) or last_error
                continue

            checked = validate_wav(out_wav)
            if checked.valid:
                scene_ok = True
                break
            last_error = "; ".join(checked.errors) or "audio validation failed"

        if scene_ok:
            paths.append(out_wav)
        else:
            failed_ids.append(str(scene.id))
            failure_details.append(f"{scene.id}: {last_error}")

    if failed_ids:
        raise ProviderUnavailable(
            "blocked: scene audio synthesis failed for scenes: "
            + ", ".join(failed_ids)
            + " (" + "; ".join(failure_details) + ")"
        )
    return paths
