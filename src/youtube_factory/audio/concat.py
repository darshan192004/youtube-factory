"""Gapless WAV concatenation with stdlib ``wave``.

All inputs must share identical parameters (channels, sample width,
frame rate, compression); any mismatch raises ``ValueError`` before
any output is written.
"""

from __future__ import annotations

import wave
from pathlib import Path

from youtube_factory.audio.validate import validate_wav
from youtube_factory.providers.tts.base import AudioInfo

_CHUNK_FRAMES = 8192


def _params_of(path: Path) -> tuple[int, int, int, str]:
    try:
        with wave.open(str(path), "rb") as wf:
            return (
                wf.getnchannels(),
                wf.getsampwidth(),
                wf.getframerate(),
                wf.getcomptype(),
            )
    except (wave.Error, EOFError, OSError) as exc:
        raise ValueError(f"cannot read WAV params from {path}: {exc}") from exc


def concat_wavs(inputs: list[Path], out: Path) -> AudioInfo:
    """Concatenate ``inputs`` gaplessly into ``out``.

    Raises ``ValueError`` on empty input or parameter mismatch.
    Returns validation info for the written file.
    """
    inputs = [Path(p) for p in inputs]
    out = Path(out)
    if not inputs:
        raise ValueError("concat_wavs requires at least one input WAV")

    expected_key = _params_of(inputs[0])
    for path in inputs[1:]:
        params = _params_of(path)
        if params != expected_key:
            raise ValueError(
                "WAV parameter mismatch: "
                f"{inputs[0]} has channels/sampwidth/framerate/comptype={expected_key}, "
                f"{path} has {params}"
            )

    channels, sampwidth, framerate, comptype = expected_key
    if comptype != "NONE":
        raise ValueError(f"unsupported WAV compression type: {comptype}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as out_wf:
        out_wf.setnchannels(channels)
        out_wf.setsampwidth(sampwidth)
        out_wf.setframerate(framerate)
        for path in inputs:
            with wave.open(str(path), "rb") as in_wf:
                remaining = in_wf.getnframes()
                while remaining > 0:
                    raw = in_wf.readframes(min(_CHUNK_FRAMES, remaining))
                    if not raw:
                        break
                    out_wf.writeframes(raw)
                    remaining -= len(raw) // max(1, sampwidth * channels)

    return validate_wav(out)
