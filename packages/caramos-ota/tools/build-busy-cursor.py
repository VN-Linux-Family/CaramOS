#!/usr/bin/env python3
"""Generate usr/share/icons/Bibata-Modern-Classic-CaramOS, CaramOS's cursor theme: Bibata Modern Classic with a busy
cursor that turns evenly (ticket H-1269: the busy cursor "vừa quay vừa giật").

Bibata's busy cursors (wait, and left_ptr_watch: the arrow with the small disc) morph: a four-colour pinwheel whose
slices grow, shrink and vanish into the black disc, 54 frames of 40 ms. Nothing is dropped, but it reads as a jerky
spin. Here the four slices keep their size and the pinwheel turns at one speed. Everything else is Bibata's: each
frame starts from Bibata's own first frame at that size (disc, white ring, shadow, arrow, hotspot), the old pinwheel
is painted over in the disc's black, and the four quarters are drawn turned a little further each frame, in Bibata's
colours (its SVGs paint them at 80 % over the black disc), with Bibata's geometry from the source SVGs
(svg/original/wait/wait-01.svg, svg/modern/left_ptr_watch/left_ptr_watch-01.svg). Every size Bibata ships is made,
16 to 96 pixels, so large and HiDPI cursors turn as smoothly.

The theme holds only these two cursors (and the names that point to them); index.theme inherits every other cursor
from Bibata-Modern-Classic, which the ISO installs (config/hooks/live/0100-caramos-setup.hook.chroot).

Usage:
  ./tools/build-busy-cursor.py                  # download the pinned Bibata release (checked against its SHA-256)
  ./tools/build-busy-cursor.py --source DIR     # use an unpacked Bibata-Modern-Classic folder
  ./tools/build-busy-cursor.py --preview DIR    # also write PNG strips and GIFs of the old and new busy cursors

The output is committed; re-run this after changing the frames or the pinned release. Needs python3-cairo
(and python3-pil for --preview).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import math
import shutil
import struct
import sys
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

try:
    import cairo
except ImportError:  # pragma: no cover - build-time tool
    sys.exit("pycairo is required: sudo apt install python3-cairo")

PKG_DIR = Path(__file__).resolve().parents[1]
THEME_NAME = "Bibata-Modern-Classic-CaramOS"
OUTPUT = PKG_DIR / "usr/share/icons" / THEME_NAME
BASE_THEME = "Bibata-Modern-Classic"
BIBATA_VERSION = "2.0.6"
BIBATA_URL = f"https://github.com/ful1e5/Bibata_Cursor/releases/download/v{BIBATA_VERSION}/{BASE_THEME}.tar.xz"
BIBATA_SHA256 = "4cfe5256374d7a465e05d6590dbc10745dc9d362bf955eaa2ac79b4070b0f3aa"

# One turn in 1.2 s: 60 frames of 20 ms, 6 degrees a frame.
FRAMES = 60
DELAY_MS = 20

XCURSOR_MAGIC = b"Xcur"
XCURSOR_IMAGE = 0xFFFD0002
XCURSOR_FILE_VERSION = 0x10000
XCURSOR_IMAGE_VERSION = 1

# Bibata's slice colours (its SVGs: fill-opacity 0.8 over the black disc), starting with the top-left quarter and
# going clockwise: blue, red, yellow, green.
SLICE_COLOURS = ("#32A0DA", "#F05024", "#FCB813", "#7EBA41")
SLICE_OPACITY = 0.8


@dataclass(frozen=True)
class Busy:
    """A busy cursor: its file name, the names that point to it, and its pinwheel in the 256-unit SVG square."""

    name: str
    links: tuple[str, ...]
    centre: tuple[float, float]
    radius: float  # the pinwheel's slices
    disc: float  # the black disc inside the white ring


BUSY = (
    # svg/original/wait/wait-01.svg: disc r 90 (the ring's stroke sits outside it), slices r 72.92.
    Busy("wait", ("watch",), (128.0, 128.0), 72.9166, 90.0),
    # svg/modern/left_ptr_watch/left_ptr_watch-01.svg: circle r 70.5 with a 17-unit stroke, slices r 48.61.
    Busy("left_ptr_watch", ("progress", "half-busy", "00000000000000020006000e7e9ffc3f",
                            "08e8e1c95fe2fc01f976f1e063a24ccd", "3ecb610c1bf2410f44200f48c40d3599"),
         (118.0, 162.0), 48.6111, 62.0),
)


@dataclass
class Image:
    size: int  # the nominal size
    width: int
    height: int
    xhot: int
    yhot: int
    delay: int
    pixels: bytes  # premultiplied ARGB, little endian (B, G, R, A): cairo's ARGB32 on x86


def read_xcursor(data: bytes) -> list[Image]:
    magic, header, _version, count = struct.unpack_from("<4sIII", data, 0)
    if magic != XCURSOR_MAGIC:
        raise ValueError("not an Xcursor file")
    images = []
    for index in range(count):
        kind, _subtype, position = struct.unpack_from("<III", data, header + 12 * index)
        if kind != XCURSOR_IMAGE:
            continue
        _chunk, _kind, size, _ver, width, height, xhot, yhot, delay = struct.unpack_from("<9I", data, position)
        start = position + 36
        images.append(Image(size, width, height, xhot, yhot, delay, data[start:start + width * height * 4]))
    return images


def write_xcursor(images: list[Image]) -> bytes:
    header = 16
    toc = header + 12 * len(images)
    out = bytearray(struct.pack("<4sIII", XCURSOR_MAGIC, header, XCURSOR_FILE_VERSION, len(images)))
    position = toc
    for image in images:
        out += struct.pack("<III", XCURSOR_IMAGE, image.size, position)
        position += 36 + len(image.pixels)
    for image in images:
        out += struct.pack("<9I", 36, XCURSOR_IMAGE, image.size, XCURSOR_IMAGE_VERSION, image.width, image.height,
                           image.xhot, image.yhot, image.delay)
        out += image.pixels
    return bytes(out)


def _rgb(colour: str) -> tuple[float, float, float]:
    return tuple(int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))


def turned_frame(first: Image, busy: Busy, angle: float) -> Image:
    """Bibata's first frame with its pinwheel replaced by the four even quarters turned `angle` radians clockwise."""

    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_ARGB32, first.width)
    if stride != first.width * 4:
        raise ValueError(f"unexpected stride {stride} for width {first.width}")
    buffer = bytearray(first.pixels)
    surface = cairo.ImageSurface.create_for_data(buffer, cairo.FORMAT_ARGB32, first.width, first.height, stride)
    cr = cairo.Context(surface)
    cr.scale(first.width / 256, first.height / 256)
    cx, cy = busy.centre
    # The old pinwheel goes under the disc's black, a little past its edge (half a pixel at this size).
    margin = 0.5 * 256 / first.width
    cr.arc(cx, cy, min(busy.radius + margin, busy.disc), 0, 2 * math.pi)
    cr.set_source_rgb(0, 0, 0)
    cr.fill()
    # The quarters as the SVG paints them, 80 % over black; the first one fills the whole disc, so the edges between
    # quarters blend two colours instead of showing black seams.
    colours = [tuple(SLICE_OPACITY * c for c in _rgb(colour)) for colour in SLICE_COLOURS]
    cr.arc(cx, cy, busy.radius, 0, 2 * math.pi)
    cr.set_source_rgb(*colours[0])
    cr.fill()
    for quarter in range(1, 4):
        # Cairo's angles turn clockwise on screen; the blue quarter starts at the left (pi), the next ones follow.
        start = math.pi + quarter * math.pi / 2 + angle
        cr.move_to(cx, cy)
        cr.arc(cx, cy, busy.radius, start, start + math.pi / 2)
        cr.close_path()
        cr.set_source_rgb(*colours[quarter])
        cr.fill()
    surface.flush()
    return Image(first.size, first.width, first.height, first.xhot, first.yhot, DELAY_MS, bytes(buffer))


def busy_cursor(bibata: bytes, busy: Busy) -> tuple[bytes, list[int]]:
    """The new cursor file, and its sizes."""

    firsts: dict[int, Image] = {}
    for image in read_xcursor(bibata):
        firsts.setdefault(image.size, image)
    images = []
    for size in sorted(firsts):
        for frame in range(FRAMES):
            images.append(turned_frame(firsts[size], busy, 2 * math.pi * frame / FRAMES))
    return write_xcursor(images), sorted(firsts)


def index_theme() -> str:
    return (
        "[Icon Theme]\n"
        f"Name={THEME_NAME}\n"
        "Comment=Bibata Modern Classic with a busy cursor that turns evenly (CaramOS)\n"
        f"Inherits={BASE_THEME}\n"
    )


def readme(sizes: list[int]) -> str:
    return (
        f"# {THEME_NAME}\n\n"
        f"CaramOS's cursor theme: **Bibata Modern Classic** {BIBATA_VERSION} by Abdulkaiz Khatri (ful1e5),\n"
        "https://github.com/ful1e5/Bibata_Cursor, with busy cursors whose four-colour pinwheel turns at one speed\n"
        "instead of morphing.\n\n"
        "- `cursors/wait` and `cursors/left_ptr_watch` are generated by `packages/caramos-ota/tools/build-busy-cursor.py`\n"
        "  from Bibata Modern Classic's own first frame of each busy cursor (disc, ring, shadow, arrow, hotspot) and\n"
        "  Bibata's slice colours and geometry (its source SVGs); only the pinwheel is redrawn.\n"
        f"- {FRAMES} frames of {DELAY_MS} ms, at every size Bibata ships: {', '.join(map(str, sizes))} pixels.\n"
        f"- Every other cursor comes from `{BASE_THEME}` (`Inherits=` in `index.theme`).\n\n"
        "License: GNU General Public License v3.0, as Bibata Cursor (https://github.com/ful1e5/Bibata_Cursor/blob/main/LICENSE).\n"
        f"Copyright: Abdulkaiz Khatri (Bibata Cursor); 2026 Vietnam Linux Family (the even busy cursors).\n"
    )


def build(source: Path) -> None:
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    cursors = OUTPUT / "cursors"
    cursors.mkdir(parents=True)
    sizes: list[int] = []
    for busy in BUSY:
        data, sizes = busy_cursor((source / "cursors" / busy.name).read_bytes(), busy)
        (cursors / busy.name).write_bytes(data)
        for link in busy.links:
            (cursors / link).symlink_to(busy.name)
    (OUTPUT / "index.theme").write_text(index_theme(), encoding="utf-8")
    (OUTPUT / "README.md").write_text(readme(sizes), encoding="utf-8")


def preview(source: Path, folder: Path, size: int = 48, scale: int = 3) -> None:
    """PNG strips and GIFs of Bibata's busy cursors and the new ones, on white, `scale` times larger."""

    from PIL import Image as Picture

    def pictures(path: Path) -> tuple[list[Picture.Image], list[int]]:
        frames = [image for image in read_xcursor(path.read_bytes()) if image.size == size]
        result = []
        for image in frames:
            picture = Picture.frombuffer("RGBA", (image.width, image.height), image.pixels, "raw", "BGRa", 0, 1)
            white = Picture.new("RGBA", picture.size, "white")
            white.alpha_composite(picture)
            result.append(white.convert("RGB").resize((image.width * scale, image.height * scale), Picture.NEAREST))
        return result, [image.delay for image in frames]

    folder.mkdir(parents=True, exist_ok=True)
    for busy in BUSY:
        for label, path in (("bibata", source / "cursors" / busy.name), ("caramos", OUTPUT / "cursors" / busy.name)):
            frames, delays = pictures(path)
            frames[0].save(folder / f"{busy.name}-{label}.gif", save_all=True, append_images=frames[1:],
                           duration=delays, loop=0, disposal=1)
            columns = 18
            width, height = frames[0].size
            strip = Picture.new("RGB", (columns * width, math.ceil(len(frames) / columns) * height), "white")
            for index, frame in enumerate(frames):
                strip.paste(frame, ((index % columns) * width, (index // columns) * height))
            strip.save(folder / f"{busy.name}-{label}.png")


def download(folder: Path) -> Path:
    with urllib.request.urlopen(BIBATA_URL, timeout=60) as response:
        data = response.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != BIBATA_SHA256:
        raise SystemExit(f"{BIBATA_URL}: SHA-256 {digest}, expected {BIBATA_SHA256}")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as archive:
        archive.extractall(folder, filter="data")
    return folder / BASE_THEME


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, help=f"an unpacked {BASE_THEME} folder (default: download it)")
    parser.add_argument("--preview", type=Path, help="write preview strips and GIFs into this folder")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        source = args.source.resolve() if args.source else download(Path(tmp))
        build(source)
        if args.preview:
            preview(source, args.preview)
    print(f"wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
