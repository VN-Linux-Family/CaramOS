#!/usr/bin/python3
"""Wallpaper pictures CaramOS Looks makes from another picture: blurred and/or dimmed (Hình nền: "Làm mờ", "Làm tối"),
and the blurred piece of the wallpaper under a bar (Xfce has no blur: a bar shows that piece to look like glass).

Every picture is made once, with Pillow, and kept in CACHE under a name made from the source file (its path, size and
modification time) and the settings: the next call with the same ones only checks the file is there, without loading
Pillow. Make them when a look is applied, never at login: a warm cache costs one stat.

    processed(path, blur=0, dim=0, size=None) -> the picture to show (path itself when nothing changes it)
    glass(path) -> the picture under the Start menu (the launcher's glass), blurred a little
    region(path, screen_size, rect, blur=0, tint=None, fit="zoom") -> the piece of the screen's wallpaper under rect
    solid(colour) -> a plain picture of that colour ("Màu trơn")
    strip(svg, width, edge) -> a bar's strip as xfce4-panel paints it under the bar, its middle column and ends


Both return None when the source cannot be read or Pillow is missing: the caller keeps the plain picture then.
"""
import hashlib
import os
import pathlib
import tempfile

CACHE = pathlib.Path.home() / ".config/caramos/look/build/wall"
FITS = ("zoom", "scaled", "centered", "stretched", "spanned")


def _source_key(path):
    """(the source's path, its size and modification time): a new picture under the same name is another source."""
    st = os.stat(path)
    return os.path.abspath(path), f"{st.st_size}|{st.st_mtime_ns}"


def _name(kind, source, *params, ext):
    """kind-<path hash>-<file and settings hash>.ext: the pictures made from one path share a prefix
    (_prune_others)."""
    where, version = source
    src = hashlib.sha256(where.encode()).hexdigest()[:12]
    par = hashlib.sha256(repr((version, params)).encode()).hexdigest()[:12]
    return f"{kind}-{src}-{par}.{ext}", f"{kind}-{src}-"


def _save(img, out, fmt):
    """Into out in one rename: a picture half written is never shown."""
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".wall-", dir=out.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            if fmt == "JPEG":
                img.convert("RGB").save(f, fmt, quality=92)
            else:
                img.save(f, fmt)
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _prune_others(prefix, keep):
    """The pictures made from the same source with other settings: only the newest one is kept."""
    for f in CACHE.glob(prefix + "*"):
        if f.name != keep:
            f.unlink(missing_ok=True)


def frame(img, size, fit="zoom"):
    """The picture as the desktop shows it on a screen of size (w, h): zoom fills and crops the middle, scaled fits
    inside on black, centered is real size in the middle, stretched fills without keeping the shape. spanned is zoom
    over the size given (all screens together)."""
    from PIL import Image
    w, h = size
    if fit == "stretched":
        return img.resize((w, h), Image.LANCZOS)
    if fit in ("zoom", "spanned"):
        scale = max(w / img.width, h / img.height)
    elif fit == "scaled":
        scale = min(w / img.width, h / img.height)
    else:  # centered
        scale = 1.0
    if scale != 1.0:
        img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)
    out = Image.new("RGB", (w, h), (0, 0, 0))
    out.paste(img, ((w - img.width) // 2, (h - img.height) // 2))
    return out


def _effects(img, blur, dim, tint=None):
    from PIL import Image, ImageFilter
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    if dim:
        img = Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), max(0, min(100, dim)) / 100)
    if tint:
        r, g, b, a = tint
        layer = Image.new("RGBA", img.size, (r, g, b, a))
        img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    return img


def solid(colour):
    """A plain picture of one colour ("#rrggbb", Hình nền's "Màu trơn"): a small PNG in CACHE, which every way of
    placing a wallpaper fills the screen with. -> its path, None when it cannot be made (no Pillow)."""
    out = CACHE / f"solid-{colour.lstrip('#').lower()}.png"
    if out.is_file():
        return out
    try:
        from PIL import Image
        _save(Image.new("RGB", (64, 36), colour), out, "PNG")
    except (ImportError, OSError, ValueError):
        return None
    return out


def pad_dim(lightness):
    """How dark Launchpad's layer over the blurred wallpaper is (%), by the picture's mean lightness (0-1): 30 on a dark
    or middling picture, up to 55 on a light one, as launchpad.js's dimForLightness."""
    light = max(0.0, min(1.0, (lightness - 0.45) / 0.45))
    return round((0.30 + 0.25 * light) * 100)


def launchpad(path):
    """Launchpad's backdrop on Xfce (xfce4-caramos-plugin's pad-background): the wallpaper path blurred as the release
    set's blur/ copies are (36 px at 720 high) and dimmed as launchpad.js dims them. -> a JPEG in CACHE, None when it
    cannot be made."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            small = im.convert("RGB").resize((16, 16))
        px = list(small.getdata())
    except (ImportError, OSError, ValueError):
        return None
    lightness = sum(0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in px) / len(px) / 255
    return processed(path, blur=36, dim=pad_dim(lightness), height=720, kind="pad")


# The Start menu's glass (owner, 20/12, "Mờ vừa"): blurred enough to calm the picture under the menu's words, not
# so much that its shapes go. The release set's blur/ copies (tools/build.py: 36 px, colours 1.15) are Launchpad's.
GLASS_HEIGHT, GLASS_BLUR = 720, 8


def glass_name(path):
    """glass-<the first 16 hex digits of the SHA-256 of the picture's absolute path>.jpg: the name under which
    launcher.js and xfce4-caramos-plugin's launcher look for the glass of the wallpaper in CACHE
    (~/.config/caramos/look/build/wall), with no list of them anywhere."""
    return f"glass-{hashlib.sha256(os.path.abspath(path).encode()).hexdigest()[:16]}.jpg"


def glass(path):
    """The Start menu's glass of the wallpaper path (owner, 20/12: the wallpaper under the menu, blurred, never what is
    behind it; "Mờ vừa": its shapes still show): GLASS_HEIGHT high, blurred GLASS_BLUR px, in its own colours. Always
    a copy made into CACHE under glass_name(), made again when the picture is newer: on the release set's blur/ copies
    (Launchpad's, 36 px) the menu looked solid. -> its path, None when it cannot be made."""
    path = pathlib.Path(path)
    out = CACHE / glass_name(path)
    try:
        if out.is_file() and out.stat().st_mtime >= path.stat().st_mtime:
            return out
        from PIL import Image
        with Image.open(path) as im:
            img = im.convert("RGB")
        img = img.resize((max(1, round(img.width * GLASS_HEIGHT / img.height)), GLASS_HEIGHT), Image.LANCZOS)
        _save(_effects(img, GLASS_BLUR, 0), out, "JPEG")
    except (ImportError, OSError, ValueError):
        return None
    return out


def processed(path, blur=0, dim=0, size=None, height=None, kind="wall"):
    """The wallpaper path with a Gaussian blur of radius blur (px, at the size made) and dim (0-100 %, towards black);
    size (w, h): made at that size first ("zoom"); height: made that high first, its shape kept (a blurred picture
    needs no 4K, and blurring it is quicker). kind: the name's first word; only the newest picture of a kind is kept
    for a source, so the desktop's ("wall") and Launchpad's ("pad") do not take each other's place. -> a JPEG in CACHE, path itself when nothing changes it, None when it
    cannot be made."""
    if not blur and not dim and not size and not height:
        return pathlib.Path(path)
    try:
        source = _source_key(path)
    except OSError:
        return None
    name, prefix = _name(kind, source, blur, dim, tuple(size) if size else None, *([height] if height else []),
                         ext="jpg")
    out = CACHE / name
    if out.is_file():
        return out
    try:
        from PIL import Image
        with Image.open(path) as im:
            img = im.convert("RGB")
            if size:
                img = frame(img, size)
            elif height and img.height > height:
                img = img.resize((max(1, round(img.width * height / img.height)), height), Image.LANCZOS)
            img = _effects(img, blur, dim)
        _save(img, out, "JPEG")
    except (ImportError, OSError, ValueError):
        return None
    _prune_others(prefix, name)
    return out


def region(path, screen_size, rect, blur=0, tint=None, fit="zoom"):
    """The piece of the wallpaper path under rect (x, y, w, h, in the screen's pixels) as a screen of screen_size
    (w, h) shows it with fit, blurred by blur (px) and covered with tint (r, g, b, alpha 0-255) -> a PNG in CACHE, None
    when it cannot be made."""
    try:
        source = _source_key(path)
    except OSError:
        return None
    x, y, w, h = rect
    name, _prefix = _name("region", source, tuple(screen_size), tuple(rect), blur, tuple(tint) if tint else None, fit,
                          ext="png")
    out = CACHE / name
    if out.is_file():
        return out
    try:
        from PIL import Image
        with Image.open(path) as im:
            screen = frame(im.convert("RGB"), screen_size, fit)
        # Blur a margin around the piece too, so its edges blur with what is next to them, not with black.
        m = int(blur * 3)
        box = (max(0, x - m), max(0, y - m), min(screen.width, x + w + m), min(screen.height, y + h + m))
        piece = _effects(screen.crop(box), blur, 0, tint)
        piece = piece.crop((x - box[0], y - box[1], x - box[0] + w, y - box[1] + h))
        _save(piece, out, "PNG")
    except (ImportError, OSError, ValueError):
        return None
    return out


def _svg_image(svg):
    """The SVG text svg drawn at its own size, as a Pillow RGBA image (GdkPixbuf's SVG loader, librsvg: the drawings
    Cinnamon shows are drawn by the same library). None when it cannot be drawn."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib
        from PIL import Image
    except (ImportError, ValueError):
        return None
    try:
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.write(svg.encode())
        loader.close()
        pb = loader.get_pixbuf()
        if pb is None or not pb.get_has_alpha():
            return None
        return Image.frombuffer("RGBA", (pb.get_width(), pb.get_height()), pb.read_pixel_bytes().get_data(), "raw",
                                "RGBA", pb.get_rowstride(), 1).copy()
    except (GLib.Error, ValueError, TypeError):
        return None


STRIP_END = 480  # px of a strip's end pictures: wider than a plugin at an end of a bar


def strip(svg, width, edge):
    """A bar's strip as xfce4-panel paints it under the whole bar (its background image): the drawing svg (a strip
    cut in nine, as Cinnamon's border-image shows it: as high as the bar, edge px at each end that keep their width)
    stretched to width px, the middle repeated. -> {"full": that picture (without width: the one made last, None
    if none), "column":
    the middle column 1 px wide, "left", "right": its ends, STRIP_END px wide}, PNGs in CACHE, for the plugins in a
    window of their own, which paint the strip under them themselves (engine.xfce_strips); None when the drawing
    cannot be made."""
    name, _prefix = _name("strip", ("strip", svg), edge, ext="png")
    out = {k: CACHE / f"{k}-{name}" for k in ("column", "left", "right")}
    if width:
        out["full"] = CACHE / f"full{int(width)}-{name}"
    if all(f.is_file() for f in out.values()):
        return {"full": out.pop("full", None) or _last_full(name), **out}
    img = _svg_image(svg)
    if img is None:
        return None
    try:
        from PIL import Image
        w, h = img.size
        edge = max(0, min(int(edge), (w - 1) // 2))
        mid = img.crop((w // 2, 0, w // 2 + 1, h))

        def stretched(width):
            pic = Image.new("RGBA", (width, h), (0, 0, 0, 0))
            pic.paste(mid.resize((max(1, width - 2 * edge), h), Image.NEAREST), (edge, 0))
            pic.paste(img.crop((0, 0, edge, h)), (0, 0))
            pic.paste(img.crop((w - edge, 0, w, h)), (width - edge, 0))
            return pic
        _save(mid, out["column"], "PNG")
        end = stretched(2 * STRIP_END)
        _save(end.crop((0, 0, STRIP_END, h)), out["left"], "PNG")
        _save(end.crop((STRIP_END, 0, 2 * STRIP_END, h)), out["right"], "PNG")
        if width:
            _save(stretched(int(width)), out["full"], "PNG")
    except (ImportError, OSError, ValueError):
        return None
    return {"full": out.pop("full", None) or _last_full(name), **out}


def restretch(full, width):
    """The whole strip strip() made (its "full", full<old width>-<name>), made again at width px from that picture
    alone: its ends kept, the column in its middle repeated between them, as strip() lays them out. For a screen that
    has another width now (xfce.strips_to_screen). -> the new picture, full<width>-<name> next to it, or None when it
    cannot be made."""
    full = pathlib.Path(full)
    if not full.name.startswith("full") or "-" not in full.name or not width:
        return None
    out = full.with_name(f"full{int(width)}-{full.name.split('-', 1)[1]}")
    if out.is_file():
        return out
    try:
        from PIL import Image
        with Image.open(full) as opened:
            img = opened.convert("RGBA")
        w, h = img.size
        middle = img.crop((w // 2, 0, w // 2 + 1, h))
        same = middle.tobytes()
        left, right = w // 2, w // 2 + 1  # the middle's columns: [left, right)
        while left > 0 and img.crop((left - 1, 0, left, h)).tobytes() == same:
            left -= 1
        while right < w and img.crop((right, 0, right + 1, h)).tobytes() == same:
            right += 1
        ends = (left, w - right)
        if int(width) <= sum(ends):
            return None
        pic = Image.new("RGBA", (int(width), h), (0, 0, 0, 0))
        pic.paste(middle.resize((int(width) - sum(ends), h), Image.NEAREST), (ends[0], 0))
        pic.paste(img.crop((0, 0, left, h)), (0, 0))
        pic.paste(img.crop((right, 0, w, h)), (int(width) - ends[1], 0))
        _save(pic, out, "PNG")
    except (ImportError, OSError, ValueError):
        return None
    return out


def _last_full(name):
    """The whole strip made last for name, at the width of the screen then (no display now: before the desktop)."""
    made = sorted(CACHE.glob(f"full*-{name}"), key=lambda f: f.stat().st_mtime)
    return made[-1] if made else None


def prune(keep=()):
    """Delete every picture in CACHE but those in keep (paths): for a caller that knows which ones are in use."""
    keep = {pathlib.Path(k).name for k in keep}
    for f in CACHE.glob("*") if CACHE.is_dir() else []:
        if f.is_file() and f.name not in keep:
            f.unlink(missing_ok=True)
