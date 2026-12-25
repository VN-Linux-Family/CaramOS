"""Xfce's lock screen is the login screen (light-locker hands the screen to LightDM's slick-greeter), so Đồng hồ's lock
screen options are the login screen's there, for every account (owner, 21/12: "In lên hình nền khoá"):

- "Đồng hồ trên màn hình khoá": slick-greeter's own clock (show-clock, clock-format in /etc/lightdm/slick-greeter.conf):
  "Ẩn" hides it, "Như đồng hồ trên thanh" gives it the bar's hours and seconds, "Mặc định của máy" leaves slick-greeter's.
- "Lời nhắn trên màn hình khoá": drawn into a copy of the login screen's picture (background), in the place, font and
  size of Cinnamon's lock screen message (cinnamon-screensaver's clock.py and stage.py), on a dark backing as its
  darkened picture gives it there. slick-greeter is not changed.

The account's side (wanted, differs) reads what is set (both files are readable by every account); the root side
(engine.py system greeter, through pkexec) takes a small JSON object on stdin, checks every value, draws the picture
with Pango and writes the three keys. No shell, no path from the account: the picture it draws on is the one
slick-greeter.conf names (or CaramOS's), and the one it writes has a fixed name.
"""
import json
import os
import pathlib
import re

CONF = pathlib.Path("/etc/lightdm/slick-greeter.conf")
GROUP = "Greeter"
STATE_DIR = pathlib.Path("/var/lib/caramos/look")
PICTURE = STATE_DIR / "login-message.png"  # the login screen's picture with the message
STATE = STATE_DIR / "login-message.json"  # what was set, and the picture it was drawn on
CARAMOS_PICTURE = "/usr/share/backgrounds/caramos/default.png"

# The clock formats "Như đồng hồ trên thanh" may give (engine.lock_screen_look's time-format): the only ones taken.
CLOCK_FORMATS = ("%H:%M", "%H:%M:%S", "%-I:%M %p", "%-I:%M:%S %p")
MESSAGE_MAX = 80  # module.json's "max" of lock_message
SIZE_RANGE = (320, 16384)
KEYS = ("show-clock", "clock-format", "message", "width", "height")

# cinnamon-screensaver as CaramOS sets it (org.cinnamon.desktop.screensaver font-time, font-date, font-message), its
# label markup (clock.py) and its layout (stage.py): the clock in the left third, the middle of the screen.
TIME_FONT, DATE_FONT, MESSAGE_FONT = "Be Vietnam Pro 64", "Be Vietnam Pro 24", "Be Vietnam Pro 14"
LABEL_FONT = "Be Vietnam Pro 11"  # the labels' own font: the " " line after the message (clock.py) is in it
LOW_RES_HEIGHT = 1000  # cs-screen-x11.c MONITOR_HEIGHT_THRESHOLD: below it, fonts at 0.66 (clock.py)
MARGIN, PADDING = 6, 6  # clock.py: margin 6, each label packed with 6
MESSAGE_COLOUR = (0xCC / 255, 0xCC / 255, 0xCC / 255)
SHADOW = (0, 0, 0, 0.8)  # cinnamon-screensaver.css .clock text-shadow 1px 1px alpha(black, 0.8)
# slick-greeter (greeter-list.vala): 40 px rows, the box 9 rows wide; other accounts in rows above and below it (up to 4)
GRID, ACCOUNT_ROWS = 40, 4
# Cinnamon's message is light grey on a darkened picture; slick-greeter shows CaramOS's light picture as it is. The
# message gets what it has on Cinnamon under it: a dark round backing, the tone of slick-greeter's own box.
BACKING = (0, 0, 0, 0.5)  # slick-greeter's box on CaramOS's picture: 123 on 244, half black
BACKING_PAD = (6, 12)
BACKING_RADIUS = 8
BACKING_GAP = 8  # between slick-greeter's box (or the last row under it) and the backing


class Invalid(ValueError):
    pass


# ---------------------------------------------------------------- the account's side

def wanted(clock_sel, time_format):
    """What Đồng hồ's picks ask of the login screen: {"show-clock": True/False/None, "clock-format": str/None,
    "message": str}. None: slick-greeter's own. time_format: the bar's (engine.lock_screen_look)."""
    pick = clock_sel.get("lock_clock", "system")
    show = False if pick == "hide" else True if pick == "bar" else None
    fmt = time_format if pick == "bar" else None
    message = clock_sel.get("lock_message") or ""
    # Cinnamon shows no message without its clock (clock.py builds neither when show-clock is off)
    return {"show-clock": show, "clock-format": fmt, "message": "" if pick == "hide" else message}


def read_conf(path=CONF):
    """{key: value} of the [Greeter] group of slick-greeter.conf (strings as written)."""
    out, group = {}, None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return out
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            group = s[1:-1]
        elif group == GROUP and "=" in s and not s.startswith("#"):
            k, v = s.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def read_state(path=STATE):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def now(conf=None, state=None, picture=PICTURE):
    """What the login screen has, in wanted()'s terms: the clock as CaramOS Looks set it (None for slick-greeter's own
    or one set by hand), the message it drew if its picture is still the login screen's."""
    conf = read_conf() if conf is None else conf
    state = read_state() if state is None else state
    show, fmt = None, None
    if state.get("clock"):
        show = {"true": True, "false": False}.get(conf.get("show-clock", "").lower())
        fmt = conf.get("clock-format")
    message = state.get("message", "") if conf.get("background") == str(picture) else ""
    return {"show-clock": show, "clock-format": fmt, "message": message,
            "width": state.get("width"), "height": state.get("height")}


def differs(want, size, conf=None, state=None, picture=PICTURE):
    """Whether the login screen needs the root helper for want at this screen size (width, height)."""
    have = now(conf, state, picture)
    if want["message"] and (have["width"], have["height"]) != tuple(size):
        return True
    return any(want[k] != have[k] for k in ("show-clock", "clock-format", "message"))


def request(want, size):
    """The JSON the root helper reads."""
    return json.dumps({**want, "width": int(size[0]), "height": int(size[1])}, ensure_ascii=False)


# ---------------------------------------------------------------- the root side

def check(raw):
    """The helper's input (bytes) -> the values, or Invalid. Only KEYS; each value of its own type and range."""
    if len(raw) > 4096:
        raise Invalid("too long")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as e:
        raise Invalid("not JSON") from e
    if not isinstance(data, dict) or set(data) != set(KEYS):
        raise Invalid("keys")
    if data["show-clock"] not in (True, False, None):
        raise Invalid("show-clock")
    if data["clock-format"] is not None and data["clock-format"] not in CLOCK_FORMATS:
        raise Invalid("clock-format")
    msg = data["message"]
    if not isinstance(msg, str) or len(msg) > MESSAGE_MAX or re.search(r"[\x00-\x1f\x7f-\x9f  ]", msg):
        raise Invalid("message")
    for k in ("width", "height"):
        v = data[k]
        if not isinstance(v, int) or isinstance(v, bool) or not SIZE_RANGE[0] <= v <= SIZE_RANGE[1]:
            raise Invalid(k)
    data["message"] = msg.strip()
    return data


def write_conf(changes, path=CONF):
    """Set ({key: str}) or take out ({key: None}) keys of the [Greeter] group, the other lines as they are."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    if not any(ln.strip() == f"[{GROUP}]" for ln in lines):
        lines = [f"[{GROUP}]"] + lines
    out, group, done = [], None, set()
    for ln in lines:
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            if group == GROUP:
                out += [f"{k}={v}" for k, v in changes.items() if v is not None and k not in done]
                done |= set(changes)
            group = s[1:-1]
        elif group == GROUP and "=" in s and not s.startswith("#"):
            k = s.split("=", 1)[0].strip()
            if k in changes:
                if changes[k] is not None and k not in done:
                    out.append(f"{k}={changes[k]}")
                done.add(k)
                continue
        out.append(ln)
    if group == GROUP:
        out += [f"{k}={v}" for k, v in changes.items() if v is not None and k not in done]
    text = "\n".join(out) + "\n"
    tmp = path.with_name(f".{path.name}.caramos")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o644)
    tmp.replace(path)


def accounts(passwd="/etc/passwd"):
    """The accounts slick-greeter lists (LightDM: uid 1000 and up, not nobody, a login shell)."""
    n = 0
    try:
        lines = pathlib.Path(passwd).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 1
    for ln in lines:
        f = ln.split(":")
        if len(f) >= 7 and f[2].isdigit() and 1000 <= int(f[2]) < 60000 and f[0] != "nobody" \
                and not f[6].endswith(("/nologin", "/false")):
            n += 1
    return max(n, 1)


def fonts(height):
    """(time, date, message) font descriptions as cinnamon-screensaver has them on a screen this high."""
    from gi.repository import Pango
    out = []
    for name in (TIME_FONT, DATE_FONT, MESSAGE_FONT):
        d = Pango.FontDescription.from_string(name)
        if height < LOW_RES_HEIGHT:
            d.set_size(int(d.get_size() * .66))
        out.append(d)
    return out


def box_bottom(height):
    """The bottom of slick-greeter's login box on a screen this high (greeter-list.vala box_y: whole 40 px rows, the box
    3 rows high in the middle under the 32 px menu bar, drawn 4 px inside them; main-window.vala centres the rows)."""
    off = (height % GRID) // 2
    row = ((height - 2 * off) // GRID - 3) // 2
    return off + row * GRID + 3 * GRID - 4


def layout(ctx, width, height, message, rows_below):
    """Where the message goes on a screen width x height -> (Pango layout of the message, x, y of its top left).
    cinnamon-screensaver's place (cinnamon_place), but its backing clear of slick-greeter's box and of the rows of the
    other accounts it shows under it: on Cinnamon the message is a few pixels under where that box ends."""
    msg, x, y = cinnamon_place(ctx, width, height, message)
    ink = msg.get_pixel_extents()[0]
    lowest = box_bottom(height) + GRID * rows_below + BACKING_GAP  # the backing's top
    return msg, x, max(y, lowest + BACKING_PAD[0] - ink.y)


def cinnamon_place(ctx, width, height, message):
    """Where cinnamon-screensaver puts its message on a screen width x height -> (Pango layout of the message, x, y of
    its top left)."""
    import gi
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo
    tf, df, mf = fonts(height)

    def lay(markup):
        lo = PangoCairo.create_layout(ctx)
        lo.set_font_description(Pango.FontDescription.from_string(LABEL_FONT))
        lo.set_markup(markup, -1)
        return lo
    region_w, region_h = width / 3, height / 3
    clock = lay(f'<b><span font_desc="{tf.to_string()}">00:00</span></b>\n'
                f'<b><span font_desc="{df.to_string()}">Monday, 21</span></b>')  # a line's height is the font's
    # the message label: as many characters wide as clock.py allows (80, 50 on a low screen), within the left third
    metrics = ctx_metrics(ctx, mf)
    wrap = min(region_w - 2 * MARGIN, (50 if height < LOW_RES_HEIGHT else 80) * metrics)
    msg = PangoCairo.create_layout(ctx)
    # clock.py wraps it in <b>, but the font_desc of the span inside sets the weight back to regular
    msg.set_font_description(mf)
    msg.set_width(int(wrap * Pango.SCALE))
    msg.set_wrap(Pango.WrapMode.WORD_CHAR)
    msg.set_alignment(Pango.Alignment.CENTER)
    msg.set_text(message, -1)  # text, never markup: the account wrote it
    space = lay(" ")
    clock_h = clock.get_pixel_size()[1]
    msg_w, msg_h = msg.get_pixel_size()
    label_h = msg_h + space.get_pixel_size()[1]
    clock_w = clock.get_pixel_size()[0]
    widget_h = min(2 * MARGIN + 4 * PADDING + clock_h + label_h, region_h)
    widget_w = min(max(clock_w, msg_w) + 2 * MARGIN, region_w)
    x0 = (region_w - widget_w) / 2  # stage.py: START, in the middle of its third
    y0 = height / 2 - widget_h / 2  # stage.py: CENTER
    top = y0 + MARGIN + 2 * PADDING + clock_h + PADDING
    left = x0 + widget_w / 2 - wrap / 2  # the layout is wrap wide, its lines in the middle
    return msg, int(left), round(top)  # GTK allocates whole pixels, dropping the half


def ctx_metrics(ctx, font):
    """Pango's approximate character width (pixels) of font, as GTK counts max-width-chars."""
    import gi
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo
    pc = PangoCairo.create_context(ctx)
    return pc.get_metrics(font, None).get_approximate_char_width() / Pango.SCALE


def zoom(pixbuf, width, height):
    """The picture as slick-greeter shows it on a screen this size (background.vala: scaled to cover, centred)."""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    w, h = pixbuf.get_width(), pixbuf.get_height()
    if w / h > width / height:
        scale = height / h
        ox, oy = (w * scale - width) / 2, 0
    else:
        scale = width / w
        ox, oy = 0, (h * scale - height) / 2
    out = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, width, height)
    pixbuf.scale(out, 0, 0, width, height, -ox, -oy, scale, scale, GdkPixbuf.InterpType.BILINEAR)
    return out


def draw(base, out, width, height, message, rows_below):
    """The picture base at width x height with the message on it, written to out (PNG)."""
    import io
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    gi.require_version("PangoCairo", "1.0")
    import cairo
    from gi.repository import GdkPixbuf, PangoCairo
    pic = zoom(GdkPixbuf.Pixbuf.new_from_file(str(base)), width, height)
    ok, png = pic.save_to_bufferv("png", [], [])  # to cairo without Gdk (GTK 3 or 4 may be loaded already)
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    ctx = cairo.Context(surface)
    ctx.set_source_surface(cairo.ImageSurface.create_from_png(io.BytesIO(png)), 0, 0)
    ctx.paint()
    PangoCairo.context_set_resolution(PangoCairo.create_context(ctx), 96)
    lo, x, y = layout(ctx, width, height, message, rows_below)
    ink = lo.get_pixel_extents()[0]
    py, px = BACKING_PAD
    bx, by = x + ink.x - px, y + ink.y - py
    bw, bh = ink.width + 2 * px, ink.height + 2 * py
    r = BACKING_RADIUS
    ctx.new_sub_path()
    ctx.arc(bx + bw - r, by + r, r, -1.5708, 0)
    ctx.arc(bx + bw - r, by + bh - r, r, 0, 1.5708)
    ctx.arc(bx + r, by + bh - r, r, 1.5708, 3.1416)
    ctx.arc(bx + r, by + r, r, 3.1416, 4.7124)
    ctx.close_path()
    ctx.set_source_rgba(*BACKING)
    ctx.fill()
    ctx.move_to(x + 1, y + 1)
    ctx.set_source_rgba(*SHADOW)
    PangoCairo.show_layout(ctx, lo)
    ctx.move_to(x, y)
    ctx.set_source_rgb(*MESSAGE_COLOUR)
    PangoCairo.show_layout(ctx, lo)
    tmp = out.with_name(f".{out.name}.tmp")
    surface.write_to_png(str(tmp))
    os.chmod(tmp, 0o644)
    tmp.replace(out)


def base_picture(conf, state, picture=PICTURE):
    """The picture the message goes on: the login screen's own, or the one it had before CaramOS Looks drew on it."""
    bg = conf.get("background")
    if bg == str(picture):
        bg = state.get("base")
    if bg and os.path.isabs(bg) and os.path.isfile(bg):
        return bg
    return CARAMOS_PICTURE if os.path.isfile(CARAMOS_PICTURE) else None


def apply(data, conf_path=CONF, picture=PICTURE, state_path=STATE, passwd="/etc/passwd"):
    """As root: the login screen as data (check()) asks. The clock keys CaramOS Looks wrote go when Đồng hồ is back
    on "Mặc định của máy"; a clock set by hand stays."""
    conf, state = read_conf(conf_path), read_state(state_path)
    changes, new = {}, {}
    if data["show-clock"] is not None or data["clock-format"] is not None:
        changes = {"show-clock": None if data["show-clock"] is None else str(data["show-clock"]).lower(),
                   "clock-format": data["clock-format"]}
        new["clock"] = True
    elif state.get("clock"):
        changes = {"show-clock": None, "clock-format": None}
    ours = conf.get("background") == str(picture)
    if data["message"]:
        base = base_picture(conf, state, picture)
        if base is None:
            raise Invalid("no picture")
        picture.parent.mkdir(parents=True, exist_ok=True)
        picture.parent.chmod(0o755)
        draw(pathlib.Path(base), picture, data["width"], data["height"], data["message"],
             min(ACCOUNT_ROWS, accounts(passwd) - 1))
        changes["background"] = str(picture)
        new.update({"base": base, "message": data["message"], "width": data["width"], "height": data["height"]})
    elif ours:
        changes["background"] = state.get("base") or None
        picture.unlink(missing_ok=True)
    if changes:
        write_conf(changes, conf_path)
    if new:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.parent.chmod(0o755)
        tmp = state_path.with_name(f".{state_path.name}.tmp")
        tmp.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o644)
        tmp.replace(state_path)
    else:
        state_path.unlink(missing_ok=True)
