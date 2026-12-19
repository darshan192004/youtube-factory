"""FFmpeg discovery, render-command construction, and rendering."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from youtube_factory.common.errors import FactoryError, ProviderUnavailable


def find_ffmpeg() -> str | None:
    """Locate an ffmpeg binary: env, PATH, then imageio-ffmpeg, else None."""
    env_value = os.environ.get("FFMPEG_BINARY", "").strip()
    if env_value:
        return env_value
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]

        exe = imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, OSError, RuntimeError):
        return None
    return str(exe) if exe else None


def find_ffprobe() -> str | None:
    """Locate ffprobe: env ``FFPROBE_BINARY``, else PATH (which only)."""
    env_value = os.environ.get("FFPROBE_BINARY", "").strip()
    if env_value:
        return env_value
    return shutil.which("ffprobe")


def _escape_subtitle_path(path: Path) -> str:
    """Quote a subtitle path for an ffmpeg filtergraph (Windows-safe)."""
    text = str(path).replace("\\", "/")
    text = text.replace("'", "\\'")
    text = text.replace(":", "\\:")
    return f"'{text}'"


def build_render_command(ffmpeg: str, scene_pngs: list[Path],
                         scene_durations: list[float], audio_wav: Path,
                         out_mp4: Path, size: tuple[int, int],
                         srt_path: Path | None = None, fps: int = 30) -> list[str]:
    """Build the ffmpeg argv for a scene-PNG + audio render (pure function)."""
    if not ffmpeg or not str(ffmpeg).strip():
        raise ValueError("ffmpeg binary path is required")
    if not scene_pngs:
        raise ValueError("at least one scene PNG is required")
    if len(scene_pngs) != len(scene_durations):
        raise ValueError(
            f"scene_pngs length {len(scene_pngs)} does not match "
            f"scene_durations length {len(scene_durations)}"
        )
    width, height = size
    if width <= 0 or height <= 0:
        raise ValueError(f"size must be positive, got {size}")
    if int(fps) <= 0:
        raise ValueError(f"fps must be positive, got {fps}")
    for duration in scene_durations:
        if float(duration) <= 0:
            raise ValueError(f"scene durations must be positive, got {duration!r}")

    cmd: list[str] = [str(ffmpeg), "-y"]
    for png, duration in zip(scene_pngs, scene_durations, strict=True):
        cmd += [
            "-loop", "1",
            "-framerate", str(int(fps)),
            "-t", f"{float(duration):.3f}",
            "-i", str(png),
        ]
    audio_index = len(scene_pngs)
    cmd += ["-i", str(audio_wav)]

    scale_crop = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1"
    )
    parts = [f"[{i}:v]{scale_crop}[v{i}]" for i in range(len(scene_pngs))]
    concat_inputs = "".join(f"[v{i}]" for i in range(len(scene_pngs)))
    if srt_path is not None:
        parts.append(f"{concat_inputs}concat=n={len(scene_pngs)}:v=1:a=0[vc]")
        parts.append(f"[vc]subtitles={_escape_subtitle_path(srt_path)}[v]")
    else:
        parts.append(f"{concat_inputs}concat=n={len(scene_pngs)}:v=1:a=0[v]")
    filter_complex = ";".join(parts)

    cmd += [
        "-filter_complex", filter_complex,
        "-map", "[v]",
        "-map", f"{audio_index}:a:0",
        "-c:v", "libx264",
        "-c:a", "aac",
        "-b:a", "128k",
        "-pix_fmt", "yuv420p",
        "-r", str(int(fps)),
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    return cmd


def build_animated_render_command(
    ffmpeg: str,
    scene_pngs: list[Path],
    scene_durations: list[float],
    audio_wav: Path,
    out_mp4: Path,
    size: tuple[int, int] = (1920, 1080),
    srt_path: Path | None = None,
    fps: int = 30,
    transition_seconds: float = 0.7,
    zoom_amount: float = 0.12,
) -> list[str]:
    """Build an animated (Ken Burns + crossfade) ffmpeg argv (pure function).

    Each scene PNG becomes a motion stream via ``zoompan`` (odd scenes
    zoom in, even scenes zoom out, alternating for variety) and consecutive
    scene streams are blended with ``xfade`` crossfades. CPU-only filters.

    Notes on precision (all deterministic, testable without running ffmpeg):

    * Inputs use ``-loop 1 -t <duration> -framerate <fps>``, which already
      yields exactly ``fps * duration`` input frames per scene.
    * ``zoompan`` therefore uses ``d=1``: with a looped input, ``d`` frames
      are emitted *per input frame*, so ``d=fps*duration`` would multiply the
      length by the input frame count. ``d=1`` produces exactly one animated
      output frame per input frame.
    * ``zrate = zoom_amount / frames`` (frames = ``fps * duration``) ramps the
      zoom from 1.0 to ``1 + zoom_amount`` across the whole scene, instead of
      completing in the first couple of frames.
    * xfade offsets are cumulative: transition ``k`` starts at
      ``sum(durations[:k]) - transition_seconds * k``.
    """
    if not ffmpeg or not str(ffmpeg).strip():
        raise ValueError("ffmpeg binary path is required")
    if not scene_pngs:
        raise ValueError("at least one scene PNG is required")
    if len(scene_pngs) != len(scene_durations):
        raise ValueError(
            f"scene_pngs length {len(scene_pngs)} does not match "
            f"scene_durations length {len(scene_durations)}"
        )
    width, height = size
    if width <= 0 or height <= 0:
        raise ValueError(f"size must be positive, got {size}")
    if int(fps) <= 0:
        raise ValueError(f"fps must be positive, got {fps}")
    if float(zoom_amount) <= 0:
        raise ValueError(f"zoom_amount must be positive, got {zoom_amount}")
    if float(transition_seconds) < 0:
        raise ValueError(
            f"transition_seconds must be non-negative, got {transition_seconds}"
        )
    for duration in scene_durations:
        if float(duration) <= 0:
            raise ValueError(f"scene durations must be positive, got {duration!r}")

    fps_int = int(fps)
    durations = [float(d) for d in scene_durations]
    # A transition must fit inside both neighbouring scenes, so clamp it.
    ts = min(float(transition_seconds), min(d / 2.0 for d in durations))
    zmax = 1.0 + float(zoom_amount)
    frames_list = [round(fps_int * d) for d in durations]
    zrates = [float(zoom_amount) / frames for frames in frames_list]

    cmd: list[str] = [str(ffmpeg), "-y"]
    for png, duration in zip(scene_pngs, durations, strict=True):
        cmd += [
            "-loop", "1",
            "-framerate", str(fps_int),
            "-t", f"{duration:.3f}",
            "-i", str(png),
        ]
    audio_index = len(scene_pngs)
    cmd += ["-i", str(audio_wav)]

    parts: list[str] = []
    for i, (zrate, frames) in enumerate(zip(zrates, frames_list)):
        if i % 2 == 1:
            # Odd scenes: slow zoom-in from 1.0 up to zmax.
            zexpr = f"min(zoom+{zrate:.6f},{zmax})"
        else:
            # Even scenes: slow zoom-out from zmax back to 1.0 (on is the
            # output frame counter; zoom carries across looped input frames).
            zexpr = f"if(eq(on,0),{zmax},max(zoom-{zrate:.6f},1))"
        parts.append(
            f"[{i}:v]zoompan=z='{zexpr}':x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':d=1:s={width}x{height}:fps={fps_int}[v{i}]"
        )

    scene_count = len(durations)
    if scene_count == 1:
        vlabel = "v0"
    else:
        prev = "v0"
        for k in range(1, scene_count):
            offset = sum(durations[:k]) - ts * k
            label = "v" if k == scene_count - 1 else f"x{k}"
            parts.append(
                f"[{prev}][v{k}]xfade=transition=fade:duration={ts:.3f}:"
                f"offset={offset:.3f}[{label}]"
            )
            prev = label
        vlabel = "v"

    if srt_path is not None:
        parts.append(f"[{vlabel}]subtitles={_escape_subtitle_path(srt_path)}[vs]")
        vlabel = "vs"
    filter_complex = ";".join(parts)

    cmd += [
        "-filter_complex", filter_complex,
        "-map", f"[{vlabel}]",
        "-map", f"{audio_index}:a:0",
        "-c:v", "libx264",
        "-c:a", "aac",
        "-b:a", "128k",
        "-pix_fmt", "yuv420p",
        "-r", str(fps_int),
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    return cmd


def render_video(scene_pngs: list[Path] | str | os.PathLike,
                 scene_durations: list[float] | list[Path],
                 audio_wav: Path | list[float],
                 out_mp4: Path,
                 size: tuple[int, int] = (1280, 720),
                 srt_path: Path | None = None,
                 fps: int = 30,
                 ffmpeg: str | None = None,
                 timeout: float = 1800,
                 animated: bool = False,
                 transition_seconds: float = 0.7,
                 zoom_amount: float = 0.12) -> Path:
    """Render a video with ffmpeg. Raises ProviderUnavailable if missing.

    Primary calling convention is keyword-based as declared above. For
    compatibility with ``build_render_command`` ordering, a leading ffmpeg
    binary argument (followed by the scene list) is also accepted.
    """
    # Compatibility shim: render_video(ffmpeg, pngs, durations, audio, out, size, ...)
    if isinstance(scene_pngs, (str, os.PathLike)) and not isinstance(
        scene_pngs, (list, tuple)
    ):
        shifted_ffmpeg = scene_pngs
        scene_pngs_list = scene_durations  # type: ignore[assignment]
        scene_durations_list = audio_wav  # type: ignore[assignment]
        audio_value = out_mp4
        out_value = size
        size_value = srt_path if isinstance(srt_path, tuple) else (1280, 720)
        srt_value = fps if isinstance(fps, (str, os.PathLike)) else None
        fps_value = ffmpeg if isinstance(ffmpeg, int) else 30
        if ffmpeg is None or not isinstance(ffmpeg, (str, os.PathLike)):
            ffmpeg = str(shifted_ffmpeg)
        scene_pngs = scene_pngs_list  # type: ignore[assignment]
        scene_durations = scene_durations_list  # type: ignore[assignment]
        audio_wav = audio_value  # type: ignore[assignment]
        out_mp4 = out_value  # type: ignore[assignment]
        size = size_value  # type: ignore[assignment]
        srt_path = srt_value  # type: ignore[assignment]
        fps = fps_value

    resolved_ffmpeg = str(ffmpeg).strip() if ffmpeg else find_ffmpeg()
    if not resolved_ffmpeg:
        raise ProviderUnavailable(
            "ffmpeg unavailable: set FFMPEG_BINARY, install ffmpeg on PATH, "
            "or install imageio-ffmpeg"
        )

    png_list = [Path(p) for p in scene_pngs]  # type: ignore[arg-type]
    duration_list = [float(d) for d in scene_durations]  # type: ignore[arg-type]
    audio_path = Path(audio_wav)  # type: ignore[arg-type]
    out_path = Path(out_mp4)

    if animated:
        args = build_animated_render_command(
            resolved_ffmpeg, png_list, duration_list, audio_path, out_path,
            size, srt_path=srt_path, fps=fps,
            transition_seconds=transition_seconds, zoom_amount=zoom_amount,
        )
    else:
        args = build_render_command(
            resolved_ffmpeg, png_list, duration_list, audio_path, out_path,
            size, srt_path=srt_path, fps=fps,
        )

    for input_path in [*png_list, audio_path]:
        if not input_path.is_file():
            raise FactoryError(f"render input missing: {input_path}")
    if srt_path is not None and not Path(srt_path).is_file():
        raise FactoryError(f"render input missing: {srt_path}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        completed = subprocess.run(
            args,
            shell=False,
            check=False,
            timeout=timeout,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        tail = ""
        if isinstance(exc.stderr, str):
            tail = exc.stderr[-2000:]
        raise FactoryError(
            f"ffmpeg render timed out after {timeout}s: {tail}"
        ) from exc
    except OSError as exc:
        raise FactoryError(f"ffmpeg could not be executed: {exc}") from exc

    if completed.returncode != 0:
        tail = (completed.stderr or completed.stdout or "")[-2000:]
        raise FactoryError(
            f"ffmpeg render failed with exit code {completed.returncode}: {tail}"
        )
    if not out_path.is_file() or out_path.stat().st_size <= 0:
        raise FactoryError("ffmpeg reported success but output is missing or empty")
    return out_path


__all__ = [
    "build_animated_render_command",
    "build_render_command",
    "find_ffmpeg",
    "find_ffprobe",
    "render_video",
]
