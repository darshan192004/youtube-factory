from __future__ import annotations

from itertools import pairwise

from PIL import Image

from youtube_factory.scripting.scripts import Scene, Script
from youtube_factory.subtitles import Cue, build_cues, write_srt, write_vtt
from youtube_factory.subtitles.srt import format_timestamp
from youtube_factory.thumbnails import make_thumbnail


def _script(scenes: list[Scene]) -> Script:
    return Script(
        topic_slug="test-topic",
        language="en",
        fmt="shorts",
        title="Test Title",
        hook="Hook",
        intro="Intro",
        ending="Ending",
        scenes=scenes,
        sources=["https://example.org"],
    )


def test_build_cues_timing_is_cumulative_and_contiguous():
    script = _script([
        Scene(id="s1", narration="First scene narration."),
        Scene(id="s2", narration="Second scene narration is a bit longer here."),
    ])
    cues = build_cues(script, [2.0, 3.0])
    assert cues
    assert cues[0].start == 0.0
    assert cues[-1].end == 5.0
    for prev, nxt in pairwise(cues):
        assert prev.end == nxt.start
    assert [c.index for c in cues] == list(range(1, len(cues) + 1))
    # Second scene cues stay inside [2.0, 5.0]; at least one cue starts at 2.0.
    assert any(c.start == 2.0 for c in cues)


def test_build_cues_wraps_to_42_chars_and_max_2_lines():
    long_text = " ".join(["word"] * 80)  # 399 chars -> many cues
    script = _script([Scene(id="s1", narration=long_text)])
    cues = build_cues(script, [10.0])
    assert len(cues) > 1
    for cue in cues:
        lines = cue.text.split("\n")
        assert 1 <= len(lines) <= 2
        assert all(len(line) <= 42 for line in lines)
        assert cue.start < cue.end
    assert cues[0].start == 0.0
    assert cues[-1].end == 10.0


def test_build_cues_splits_duration_proportionally_to_length():
    # Wrapping produces several full cues plus one tiny trailing cue.
    # Proportional splitting (not equal splitting) must give the tiny
    # trailing cue far less than an equal share (9s / number_of_cues).
    long_part = " ".join(["filler"] * 61)
    script = _script([Scene(id="s1", narration=f"Tiny. {long_part}")])
    cues = build_cues(script, [9.0])
    assert len(cues) >= 3
    first = cues[0]
    last = cues[-1]
    assert len(last.text) < len(first.text)
    assert last.end - last.start < (first.end - first.start) / 2
    assert last.end - last.start < 9.0 / len(cues)


def test_build_cues_empty_narration_scene_advances_clock_without_cue():
    script = _script([
        Scene(id="s1", narration="   "),
        Scene(id="s2", narration="Real narration here."),
    ])
    cues = build_cues(script, [2.0, 1.0])
    assert len(cues) == 1
    assert cues[0].start == 2.0
    assert cues[0].end == 3.0
    assert cues[0].text == "Real narration here."


def test_format_timestamp_exact_strings():
    assert format_timestamp(0) == "00:00:00,000"
    assert format_timestamp(1.5) == "00:00:01,500"
    assert format_timestamp(62.34) == "00:01:02,340"
    assert format_timestamp(3661.5) == "01:01:01,500"
    assert format_timestamp(36000) == "10:00:00,000"


def test_write_srt_exact_output(tmp_path):
    cues = [
        Cue(index=1, start=0.0, end=1.5, text="Hello world"),
        Cue(index=2, start=61.25, end=62.0, text="Second line\ncontinues"),
    ]
    out = tmp_path / "subs.srt"
    assert write_srt(cues, out) == out
    expected = (
        "1\n"
        "00:00:00,000 --> 00:00:01,500\n"
        "Hello world\n"
        "\n"
        "2\n"
        "00:01:01,250 --> 00:01:02,000\n"
        "Second line\n"
        "continues\n"
        "\n"
    )
    assert out.read_text(encoding="utf-8") == expected


def test_write_vtt_exact_output(tmp_path):
    cues = [
        Cue(index=1, start=0.0, end=1.5, text="Hello world"),
        Cue(index=2, start=61.25, end=62.0, text="Second line\ncontinues"),
    ]
    out = tmp_path / "subs.vtt"
    assert write_vtt(cues, out) == out
    expected = (
        "WEBVTT\n"
        "\n"
        "1\n"
        "00:00:00.000 --> 00:00:01.500\n"
        "Hello world\n"
        "\n"
        "2\n"
        "00:01:01.250 --> 00:01:02.000\n"
        "Second line\n"
        "continues\n"
        "\n"
    )
    assert out.read_text(encoding="utf-8") == expected


def test_make_thumbnail_size_nonblank_and_deterministic(tmp_path):
    out1 = tmp_path / "thumb1.png"
    out2 = tmp_path / "thumb2.png"
    assert make_thumbnail("Why Is the Sky Blue?", "en", out1) == out1
    assert make_thumbnail("Why Is the Sky Blue?", "en", out2) == out2
    with Image.open(out1) as img:
        assert img.size == (1280, 720)
        extrema = img.convert("RGB").getextrema()
        assert any(lo != hi for lo, hi in extrema)
    assert out1.read_bytes() == out2.read_bytes()


def test_make_thumbnail_long_title_and_unicode_do_not_crash(tmp_path):
    for language, title in [
        ("en", "An Extremely Long Thumbnail Title That Keeps Going And Going"),
        ("hi", "आकाश नीला क्यों है यह जानिए"),
        ("gu", "આકાશ વાદળી કેમ દેખાય છે જાણો"),
    ]:
        out = tmp_path / f"{language}.png"
        make_thumbnail(title, language, out)
        with Image.open(out) as img:
            assert img.size == (1280, 720)


def test_make_thumbnail_custom_size(tmp_path):
    out = tmp_path / "small.png"
    make_thumbnail("Short", "en", out, size=(640, 360))
    with Image.open(out) as img:
        assert img.size == (640, 360)
