#!/usr/bin/env python3
"""Frames of the Plymouth theme caramos-khe, "Khế động" (CaramOS Looks' design 7.9): CaramOS's boot logo (the khế on its
orange circle, the word CaramOS below) with its five petals lighting up in turn, clockwise from the top, one turn in
two seconds.

    tools/khe-frames.py [BASE.png [OUT_DIR]] [--check]

BASE.png: the logo frame of the still theme "caramos" (240 x 240, the word CaramOS under the circle), whose word is
kept; by default the one of package caramos-branding (packages/caramos-desktop/payload/caramos-branding). OUT_DIR: by
default usr/share/plymouth/themes/caramos-khe of this package.

Writes throbber-0001.png ... throbber-0060.png (Plymouth's two-step loops the throbber over 2 s and redraws it 30 times
a second, so 60 frames show each one once) and animation-0001.png, the logo still: two-step takes a theme's
throbber-* frames for its end animation, and drops the throbber, when the theme has no animation-* frames. --check
draws every petal lit into OUT_DIR/check-*.png and prints how far it is from BASE.png. Needs Pillow (python3-pil).

Two more files show the same logo before and after Plymouth, so the frames go on without a gap:
  usr/share/caramos-ota/boot-cover.z  the 60 frames on black, 32 bits, blue first, zlib: usr/lib/caramos-ota/boot-cover
                                      shows them from Xorg's start until the desktop is drawn;
  assets/grub/loading.png             the logo in the middle of 1920 x 1080: the USB's GRUB shows it while it reads the
                                      kernel (scripts/boot_config.sh).
"""
import math
import sys
import zlib
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

SIZE = 240
SS = 4  # drawn this many times bigger, then made smaller: smooth edges
ORANGE = (249, 168, 37)
WHITE = (255, 255, 255)
CENTRE = (120.0, 107.5)  # the circle in the current frame: rows 32-183, columns 44-195
UNIT = 76.0 / 147.0  # pixels per unit of CaramOS_only_icon.svg's logo group (circle r 140 + half its 14 stroke)
FRAMES = 60
DIM = 0.42  # how white a petal is when not lit: between the circle's orange (0) and white (1)
REACH = 0.3  # how far (in turns) a petal's light reaches each way: neighbours overlap, so the light moves smoothly
WORD_TOP = 190  # the word CaramOS starts below this row
COLOURS = 128  # frames are saved with a palette (Plymouth's loader expands it, transparency too): a quarter the size


def quad(p0, c, p1, steps=24):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]) for t in (i / steps for i in range(steps + 1))]


# CaramOS_only_icon.svg: a petal is "M 0,0 Q 50,-35 0,-100 -50,-35 0,0" (stroke 5, round) in a group scaled 1.1;
# a seed is "m 0,-50 q 10,20 0,40 -10,-20 0,-40", orange, unscaled. Both turn by 72 degrees.
PETAL = [(x * 1.1, y * 1.1) for x, y in quad((0, 0), (50, -35), (0, -100)) + quad((0, -100), (-50, -35), (0, 0))[1:]]
PETAL_STROKE = 5 * 1.1
SEED = quad((0, -50), (10, -30), (0, -10)) + quad((0, -10), (-10, -30), (0, -50))[1:]


def place(points, turn):
    a = math.radians(72 * turn)
    ca, sa = math.cos(a), math.sin(a)
    return [((CENTRE[0] + (x * ca - y * sa) * UNIT) * SS, (CENTRE[1] + (x * sa + y * ca) * UNIT) * SS) for x, y in points]


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def light(k, t):
    """How lit petal k is at time t (both in turns, petal 0 at the top): a soft bump that comes round once a turn."""
    d = abs((t - k / 5 + 0.5) % 1 - 0.5)
    return math.cos(math.pi / 2 * d / REACH) ** 2 if d < REACH else 0.0


def logo(lit, word):
    """One frame: lit[k] in 0..1 for each petal; word: the frame whose rows from WORD_TOP down are kept."""
    big = Image.new("RGBA", (SIZE * SS, SIZE * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    r = 147 * UNIT * SS
    cx, cy = CENTRE[0] * SS, CENTRE[1] * SS
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ORANGE + (255,))
    for k in range(5):
        colour = mix(ORANGE, WHITE, DIM + (1 - DIM) * lit[k]) + (255,)
        pts = place(PETAL, k)
        d.polygon(pts, fill=colour)
        d.line(pts + [pts[0]], fill=colour, width=round(PETAL_STROKE * UNIT * SS), joint="curve")
        d.polygon(place(SEED, k), fill=ORANGE + (255,))
    out = big.resize((SIZE, SIZE), Image.LANCZOS)
    below = word.crop((0, WORD_TOP, SIZE, SIZE))
    out.paste(below, (0, WORD_TOP))
    return out


def save(im, path):
    im.quantize(colors=COLOURS, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(path, optimize=True)


def on_black(im):
    out = Image.new("RGBA", im.size, (0, 0, 0, 255))
    out.alpha_composite(im.convert("RGBA"))
    return out


def main(argv):
    here = Path(__file__).resolve().parent.parent
    paths = [a for a in argv if not a.startswith("--")]
    base = Image.open(paths[0] if paths else here.parent / "caramos-desktop/payload/caramos-branding/usr/share/plymouth"
                      / "themes/caramos/animation-0001.png").convert("RGBA")
    out = Path(paths[1]) if len(paths) > 1 else here / "usr/share/plymouth/themes/caramos-khe"
    if "--check" in argv:
        full = logo([1.0] * 5, base)
        diff = ImageChops.difference(full, base).convert("L")
        hist = diff.histogram()
        big = sum(hist[24:])
        print(f"pixels off by more than 24: {big} of {SIZE * SIZE}; worst {max(i for i, n in enumerate(hist) if n)}")
        out.mkdir(parents=True, exist_ok=True)
        full.save(out / "check-full.png")
        diff.point(lambda v: min(255, v * 4)).save(out / "check-diff.png")
        return
    out.mkdir(parents=True, exist_ok=True)
    for f in range(FRAMES):
        t = f / FRAMES
        save(logo([light(k, t) for k in range(5)], base), out / f"throbber-{f + 1:04d}.png")
    save(logo([1.0] * 5, base), out / "animation-0001.png")
    if len(paths) < 2:
        cover = b"".join(on_black(Image.open(p)).tobytes("raw", "BGRA") for p in sorted(out.glob("throbber-*.png")))
        (here / "usr/share/caramos-ota/boot-cover.z").write_bytes(zlib.compress(cover, 9))
        # The first frame, as Plymouth starts with it.
        screen = Image.new("RGB", (1920, 1080))
        screen.paste(on_black(Image.open(out / "throbber-0001.png")).convert("RGB"), ((1920 - SIZE) // 2, (1080 - SIZE) // 2))
        screen.save(here.parent.parent / "assets/grub/loading.png", optimize=True)


if __name__ == "__main__":
    main(sys.argv[1:])
