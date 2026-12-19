from __future__ import annotations

from pathlib import Path

from PIL import Image

from youtube_factory.providers.visuals import ProceduralVisualProvider
from youtube_factory.providers.visuals.procedural import (
    bar_chart_png,
    timeline_png,
)
from youtube_factory.scripting.scripts import Scene


def _scene(scene_id: str = "s1", narration: str = "The sky is blue because air scatters sunlight.") -> Scene:
    return Scene(id=scene_id, narration=narration, visual_direction="wide sky shot")


def _assert_valid_png(path: Path, size: tuple[int, int]) -> Image.Image:
    assert path.exists()
    assert path.stat().st_size > 0
    with Image.open(path) as img:
        img.load()
        assert img.size == size
        assert img.mode in ("RGB", "RGBA")
        return img.copy()


def _is_nonblank(path: Path) -> bool:
    with Image.open(path) as img:
        rgb = img.convert("RGB")
        extrema = rgb.getextrema()
        return any(lo != hi for lo, hi in extrema)


def test_procedural_scene_render_creates_valid_png_correct_size(tmp_path):
    provider = ProceduralVisualProvider()
    out = tmp_path / "scene1.png"
    result = provider.render_scene(_scene(), "en", out, (640, 360))
    assert result == out
    _assert_valid_png(out, (640, 360))
    assert _is_nonblank(out)


def test_procedural_scene_render_is_deterministic(tmp_path):
    provider = ProceduralVisualProvider()
    out1 = tmp_path / "a.png"
    out2 = tmp_path / "nested" / "b.png"
    provider.render_scene(_scene(), "en", out1, (640, 360))
    provider.render_scene(_scene(), "en", out2, (640, 360))
    assert out1.read_bytes() == out2.read_bytes()


def test_procedural_scene_render_varies_with_scene_id(tmp_path):
    provider = ProceduralVisualProvider()
    out1 = tmp_path / "a.png"
    out2 = tmp_path / "b.png"
    provider.render_scene(_scene("s1"), "en", out1, (640, 360))
    provider.render_scene(_scene("s999"), "en", out2, (640, 360))
    assert out1.read_bytes() != out2.read_bytes()


def test_procedural_scene_render_supports_portrait_size(tmp_path):
    provider = ProceduralVisualProvider()
    out = tmp_path / "portrait.png"
    provider.render_scene(_scene(), "en", out, (360, 640))
    _assert_valid_png(out, (360, 640))


def test_procedural_hi_gu_scenes_do_not_crash(tmp_path):
    provider = ProceduralVisualProvider()
    cases = [
        ("hi", Scene(id="s1", narration="भारत में आकाश नीला इसलिए दिखता है क्योंकि हवा सूर्य के प्रकाश को बिखेरती है।")),
        ("gu", Scene(id="s2", narration="ગુજરાતમાં આકાશ વાદળી દેખાય છે કારણ કે હવા સૂર્યપ્રકાશને વિખેરે છે.")),
    ]
    for language, scene in cases:
        out = tmp_path / f"{language}.png"
        result = provider.render_scene(scene, language, out, (640, 360))
        assert result == out
        _assert_valid_png(out, (640, 360))
        assert _is_nonblank(out)


def test_bar_chart_png_creates_valid_deterministic_png(tmp_path):
    data = [("Apples", 3.0), ("Pears", 1.0), ("Figs", 2.0)]
    out1 = tmp_path / "chart1.png"
    out2 = tmp_path / "chart2.png"
    assert bar_chart_png(data, out1, (800, 450)) == out1
    assert bar_chart_png(data, out2, (800, 450)) == out2
    _assert_valid_png(out1, (800, 450))
    assert _is_nonblank(out1)
    assert out1.read_bytes() == out2.read_bytes()


def test_bar_chart_png_empty_data_does_not_crash(tmp_path):
    out = tmp_path / "empty_chart.png"
    bar_chart_png([], out, (320, 180))
    _assert_valid_png(out, (320, 180))


def test_timeline_png_creates_valid_deterministic_png(tmp_path):
    events = [("1900", "First event"), ("1950", "Second event"), ("2024", "Third event")]
    out1 = tmp_path / "timeline1.png"
    out2 = tmp_path / "timeline2.png"
    assert timeline_png(events, out1, (800, 450)) == out1
    assert timeline_png(events, out2, (800, 450)) == out2
    _assert_valid_png(out1, (800, 450))
    assert _is_nonblank(out1)
    assert out1.read_bytes() == out2.read_bytes()


def test_timeline_png_empty_events_does_not_crash(tmp_path):
    out = tmp_path / "empty_timeline.png"
    timeline_png([], out, (320, 180))
    _assert_valid_png(out, (320, 180))


def test_procedural_provider_name():
    assert ProceduralVisualProvider().name == "procedural"
