from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from PIL import Image

SCRIPT_PATH = (
    Path(__file__).resolve().parent.parent / "scripts" / "make_channel_art.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("make_channel_art", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["make_channel_art"] = module
    spec.loader.exec_module(module)
    return module


channel_art = _load_module()
CHANNELS = channel_art.CHANNELS
LANGS = ["en", "hi", "gu"]


def _open_rgb(path: Path) -> Image.Image:
    with Image.open(path) as img:
        img.load()
        return img.convert("RGB")


def _assert_valid_png(path: Path, size: tuple[int, int]) -> None:
    assert path.exists()
    assert path.stat().st_size > 0
    with Image.open(path) as img:
        img.load()
        assert img.format == "PNG"
        assert img.size == size


def _assert_not_blank_or_single_color(path: Path) -> None:
    rgb = _open_rgb(path)
    extrema = rgb.getextrema()
    assert extrema is not None
    assert all(lo < hi for lo, hi in extrema)
    total = rgb.width * rgb.height
    colors = rgb.getcolors(maxcolors=total)
    assert colors is not None
    assert max(count for count, _ in colors) < total


@pytest.mark.parametrize("lang", LANGS)
def test_avatar_and_banner_sizes(tmp_path, lang):
    cfg = CHANNELS[lang]
    avatar_out = tmp_path / lang / "avatar.png"
    banner_out = tmp_path / lang / "banner.png"

    assert channel_art.make_avatar(cfg, avatar_out) == avatar_out
    assert channel_art.make_banner(cfg, banner_out) == banner_out

    _assert_valid_png(avatar_out, (800, 800))
    _assert_valid_png(banner_out, (2048, 1152))


@pytest.mark.parametrize("lang", LANGS)
def test_avatar_and_banner_are_not_blank(tmp_path, lang):
    cfg = CHANNELS[lang]
    avatar_out = tmp_path / lang / "avatar.png"
    banner_out = tmp_path / lang / "banner.png"
    channel_art.make_avatar(cfg, avatar_out)
    channel_art.make_banner(cfg, banner_out)

    _assert_not_blank_or_single_color(avatar_out)
    _assert_not_blank_or_single_color(banner_out)


def test_avatar_is_deterministic(tmp_path):
    cfg = CHANNELS["en"]
    out1 = tmp_path / "avatar1.png"
    out2 = tmp_path / "nested" / "avatar2.png"

    channel_art.make_avatar(cfg, out1)
    channel_art.make_avatar(cfg, out2)

    assert out1.read_bytes() == out2.read_bytes()


def test_channels_has_exactly_en_hi_gu_with_distinct_values():
    assert set(CHANNELS) == {"en", "hi", "gu"}
    assert len(CHANNELS) == 3

    names = [CHANNELS[lang]["name"] for lang in LANGS]
    initials = [CHANNELS[lang]["initials"] for lang in LANGS]
    accents = [tuple(CHANNELS[lang]["accent"]) for lang in LANGS]

    assert len(set(names)) == 3
    assert len(set(initials)) == 3
    assert len(set(accents)) == 3


@pytest.mark.parametrize("lang", LANGS)
def test_banner_contains_accent_color(tmp_path, lang):
    cfg = CHANNELS[lang]
    banner_out = tmp_path / lang / "banner.png"
    channel_art.make_banner(cfg, banner_out)

    rgb = _open_rgb(banner_out)
    total = rgb.width * rgb.height
    colors = rgb.getcolors(maxcolors=total)
    assert colors is not None
    present = {tuple(color) for _, color in colors}
    assert tuple(cfg["accent"]) in present
