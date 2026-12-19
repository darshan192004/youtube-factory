"""Post-render quality checks for videos and thumbnails."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from youtube_factory.rendering.ffmpeg import find_ffprobe

EXPECTED_THUMBNAIL_SIZE = (1280, 720)


@dataclass
class QCResult:
    passed: bool
    issues: list[str] = field(default_factory=list)
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    has_audio: bool = False


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def probe_video(path: Path, expected_size: tuple[int, int] | None = None,
                min_duration: float | None = None, max_duration: float | None = None,
                allow_partial: bool = False, **kwargs: Any) -> QCResult:
    """Probe a rendered video with ffprobe and check size/duration/audio.

    If ffprobe is unavailable the result always fails (``ffprobe unavailable:
    partial QC``) unless ``allow_partial=True`` and the file exists non-empty,
    in which case only existence/size can be verified.
    """
    if min_duration is None and "min_duration_seconds" in kwargs:
        min_duration = kwargs.pop("min_duration_seconds")
    if max_duration is None and "max_duration_seconds" in kwargs:
        max_duration = kwargs.pop("max_duration_seconds")
    if kwargs:
        raise TypeError(f"unexpected keyword arguments: {sorted(kwargs)}")

    video_path = Path(path)
    ffprobe = find_ffprobe()

    if not ffprobe:
        issues = ["ffprobe unavailable: partial QC"]
        if not video_path.is_file():
            issues.append(f"video missing: {video_path}")
            return QCResult(passed=False, issues=issues)
        if video_path.stat().st_size <= 0:
            issues.append(f"video empty: {video_path}")
            return QCResult(passed=False, issues=issues)
        return QCResult(passed=bool(allow_partial), issues=issues)

    if not video_path.is_file():
        return QCResult(passed=False, issues=[f"video missing: {video_path}"])

    try:
        completed = subprocess.run(
            [
                ffprobe, "-v", "error",
                "-show_streams", "-show_format", "-of", "json",
                str(video_path),
            ],
            shell=False,
            check=False,
            timeout=60,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return QCResult(passed=False, issues=[f"ffprobe failed: {exc}"])

    if completed.returncode != 0:
        tail = (completed.stderr or "")[-500:]
        return QCResult(passed=False, issues=[f"ffprobe failed: {tail}".strip()])

    try:
        data = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError as exc:
        return QCResult(passed=False, issues=[f"ffprobe returned invalid JSON: {exc}"])

    streams = data.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    width = _as_int(video_stream.get("width")) if video_stream else None
    height = _as_int(video_stream.get("height")) if video_stream else None

    fmt = data.get("format") or {}
    duration = _as_float(fmt.get("duration"))
    if duration is None and video_stream is not None:
        duration = _as_float(video_stream.get("duration"))

    issues: list[str] = []
    if video_stream is None:
        issues.append("no video stream")
    if not has_audio:
        issues.append("no audio stream")
    if (
        expected_size is not None
        and video_stream is not None
        and (width, height) != tuple(expected_size)
    ):
        issues.append(
            f"size mismatch: expected {tuple(expected_size)}, got {(width, height)}"
        )
    if duration is None:
        issues.append("duration unavailable")
    else:
        if min_duration is not None and duration < float(min_duration):
            issues.append(f"duration {duration:.3f}s below minimum {min_duration}s")
        if max_duration is not None and duration > float(max_duration):
            issues.append(f"duration {duration:.3f}s above maximum {max_duration}s")

    return QCResult(
        passed=not issues,
        issues=issues,
        duration_seconds=duration,
        width=width,
        height=height,
        has_audio=has_audio,
    )


def check_thumbnail(path: Path) -> QCResult:
    """Check a thumbnail is exactly 1280x720 and not a single blank color."""
    thumb_path = Path(path)
    if not thumb_path.is_file():
        return QCResult(passed=False, issues=[f"thumbnail missing: {thumb_path}"])
    try:
        with Image.open(thumb_path) as img:
            img.load()
            width, height = img.size
            issues: list[str] = []
            if (width, height) != EXPECTED_THUMBNAIL_SIZE:
                issues.append(
                    f"thumbnail size mismatch: expected {EXPECTED_THUMBNAIL_SIZE}, "
                    f"got {(width, height)}"
                )
            extrema = img.convert("RGB").getextrema()
            if all(lo == hi for lo, hi in extrema):
                issues.append("thumbnail is blank (single color)")
            return QCResult(
                passed=not issues, issues=issues, width=width, height=height
            )
    except Exception as exc:  # noqa: BLE001 - QC reports unreadable files, never raises
        return QCResult(passed=False, issues=[f"thumbnail unreadable: {exc}"])


__all__ = ["QCResult", "check_thumbnail", "probe_video"]
