#!/usr/bin/python3
"""Window frames of CaramOS Looks' own (Cửa sổ: "Viền cửa sổ", "Bo góc cửa sổ", "Thanh tiêu đề"), made when a look
is applied, in ~/.local/share/themes (the window managers look for themes there).

- Cinnamon: Muffin draws the frames with the GTK theme's CSS (.ssd decoration, .titlebar.default-decoration), not
  metacity-1 (VM 1.5.4, 16/12: Cinnamon-Delight has no metacity XML; org.cinnamon.desktop.wm.preferences theme changes
  nothing). gtk() makes "<theme>-caramos-frame-<code>": its gtk-3.0 CSS imports the theme's and adds the frame's; the
  rest are links to the theme's folders. Only server-side frames (.ssd) change: an app drawing its own title bar (GTK
  header bars, libadwaita) stays as it is.
- Xfce: xfwm4 draws pictures. xfwm4() makes "<theme>-caramos-frame-<code>" with the theme's xfwm4 pictures, the side
  and bottom ones in the border's colour.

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
MARK = "-caramos-frame-"
BASES = (THEMES, pathlib.Path.home() / ".themes", pathlib.Path("/usr/share/themes"))
# A maximized or tiled window has no border nor round corners.
EDGE = (".maximized", ".tiled", ".tiled-left", ".tiled-right", ".tiled-top", ".tiled-bottom")
THIN = 20  # px: the title bar's height, "Thấp"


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


def _name(theme, src, spec, kind):
    """<theme>-caramos-frame-<code>: the theme's name first, so "dark" in it still says the mode (Control Center)."""
    code = hashlib.sha256(json.dumps([str(src), spec, kind], sort_keys=True).encode()).hexdigest()[:10]
    return theme + MARK + code


def _make(name, fill):
    """THEMES/name made by fill(folder), in one rename; one already there is used again."""
    out = THEMES / name
    if out.is_dir():
        return name
    THEMES.mkdir(parents=True, exist_ok=True)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix=".frame-", dir=THEMES))
    try:
        (tmp / "index.theme").write_text(f"[Desktop Entry]\nType=X-GNOME-Metatheme\nName={name}\n"
                                         "Comment=CaramOS Looks\n", encoding="utf-8")
        fill(tmp)
        os.replace(tmp, out)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return name


def gtk(theme, spec):
    """The GTK theme with spec's frames (Cinnamon) -> its name; the other frame themes go."""
    src = find(theme, "gtk-3.0")
    if src is None:
        return None
    name = _name(theme, src, spec, "gtk")

    def fill(d):
        (d / "gtk-3.0").mkdir()
        for f in ("gtk.css", "gtk-dark.css"):
            if (src / "gtk-3.0" / f).is_file():
                (d / "gtk-3.0" / f).write_text(f'@import url("{(src / "gtk-3.0" / f).as_uri()}");\n' + css(spec),
                                               encoding="utf-8")
        for part in src.iterdir():  # gtk-4.0, gtk-2.0, cinnamon...: the theme's own
            if part.name not in ("gtk-3.0", "index.theme") and part.is_dir() and not part.name.startswith("."):
                (d / part.name).symlink_to(part)
    try:
        made = _make(name, fill)
    except OSError:
        return None
    prune(keep=made)
    return made


def _rgb(color):
    c = color.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def paint_xfwm4(d, spec):
    """xfwm4's pictures in d: the side and bottom ones spec["width"] px in the border's colour; the title bar's top
    rows and its corners' outer columns too."""
    from PIL import Image
    width = int(spec.get("width") or 0)
    if not width:
        return
    sizes = {"left": lambda w, h: (width, h), "right": lambda w, h: (width, h), "bottom": lambda w, h: (w, width),
             "bottom-left": lambda w, h: (width, width), "bottom-right": lambda w, h: (width, width)}
    sides = {f"{p}-{f}.png" for p in list(sizes) + ["top-left", "top-right"] + [f"title-{n}" for n in range(1, 6)]
             for f in ("active", "inactive")}
    for f in sorted(d.glob("*.png")):  # the buttons: their top rows are the window's top edge too
        state = f.stem.rsplit("-", 1)[-1]
        if f.name in sides or state not in ("active", "inactive", "prelight", "pressed"):
            continue
        rgb = _rgb(spec["inactive" if state == "inactive" else "active"])
        with Image.open(f) as im:
            im = im.convert("RGBA")
        px = im.load()
        for x in range(im.width):
            for y in range(min(width, im.height)):
                if px[x, y][3]:
                    px[x, y] = rgb + (px[x, y][3],)
        im.save(f)
    for focus in ("active", "inactive"):
        rgb = _rgb(spec[focus])
        for part, size in sizes.items():
            f = d / f"{part}-{focus}.png"
            if f.is_file():
                with Image.open(f) as im:
                    w, h = im.size
                Image.new("RGBA", size(w, h), rgb + (255,)).save(f)
        # The title bar's top rows, and the outer columns of its corners: the border goes all around the window.
        tops = [("top-left", lambda w: range(0, min(width, w))), ("top-right", lambda w: range(max(0, w - width), w))]
        tops += [(f"title-{n}", lambda w: range(0)) for n in range(1, 6)]
        for part, cols in tops:
            f = d / f"{part}-{focus}.png"
            if not f.is_file():
                continue
            with Image.open(f) as im:
                im = im.convert("RGBA")
            px = im.load()
            edge = {(x, y) for x in cols(im.width) for y in range(im.height)}
            edge |= {(x, y) for x in range(im.width) for y in range(min(width, im.height))}
            for x, y in edge:
                if px[x, y][3]:  # a round corner's see-through pixels stay see-through
                    px[x, y] = rgb + (px[x, y][3],)
            im.save(f)


def xfwm4(theme, spec):
    """The xfwm4 theme with spec's border (Xfce) -> its name; the other frame themes go."""
    src = find(theme, "xfwm4")
    if src is None:
        return None
    name = _name(theme, src, spec, "xfwm4")

    def fill(d):
        shutil.copytree(src / "xfwm4", d / "xfwm4", symlinks=True)
        paint_xfwm4(d / "xfwm4", spec)
    try:
        made = _make(name, fill)
    except (OSError, ImportError, ValueError):
        return None
    prune(keep=made)
    return made


def prune(keep=None):
    """Delete the frame themes but keep (None: all of them, when the look picks no frame)."""
    if not THEMES.is_dir():
        return
    for d in THEMES.glob("*" + MARK + "*"):
        if d.name != keep and d.is_dir() and not d.is_symlink():
            shutil.rmtree(d, ignore_errors=True)
