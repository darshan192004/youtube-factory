"""Deterministic procedural visuals rendered with Pillow.

Limitation: Pillow without libraqm does not correctly shape complex scripts
such as Devanagari and Gujarati (conjuncts / reordering may render wrongly).
For ``hi``/``gu`` scenes this provider therefore relies primarily on the big
scene number and seeded shapes, draws only a short narration excerpt, and
never crashes on unicode text (drawing falls back to ASCII-stripped text).
"""

from __future__ import annotations

import hashlib
import logging
import random
import re
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from youtube_factory.scripting.scripts import Scene

# (top, bottom, accent, text) gradient palettes, chosen by scene index.
_PALETTES: list[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int],
                      tuple[int, int, int]]] = [
    ((18, 24, 48), (64, 32, 86), (255, 183, 3), (245, 245, 245)),
    ((8, 47, 73), (14, 116, 144), (251, 191, 36), (240, 249, 255)),
    ((69, 26, 3), (146, 64, 14), (253, 224, 71), (255, 251, 235)),
    ((5, 46, 22), (22, 101, 52), (190, 242, 100), (240, 253, 244)),
    ((63, 13, 30), (150, 27, 75), (252, 211, 77), (253, 242, 248)),
    ((12, 12, 12), (55, 65, 81), (96, 165, 250), (249, 250, 251)),
]

_Palette = tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int],
                 tuple[int, int, int]]


def _seed_for(text: str) -> int:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _scene_number(scene_id: str) -> int | None:
    match = re.search(r"(\d+)(?!.*\d)", scene_id)
    if match is None:
        match = re.search(r"(\d+)", scene_id)
    return int(match.group(1)) if match else None


def _font(size: int) -> ImageFont.ImageFont:
    """Load Pillow's bundled default font at ``size``; never needs font files."""
    try:
        return ImageFont.load_default(size=max(8, int(size)))
    except (OSError, TypeError, ValueError):
        return ImageFont.load_default()


def _font_size(font: ImageFont.ImageFont, fallback: int) -> int:
    size = getattr(font, "size", fallback)
    return int(size) if size else fallback


def _gradient(size: tuple[int, int], top: tuple[int, int, int],
              bottom: tuple[int, int, int]) -> Image.Image:
    width, height = size
    strip = Image.new("RGB", (1, height))
    pixels = []
    for y in range(height):
        frac = y / max(1, height - 1)
        pixels.append(tuple(int(a + (b - a) * frac) for a, b in zip(top, bottom, strict=True)))
    strip.putdata(pixels)
    return strip.resize((width, height))


def _safe_text(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str,
               font: ImageFont.ImageFont, fill: tuple[int, int, int],
               anchor: str | None = None) -> None:
    kwargs: dict[str, object] = {}
    if anchor is not None:
        kwargs["anchor"] = anchor
    try:
        draw.text(xy, text, font=font, fill=fill, **kwargs)  # type: ignore[arg-type]
        return
    except (OSError, TypeError, ValueError) as exc:
        logger.debug("text draw failed, retrying ASCII-stripped: %s", exc)
    stripped = " ".join("".join(c if ord(c) < 128 else " " for c in text).split())
    if not stripped:
        return
    try:
        draw.text(xy, stripped, font=font, fill=fill, **kwargs)  # type: ignore[arg-type]
    except (OSError, TypeError, ValueError) as exc:
        logger.debug("ASCII-stripped text draw failed, skipping text: %s", exc)


def _wrap_by_pixels(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont,
                    max_width: float) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        # Break a single over-long word into character chunks that fit.
        while word and draw.textlength(word, font=font) > max_width:
            cut = 1
            while cut < len(word) and draw.textlength(word[: cut + 1], font=font) <= max_width:
                cut += 1
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:cut])
            word = word[cut:]
        if not word:
            continue
        candidate = f"{current} {word}".strip()
        if current and draw.textlength(candidate, font=font) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _draw_shapes(draw: ImageDraw.ImageDraw, size: tuple[int, int], rng: random.Random,
                 accent: tuple[int, int, int]) -> None:
    width, height = size
    for _ in range(6):
        radius = rng.randint(max(12, min(width, height) // 18), max(20, min(width, height) // 5))
        cx = rng.randint(0, width)
        cy = rng.randint(0, height)
        alpha = rng.randint(50, 130)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius],
                     fill=accent + (alpha,))
    bar_count = 4
    slot = width / bar_count
    for i in range(bar_count):
        bar_h = rng.randint(max(16, height // 16), max(24, height // 4))
        x0 = int(i * slot + slot * 0.15)
        x1 = int(x0 + slot * 0.7)
        draw.rectangle([x0, height - bar_h, x1, height], fill=accent + (90,))


def _new_canvas(size: tuple[int, int], palette: _Palette) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    width, height = size
    if width <= 0 or height <= 0:
        raise ValueError(f"size must be positive, got {size}")
    top, bottom, _accent, _text = palette
    img = _gradient((width, height), top, bottom)
    return img, ImageDraw.Draw(img, "RGBA")


class ProceduralVisualProvider:
    """Pillow-only scene renderer: gradient, shapes, number, excerpt."""

    name = "procedural"

    def render_scene(self, scene: Scene, language: str, out_png: Path,
                     size: tuple[int, int]) -> Path:
        out = Path(out_png)
        out.parent.mkdir(parents=True, exist_ok=True)
        width, height = size
        number = _scene_number(str(scene.id))
        seed = _seed_for(f"{scene.id}:{scene.narration}:{scene.visual_direction}")
        palette_index = (number - 1) if number is not None else seed % len(_PALETTES)
        palette = _PALETTES[palette_index % len(_PALETTES)]
        _top, _bottom, accent, text_color = palette

        img, draw = _new_canvas(size, palette)
        rng = random.Random(seed)
        _draw_shapes(draw, size, rng, accent)

        margin = max(16, min(width, height) // 12)
        display_number = str(number) if number is not None else str(palette_index + 1)
        number_font = _font(max(40, min(180, height // 3)))
        number_size = _font_size(number_font, max(40, min(180, height // 3)))
        _safe_text(draw, (margin, margin), display_number, number_font, text_color)

        lang_font = _font(max(14, min(36, height // 18)))
        if language:
            _safe_text(draw, (width - margin, margin), str(language).upper(),
                       lang_font, accent, anchor="ra")

        y = margin + number_size + margin // 2
        if scene.visual_direction.strip():
            direction_font = _font(max(14, min(32, height // 22)))
            direction_lines = _wrap_by_pixels(
                draw, " ".join(scene.visual_direction.split()), direction_font,
                width - 2 * margin,
            )[:2]
            line_h = int(direction_font.size * 1.3) + 4
            for line in direction_lines:
                _safe_text(draw, (margin, y), line, direction_font, accent)
                y += line_h
            y += margin // 2

        # Narration excerpt: short for hi/gu (unshaped scripts), longer for en.
        excerpt_limit = 60 if str(language).lower().startswith(("hi", "gu")) else 220
        narration = " ".join(str(scene.narration).split())[:excerpt_limit]
        body_font = _font(max(16, min(44, height // 16)))
        lines = _wrap_by_pixels(draw, narration, body_font, width - 2 * margin)
        line_h = int(body_font.size * 1.35) + 4
        max_lines = max(0, (height - y - margin) // line_h)
        for line in lines[:max_lines]:
            _safe_text(draw, (margin, y), line, body_font, text_color)
            y += line_h

        img.save(out, format="PNG")
        return out


def bar_chart_png(data: list[tuple[str, float]], out: Path,
                  size: tuple[int, int] = (1280, 720)) -> Path:
    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = size
    palette = _PALETTES[1]
    _top, _bottom, accent, text_color = palette
    img, draw = _new_canvas(size, palette)
    title_font = _font(max(18, min(44, height // 16)))
    label_font = _font(max(12, min(30, height // 24)))
    _safe_text(draw, (max(16, width // 20), max(12, height // 24)), "Bar Chart",
               title_font, text_color)

    margin_x = max(24, width // 12)
    plot_top = max(70, height // 5)
    plot_bottom = height - max(50, height // 6)
    plot_w = width - 2 * margin_x
    plot_h = max(1, plot_bottom - plot_top)
    draw.line([(margin_x, plot_bottom), (width - margin_x, plot_bottom)],
              fill=text_color, width=3)

    if data:
        max_abs = max(abs(float(v)) for _label, v in data) or 1.0
        slot = plot_w / len(data)
        bar_w = max(8.0, slot * 0.6)
        for i, (label, value) in enumerate(data):
            v = float(value)
            bar_h = int(plot_h * abs(v) / max_abs)
            x0 = margin_x + i * slot + (slot - bar_w) / 2
            x1 = x0 + bar_w
            draw.rectangle([x0, plot_bottom - bar_h, x1, plot_bottom], fill=accent)
            value_text = f"{v:g}"
            _safe_text(draw, ((x0 + x1) / 2, plot_bottom - bar_h - 6), value_text,
                       label_font, text_color, anchor="mb")
            label_lines = _wrap_by_pixels(draw, str(label), label_font, slot * 0.95)[:2]
            ly = plot_bottom + 8
            for line in label_lines:
                _safe_text(draw, ((x0 + x1) / 2, ly), line, label_font, text_color,
                           anchor="ma")
                ly += int(label_font.size * 1.25) + 2

    img.save(out_path, format="PNG")
    return out_path


def timeline_png(events: list[tuple[str, str]], out: Path,
                 size: tuple[int, int] = (1280, 720)) -> Path:
    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = size
    palette = _PALETTES[3]
    _top, _bottom, accent, text_color = palette
    img, draw = _new_canvas(size, palette)
    title_font = _font(max(18, min(44, height // 16)))
    label_font = _font(max(12, min(28, height // 26)))
    _safe_text(draw, (max(16, width // 20), max(12, height // 24)), "Timeline",
               title_font, text_color)

    margin_x = max(30, width // 10)
    y_mid = height // 2
    draw.line([(margin_x, y_mid), (width - margin_x, y_mid)], fill=accent, width=4)
    radius = max(8, min(width, height) // 36)

    if not events:
        _safe_text(draw, (width // 2, y_mid - radius * 2), "No events yet",
                   label_font, text_color, anchor="mm")
    for i, (when, what) in enumerate(events):
        if len(events) == 1:
            x = width / 2
        else:
            x = margin_x + (width - 2 * margin_x) * i / (len(events) - 1)
        draw.ellipse([x - radius, y_mid - radius, x + radius, y_mid + radius],
                     fill=accent, outline=text_color, width=2)
        _safe_text(draw, (x, y_mid - radius - 10), str(when), label_font, text_color,
                   anchor="mb")
        lines = _wrap_by_pixels(draw, str(what), label_font,
                                max(60.0, width / max(1, len(events)) * 0.9))[:2]
        ly = y_mid + radius + 10
        for line in lines:
            _safe_text(draw, (x, ly), line, label_font, text_color, anchor="ma")
            ly += int(label_font.size * 1.25) + 2

    img.save(out_path, format="PNG")
    return out_path


__all__ = ["ProceduralVisualProvider", "bar_chart_png", "timeline_png"]
