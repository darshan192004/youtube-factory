"""Generate channel avatar (800x800) + banner (2048x1152) PNGs locally with Pillow.

One-time brand-asset generator for the three language channels. Output goes
to --out (default .tmp-workspace/channel-art/<lang>/); images are temporary
setup assets uploaded to YouTube Studio, never committed to Git.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from PIL import Image, ImageDraw, ImageFont

CHANNELS = {
    "en": {"name": "FactLens Documentaries", "initials": "FL", "top": (11, 42, 74), "bottom": (13, 92, 110), "accent": (94, 234, 212), "tagline": "Evidence-based short documentaries"},
    "hi": {"name": "SachKatha", "initials": "SK", "top": (74, 14, 14), "bottom": (124, 45, 18), "accent": (251, 191, 36), "tagline": "सच कहानियाँ, प्रमाण के साथ", "tag_font": [r"C:\Windows\Fonts\Nirmala.ttc"]},
    "gu": {"name": "TathyaVarta", "initials": "TV", "top": (14, 58, 46), "bottom": (22, 101, 52), "accent": (250, 204, 21), "tagline": "તથ્ય વાર્તાઓ, પુરાવા સાથે", "tag_font": [r"C:\Windows\Fonts\NotoSans-Regular.ttf"]},
}

_FONT_BOLD_CANDIDATES = [r"C:\Windows\Fonts\arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
_FONT_REG_CANDIDATES = [r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    for candidate in _FONT_BOLD_CANDIDATES if bold else _FONT_REG_CANDIDATES:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()  # type: ignore[return-value]


def _gradient(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    height = size[1]
    for y in range(height):
        t = y / max(height - 1, 1)
        color = tuple(int(top[c] + (bottom[c] - top[c]) * t) for c in range(3))
        draw.line([(0, y), (size[0], y)], fill=color)
    return img


def make_avatar(cfg: dict, out: Path) -> Path:
    size = (800, 800)
    img = _gradient(size, cfg["top"], cfg["bottom"])
    draw = ImageDraw.Draw(img, "RGBA")
    cx, cy = 400, 400
    for r, alpha in [(300, 60), (252, 90), (204, 130)]:
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*cfg["accent"], alpha), width=6)
    draw.ellipse([cx - 150, cy - 150, cx + 150, cy + 150], fill=(*cfg["accent"], 235))
    font = _font(150, bold=True)
    draw.text((cx, cy), cfg["initials"], font=font, fill=cfg["top"], anchor="mm")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return out


def make_banner(cfg: dict, out: Path) -> Path:
    size = (2048, 1152)
    img = _gradient(size, cfg["top"], cfg["bottom"])
    draw = ImageDraw.Draw(img, "RGBA")
    for cx, cy, r in [(250, 250, 180), (1850, 850, 260), (1700, 220, 110)]:
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*cfg["accent"], 110), width=5)
    draw.rectangle([0, 860, 2048, 872], fill=(*cfg["accent"], 220))
    name_font = _font(150, bold=True)
    draw.text((1024, 500), cfg["name"], font=name_font, fill=(255, 255, 255), anchor="mm")
    tag_font = _font(54, bold=False)
    for candidate in cfg.get("tag_font", []):
        if Path(candidate).exists():
            tag_font = ImageFont.truetype(candidate, 54)
            break
    draw.text((1024, 640), cfg["tagline"], font=tag_font, fill=(*cfg["accent"], 255), anchor="mm")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=".tmp-workspace/channel-art")
    parser.add_argument("--languages", default="en,hi,gu")
    args = parser.parse_args()
    base = Path(args.out)
    for lang in args.languages.split(","):
        cfg = CHANNELS[lang.strip()]
        avatar = make_avatar(cfg, base / lang / "avatar.png")
        banner = make_banner(cfg, base / lang / "banner.png")
        print(f"{lang}: {avatar} + {banner}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
