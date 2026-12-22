#!/usr/bin/python3
"""Window frames of CaramOS Looks' own (Cửa sổ: "Viền cửa sổ", "Bo góc cửa sổ", "Thanh tiêu đề"), made when a look
is applied, in ~/.local/share/themes (the window managers look for themes there).

- Cinnamon: Muffin draws the frames with the GTK theme's CSS (.ssd decoration, .titlebar.default-decoration), not
  metacity-1 (VM 1.5.4, 16/12: Cinnamon-Delight has no metacity XML; org.cinnamon.desktop.wm.preferences theme changes
  nothing; ~/.config/gtk-3.0/gtk.css is not read for the frames). gtk() makes "<theme>-CaramOS-Looks-<1 or 2>": its
  gtk-3.0 CSS imports the theme's and adds the frame's; the rest are links to the theme's folders. Only server-side
  frames (.ssd) change: an app drawing its own title bar (GTK header bars, libadwaita) stays as it is.
- Xfce: xfwm4 draws pictures. xfwm4() makes "<theme>-CaramOS-Looks-<1 or 2>" with the theme's xfwm4 pictures redrawn
  (paint_xfwm4).

spec: {"width": px (0: the theme's border), "active": "#rrggbb", "inactive": "#rrggbb", "corner": None (the theme's),
0 (square) or px, "titlebar": "on" | "thin", "close": whether the close button fills the title bar's corner (Windows
buttons: rounded with it)}. Both return the theme's name, None when it cannot be made (the look's theme as it is then).
"""
import hashlib
import json
import os
import pathlib
import shutil
import tempfile

THEMES = pathlib.Path.home() / ".local/share/themes"
MARK = "-CaramOS-Looks-"  # <theme>-CaramOS-Looks-1 and -2
STAMP = ".caramos-frame"  # in a frame theme: what it was made from (_stamp)
BASES = (THEMES, pathlib.Path.home() / ".themes", pathlib.Path("/usr/share/themes"))
# A maximized or tiled window has no border nor round corners.
EDGE = (".maximized", ".tiled", ".tiled-left", ".tiled-right", ".tiled-top", ".tiled-bottom")
THIN = 20  # px: the title bar's height, "Thấp" (Cinnamon)
THIN_XFWM4 = 22  # px: the title bar's pictures, "Thấp" (Xfce)


def find(name, part):
    """The folder of the theme name that has part (gtk-3.0, xfwm4), the user's own first; None."""
    for base in BASES:
        if (base / name / part).is_dir():
            return base / name
    return None


def _flat(selector):
    return ", ".join(f".ssd{e} {selector}" for e in EDGE)


def css(spec):
    """The frame's CSS, after the theme's."""
    out = ["/* CaramOS Looks: the window frame */"]
    width, corner = int(spec.get("width") or 0), spec.get("corner")
    if width:
        out += [f".ssd decoration {{ box-shadow: 0 0 0 {width}px {spec['active']}; }}",
                f".ssd decoration:backdrop {{ box-shadow: 0 0 0 {width}px {spec['inactive']}; }}",
                f"{_flat('decoration')}, {_flat('decoration:backdrop')} {{ box-shadow: none; }}"]
    if corner is not None:
        r = f"{int(corner)}px {int(corner)}px 0 0"
        bar = ".titlebar.default-decoration"
        out += [f".ssd decoration, .ssd headerbar{bar}, .ssd {bar} {{ border-radius: {r}; }}",
                f"{_flat('decoration')}, {_flat(bar)} {{ border-radius: 0; }}"]
        if spec.get("close"):
            out += [f".ssd {bar} button.titlebutton.close {{ border-radius: 0 {int(corner)}px 0 0; }}",
                    f"{_flat(bar + ' button.titlebutton.close')} {{ border-radius: 0; }}"]
    if spec.get("titlebar") == "thin":
        bar = ".titlebar.default-decoration"
        out += [f".ssd headerbar{bar}, .ssd {bar}:not(headerbar) {{ min-height: {THIN}px; padding-top: 0; "
                "padding-bottom: 0; }",
                f".ssd {bar} button.titlebutton {{ min-height: {THIN}px; padding-top: 0; padding-bottom: 0; "
                "margin-top: 0; margin-bottom: 0; }"]
    return "\n".join(out) + "\n"


def _stamp(src, spec, kind):
    return hashlib.sha256(json.dumps([str(src), spec, kind], sort_keys=True).encode()).hexdigest()[:16]


def _make(theme, stamp, fill, now):
    """THEMES/<theme>-CaramOS-Looks-<1 or 2> made by fill(folder), in one rename -> its name. One with the same stamp
    is used again; else the slot that is not now (the theme in use): the window manager reads a theme again only when
    its name changes. The name says what it is in Cài đặt > Giao diện, and keeps the theme's (Control Center reads
    "dark" and "Cinnamon-Delight" there)."""
    names = [theme + MARK + n for n in ("1", "2")]
    for name in names:
        try:
            if (THEMES / name / STAMP).read_text(encoding="utf-8") == stamp:
                return name
        except OSError:
            pass
    name = names[1] if now == names[0] else names[0]
    THEMES.mkdir(parents=True, exist_ok=True)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix=".frame-", dir=THEMES))
    try:
        (tmp / "index.theme").write_text(f"[Desktop Entry]\nType=X-GNOME-Metatheme\nName={name}\n"
                                         "Comment=CaramOS Looks\n", encoding="utf-8")
        fill(tmp)
        (tmp / STAMP).write_text(stamp, encoding="utf-8")
        old = THEMES / name
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old)
        os.replace(tmp, old)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return name


def gtk(theme, spec, now=None):
    """The GTK theme with spec's frames (Cinnamon) -> its name; the other frame themes go. now: the GTK theme in
    use."""
    src = find(theme, "gtk-3.0")
    if src is None:
        return None

    def fill(d):
        (d / "gtk-3.0").mkdir()
        for f in ("gtk.css", "gtk-dark.css"):
            if (src / "gtk-3.0" / f).is_file():
                (d / "gtk-3.0" / f).write_text(f'@import url("{(src / "gtk-3.0" / f).as_uri()}");\n' + css(spec),
                                               encoding="utf-8")
        if (src / "gtk-3.0" / "thumbnail.png").is_file():  # its picture in Cài đặt > Giao diện: the theme's
            (d / "gtk-3.0" / "thumbnail.png").symlink_to(src / "gtk-3.0" / "thumbnail.png")
        # gtk-4.0, gtk-2.0, assets...: the theme's own. Not "cinnamon": the desktop's theme keeps its name, and Cài đặt >
        # Giao diện would list the copy among the desktop themes too.
        for part in src.iterdir():
            if part.name not in ("gtk-3.0", "cinnamon", "index.theme") and part.is_dir() and not part.name.startswith("."):
                (d / part.name).symlink_to(part)
    try:
        made = _make(theme, _stamp(src, spec, "gtk"), fill, now)
    except OSError:
        return None
    prune(keep=made)
    return made


def _rgb(color):
    c = color.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _lower(im, height, middle):
    """im height px high: without a band of its middle rows (middle: a title bar's picture, its top and bottom edges
    stay) or as much off its top as off its bottom (a button: its sign stays in the middle)."""
    from PIL import Image
    if im.height <= height:
        return im
    if middle:
        top = height // 2
        out = Image.new("RGBA", (im.width, height))
        out.paste(im.crop((0, 0, im.width, top)), (0, 0))
        out.paste(im.crop((0, im.height - (height - top), im.width, im.height)), (0, top))
        return out
    cut = (im.height - height) // 2
    return im.crop((0, cut, im.width, cut + height))


def _corner(im, radius, width, rgb, left):
    """A title bar's top corner picture with its outer corner square (radius 0) or round (radius px, anti-aliased;
    the picture widened to radius with its inner column) and, width > 0, the border along its outer edges."""
    from PIL import Image
    if radius is not None and im.width < radius:  # wide enough for the round
        wide = Image.new("RGBA", (radius, im.height))
        col = im.crop((im.width - 1, 0, im.width, im.height) if left else (0, 0, 1, im.height))
        for x in range(radius - im.width):
            wide.paste(col, (im.width + x, 0) if left else (x, 0))
        wide.paste(im, (0, 0) if left else (radius - im.width, 0))
        im = wide
    px = im.load()
    w, h = im.size
    inner = (0, 0, 0)
    for y in range(h - 1, -1, -1):
        # The colour a square corner gets where the theme's was see-through: the row's, from the inner side (the
        # row below's for a row see-through all along).
        row = [px[x, y] for x in (range(w - 1, -1, -1) if left else range(w))]
        inner = next((c[:3] for c in row if c[3]), inner)
        for x in range(w):
            ox = x if left else w - 1 - x  # columns from the outer edge
            if radius is None:
                d = min(ox, y) + 0.5
                alpha = px[x, y][3] / 255
            else:
                if ox < radius and y < radius:
                    d = radius - ((radius - ox - 0.5) ** 2 + (radius - y - 0.5) ** 2) ** 0.5
                else:
                    d = min(ox, y) + 0.5
                alpha = max(0.0, min(1.0, d + 0.5)) if radius else 1.0
            colour = px[x, y][:3] if px[x, y][3] else inner
            if width and d < width + 0.5:
                colour = rgb
            px[x, y] = colour + (round(255 * alpha),)
    return im


def paint_xfwm4(d, spec):
    """xfwm4's pictures in d as spec says:
    - "thin": the title bar's pictures and the buttons THIN_XFWM4 px high;
    - "corner": the title bar's top corners square or round (see-through pixels: xfwm4 shapes the frame with them);
      the bottom corners stay square;
    - "width": the side and bottom pictures that wide in the border's colour, the top rows of the title bar and the
      buttons, the outer edge of the top corners too."""
    from PIL import Image
    width, corner = int(spec.get("width") or 0), spec.get("corner")
    thin = spec.get("titlebar") == "thin"
    for xpm in d.glob("*.xpm"):  # the pictures as PNG: xfwm4 reads both
        if not xpm.with_suffix(".png").exists():
            with Image.open(xpm) as im:
                im.convert("RGBA").save(xpm.with_suffix(".png"))
        xpm.unlink()
    title = ["top-left", "top-right"] + [f"title-{n}" for n in range(1, 6)]
    edges = {"left": lambda w, h: (width, h), "right": lambda w, h: (width, h), "bottom": lambda w, h: (w, width),
             "bottom-left": lambda w, h: (width, width), "bottom-right": lambda w, h: (width, width)}
    for f in sorted(d.glob("*.png")):
        part, _, state = f.stem.rpartition("-")
        if state not in ("active", "inactive", "prelight", "pressed") or part in edges:
            continue
        rgb = _rgb(spec["inactive" if state == "inactive" else "active"])
        with Image.open(f) as im:
            im = im.convert("RGBA")
        if thin:
            im = _lower(im, THIN_XFWM4, middle=part in title)
        if part in ("top-left", "top-right"):
            im = _corner(im, corner, width, rgb, part == "top-left")
        elif width:
            px = im.load()
            for x in range(im.width):
                for y in range(min(width, im.height)):
                    if px[x, y][3]:
                        px[x, y] = rgb + (px[x, y][3],)
        im.save(f)
    if width:
        for focus in ("active", "inactive"):
            for part, size in edges.items():
                f = d / f"{part}-{focus}.png"
                if f.is_file():
                    with Image.open(f) as im:
                        w, h = im.size
                    Image.new("RGBA", size(w, h), _rgb(spec[focus]) + (255,)).save(f)


def xfwm4(theme, spec, now=None):
    """The xfwm4 theme with spec's frame (Xfce) -> its name; the other frame themes go. now: the xfwm4 theme in
    use."""
    src = find(theme, "xfwm4")
    if src is None:
        return None

    def fill(d):
        shutil.copytree(src / "xfwm4", d / "xfwm4", symlinks=True)
        paint_xfwm4(d / "xfwm4", spec)
    try:
        made = _make(theme, _stamp(src, spec, "xfwm4"), fill, now)
    except (OSError, ImportError, ValueError):
        return None
    prune(keep=made)
    return made


def is_copy_of(name, want):
    """Whether the GTK theme name is what engine.look_parts() wants: the theme, or with a frame ("<theme>" MARK "*")
    one of its two copies; the theme itself too when no copy can be made of it (no gtk-3.0)."""
    if not want.endswith(MARK + "*"):
        return name == want
    theme = want[:-len(MARK + "*")]
    return name in (theme + MARK + "1", theme + MARK + "2") or (name == theme and find(theme, "gtk-3.0") is None)


def unused(now):
    """Delete the frame themes but the GTK theme in use (now): one picked in Cài đặt > Giao diện over a look's frame
    leaves its copy unused (the look's extension calls this, engine.py frames-unused)."""
    prune(keep=now if now and (THEMES / now / STAMP).is_file() else None)


def prune(keep=None):
    """Delete the frame themes but keep (None: all of them, when the look picks no frame)."""
    if not THEMES.is_dir():
        return
    old = list(THEMES.glob("*-caramos-frame-*"))  # the first names (16/12, before 1.6.0)
    for d in list(THEMES.glob("*" + MARK + "1")) + list(THEMES.glob("*" + MARK + "2")) + old:
        if d.name != keep and d.is_dir() and not d.is_symlink():
            shutil.rmtree(d, ignore_errors=True)
