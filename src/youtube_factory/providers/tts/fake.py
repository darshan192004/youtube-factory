"""Deterministic sine-tone TTS test double.

TEST DOUBLE ONLY, not a voice. This provider exists so pipeline,
validation, concatenation, and benchmark plumbing can be exercised
offline in CI. It never claims to speak any language, and its output
must never be published or cited as a TTS result.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

from youtube_factory.providers.tts.base import AudioInfo

_SAMPLE_RATE = 22050
_AMPLITUDE = 12000  # well above the silence threshold, well below clipping
_SECONDS_PER_WORD = 0.4  # ~150 wpm
_FREQUENCY_BY_GENDER = {"male": 196.0, "female": 261.63}


class FakeToneTTSProvider:
    """Writes a short deterministic sine WAV (22050 Hz, mono).

    Duration grows linearly with word count; the tone frequency depends
    only on gender, so identical inputs produce identical bytes.
    """

    name = "fake-tone"

    def __init__(self, name: str = "fake-tone") -> None:
        self.name = name

    def synthesize(
        self,
        text: str,
        language: str,
        gender: str,
        out_wav: Path,
        voice: str | None = None,
    ) -> AudioInfo:
        # Local import: avoids a circular import via the audio package
        # (audio.validate imports AudioInfo from providers.tts.base).
        from youtube_factory.audio.validate import validate_wav

        out_wav = Path(out_wav)
        out_wav.parent.mkdir(parents=True, exist_ok=True)

        words = max(1, len(text.split()))
        duration = words * _SECONDS_PER_WORD
        n_frames = round(duration * _SAMPLE_RATE)
        frequency = _FREQUENCY_BY_GENDER.get(gender, 220.0)

        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(_SAMPLE_RATE)
            written = 0
            while written < n_frames:
                chunk_count = min(8192, n_frames - written)
                chunk = [
                    round(
                        _AMPLITUDE
                        * math.sin(
                            2 * math.pi * frequency * (written + offset) / _SAMPLE_RATE
                        )
                    )
                    for offset in range(chunk_count)
                ]
                wf.writeframes(struct.pack("<" + "h" * chunk_count, *chunk))
                written += chunk_count

        return validate_wav(out_wav)
