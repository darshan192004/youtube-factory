from __future__ import annotations

import math
import shutil
import sys
import wave
from pathlib import Path

import pytest
from PIL import Image

from youtube_factory.common.errors import ProviderUnavailable
from youtube_factory.providers.visuals import ProceduralVisualProvider
from youtube_factory.rendering import (
    QCResult,
    build_animated_render_command,
    build_render_command,
    check_thumbnail,
    find_ffmpeg,
    probe_video,
    render_video,
)
from youtube_factory.rendering import ffmpeg as ffmpeg_module
from youtube_factory.rendering import qc as qc_module
from youtube_factory.scripting.scripts import Scene, Script
from youtube_factory.subtitles import build_cues, write_srt
from youtube_factory.thumbnails import make_thumbnail


def _joined(cmd: list[str]) -> str:
    return "\n".join(cmd)


def test_build_render_command_contains_codecs_scale_and_concat():
    pngs = [Path("scene1.png"), Path("scene2.png")]
    cmd = build_render_command(
        "ffmpeg", pngs, [1.0, 2.5], Path("audio.wav"), Path("out.mp4"), (640, 360)
    )
    assert cmd[0] == "ffmpeg"
    assert cmd[-1] == "out.mp4"
    joined = _joined(cmd)
    assert "libx264" in cmd
    assert "aac" in cmd
    assert "yuv420p" in cmd
    assert "+faststart" in joined
    assert "scale=640:360" in joined
    assert "crop=640:360" in joined
    assert "concat=n=2:v=1:a=0" in joined
    assert cmd.count("-loop") == 2
    assert "1.000" in cmd
    assert "2.500" in cmd
    assert "audio.wav" in cmd
    assert "subtitles=" not in joined


def test_build_render_command_adds_escaped_subtitles_filter():
    srt = Path("C:/tmp/my subs.srt")
    cmd = build_render_command(
        "ffmpeg",
        [Path("scene1.png")],
        [1.0],
        Path("audio.wav"),
        Path("out.mp4"),
        (1280, 720),
        srt_path=srt,
    )
    joined = _joined(cmd)
    assert "subtitles=" in joined
    # Windows drive colon must be escaped for the ffmpeg filter parser.
    assert r"C\:" in joined
    assert "my subs.srt" in joined


def test_build_render_command_rejects_mismatched_and_empty_inputs():
    with pytest.raises(ValueError):
        build_render_command(
            "ffmpeg", [Path("a.png")], [1.0, 2.0], Path("a.wav"), Path("o.mp4"), (640, 360)
        )
    with pytest.raises(ValueError):
        build_render_command("ffmpeg", [], [], Path("a.wav"), Path("o.mp4"), (640, 360))
    with pytest.raises(ValueError):
        build_render_command(
            "ffmpeg", [Path("a.png")], [0.0], Path("a.wav"), Path("o.mp4"), (640, 360)
        )


def test_find_ffmpeg_prefers_env_var(monkeypatch):
    monkeypatch.setenv("FFMPEG_BINARY", "my-custom-ffmpeg")
    assert find_ffmpeg() == "my-custom-ffmpeg"


def test_find_ffmpeg_returns_none_when_nothing_available(monkeypatch):
    monkeypatch.delenv("FFMPEG_BINARY", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name, **kw: None)
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)
    assert find_ffmpeg() is None


def test_render_video_raises_provider_unavailable_without_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.setattr(ffmpeg_module, "find_ffmpeg", lambda: None)
    with pytest.raises(ProviderUnavailable):
        render_video(
            scene_pngs=[tmp_path / "missing.png"],
            scene_durations=[1.0],
            audio_wav=tmp_path / "missing.wav",
            out_mp4=tmp_path / "out.mp4",
            size=(640, 360),
        )


def test_probe_video_missing_ffprobe_fails_unless_partial_allowed(tmp_path, monkeypatch):
    monkeypatch.setattr(qc_module, "find_ffprobe", lambda: None)
    video = tmp_path / "video.mp4"
    video.write_bytes(b"\x00" * 2048)

    result = probe_video(video, (640, 360))
    assert isinstance(result, QCResult)
    assert result.passed is False
    assert any("ffprobe unavailable: partial QC" in issue for issue in result.issues)

    missing = probe_video(tmp_path / "nope.mp4", (640, 360), allow_partial=True)
    assert missing.passed is False

    partial = probe_video(video, (640, 360), allow_partial=True)
    assert partial.passed is True
    assert any("ffprobe unavailable: partial QC" in issue for issue in partial.issues)


def test_check_thumbnail_accepts_good_thumbnail(tmp_path):
    out = tmp_path / "thumb.png"
    make_thumbnail("Great Title", "en", out)
    result = check_thumbnail(out)
    assert result.passed is True
    assert result.width == 1280
    assert result.height == 720
    assert result.issues == []


def test_check_thumbnail_rejects_blank_wrong_size_and_missing(tmp_path):
    blank = tmp_path / "blank.png"
    Image.new("RGB", (1280, 720), (10, 20, 30)).save(blank)
    blank_result = check_thumbnail(blank)
    assert blank_result.passed is False
    assert any("blank" in issue or "single" in issue for issue in blank_result.issues)

    wrong = tmp_path / "wrong.png"
    make_thumbnail("Great Title", "en", wrong, size=(640, 360))
    wrong_result = check_thumbnail(wrong)
    assert wrong_result.passed is False
    assert wrong_result.width == 640

    missing_result = check_thumbnail(tmp_path / "nope.png")
    assert missing_result.passed is False
    assert missing_result.width is None


def _write_wav(path: Path, seconds: float, freq: float = 440.0) -> None:
    rate = 22050
    frames = bytearray()
    for i in range(int(rate * seconds)):
        sample = int(12000 * math.sin(2 * math.pi * freq * i / rate))
        frames += int(sample).to_bytes(2, "little", signed=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(bytes(frames))


def _concat_wavs(sources: list[Path], out: Path) -> None:
    frames = bytearray()
    params = None
    for src in sources:
        with wave.open(str(src), "rb") as wav:
            params = wav.getparams()
            frames += wav.readframes(wav.getnframes())
    assert params is not None
    with wave.open(str(out), "wb") as wav:
        wav.setparams(params)
        wav.writeframes(bytes(frames))


def test_render_video_integration_with_sine_wavs(tmp_path):
    ffmpeg = find_ffmpeg()
    if ffmpeg is None:
        pytest.skip("ffmpeg unavailable: install imageio-ffmpeg or set FFMPEG_BINARY")

    provider = ProceduralVisualProvider()
    pngs: list[Path] = []
    scenes = [
        Scene(id="s1", narration="First scene narration for the render test."),
        Scene(id="s2", narration="Second scene narration for the render test."),
    ]
    for scene in scenes:
        png = tmp_path / f"{scene.id}.png"
        provider.render_scene(scene, "en", png, (640, 360))
        pngs.append(png)

    wav1 = tmp_path / "part1.wav"
    wav2 = tmp_path / "part2.wav"
    _write_wav(wav1, 1.0, 440.0)
    _write_wav(wav2, 1.0, 660.0)
    audio = tmp_path / "narration.wav"
    _concat_wavs([wav1, wav2], audio)

    script = Script(
        topic_slug="render-test",
        language="en",
        fmt="shorts",
        title="Render Test",
        hook="Hook",
        intro="Intro",
        ending="Ending",
        scenes=scenes,
        sources=["https://example.org"],
    )
    cues = build_cues(script, [1.0, 1.0])
    srt = tmp_path / "subs.srt"
    write_srt(cues, srt)

    out_mp4 = tmp_path / "rendered.mp4"
    result = render_video(
        scene_pngs=pngs,
        scene_durations=[1.0, 1.0],
        audio_wav=audio,
        out_mp4=out_mp4,
        size=(640, 360),
        srt_path=srt,
    )
    assert result == out_mp4
    assert out_mp4.exists()
    assert out_mp4.stat().st_size > 10_000

    from youtube_factory.rendering.ffmpeg import find_ffprobe

    if find_ffprobe() is None:
        pytest.skip("ffprobe unavailable for QC; render output verified above")
    qc = probe_video(out_mp4, (640, 360), min_duration=1.5, max_duration=2.6)
    assert qc.passed is True, qc.issues
    assert qc.has_audio is True
    assert qc.width == 640
    assert qc.height == 360


def test_build_animated_render_command_contains_zoompan_xfade_and_codecs():
    cmd = build_animated_render_command(
        "ffmpeg",
        [Path("scene1.png"), Path("scene2.png")],
        [2.0, 3.0],
        Path("audio.wav"),
        Path("out.mp4"),
        size=(640, 360),
    )
    assert cmd[0] == "ffmpeg"
    assert cmd[-1] == "out.mp4"
    joined = _joined(cmd)
    assert "zoompan" in joined
    assert "xfade" in joined
    assert "transition=fade" in joined
    assert "libx264" in cmd
    assert "aac" in cmd
    assert "yuv420p" in cmd
    assert "+faststart" in joined
    assert "fps=30" in joined
    assert ["-r", "30"] in [cmd[i : i + 2] for i in range(len(cmd) - 1)]
    # Odd scenes zoom in, even scenes zoom out (index parity variety).
    assert "min(zoom+" in joined
    assert "if(eq(on,0)" in joined
    # Hand-computed xfade for [2.0, 3.0] with ts=0.7:
    # offset = 2.0 - 0.7 = 1.3, transition duration 0.7.
    assert "offset=1.300" in joined
    assert "duration=0.700" in joined
    # No subtitles unless requested.
    assert "subtitles=" not in joined


def test_build_animated_render_command_clamps_transition_for_tiny_scene():
    cmd = build_animated_render_command(
        "ffmpeg",
        [Path("scene1.png"), Path("scene2.png")],
        [0.4, 3.0],
        Path("audio.wav"),
        Path("out.mp4"),
        size=(640, 360),
        transition_seconds=0.7,
    )
    joined = _joined(cmd)
    # Clamped to min(0.7, 0.4/2) = 0.2; offset = 0.4 - 0.2 = 0.2.
    assert "duration=0.200" in joined
    assert "offset=0.200" in joined


def test_build_animated_render_command_validation():
    with pytest.raises(ValueError):
        build_animated_render_command(
            "ffmpeg", [Path("a.png")], [1.0, 2.0], Path("a.wav"), Path("o.mp4")
        )
    with pytest.raises(ValueError):
        build_animated_render_command("ffmpeg", [], [], Path("a.wav"), Path("o.mp4"))
    with pytest.raises(ValueError):
        build_animated_render_command(
            "ffmpeg", [Path("a.png")], [0.0], Path("a.wav"), Path("o.mp4")
        )
    with pytest.raises(ValueError):
        build_animated_render_command(
            "ffmpeg", [Path("a.png")], [1.0], Path("a.wav"), Path("o.mp4"),
            transition_seconds=-0.5,
        )
    with pytest.raises(ValueError):
        build_animated_render_command(
            "ffmpeg", [Path("a.png")], [1.0], Path("a.wav"), Path("o.mp4"),
            zoom_amount=0.0,
        )


def test_render_video_animated_integration_with_sine_wavs(tmp_path):
    ffmpeg = find_ffmpeg()
    if ffmpeg is None:
        pytest.skip("ffmpeg unavailable: install imageio-ffmpeg or set FFMPEG_BINARY")

    pngs: list[Path] = []
    for name, color in [("s1", (200, 60, 60)), ("s2", (60, 200, 60))]:
        png = tmp_path / f"{name}.png"
        Image.new("RGB", (640, 360), color).save(png)
        pngs.append(png)

    wav1 = tmp_path / "part1.wav"
    wav2 = tmp_path / "part2.wav"
    _write_wav(wav1, 1.5, 440.0)
    _write_wav(wav2, 2.0, 660.0)
    audio = tmp_path / "narration.wav"
    _concat_wavs([wav1, wav2], audio)

    srt = tmp_path / "subs.srt"
    srt.write_text(
        "1\n00:00:00,000 --> 00:00:01,500\nFirst subtitle.\n\n"
        "2\n00:00:01,500 --> 00:00:03,500\nSecond subtitle.\n",
        encoding="utf-8",
    )

    durations = [1.5, 2.0]
    out_mp4 = tmp_path / "animated.mp4"
    result = render_video(
        scene_pngs=pngs,
        scene_durations=durations,
        audio_wav=audio,
        out_mp4=out_mp4,
        size=(640, 360),
        srt_path=srt,
        ffmpeg=ffmpeg,
        animated=True,
        transition_seconds=0.7,
        zoom_amount=0.12,
    )
    assert result == out_mp4
    assert out_mp4.exists()
    assert out_mp4.stat().st_size > 10_000

    from youtube_factory.rendering.ffmpeg import find_ffprobe

    if find_ffprobe() is None:
        pytest.skip("ffprobe unavailable for QC; animated render output verified above")
    qc = probe_video(out_mp4, (640, 360))
    assert qc.passed is True, qc.issues
    assert qc.width == 640
    assert qc.height == 360
    assert qc.duration_seconds is not None
    durations_sum = sum(durations)
    assert durations_sum - 2 <= qc.duration_seconds <= durations_sum + 2
