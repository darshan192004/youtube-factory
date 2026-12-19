"""Deterministic Pillow thumbnail generation.

Limitation: like the procedural visuals, Pillow without libraqm may not
shape Devanagari/Gujarati correctly; drawing never crashes on such text
(it falls back to ASCII-stripped text).
"""

from __future__ import annotations

import hashlib
import logging
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

_PALETTES: list[tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int],
                      tuple[int, int, int]]] = [
    ((15, 23, 42), (67, 56, 202), (250, 204, 21), (255, 255, 255)),
    ((69, 10, 10), (185, 28, 28), (253, 224, 71), (255, 255, 255)),
    ((6, 78, 59), (5, 150, 105), (254, 240, 138), (255, 255, 255)),
    ((12, 12, 12), (0, 0, 0), (248, 113, 113), (255, 255, 255)),
]

MAX_TITLE_LINES = 3


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=max(8, int(size)))
    except (OSError, TypeError, ValueError):
        return ImageFont.load_default()


def _gradient(size: tuple[int, int], top: tuple[int, int, int],
              bottom: tuple[int, int, int]) -> Image.Image:
    width, height = size
    strip = Image.new("RGB", (1, height))
    strip.putdata([
        tuple(int(a + (b - a) * (y / max(1, height - 1))) for a, b in zip(top, bottom, strict=True))
        for y in range(height)
    ])
    return strip.resize((width, height))


def _safe_text(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str,
               font: ImageFont.ImageFont, fill: tuple[int, int, int]) -> None:
    try:
        draw.text(xy, text, font=font, fill=fill)
        return
    except (OSError, TypeError, ValueError) as exc:
        logger.debug("text draw failed, retrying ASCII-stripped: %s", exc)
    stripped = " ".join("".join(c if ord(c) < 128 else " " for c in text).split())
    if stripped:
        try:
            draw.text(xy, stripped, font=font, fill=fill)
        except (OSError, TypeError, ValueError) as exc:
            logger.debug("ASCII-stripped text draw failed, skipping text: %s", exc)


def _wrap_by_pixels(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont,
                    max_width: float) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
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


def _truncate_lines(draw: ImageDraw.ImageDraw, lines: list[str], font: ImageFont.ImageFont,
                    max_width: float) -> list[str]:
    if len(lines) <= MAX_TITLE_LINES:
        return lines
    kept = lines[:MAX_TITLE_LINES]
    last = kept[-1].rstrip()
    while last and draw.textlength(last + "...", font=font) > max_width:
        last = last[:-1].rstrip()
    kept[-1] = f"{last}..." if last else "..."
    return kept


def make_thumbnail(title: str, language: str, out_png: Path,
                   size: tuple[int, int] = (1280, 720)) -> Path:
    """Render a deterministic high-contrast thumbnail to ``out_png``."""
    out = Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    width, height = size
    if width <= 0 or height <= 0:
        raise ValueError(f"size must be positive, got {size}")

    seed_text = f"{language}:{title}"
    seed = int.from_bytes(hashlib.sha256(seed_text.encode("utf-8")).digest()[:8], "big")
    rng = random.Random(seed)
    top, bottom, accent, text_color = _PALETTES[seed % len(_PALETTES)]

    img = _gradient(size, top, bottom)
    draw = ImageDraw.Draw(img, "RGBA")

    # Focal circle motif on the right-hand side.
    cx, cy = width * 0.74, height * 0.5
    radius = min(width, height) * 0.36
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=accent + (255,))
    inner = radius * 0.62
    draw.ellipse([cx - inner, cy - inner, cx + inner, cy + inner], fill=top + (255,))
    for _ in range(5):
        r = rng.randint(6, max(8, min(width, height) // 22))
        sx = rng.randint(0, width)
        sy = rng.randint(0, height)
        draw.ellipse([sx - r, sy - r, sx + r, sy + r], fill=text_color + (110,))

    clean_title = " ".join(str(title).split()) or "Untitled"
    margin = max(20, width // 16)
    title_max_w = width * 0.60
    font_size = max(24, min(96, height // 9))
    font = _font(font_size)
    lines = _truncate_lines(
        draw, _wrap_by_pixels(draw, clean_title, font, title_max_w), font, title_max_w
    )
    line_h = int(font_size * 1.2) + 6
    total_h = line_h * max(1, len(lines))
    y = max(margin, (height - total_h) // 2)
    shadow = (0, 0, 0)
    offset = max(2, font_size // 18)
    for line in lines:
        _safe_text(draw, (margin + offset, y + offset), line, font, shadow)
        _safe_text(draw, (margin, y), line, font, text_color)
        y += line_h

    img.save(out, format="PNG")
    return out


__all__ = ["make_thumbnail"]
