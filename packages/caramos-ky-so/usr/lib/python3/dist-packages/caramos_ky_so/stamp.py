"""The visible part of a signature: a small picture with the signer's name and the time, drawn with Pillow in a font
that has the Vietnamese letters (Be Vietnam Pro on CaramOS, else DejaVu Sans).

pyHanko's own text stamps use a PDF standard font without Vietnamese letters, and its embedded-font path needs
uharfbuzz, which Ubuntu does not package; a picture behind pyHanko's static stamp avoids both. The signature
itself does not depend on the picture: it is only how the field looks on the page."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

FALLBACK_FONTS = (
    "/usr/share/fonts/truetype/be-vietnam-pro/BeVietnamPro-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)
INK = (39, 97, 64, 255)        # DESIGN.md's link green, #276140
WIDTH_PT, HEIGHT_PT = 200, 64  # the field on the page, in points
SCALE = 5                      # pixels per point: sharp when printed


def font_path() -> Optional[str]:
    try:
        found = subprocess.run(["fc-match", "-f", "%{file}", "Be Vietnam Pro:style=Regular"],
                               capture_output=True, text=True, timeout=5).stdout.strip()
        if found and "vietnam" in found.lower() and Path(found).is_file():
            return found
    except (OSError, subprocess.SubprocessError):
        pass
    return next((path for path in FALLBACK_FONTS if Path(path).is_file()), None)


def _font(path: Optional[str], size: int):
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def render(lines: list[str], width_pt: int = WIDTH_PT, height_pt: int = HEIGHT_PT, scale: int = SCALE,
           font_file: Optional[str] = None) -> Image.Image:
    """A transparent picture with a thin frame and the lines, shrunk until they fit."""

    width, height = width_pt * scale, height_pt * scale
    image = Image.new("RGBA", (width, height), (255, 255, 255, 0))
    draw = ImageDraw.Draw(image)
    border = max(1, scale // 2)
    draw.rounded_rectangle((border, border, width - border - 1, height - border - 1), radius=3 * scale,
                           outline=INK, width=border)
    path = font_file if font_file is not None else font_path()
    pad = 6 * scale
    lines = [line for line in lines if line]
    size = 13 * scale
    while size > 4 * scale:
        font = _font(path, size)
        line_height = int(size * 1.3)
        widest = max((draw.textlength(line, font=font) for line in lines), default=0)
        if widest <= width - 2 * pad and line_height * len(lines) <= height - 2 * pad + (line_height - size):
            break
        size -= scale // 2 or 1
    font = _font(path, size)
    line_height = int(size * 1.3)
    top = (height - line_height * len(lines)) // 2
    for number, line in enumerate(lines):
        draw.text((pad, top + number * line_height), line, font=font, fill=INK)
    return image
