"""SRT/VTT subtitle cue generation from script scenes."""

from __future__ import annotations

import math
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from youtube_factory.scripting.scripts import Script

MAX_LINE_CHARS = 42
MAX_LINES_PER_CUE = 2


@dataclass
class Cue:
    index: int
    start: float
    end: float
    text: str


def format_timestamp(sec: float) -> str:
    """Format seconds as ``HH:MM:SS,mmm`` (SRT style)."""
    value = float(sec)
    if not math.isfinite(value):
        raise ValueError(f"timestamp must be finite, got {sec!r}")
    total_ms = round(max(0.0, value) * 1000.0)
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _format_timestamp_vtt(sec: float) -> str:
    return format_timestamp(sec).replace(",", ".")


def _scenes_of(script: Script | list | tuple) -> list[object]:
    if isinstance(script, (list, tuple)):
        return list(script)
    scenes = getattr(script, "scenes", None)
    if scenes is None:
        raise TypeError("script must be a Script or a sequence of scenes")
    return list(scenes)


def _narration_of(scene: object) -> str:
    if isinstance(scene, str):
        return scene
    return str(getattr(scene, "narration", "") or "")


def _cue_texts(narration: str) -> list[str]:
    """Wrap narration into cue texts of at most 2 lines x 42 chars."""
    normalized = " ".join(narration.split())
    if not normalized:
        return []
    lines = textwrap.wrap(
        normalized,
        width=MAX_LINE_CHARS,
        break_long_words=True,
        break_on_hyphens=False,
    )
    return [
        "\n".join(lines[i : i + MAX_LINES_PER_CUE])
        for i in range(0, len(lines), MAX_LINES_PER_CUE)
    ]


def build_cues(script: Script | list | tuple,
               scene_durations: list[float]) -> list[Cue]:
    """Build timed cues.

    Timing is cumulative over ``scene_durations`` (one per scene). Within a
    scene, cues split the scene duration proportionally to cue text length.
    """
    scenes = _scenes_of(script)
    if len(scene_durations) != len(scenes):
        raise ValueError(
            f"scene_durations length {len(scene_durations)} "
            f"does not match scene count {len(scenes)}"
        )
    cues: list[Cue] = []
    clock = 0.0
    for scene, duration in zip(scenes, scene_durations, strict=True):
        scene_duration = float(duration)
        if not math.isfinite(scene_duration) or scene_duration < 0:
            raise ValueError(f"scene duration must be >= 0, got {duration!r}")
        scene_start = clock
        clock += scene_duration
        if scene_duration == 0:
            continue
        texts = _cue_texts(_narration_of(scene))
        if not texts:
            continue
        weights = [max(1, len(t.replace("\n", " "))) for t in texts]
        total_weight = sum(weights)
        cursor = scene_start
        for i, (text, weight) in enumerate(zip(texts, weights, strict=True)):
            if i == len(texts) - 1:
                end = scene_start + scene_duration
            else:
                end = cursor + scene_duration * weight / total_weight
            cues.append(Cue(index=len(cues) + 1, start=cursor, end=end, text=text))
            cursor = end
    return cues


def _write_blocks(cues: list[Cue], path: Path, timestamp_fn) -> Path:  # type: ignore[no-untyped-def]
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    blocks = [
        f"{cue.index}\n"
        f"{timestamp_fn(cue.start)} --> {timestamp_fn(cue.end)}\n"
        f"{cue.text.rstrip(chr(10))}\n"
        for cue in cues
    ]
    body = "\n".join(blocks)
    if blocks:
        body += "\n"
    out.write_text(body, encoding="utf-8", newline="\n")
    return out


def write_srt(cues: list[Cue], path: Path) -> Path:
    """Write cues as an SRT file (UTF-8)."""
    return _write_blocks(cues, path, format_timestamp)


def write_vtt(cues: list[Cue], path: Path) -> Path:
    """Write cues as a WebVTT file (UTF-8, ``WEBVTT`` header, dot millis)."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    blocks = [
        f"{cue.index}\n"
        f"{_format_timestamp_vtt(cue.start)} --> {_format_timestamp_vtt(cue.end)}\n"
        f"{cue.text.rstrip(chr(10))}\n"
        for cue in cues
    ]
    body = "WEBVTT\n\n" + "\n".join(blocks)
    if blocks:
        body += "\n"
    out.write_text(body, encoding="utf-8", newline="\n")
    return out


__all__ = ["Cue", "build_cues", "format_timestamp", "write_srt", "write_vtt"]
