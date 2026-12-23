#!/usr/bin/env python3
"""Make the pictures of the live USB boot menu (live-theme.txt): background.png and the select_*.png band
behind the chosen entry.

The background is 1920x1080: the lotus of the CaramOS wallpaper, drawn in gold on a dark blue-black with a warm
light behind it, and the logo at the top. The theme crops it to fill screens of any shape, so the logo and the
flower stay inside the middle 4:3 part (x 240-1680). Needs only Pillow; the .png files are committed, so ISO
builds do not run this.

usage: python3 make-background.py LOTUS

LOTUS is the drawing of the lotus. 1.7.0 no longer has it in the overlay; take it from the tag v1.5.4:

  git show v1.5.4:config/includes.chroot/usr/share/backgrounds/caramos/elegant-lotus-drawing-stockcake.jpg > lotus.jpg
  python3 assets/grub/make-background.py lotus.jpg

Its source is not confirmed (assets/grub/copyright, background.png).
"""
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
LOGO = REPO / 'assets/Horizontal Lockup/caramost-lockup.png'
W, H = 1920, 1080
ORANGE = (246, 166, 35)


def light(cx, cy, rx, ry, strength, power):
    """A soft elliptic light as a full-size mask, computed at 1/10 size and scaled up, so it has no edges."""
    sw, sh = W // 10, H // 10
    mask = Image.new('L', (sw, sh))
    px = mask.load()
    for y in range(sh):
        for x in range(sw):
            d = math.hypot((x * 10 + 5 - cx) / rx, (y * 10 + 5 - cy) / ry)
            px[x, y] = int(255 * strength * max(0.0, 1.0 - d) ** power)
    return mask.resize((W, H), Image.BICUBIC)


def background(lotus):
    img = Image.new('RGB', (W, H), (11, 13, 18))
    img = Image.composite(Image.new('RGB', (W, H), (52, 30, 14)), img, light(1400, 760, 1250, 900, 1.0, 1.7))
    img = Image.composite(Image.new('RGB', (W, H), (150, 78, 20)), img, light(1430, 800, 560, 430, 0.42, 2.0))

    # The drawing is dark ink on paper: its lines become the mask of a gold layer, the paper drops out.
    drawing = Image.open(lotus).convert('L').crop((0, 120, 1370, 816))
    ink = ImageOps.invert(drawing).point(lambda v: 0 if v < 22 else min(255, int((v - 22) * 2.2)))
    ink = ink.resize((int(ink.width * 0.8), int(ink.height * 0.8)), Image.LANCZOS)
    mask = Image.new('L', (W, H), 0)
    mask.paste(ink, (820, H - ink.height - 10))
    img = Image.composite(Image.new('RGB', (W, H), (240, 176, 84)), img, mask.point(lambda v: int(v * 0.66)))

    # A little grain, so the dark gradient does not show bands once GRUB scales the picture. Seeded, so the
    # script makes the same file every time.
    random.seed(7)
    noise = Image.frombytes('L', (W, H), random.randbytes(W * H))
    img = Image.blend(img, Image.merge("RGB", (noise, noise, noise)), 0.006)

    logo = Image.open(LOGO).convert('RGBA')
    width = 420
    logo = logo.resize((width, round(logo.height * width / logo.width)), Image.LANCZOS)
    out = img.convert('RGBA')
    out.alpha_composite(logo, ((W - width) // 2, 140))
    out.convert('RGB').save(HERE / 'background.png', optimize=True)


def selection():
    # GRUB stretches select_c.png behind the chosen entry and select_w.png down its left edge.
    Image.new('RGBA', (8, 8), ORANGE + (38,)).save(HERE / 'select_c.png', optimize=True)
    Image.new('RGBA', (4, 8), ORANGE + (255,)).save(HERE / 'select_w.png', optimize=True)


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1].startswith('-'):
        sys.exit(__doc__)
    background(Path(sys.argv[1]))
    selection()
