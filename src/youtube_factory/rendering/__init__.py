"""Video rendering (M3): FFmpeg assembly + ffprobe QC gates."""

from youtube_factory.rendering.ffmpeg import (
    build_animated_render_command,
    build_render_command,
    find_ffmpeg,
    find_ffprobe,
    render_video,
)
from youtube_factory.rendering.qc import QCResult, check_thumbnail, probe_video

__all__ = [
    "QCResult",
    "build_animated_render_command",
    "build_render_command",
    "check_thumbnail",
    "find_ffmpeg",
    "find_ffprobe",
    "probe_video",
    "render_video",
]
