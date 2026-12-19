"""WAV validation with stdlib ``wave`` only.

Never raises on bad audio: every failure mode is reported as an
``AudioInfo`` with ``valid=False`` and human-readable ``errors``.
"""

from __future__ import annotations

import struct
import wave
from pathlib import Path

from youtube_factory.providers.tts.base import AudioInfo

_CHUNK_FRAMES = 8192


def _decode_samples(raw: bytes, sampwidth: int) -> list[int]:
    """Decode interleaved PCM bytes to signed ints, scaled to 16-bit-ish amps."""
    if sampwidth == 1:
        # 8-bit WAV samples are unsigned (128 = silence).
        return [byte - 128 for byte in raw]
    if sampwidth == 2:
        count = len(raw) // 2
        return list(struct.unpack("<" + "h" * count, raw[: count * 2]))
    if sampwidth == 3:
        values: list[int] = []
        for offset in range(0, len(raw) - 2, 3):
            values.append(int.from_bytes(raw[offset : offset + 3], "little", signed=True))
        return values
    if sampwidth == 4:
        count = len(raw) // 4
        return list(struct.unpack("<" + "i" * count, raw[: count * 4]))
    return []


def _max_amp(sampwidth: int) -> int:
    if sampwidth == 1:
        return 128
    if sampwidth == 2:
        return 32768
    if sampwidth == 3:
        return 8388608
    if sampwidth == 4:
        return 2147483648
    return 0


def validate_wav(path: Path) -> AudioInfo:
    """Validate a WAV file; never raises on bad audio."""
    path = Path(path)
    errors: list[str] = []

    if not path.exists():
        return AudioInfo(
            path=str(path),
            duration_seconds=0.0,
            sample_rate=0,
            channels=0,
            silent=False,
            clipped=False,
            valid=False,
            errors=[f"file does not exist: {path}"],
        )

    try:
        with wave.open(str(path), "rb") as wf:
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sample_rate = wf.getframerate()
            n_frames = wf.getnframes()

            if sample_rate <= 0:
                errors.append(f"invalid sample rate: {sample_rate}")
            if channels not in (1, 2):
                errors.append(f"unsupported channel count: {channels} (expected 1 or 2)")
            if sampwidth <= 0:
                errors.append(f"invalid sample width: {sampwidth}")

            duration = (n_frames / sample_rate) if sample_rate > 0 else 0.0
            if duration <= 0:
                errors.append("duration is not positive")

            max_amp = _max_amp(sampwidth)
            # Scale the 16-bit silent threshold (< 50) to the actual sample width.
            silent_threshold = 50 * max_amp // 32768 if max_amp else 50
            total_samples = 0
            silent = True
            clipped_count = 0

            if sampwidth > 0 and max_amp > 0:
                remaining = n_frames
                while remaining > 0:
                    raw = wf.readframes(min(_CHUNK_FRAMES, remaining))
                    if not raw:
                        break
                    remaining -= len(raw) // max(1, sampwidth * channels)
                    samples = _decode_samples(raw, sampwidth)
                    total_samples += len(samples)
                    for amp in samples:
                        if abs(amp) >= silent_threshold:
                            silent = False
                        if amp >= max_amp - 1 or amp <= -max_amp:
                            clipped_count += 1

            if total_samples == 0:
                silent = True
                if "duration is not positive" not in errors:
                    errors.append("no audio samples")

            clipped_fraction = (clipped_count / total_samples) if total_samples else 0.0
            clipped = clipped_fraction > 0.001  # > 0.1% of samples at max
            if clipped:
                errors.append(
                    f"audio is clipped ({clipped_fraction:.2%} of samples at maximum)"
                )
            if silent and total_samples > 0:
                errors.append("audio is silent")
    except (wave.Error, EOFError, OSError, struct.error) as exc:
        return AudioInfo(
            path=str(path),
            duration_seconds=0.0,
            sample_rate=0,
            channels=0,
            silent=False,
            clipped=False,
            valid=False,
            errors=[f"not a parseable WAV file: {exc}"],
        )

    return AudioInfo(
        path=str(path),
        duration_seconds=float(duration),
        sample_rate=int(sample_rate),
        channels=int(channels),
        silent=bool(silent),
        clipped=bool(clipped),
        valid=not errors,
        errors=errors,
    )
