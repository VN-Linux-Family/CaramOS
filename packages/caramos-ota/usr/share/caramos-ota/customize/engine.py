#!/usr/bin/python3
"""CaramOS look engine: builds the desktop from modules.

A module is a folder modules/<slot>/<id>/ with a module.json (name, options, layout, hooks) and, if it draws
anything, a style.css template. One module fills each slot (taskbar, topbar, start-button, start-menu,
control-center, today, clock, windows, files, theme, wallpaper). A preset (presets/<id>.json) picks a module for
every slot and sets option values; the user may then change any module or option.

Usage:
  engine.py list                         modules and presets as JSON (for the CaramOS Looks window)
  engine.py preset ID [--use SLOT=ID]... [--set SLOT.KEY=VALUE]... [--dry] [--partial] [--look-pins]
  engine.py active [--dry]               apply ~/.config/caramos/look/active.json
  engine.py apply                        apply the look given as JSON on stdin (as in active.json)
  engine.py undo [--pending] [--quiet]   back to the look before (Hoàn tác); --pending: only when a big change still
                                         waits for "Giữ" (after the window or the session closed first), with a
                                         notification unless --quiet
  engine.py variant light|dark           the look in use in light or dark (Control Center's dark mode); exit 5 when
                                         CaramOS's own look is in use
  engine.py set SLOT.KEY=VALUE           one option of the look in use (Control Center's taskbar Centre/Left); exit 5
                                         for CaramOS's own look, 6 when the part in use has no such option or value
  engine.py first-login                  before the desktop starts (CaramOS's Xsession hook): a new account's first
                                         login gets CaramOS's look in dark at once, offline; "Bạn quen dùng máy nào?"
                                         still opens once with it picked
  engine.py refresh                      make the applet copies and stylesheets again after an update (no setting
                                         changes, but for those refresh() names; CaramOS runs it at login, before
                                         Cinnamon starts)
  engine.py css ID                       print the stylesheet a preset makes
  engine.py export FILE                  save the look in use as a .caramos-look file
  engine.py system set [--lock]          as root: the look on stdin (as in a .caramos-look file) for every account of
                                         the computer, its sets installed for all; --lock: back at every login.
                                         Exit 7 without root, 8 for a look that cannot be used
  engine.py system clear                 as root: no look for every account any more (each keeps the one it has)
  engine.py system sets                  as root: the sets installed for every account again, those with a new
                                         release (CaramOS's daily check); prints each one. Exit 3 when the release
                                         cannot be had, 7 without root
  engine.py system boot khe|still       as root: the boot screen, Khế động or Khế tĩnh (update-initramfs, up to a
                                         minute). Exit 7 without root, 9 when it stays as it was
  engine.py system greeter               as root, Xfce: the login screen's clock and the lock screen message drawn on
                                         its picture (greeter.py), from a JSON object on stdin. Exit 7 without root,
                                         8 when a value is not one it takes
  engine.py system login                at login, once Cinnamon or Xfce is up: the look for every account, if this
                                         account has not had it yet, or it is locked and something was changed
  engine.py daily-photo                  the look again when it shows "Việt Nam mỗi ngày" and the day's new photo
                                         needs other text on the top bar or the desktop (caramos-daily-wallpaper)
  engine.py repair                       the bars of the look in use again when they are broken (no bar, no Start
                                         button or no window list), with a notice that can undo it (the extension
                                         runs it when Cinnamon starts and sees one of these)
  engine.py repair-undo                  back to the bars from before the last repair; no repair until the next look
  engine.py frames-unused                deletes the window frame themes but the GTK theme in use (the extension
                                         runs it when the GTK theme changes: picked in Cài đặt > Giao diện)
  engine.py session                      Xfce, at the start of a session: undo --pending, else repair (what the
                                         extension does on Cinnamon)

Templates: @NAME@ is an option (lower case), a theme colour (TEXT, HOVER, ...), a module colour from "vars", or
ASSETS / THEMEDIR / VARIANT. @{ expr }@ is a small expression (numbers, strings, + - * / // %, comparisons,
and/or/not, x if c else y, rgba(hex, alpha), min, max, round, int). Lines /*@if expr@*/, /*@else@*/, /*@end@*/
keep or drop the lines between them.
"""
import json
import os
import pathlib
import re
import subprocess
import sys

sys.dont_write_bytecode = True  # `system` runs as root: usr/bin/caramos-ota says why
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import words  # noqa: E402
from words import tr  # noqa: E402
MODULES = HERE / "modules"
PRESETS = HERE / "presets"
HOME = pathlib.Path.home()
CONF = HOME / ".config/caramos/look"
ACTIVE = CONF / "active.json"
DOWNLOAD_FAILED = 3  # exit code: a set the look needs could not be downloaded; stderr says why, in Vietnamese
NOTHING_TO_UNDO = 4  # exit code of undo
NOT_A_LOOK = 5  # exit code of variant and set: CaramOS's own look is in use
NO_SUCH_OPTION = 6  # exit code of set: the part in use has no such option, or not that value
MISSING_FILE = 7  # exit code: a file of CaramOS Looks itself is not there (a copy without it); stderr names it
HISTORY = CONF / "history"  # the looks in use before the last ones (newest last), for Hoàn tác
HISTORY_KEEP = 10
# A big change waiting for "Giữ": {"engine": this file, "since": time}. CaramOS Looks writes it when it asks, and takes it
# away on Giữ or Quay lại. Left behind (the window or the session closed first), it makes the next opening of
# CaramOS Looks, or the extension at the next login, go back (undo --pending).
PENDING = CONF / "pending"
PENDING_WAIT = 20  # seconds: the 15 s question, and a little more, before anything else goes back for it
LOCK = CONF / "lock"
# A new account's first login: "Bạn quen dùng máy nào?" (firstrun.py). CaramOS puts it in /etc/skel.
FIRST_RUN = CONF / "first-run"
# The mark from CaramOS's update for accounts made before 1.6.0, still on the old look: the chooser invites them to the
# new CaramOS look and keeps the look they have on the screen until they pick one (firstrun.first_pick).
INVITE = "invite"


# The look first_login() put on a new account before its desktop started (its preset id): "Bạn quen dùng máy nào?" opens
# once over it, with it picked, instead of taking it for a look the person chose.
FIRST_LOOK = CONF / "first-look"
FIRST_LOOK_PRESET = "caramos-dark"  # CaramOS's look since 1.6.0, in dark as ChromeOS (owner, 15/12)


def invited():
    """Whether the first-run mark is an update's invitation (INVITE), not a new account's."""
    try:
        return FIRST_RUN.read_text(encoding="utf-8").strip() == INVITE
    except OSError:
        return False
# While a look is set at the first login (firstrun.py, or system_login), its process id is in there: the first-login
# windows of the App Center and Driver Check wait, so there is one window at a time.
OPEN_MARK = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "caramos-look-first-run"
# A computer lab (design 7.18): a look for every account, set as root (engine.py system set), as in a .caramos-look
# file. With the lock it comes back at every login. SYSTEM_DONE: what the login step applied to this account.
SYSTEM_DIR = pathlib.Path("/etc/caramos/look")
SYSTEM_LOOK = SYSTEM_DIR / "system.json"
SYSTEM_LOCK = SYSTEM_DIR / "lock"
SYSTEM_DONE = CONF / "system"
NOT_ROOT = 7  # exit code of system set, clear and boot
BAD_LOOK = 8  # exit code of system set: the look cannot be used (stderr says why, in Vietnamese)
# Mọi tài khoản's "Màn khởi động" (design 7.9): CaramOS's Plymouth themes, "khe" (Khế động, caramos-ota from 1.6.0) and
# "still" (Khế tĩnh, made by the ISO's hook 0900-caramos-plymouth).
PLYMOUTH = pathlib.Path("/usr/share/plymouth/themes")
BOOT_SCREENS = {"khe": "caramos-khe/caramos-khe.plymouth", "still": "caramos/caramos.plymouth"}
NO_CARAMOS_XFCE = 10  # exit code: a session without CaramOS's own parts of that desktop, nothing changed (beside())
BOOT_FAILED = 9  # exit code of system boot: the boot screen stays as it was (stderr says why, in Vietnamese)
ENGINE_MARK = CONF / "engine"  # where this engine is, for the extension (it repairs broken bars)
APPLYING = CONF / "applying"  # the pid of a run() under way: the extension leaves the bars alone meanwhile
REPAIRED = CONF / "repaired.json"  # the bars before the last repair, for its Hoàn tác
REPAIR_OFF = CONF / "repair-off"  # no repair until the next look: Hoàn tác of one, or a repair that did not help
NOTICE_WAIT = 600  # seconds the repair notice waits for Hoàn tác (motion.NOTICE_WAIT: a notice kept for good)
SPIN = CONF / "start-spin"  # the Start logo turns on hover (the extension reads it)
# "Ứng dụng trên thanh" off (gap doc 13.1): the look has no window list, so a bar without one is not broken (broken(),
# xfce.bars_broken() and the extension read it).
NO_TASKS = CONF / "no-tasks"
# "Nút Start: Ẩn": the extension hides the Start applet's button; the applet stays, so Super still opens its menu.
START_HIDDEN = CONF / "start-hidden"
# "Thẻ nhỏ báo thông báo mới" (status notify_summary) on Cinnamon: the extension shows its card while this is there, with
# the words and whether the look is dark (notify_summary()).
NOTIFY_SUMMARY = CONF / "notify-summary"
# "Ẩn thanh tiêu đề khi phóng to" (topbar max_titleless) on Cinnamon: while this is there, the extension takes the title
# bar from maximised windows and the top bar's app name shows their buttons (max_titleless()).
TITLELESS = CONF / "titleless"
CARAMOS_LOGO = "/usr/share/pixmaps/caramos-logo.png"  # CaramOS's own Start logo: a khế too, it turns as well
OWN_LOGO = HOME / ".local/share/caramos/look"  # logo-custom-<hash>.png: the person's own Start logo (Ảnh của bạn)
OWN_LOGO_MAX = 1 << 20  # bytes of the picture they pick (design 7.9)
# In the order they go back: the bars after their heights, as in apply.set_bars().
PANEL_KEYS = ("enabled-applets", "panels-height", "panels-autohide", "panels-enabled")
# What the login step compares when the look is locked: changed in Cinnamon's own settings, it comes back.
SYSTEM_KEYS = (("org.cinnamon", "enabled-applets"), ("org.cinnamon", "panels-enabled"),
               ("org.cinnamon.desktop.interface", "gtk-theme"), ("org.cinnamon.desktop.interface", "icon-theme"),
               ("org.cinnamon.desktop.interface", "cursor-theme"), ("org.cinnamon.theme", "name"),
               ("org.cinnamon.desktop.background", "picture-uri"))
STYLES = pathlib.Path("/usr/share/cinnamon/styles.d")  # Cinnamon's styles; CaramOS's own look is "CaramOS"
# The look of a desktop no look has touched yet: the user's own settings, kept in orig.json (apply.caramos()).
# CaramOS's look before 1.6.0, "CaramOS cổ điển": the desktop's own settings (restore). Records of older engines
# call it "caramos", the id of the new CaramOS look now (classic() reads them right).
CLASSIC = "caramos-classic"
OWN = {"schema": 1, "preset": CLASSIC, "restore": True, "variant": "light", "modules": {}}
LOOK_KEYS = ("preset", "restore", "variant", "modules", "pins")
CSS_OUT = CONF / "cinnamon.css"
BUILD = CONF / "build"
EXT_UUID = "caramos-look@caramos"
EXT_SRC = HERE / "extension" / EXT_UUID
EXT_DST = HOME / ".local/share/cinnamon/extensions" / EXT_UUID
EXT_SYS = pathlib.Path("/usr/share/cinnamon/extensions") / EXT_UUID  # where caramos-ota installs it, for everyone
SLOTS = ["windows", "fonts", "icons", "cursor", "wallpaper", "taskbar", "topbar", "start-button", "start-menu",
         "control-center", "today", "clock", "files", "status"]

# Panel items and the applet (uuid, instance) behind each. Layouts in module.json name items, never applets.
ITEMS = {
    "start": ("Cinnamenu@json", 0),
    "tasks": ("grouped-window-list@cinnamon.org", 1),
    "tray": ("systray@cinnamon.org", 2),
    "notifications": ("notifications@cinnamon.org", 5),
    "clock": ("calendar@cinnamon.org", 7),
    "help": ("caramos-help@caramos", 8),
    "show-desktop": ("cornerbar@cinnamon.org", 9),
    "printers": ("caramos-printers@caramos", 10),
    "control-center": ("caramos-control-center@caramos", 24),  # CaramOS has it as 0, the Start menu's id
    "appname": ("caramos-appname@caramos", 20),
    "separator": ("separator@cinnamon.org", 21),
    "launchers": ("panel-launchers@cinnamon.org", 22),
    "today": ("caramos-today@caramos", 23),
    "workspaces": ("workspace-switcher@cinnamon.org", 25),
}
# What every look has (the tests check every combination of parts): a bar with the Start button and the window list.
# Without one of them the desktop is broken, not changed by hand.
ESSENTIAL = (ITEMS["start"][0], ITEMS["tasks"][0])
SHADOWS = {"soft": ([30, -1, 0, 12, 110], [20, -1, 0, 8, 60]), "medium": ([24, -1, 0, 8, 90], [16, -1, 0, 4, 50])}
# Owner 19/12 ("làm như macOS"): white names with a dark shadow over any picture, as macOS draws them; a picked one in a
# rounded box of the accent colour. Both tones keep their key: wallpaper_tone still picks one, they read the same.
# On the pale pictures of the light looks one soft shadow left the letters hard to read (1.7.0's test): a tight dark edge
# on every side of them, twice as one is too thin, then the shadow. The same text on Xfce (XFCE_LABEL_COLOURS).
LABEL_SHADOW = ("0 0 2px rgba(0, 0, 0, 0.9), 0 0 2px rgba(0, 0, 0, 0.9), 0 0 3px rgba(0, 0, 0, 0.7), "
                "0 1px 3px rgba(0, 0, 0, 0.9), 0 0 6px rgba(0, 0, 0, 0.55)")
MACOS_LABELS = (".nemo-desktop.nemo-canvas-item {\n  color: #ffffff;\n"
                f"  text-shadow: {LABEL_SHADOW};\n}}\n"
                ".nemo-desktop.nemo-canvas-item:selected {\n  background-color: @theme_selected_bg_color;\n"
                "  color: #ffffff;\n  text-shadow: none;\n  border-radius: 6px;\n}\n")
DESKTOP_LABELS = {"light": MACOS_LABELS, "dark": MACOS_LABELS}
# Mean relative luminance of the wallpaper's left third, where the desktop's icons sit: below it the labels are white.
# Light wallpapers measure 0.5-0.8 there and dark ones 0.01-0.11.
LABELS_DARK_BELOW = 0.25


def wallpaper_tone(path):
    """'dark' or 'light' for the desktop labels on this picture, or None when it cannot be read (the variant decides)."""
    import apply
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib
    except (ImportError, ValueError):
        return None  # no GdkPixbuf: the variant decides
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 96, 54, False)
    except GLib.Error:
        return None
    px, stride, n = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()
    lums = [apply.luminance(px[y * stride + x * n:y * stride + x * n + 3]) for y in range(pb.get_height()) for x in range(32)]
    return "dark" if sum(lums) / len(lums) < LABELS_DARK_BELOW else "light"


# Mean relative luminance of the picture's top band, under the top bar, below which the bar's text is white: MacTahoe's
# day picture measures 0.40 there (white, as macOS draws it), CaramOS's light pictures 0.68-0.95, the dark ones 0.01-0.03.
TOP_DARK_BELOW = 0.55


def wallpaper_top_tone(path):
    """'dark' or 'light' for the top bar's text over this picture's top band (the top 3.5 %, as tall as the bar on a
    screen of 1080), or None when it cannot be read."""
    import apply
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib
    except (ImportError, ValueError):
        return None
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 96, 54, False)
    except GLib.Error:
        return None
    px, stride, n = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()
    lums = [apply.luminance(px[y * stride + x * n:y * stride + x * n + 3]) for y in range(2) for x in range(96)]
    return "dark" if sum(lums) / len(lums) < TOP_DARK_BELOW else "light"


# A top bar this see-through or more shows the picture through it (white_on_see_through).
SEE_THROUGH_FROM = 60


def white_on_see_through(mods, sel, variant, top=None):
    """Owner (18/12): "ở macOS lúc nào tụi nó cũng là icon màu trắng hết". The see-through strip of the macOS top bar
    has white words and icons in light mode too (the dark mode's text colour), with a soft shadow under them for a
    light picture (menubar/style.css); a bar mostly opaque, the islands (light pills) or text coloured by hand keep
    their own. No dark film behind them: owner (18/12, real machine), "vẫn có nét mờ mờ" at 100; a bar left all
    see-through is all see-through.
    top: the picture's top band (wallpaper_top_tone). Owner (18/12): as macOS, the text is white or black by the
    picture under it, in either mode; unknown, white in light mode as before. -> a new selection (sel untouched)."""
    tone = top
    top = sel.get("topbar", {})
    m = mods.get("topbar", {}).get(top.get("use"))
    if (variant == "dark" and tone is None) or not m or top.get("style", "strip") != "strip" or \
            top.get("transparency", 0) < SEE_THROUGH_FROM:
        return sel
    default = next((o["default"] for o in m.get("options", []) if o["key"] == "fg"), None)
    # either mode's own text colour is no colour by hand: a look saved in light mode keeps the light one as a value
    if not isinstance(default, dict) or top.get("fg") not in (default.get(variant) if tone is None else
                                                              default.values()):
        return sel
    return {**sel, "topbar": {**top, "fg": default["light" if tone == "light" else "dark"]}}


# A picture of the user's own, picked with "Ảnh khác…" on the Hình nền page: kept as its path, read where it is (as
# System Settings > Backgrounds does), never put in a look file (export_look, read_look_json).
OWN_PICTURE = (".jpg", ".jpeg", ".png")


def own_picture(value):
    """Whether value is the path of a picture of the user's own that is there."""
    p = pathlib.Path(str(value))
    return p.is_absolute() and p.suffix.lower() in OWN_PICTURE and p.is_file()


def picture_gone(look):
    """The picture of the user's own ("Ảnh khác…") that a look record (active.json) has for the wallpaper, when it is
    not there any more (deleted, moved, or on a USB drive that is out); None otherwise. clean() puts the look's own
    wallpaper in its place, so CaramOS Looks shows that one, and Áp dụng sets it."""
    if not isinstance(look, dict) or look.get("restore"):
        return None
    wp = (look.get("modules") or {}).get("wallpaper")
    f = str(wp.get("file") or "") if isinstance(wp, dict) else ""
    return pathlib.Path(f) if f.startswith("/") and not own_picture(f) else None


def without_gone_picture(look):
    """look, with its preset's wallpaper part in place of a picture of the user's own that is gone (picture_gone()):
    clean() alone would give the wallpaper module's first picture, not the look's."""
    if picture_gone(look) is None:
        return look
    look = json.loads(json.dumps(look))
    try:
        own = load_preset(look.get("preset") or "")["modules"].get("wallpaper")
    except (OSError, ValueError, KeyError, TypeError):
        own = None  # a look from a file, with no preset of this computer
    if own:
        look["modules"]["wallpaper"] = own
    else:
        look["modules"].pop("wallpaper")
    return look


# CaramOS's own wallpapers (Cinnamon's folder and the Xfce edition's): Control Center shows Indigo Night in dark mode
# where the account has Sage Mist, and Sage Mist in light where it has Indigo Night.
OWN_WALLPAPER_DIRS = ("/usr/share/backgrounds/caramos", "/usr/share/backgrounds/CaramOS")
OWN_WALLPAPER_KEY = "org.cinnamon.desktop.background picture-uri"  # in apply.save_orig()'s "gs"
XFCE_BACKDROPS = "/usr/share/backgrounds/xfce/"
LOOKS_WALLPAPERS = "Hình nền giao diện"  # apply.WALLS: the folder of the looks' pictures
OWN_DAY = ("03-sage-mist-2k.jpg", "default.png")
OWN_NIGHT = "02-indigo-night-2k.jpg"

# Owner (17/12): the Hình nền page lacked the system's pictures, "mất 5 hình của caramos, mất bộ hình nền việt nam mỗi
# ngày". CaramOS's own five, as System Settings > Backgrounds shows them, each with its tone, light or dark: the page's
# light picture offers the light ones, its dark one the dark ones (Terracotta Cutout is mid-grey, in light).
OS_WALLPAPERS = (("01-paper-dawn-2k.jpg", "light"), ("02-indigo-night-2k.jpg", "dark"), ("03-sage-mist-2k.jpg", "light"),
                 ("04-terracotta-cutout-2k.jpg", "light"), ("05-glass-aurora-2k.jpg", "dark"))
# "Việt Nam mỗi ngày" (caramos-daily-wallpaper): a photo of Vietnam a day, saved in this folder, named from the day
# ("2026-12-17 Tên ảnh (Ảnh: …).jpg"). The look keeps DAILY and shows the newest photo there each time it is applied;
# the daily service changes a wallpaper of that folder to each new day's photo by itself.
DAILY = "daily"
DAILY_DIR = HOME / ".local/share/caramos/wallpapers" / "Việt Nam mỗi ngày"


def os_wallpapers():
    """[(path, tone)] of CaramOS's own pictures that are on this computer."""
    out = []
    for name, tone in OS_WALLPAPERS:
        path = next((pathlib.Path(d) / name for d in OWN_WALLPAPER_DIRS if (pathlib.Path(d) / name).is_file()), None)
        if path:
            out.append((path, tone))
    return out


def daily_picture():
    """The newest photo of "Việt Nam mỗi ngày", None before the first one came."""
    try:
        photos = sorted(f for f in DAILY_DIR.iterdir() if f.suffix.lower() in OWN_PICTURE and not f.name.startswith("."))
    except OSError:
        return None
    return photos[-1] if photos else None


def picture_tone(value):
    """"light", "dark" or None (both) for a picture of the Hình nền page: the looks' own by their names ("Sóng sáng",
    "Sóng tối"), CaramOS's own by OS_WALLPAPERS."""
    stem = pathlib.Path(str(value)).stem
    if "/" not in str(value):
        if stem.startswith("Hoa khế to"):  # big flowers on a white ground, with no tone in their names
            return "light"
        return "light" if stem.endswith(" sáng") else "dark" if stem.endswith(" tối") else None
    return next((tone for name, tone in OS_WALLPAPERS if pathlib.Path(value).name == name), None)


def own_wallpaper_in(path, dark):
    """CaramOS's own wallpaper in light or dark as Control Center swaps it; any other picture as it is."""
    if path is None or str(path.parent) not in OWN_WALLPAPER_DIRS:
        return path
    other = path.parent / OWN_NIGHT if dark and path.name in OWN_DAY else \
        path.parent / OWN_DAY[0] if not dark and path.name == OWN_NIGHT else None
    return other if other and other.exists() else path


# "Màu trơn" (Hình nền): a wallpaper of one colour, kept as "solid:#rrggbb" in the look (a .caramos-look carries it).
SOLID = re.compile(r"solid:#[0-9a-f]{6}")
# The colours offered (the chooser's tiles, named there); "Màu khác…" picks any other.
SOLIDS = ["solid:#2f4a3a", "solid:#1f2a38", "solid:#2b2b2b", "solid:#d9dee2", "solid:#e9e4d8"]


def solid_colour(value):
    """"#rrggbb" of a "Màu trơn" value, None for a picture."""
    return value[len("solid:"):] if isinstance(value, str) and SOLID.fullmatch(value) else None


def for_mode(sel, variant):
    """sel with "Ảnh khi dùng chế độ tối" (Hình nền) in place of the picture in dark mode: the rest of the look reads
    sel["wallpaper"]["file"] only. A picture of the user's own that is gone counts as none. "Màu trơn": the plain
    picture of that colour (wallimg.solid), as a picture of the user's own; CaramOS's own when it cannot be made."""
    wp = sel.get("wallpaper") or {}
    dark = str(wp.get("dark_file") or "")
    if not (variant != "dark" or not dark or (dark.startswith("/") and not own_picture(dark))):
        sel = {**sel, "wallpaper": {**wp, "file": dark}}
    if sel.get("wallpaper", {}).get("file") == DAILY:  # today's photo; CaramOS's own before the first one came
        photo = daily_picture()
        sel = {**sel, "wallpaper": {**sel["wallpaper"], "file": str(photo) if photo else "caramos"}}
    own = str(sel.get("wallpaper", {}).get("file") or "")
    if own and not own.startswith("/") and ":" not in own and own != "caramos":
        import apply
        walls = apply.wallpapers() / apply.WALLS
        # a picture newer than the wallpapers downloaded (the macOS looks' "Sóng xanh"): CaramOS's own until the set
        # comes again, not an empty desktop
        if walls.is_dir() and not (walls / own).is_file():
            sel = {**sel, "wallpaper": {**sel["wallpaper"], "file": "caramos"}}
    colour = solid_colour(sel.get("wallpaper", {}).get("file"))
    if colour:
        import wallimg
        made = wallimg.solid(colour)
        # Owner (17/12): "Làm mờ", "Làm tối", "Đổi ảnh", "Cách đặt ảnh" are for a picture: greyed out with "Màu
        # trơn" (applies_not_all), and so left out here, also when set before it was picked (a centred 64 px
        # picture, or the next picture of the folder of made colours, is not what was asked for).
        sel = {**sel, "wallpaper": {**sel["wallpaper"], "file": str(made) if made else "caramos", "blur": "none", "dim": 0,
                                    "slideshow": "off", "fit": "system"}}
    return sel


def wallpaper_path(sel, orig, variant=None):
    """The picture the look puts on the desktop: one of the looks' wallpapers, or the user's own (the one from
    before the first look, "caramos", or one picked with "Ảnh khác…"). With a variant, CaramOS's own wallpaper is
    the one of that mode (own_wallpaper_in), for the desktop labels' tone."""
    import apply
    wp = sel["wallpaper"]["file"]
    if wp.startswith("/"):
        return pathlib.Path(wp)
    if wp != "caramos":
        return apply.wallpapers() / apply.WALLS / wp
    if "gs" not in orig:  # Xfce: the first monitor's picture from before the first look
        import xfce
        own = xfce.shown_first(orig.get("wallpapers", {}))
        path = pathlib.Path(own) if own else None
        return own_wallpaper_in(path, variant == "dark") if variant else path
    uri = orig["gs"]["org.cinnamon.desktop.background picture-uri"].strip("'")
    path = pathlib.Path(uri[len("file://"):]) if uri.startswith("file://") else None
    return own_wallpaper_in(path, variant == "dark") if variant else path


def own_half_uri(sel, orig, pic):
    """On Cinnamon, the URI of CaramOS's own wallpaper in the look's half (pic: wallpaper_path() with the variant)
    when it is not the one from before the first look: Sage Mist and Indigo Night. Control Center swaps them only
    when the colour scheme changes, so a look applied again in the same half put back the light one from before
    (the dark look on Sage Mist, its white desktop labels on a pale picture). None: the picture from before, as it
    is (a picture of the user's own, or CaramOS's own one already in this half)."""
    if sel["wallpaper"]["file"] != "caramos" or not pic or pic == wallpaper_path(sel, orig):
        return None
    return pic.as_uri()


# ---------------------------------------------------------------- modules and presets

def load_modules():
    mods = {}
    for f in sorted(MODULES.glob("*/*/module.json")):
        m = json.loads(f.read_text(encoding="utf-8"))
        m["dir"] = f.parent
        mods.setdefault(m["slot"], {})[m["id"]] = m
    return mods


def load_preset(pid):
    return json.loads((PRESETS / f"{pid}.json").read_text(encoding="utf-8"))


def by_variant(value, variant):
    return value[variant] if isinstance(value, dict) and set(value) == {"light", "dark"} else value


# The five colours a bar's colour option ("swatches": true) offers besides the look's own (design 7.6), as (pale,
# deep). A bar whose own colour is light in a variant gets the pale ones: the theme writes dark text and icons on it;
# a dark one (the Unity bar, every bar in dark mode) the deep ones. Both of a pair are the same colour, so dark mode
# keeps the colour picked (with_variant).
SWATCHES = {"green": ("#dcebe0", "#1f3a2b"), "caramel": ("#f5e4cf", "#47301d"), "blue": ("#dde7f3", "#1c2a3c"),
            "rose": ("#f3dfe4", "#3c2028"), "stone": ("#e9e7e1", "#2d2c29")}
# A text colour option ("swatches": "text"): white or near black, besides "auto" (dark or light, whichever reads on
# the bar's colour).
TEXT_SWATCHES = {"white": "#ffffff", "black": "#1b1b1b"}
# A mark's colour ("swatches": "marks"): bright, the same in light and dark (CaramOS's orange first).
MARK_SWATCHES = {"orange": "#f9a825", "leaf": "#3fae6a", "sky": "#3d8fe0", "pink": "#e5577b", "white": "#ffffff"}
# The value of a colour option with "auto": the look picks it (from the light or dark half, the bar's colour, the
# theme). Such an option names its tone (pale or deep) in "tone", as its default does not.
AUTO = "auto"
# A block's colour "none" (it draws no background of its own) and corners "pill" (round at the ends: as high as it is).
NONE = "none"
PILL = "pill"


def css_rgba(colour):
    """(r, g, b, a) of "#rrggbb", "rgb(…)" or "rgba(…)"."""
    c = colour.strip()
    if c.startswith("#"):
        return (*(int(c[i:i + 2], 16) for i in (1, 3, 5)), 1.0)
    parts = [float(p) for p in c[c.index("(") + 1:c.rindex(")")].split(",")]
    return (*parts[:3], parts[3] if len(parts) > 3 else 1.0)


def over_colour(top, under):
    """rgba() of a colour laid over another, as the screen shows them: Xfce's panel draws the bar's line beside the
    bar, over the wallpaper, where Cinnamon lays it over the bar (taskbar/blocks/gtk.css)."""
    (r1, g1, b1, a1), (r2, g2, b2, a2) = css_rgba(top), css_rgba(under)
    a = a1 + a2 * (1 - a1)
    if not a:
        return "rgba(0, 0, 0, 0)"
    r, g, b = (round((c1 * a1 + c2 * a2 * (1 - a1)) / a) for c1, c2 in ((r1, r2), (g1, g2), (b1, b2)))
    return f"rgba({r}, {g}, {b}, {round(a, 3):g})"


def light_colour(hexcolour):
    """Whether dark text reads on a colour: its relative luminance (sRGB) is 0.18 or more."""
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(hexcolour[i:i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b >= 0.18


def swatches(o, variant):
    """{name: #rrggbb} a colour option offers in a variant: pale or deep as the look's own colour there."""
    if o.get("type") != "color" or not o.get("swatches"):
        return {}
    if o["swatches"] == "text":
        return dict(TEXT_SWATCHES)
    if o["swatches"] == "marks":
        return dict(MARK_SWATCHES)
    tone = 0 if light_colour(by_variant(o.get("tone", o["default"]), variant)) else 1
    return {name: pair[tone] for name, pair in SWATCHES.items()}


# What GLib.DateTime.format (Cinnamon's clock, xfce4-caramos-plugin's) takes: a conversion it does not know, or a "%" at
# the end, makes it give nothing, and the clock would be blank. "Cách hiện tự đặt" (Đồng hồ) is checked against this.
STRFTIME = re.compile(r"(?:[^%\x00-\x1f\x7f]|%[-_0^#]?[OE]?[aAbBcCdeFgGhHIjklmMnpPrRsStTuVwxXyYzZ%]|%:{1,3}z)*")


def strftime_ok(text):
    """True for a clock format GLib takes: known conversions only, no control character."""
    return isinstance(text, str) and STRFTIME.fullmatch(text) is not None


def clock_format(c):
    """The format of the look's "Cách hiện" (Đồng hồ): "Tự đặt" is its "Cách hiện tự đặt"."""
    return c.get("custom") or "%H:%M" if c["format"] == "custom" else c["format"]


def takes(m, key, value, variant="light"):
    """Whether module m has the option key and takes value as it is (clean() keeps it): what a style picked instead
    of another keeps of what was set (CaramOS Looks, _pick_module)."""
    o = next((x for x in m.get("options", []) if x["key"] == key), None)
    return o is not None and clean(o, value, variant) == value


def carried(mods, slot, before, mid, variant="light"):
    """What a part's style picked instead of another keeps of its options (CaramOS Looks, _pick_module): those set
    away from the old style's default, that the new one has too and takes as they are. A value at the old default
    (active.json holds every option) is the old style's, not the person's: the Bảng ứng dụng's 5 columns would give
    Launchpad 5 columns instead of its own 7."""
    old = mods[slot].get(before.get("use"), {})
    # the old defaults as they were: one that follows another option ("default_by": 1 column for a list) with it
    drivers = {k for o in old.get("options", []) for k in o.get("default_by", {}) if k in before}
    was = resolve(mods, {slot: {"use": old["id"], **{k: before[k] for k in drivers}}}, variant)[slot] if old else {}
    if drivers:
        was |= {k: resolve(mods, {slot: {"use": old["id"]}}, variant)[slot][k] for k in drivers}
    return {k: v for k, v in before.items()
            if k != "use" and (k not in was or v != was[k]) and takes(mods[slot][mid], k, v, variant)}


def clean(o, value, variant):
    """The option's value, or its default when the value is missing or out of place."""
    default = by_variant(o["default"], variant)
    value = by_variant(value, variant)  # a value of its own in each half (a look made from an old style: Dock's 64/52 %)
    if value is None:
        return default
    t = o["type"]
    try:
        if t == "int" and o.get("pill") and value == PILL:
            return PILL  # "Tròn hẳn": a block's corners as round as it is high
        if t == "int":
            v = int(value)
            v = max(o.get("min", v), min(o.get("max", v), v))
            return v
        if t == "switch":
            return value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")
        if t == "choice":
            # "was": what a choice was before (the launcher's "Mở gần đây" was a switch: true is "show" now)
            value = next((c["value"] for c in o["choices"] if any(value is w or (type(value) is type(w) and value == w)
                                                                  for w in c.get("was", ()))), value)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = json.dumps(value)  # --set cursor.size=48: the choices are words ("48"), the command line a number
            # "retired": values no longer offered that a look saved before still keeps (Ubuntu Sans, Phông chữ)
            return value if value in [c["value"] for c in o["choices"]] + o.get("retired", []) else default
        if t == "color":
            if value == AUTO and o.get("auto"):
                return AUTO
            if value == NONE and o.get("none"):
                return NONE  # "Không nền": a block that draws nothing of its own (the Dock's Start and tray)
            return value if re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)) else default
        if t == "file":
            v = str(value)
            if v == "":  # "Như ảnh trên": the picture of the option before it
                return v if o.get("same") else default
            if v.startswith("solid:"):  # "Màu trơn"
                return v.lower() if SOLID.fullmatch(v.lower()) else default
            if "/" not in v:
                return v
            return v if own_picture(v) else default
        if t == "image":
            value = next((c["value"] for c in o["choices"] if value in c.get("was", ())), value)
            return value if value in [c["value"] for c in o["choices"]] else default
        if t == "text":  # one line, at most "max" long; "check": "strftime" a clock format GLib takes
            v = str(value).strip()
            if not v and o.get("empty"):  # "empty": nothing is a value of its own (Lời nhắn: none)
                return ""
            if not v or len(v) > o.get("max", 80) or any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in v):
                return default
            return v if o.get("check") != "strftime" or strftime_ok(v) else default
        if t == "set":  # the choices switched on, in their order; a list only
            if not isinstance(value, list):
                return default
            return [c["value"] for c in o["choices"] if c["value"] in value]
    except (TypeError, ValueError):
        pass
    return default


OFF = "off"  # a part switched off: what it had (resolve)


def switched(mods):
    """The one style of a part shown as a switch, on or off ("none" and one other: the top bar, Hôm nay); None."""
    others = [mid for mid in mods if mid != "none"]
    return others[0] if "none" in mods and len(others) == 1 else None


def replaced(mods, slot, mid):
    """(module, values) that took the place of a part's module no longer there ("replaces": the Start button's "Như
    CaramOS" is the logo choice "Như CaramOS" of the one module since 17/12); None."""
    return next(((x["id"], vals) for x in mods.get(slot, {}).values() for was, vals in x.get("replaces", {}).items()
                 if was == mid), None)


def moved(mods, slot):
    """{option: the part it moved to} of a part's modules ("moved": the fonts of Cửa sổ went to Phông chữ, 17/12)."""
    return {k: to for m in mods.get(slot, {}).values() for k, to in m.get("moved", {}).items()}


def migrate(mods, chosen):
    """chosen (a look's parts as an older CaramOS Looks saved them) with every option that moved to another part
    ("moved") in that part: a look saved with Cửa sổ's "Phông chữ" keeps its font on the page Phông chữ. A value the
    new part already has wins; the same dict when nothing moved."""
    if not isinstance(chosen, dict) or not any(isinstance(want, dict) and (
            set(want) & set(moved(mods, slot)) or replaced(mods, slot, want.get("use"))) for slot, want in chosen.items()):
        return chosen
    out = {slot: dict(want) if isinstance(want, dict) else want for slot, want in chosen.items()}
    for slot, want in chosen.items():
        if not isinstance(want, dict):
            continue
        took = replaced(mods, slot, want.get("use"))
        if took:
            out[slot] = {**took[1], **out[slot], "use": took[0]}
        for key, to in moved(mods, slot).items():
            if key in want:
                value = out[slot].pop(key)
                if not isinstance(out.get(to), dict):
                    out[to] = {}
                part = out[to]
                part.setdefault("use", next(iter(mods[to])))
                part.setdefault(key, value)
    return out


def resolve(mods, chosen, variant):
    """chosen: {slot: {"use": id, key: value}} -> the same with every slot filled and every option cleaned. A taskbar
    of a style before the blocks comes out in blocks (blocks_look)."""
    clock = chosen.get("clock") if isinstance(chosen, dict) and isinstance(chosen.get("clock"), dict) else {}
    tb = chosen.get("taskbar") if isinstance(chosen, dict) and isinstance(chosen.get("taskbar"), dict) else {}
    if "taskbar" in mods and tb.get("use") not in mods["taskbar"]:  # none named: the first style, in blocks as well
        chosen = {**chosen, "taskbar": {**tb, "use": next(iter(mods["taskbar"]))}}
    chosen = blocks_look(mods, migrate(mods, chosen))
    out = {}
    for slot in SLOTS:
        want = dict(chosen.get(slot, {}))
        mid = want.pop("use", None)
        if mid not in mods.get(slot, {}):
            mid = next(iter(mods[slot]))
        m = mods[slot][mid]
        # "was": an option that took the place of others, from their values in a look saved before it (the Windows
        # bar's "Khoảng cách tới biểu tượng" from its old "Chiều cao" and icons).
        for o in m.get("options", []):
            if o.get("was") and o["key"] not in want:
                env = {p["key"]: p.get("default") for p in m.get("options", [])} | want
                try:
                    want[o["key"]] = int(Expr(env).eval(o["was"]))
                except Exception:
                    pass
        out[slot] = {"use": mid, **{o["key"]: clean(o, want.get(o["key"]), variant) for o in m.get("options", [])}}
        for o in m.get("options", []):  # "default_by": {option: {value: default}}, a default that follows another
            if o.get("default_by") and o["key"] not in want:
                by = {k: v[out[slot][k]] for k, v in o["default_by"].items() if out[slot].get(k) in v}
                if by:
                    out[slot][o["key"]] = clean({**o, "default": next(iter(by.values()))}, None, variant)
        # Owner (17/12): a part switched off ("Không có": the top bar, Hôm nay) keeps what was set in "off" (active.json
        # keeps it), back as it was when switched on again. A look without it ({"use": "none"}) as before.
        off = want.get(OFF)
        if mid == "none" and isinstance(off, dict) and off.get("use") in mods[slot] and off["use"] != "none":
            out[slot][OFF] = resolve(mods, {slot: off}, variant)[slot]
    # Owner (17/12): one "Ngày âm lịch" (Đồng hồ) for the bar. "Ngày" (the date pill) with it is "date-lunar", as
    # every look and xfce4-caramos-plugin (it reads active.json) had it; a look saved with "date-lunar" and no "lunar"
    # (from before) has it on, whatever its Hôm nay said.
    c = out.get("clock", {})
    if c.get("format") == "date":
        if clock.get("format") == "date-lunar" and "lunar" not in clock:
            c["lunar"] = True
        c["format"] = "date-lunar" if c.get("lunar", True) else "date"
    # Cinnamon has one panel an edge: a taskbar on top ("Vị trí") takes the top bar's place. The top bar it took waits
    # in the top bar's "under" (active.json keeps it), back with the taskbar at the bottom.
    under = (chosen.get("topbar") or {}).get("under")
    under = under if isinstance(under, dict) and under.get("use") in mods["topbar"] and under["use"] != "none" else None
    if out["taskbar"].get("position") == "top" and "none" in mods["topbar"]:
        if out["topbar"]["use"] != "none":
            under = out["topbar"]
        elif under:
            under = resolve(mods, {"topbar": under}, variant)["topbar"]
        if under:
            out["topbar"] = {**resolve(mods, {"topbar": {"use": "none"}}, variant)["topbar"], "under": under}
    elif under and out["topbar"]["use"] == "none":
        out["topbar"] = resolve(mods, {"topbar": under}, variant)["topbar"]
    return out


# ---------------------------------------------------------------- templates

class Expr:
    # auto(option, fallback): a colour option's value, or the fallback while it is "auto".
    FUNCS = {"min": min, "max": max, "round": round, "int": int, "light": light_colour, "over": over_colour,
             "auto": lambda value, fallback: fallback if value == AUTO else value}

    def __init__(self, env):
        self.env = env

    @staticmethod
    def rgba(hexcolor, alpha):
        h = hexcolor.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        return f"rgba({r}, {g}, {b}, {round(float(alpha), 3):g})"

    def eval(self, text):
        global ast
        import ast  # here: the login step (session) draws nothing and must start fast
        return self._ev(ast.parse(text.strip(), mode="eval").body)

    def _ev(self, n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, str, bool)):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in self.env:
                return self.env[n.id]
            raise NameError(n.id)
        if isinstance(n, ast.BinOp):
            a, b = self._ev(n.left), self._ev(n.right)
            ops = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b,
                   ast.FloorDiv: lambda: a // b, ast.Mod: lambda: a % b}
            return ops[type(n.op)]()
        if isinstance(n, ast.UnaryOp):
            v = self._ev(n.operand)
            return {ast.USub: lambda: -v, ast.Not: lambda: not v, ast.UAdd: lambda: v}[type(n.op)]()
        if isinstance(n, ast.BoolOp):
            vals = [self._ev(v) for v in n.values]
            return all(vals) if isinstance(n.op, ast.And) else any(vals)
        if isinstance(n, ast.Compare):
            left = self._ev(n.left)
            for op, right in zip(n.ops, n.comparators):
                r = self._ev(right)
                ok = {ast.Eq: left == r, ast.NotEq: left != r, ast.Lt: left < r, ast.LtE: left <= r,
                      ast.Gt: left > r, ast.GtE: left >= r}[type(op)]
                if not ok:
                    return False
                left = r
            return True
        if isinstance(n, ast.IfExp):
            return self._ev(n.body) if self._ev(n.test) else self._ev(n.orelse)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            args = [self._ev(a) for a in n.args]
            if n.func.id == "rgba":
                return self.rgba(*args)
            if n.func.id in self.FUNCS:
                return self.FUNCS[n.func.id](*args)
        raise ValueError(f"not allowed in a template: {ast.dump(n)[:80]}")


def fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def render(text, env, where):
    ex = Expr(env)
    out, keep = [], [True]
    for line in text.splitlines(keepends=True):
        s = line.strip()
        m = re.fullmatch(r"/\*@if (.+)@\*/", s)
        if m:
            keep.append(keep[-1] and bool(ex.eval(m.group(1))))
            continue
        if s == "/*@else@*/":
            outer = keep[-2]
            keep[-1] = outer and not keep[-1]
            continue
        if s == "/*@end@*/":
            keep.pop()
            continue
        if keep[-1]:
            out.append(line)
    text = "".join(out)
    text = re.sub(r"@\{(.+?)\}@", lambda m: fmt(ex.eval(m.group(1))), text)

    def name(m):
        if m.group(1) not in env:
            raise KeyError(f"{where}: no value for @{m.group(1)}@")
        return fmt(env[m.group(1)])
    return re.sub(r"@([A-Za-z_][A-Za-z0-9_]*)@", name, text)


# ---------------------------------------------------------------- compose

# Cinnamon's St weighs the rules of two stylesheets by their selectors and, on a tie, takes the one it loaded first:
# the theme. The look's stylesheet comes last (the extension loads it on top of the theme), so a rule that named its
# element as the theme does (.dialog, .menu) did nothing. The extension puts SCOPE on Main.uiGroup, under which
# Cinnamon draws everything it styles (bars, menus, dialogs, OSDs, the windows' group), and every selector of the
# modules starts with it: one class more than the theme's own rule.
SCOPE = "caramos-look"


def over_theme(css):
    """css with every selector under .SCOPE. Comments stay; a selector list must not hold one."""
    def scoped(m):
        lead = m.group(1)[:len(m.group(1)) - len(m.group(1).lstrip())]
        sels = [s.strip() for s in m.group(1).split(",")]
        if not all(sels):
            raise ValueError(f"an empty selector in {m.group(1)!r}")
        return lead + ",\n".join(f".{SCOPE} {s}" for s in sels) + " {"
    parts = re.split(r"(/\*.*?\*/)", css, flags=re.S)
    return "".join(p if p.startswith("/*") else re.sub(r"([^{}]+)\{", scoped, p) for p in parts)


def theme_dir(name):
    for base in (HOME / ".local/share/themes", HOME / ".themes", pathlib.Path("/usr/share/themes")):
        if (base / name / "cinnamon").is_dir():
            return base / name / "cinnamon"
    return pathlib.Path("/usr/share/themes") / name / "cinnamon"


# The folder of each module's drawings, as compose() last named it: compose_xfce() uses the same.
ASSETS_NOW = {}


def build_assets(slot, m, env, build=True, zones=()):
    """A module's drawings (its *.in templates, rendered, and its other files) in a folder of BUILD named after what
    they hold: Cinnamon keeps a picture it has shown by its file name, even after the file changed, so new drawings
    need a new name. The module's older folders go. -> the folder. zones: [(zone, its env)] for the drawings a module
    makes once for each zone ("per_zone": the taskbar in blocks' island-left.svg...)."""
    import apply
    import hashlib
    files = {}
    per_zone = m.get("per_zone", [])
    for name in per_zone:
        stem = name.removesuffix(".svg.in")
        for zone, zenv in zones:
            files[f"{stem}-{zone}.svg"] = render((m["dir"] / name).read_text(encoding="utf-8"), zenv,
                                                f"{slot}/{m['id']}/{name}").encode()
    for f in sorted(m["dir"].iterdir()):
        if f.name in ("module.json", "style.css", "gtk.css", "xfce.css", *per_zone, m.get("block_css", "")) \
                or not f.is_file():
            continue
        if f.suffix == ".in":
            files[f.stem] = render(f.read_text(encoding="utf-8"), env, f"{slot}/{m['id']}/{f.name}").encode()
        else:
            files[f.name] = f.read_bytes()
    digest = hashlib.sha256(b"".join(n.encode() + b"\0" + b + b"\0" for n, b in files.items())).hexdigest()[:12]
    assets = BUILD / f"{slot}-{m['id']}-{digest}"
    ASSETS_NOW[(slot, m["id"])] = assets
    if build:
        for old in BUILD.glob(f"{slot}-{m['id']}*") if BUILD.is_dir() else ():
            if old != assets and old.name in (f"{slot}-{m['id']}", f"{slot}-{m['id']}-{old.name[-12:]}"):
                apply.remove_tree(old)
        if not assets.is_dir():
            tmp = assets.with_name(assets.name + ".tmp")
            if tmp.exists():
                apply.remove_tree(tmp)
            tmp.mkdir(parents=True)
            for name, data in files.items():
                (tmp / name).write_bytes(data)
            tmp.rename(assets)
    return assets


# CaramOS's own Cinnamon themes (windows/caramos): they draw the three islands of "Ba cụm CaramOS" (caramos-ota migration
# 20260803120000); the islands' sheet draws them only over another look's theme.
OWN_THEMES = ("Cinnamon-Delight", "Cinnamon-Delight-Dark")


# A part switched off whose CSS stays in the look's theme (compose): owner (18/12, real machine), Hôm nay on or off
# made the bar jump, as its lines came and went and Cinnamon loaded the whole theme again. They only style its own
# applet, which is then not there.
CSS_WHEN_OFF = {"today": "today"}


def compose(mods, sel, variant, build=True, labels=None):
    """-> (css, gtk_css, layout pieces and settings) for apply.apply(). labels: 'light' or 'dark' desktop labels
    (dark ones on a light wallpaper); by default those of the variant."""
    import apply
    theme = mods["windows"][sel["windows"]["use"]]
    palette = theme["palette"][variant]
    tset = theme["set"][variant]
    css_parts, gtk_parts = [], [DESKTOP_LABELS[labels or variant]]
    # What a bar really holds, once the top bar took its items (Start, the tray, the clock): owner (17/12), the
    # Hyprland-like islands with the top bar on drew the clock's island in the middle with no clock in it, one empty
    # pill across the screen. CENTER_CLOCK: the clock is in the bar's middle; RIGHT_EMPTY: nothing at its right but
    # the show-desktop corner.
    held = {m["slot"]: lay for _side, m, _o, lay in bars(mods, sel)}
    for slot in SLOTS:
        m = mods[slot][CSS_WHEN_OFF.get(slot, sel[slot]["use"]) if sel[slot]["use"] == "none" else sel[slot]["use"]]
        if "css" not in m and "gtk" not in m:
            continue
        lay = held.get(slot, {})
        # OWN_THEME: CaramOS's own Cinnamon theme, which draws "Ba cụm CaramOS"'s islands itself.
        env = {"VARIANT": variant, "THEMEDIR": str(theme_dir(tset["theme"])), "OWN_THEME": tset["theme"] in OWN_THEMES,
               # CC_ICONS: xfce4-caramos-plugin draws the Control Center's icons at each layout's size (cc-icons-1)
               "CC_ICONS": "cc-icons-1" in plugin_features(),
               "CENTER_CLOCK": "clock" in lay.get("center", ["clock"]),
               # CLOCK_MID: some bar has the clock alone in its middle (the Control Center's own time then goes).
               "CLOCK_MID": any(b.get("center") == ["clock"] for b in held.values()),
               "RIGHT_EMPTY": bool(lay) and not [i for i in lay.get("right", []) if i != "show-desktop"],
               **palette, **by_variant(m.get("vars", {}), variant), **derived(m, sel[slot])}
        env.pop("use", None)
        zones = []
        if "blocks" in m:
            env.update(blocks_env(sel[slot], lay, palette, by_variant(m.get("vars", {}), variant), variant))
            # The circle round a Start button alone at the bar's end: 44 px, wider round a bigger picture.
            start = sel["start-button"]
            drawn = sel[slot]["start_icon"] if start.get("icon") == "caramos" else start_size(mods, sel)
            env["START_BOX"] = max(44, int(drawn) + START_AIR)
            zones = blocks_zones(sel[slot], lay, env, variant)
            # Xfce's bars are the nearest style before the blocks (legacy_sel): their drawings too, for its CSS.
            old = legacy_sel(mods, sel, variant)[slot]
            om = mods[slot][old["use"]]
            build_assets(slot, om, {"VARIANT": variant, "THEMEDIR": env["THEMEDIR"], "OWN_THEME": env["OWN_THEME"],
                                    "CENTER_CLOCK": env["CENTER_CLOCK"], "RIGHT_EMPTY": env["RIGHT_EMPTY"], **palette,
                                    **by_variant(om.get("vars", {}), variant),
                                    **{k: v for k, v in old.items() if k != "use"}}, build)
        assets = build_assets(slot, m, env, build, zones)
        env["ASSETS"] = str(assets)
        if "css" in m:
            css = render((m["dir"] / m["css"]).read_text(encoding="utf-8"), env, f"{slot}/{m['id']}")
            for _zone, zenv in zones:  # the taskbar in blocks: block.css once for each zone that holds a block
                css += render((m["dir"] / m["block_css"]).read_text(encoding="utf-8"), {**zenv, "ASSETS": str(assets)},
                              f"{slot}/{m['id']}/{m['block_css']}")
            css_parts.append(f"/* ===== {slot}: {m['id']} ===== */\n{over_theme(css)}")
        if "gtk" in m:
            gtk_parts.append(render((m["dir"] / m["gtk"]).read_text(encoding="utf-8"), env, f"{slot}/{m['id']}/gtk"))
    if right_split_css(mods, sel, variant):  # after the bars' own, so it paints over their islands and pills
        css_parts.append(over_theme(right_split_css(mods, sel, variant)))
    css_parts.append(over_theme(SOFT_HOVER.replace("@GLOW@", GLOW[variant])))
    if status_icons_css(mods, sel):
        css_parts.append(over_theme(status_icons_css(mods, sel)))
    return "\n".join(css_parts), "\n".join(gtk_parts)


def status_icons_css(mods, sel):
    """Owner (17/12): "icon thì cái to cái nhỏ", "mỗi cái 1 size". The Control Center's Wi-Fi, sound and battery at
    the right of a bar are 16 px in its own stylesheet, whatever the bar's icons: they take the tray's size (the right
    zone's full-colour one, zones[2]). The symbolic icons beside them (help, notifications, printers) are the right
    zone's symbolic size (zones[5]). From a 20 px tray up, the words there (the time, the battery's per cent) grow
    with it. The Windows bar keeps its right corner at 16 px whatever its icons (owner: "Cố định như trước"), so
    nothing here for it."""
    out = []
    for side, m, o, lay in bars(mods, sel):
        if not m.get("panel", {}).get("zones") and "blocks" not in m:
            continue
        tray = panel_size(m, o, lay)[1][2]
        if tray != 16:
            out.append(f".panel-{side} .caramos-cc-panel-icon {{\n  icon-size: {tray}px;\n}}\n")
        if tray >= 20:
            pt = round((9.5 + (tray - 16) * 0.2) * 2) / 2
            out.append(f".panel-{side} .panelRight .applet-label,\n.panel-{side} .caramos-cc-panel-battery {{\n"
                       f"  font-size: {pt:g}pt;\n}}\n")
    return "/* ===== the status icons as big as the tray ===== */\n" + "".join(out) if out else ""


# Owner (17/12): "mọi cử chỉ hover chỉ là sáng nhẹ lên thôi". The lines of the applets' menus (right click, the
# calendar's, the sound's) lit 12 % white in a 4 px box under the pointer; now a soft round glow, as the islands'.
# The theme's own rules say .menu .popup-menu-item:hover, so these say as much and come after. The classic menu's
# app under the pointer (-selected) too; the text keeps its colour.
GLOW = {"dark": "rgba(255, 255, 255, 0.08)", "light": "rgba(0, 0, 0, 0.06)"}
SOFT_HOVER = """/* ===== every hover a soft glow ===== */
.menu .popup-menu-item:hover,
.menu .popup-menu-item:active,
.popup-menu .popup-menu-item:hover,
.popup-menu .popup-menu-item:active,
.popup-combo-menu .popup-menu-item:hover,
.popup-combo-menu .popup-menu-item:active,
.menu .popup-sub-menu .popup-menu-item:hover,
.menu .popup-sub-menu .popup-menu-item:active,
.menu .menu-application-button-selected {
  background-color: @GLOW@;
  background-gradient-direction: none;
  background-image: none;
  border-radius: 10px;
  box-shadow: none;
}
"""


# A bar's strip on Xfce (a module's "xfce": {"strip"}: "Cách mép màn hình", "Nhấn góc", "Một thanh nổi"): Cinnamon draws
# it with the module's drawing cut in nine (border-image), which xfce4-panel does not draw. xfce4-panel paints a picture
# under the whole panel (background-style 2) instead, here that drawing stretched to the screen's width
# (wallimg.strip). The plugins that run in a window of their own (wrapper-2.0) get that picture too, but from their own
# left edge: XFCE_WRAPPER_PLAIN, in the look's ~/.config/gtk-3.0/gtk.css (the wrapper's CSS is above the theme's), takes
# it away, and the theme layer paints the strip under them (XFCE_STRIP_UNDER; their window is see-through, the panel
# paints nothing under it): its middle column repeated, or at an end of the bar that end, from the bar's edge.
XFCE_WRAPPER_PLAIN = "\n/* The plugins in a window of their own: no strip from their own left edge (engine.xfce_strips) */\n" \
    "#XfcePanelWindowWrapper { background-image: none; }\n"
XFCE_STRIP_UNDER = """#{name} > * {{
  background-color: transparent;
  background-image: url("file://{picture}");
  background-repeat: {repeat};
  background-position: {where} top;
}}
"""
# Feedback & Help with feedback-1: xfce4-caramos-plugin's caramos-feedback at the launcher's id (xfce_layout), named as
# xfce4-panel names a plugin: compose_xfce gives it every rule written for "#launcher-6".
XFCE_HELP = "#caramos-feedback-6"
# The button of a plugin that may sit at an end of a bar, which the strip's inset moves in (xfce_strip_css).
XFCE_STRIP_ENDS = {1: "#whiskermenu-1 button,\n#caramos-launcher-1 button", 6: "#launcher-6 button",
                   15: "#caramos-show-desktop", 5: "#caramos-cc-indicator > box",
                   270: "#caramos-today-270 button,\n#caramos-today-270 caramos-today-button"}  # XFCE_TODAY
# The plugins that run in a window of their own (X-XFCE-Internal=false), by the ids the looks give them; the Start
# button is one when it is Whisker's (xfce_look's "launcher": caramos-launcher otherwise).
# Owner 19/12 (CaramOS's look): the tray is in the panel's own window (its plugin file says X-XFCE-Internal=true), so a
# strip painted under it lay twice over the bar: a darker box round the tray's icons.
XFCE_EXTERNAL = {2: "docklike"}


def xfce_strip_spec(mods, sel, variant, slot):
    """(the module's strip drawing, its ends' width in px, how far in from the screen's edge it starts: "inset", its
    Start button's margins and colour when pointed at: "start" {"v", "h", "left", "hover"}) when its "xfce": {"strip"}
    is on for the options picked ("when"; "set" gives options their value for this drawing only), else None."""
    m = mods[slot][sel[slot]["use"]]
    spec = m.get("xfce", {}).get("strip")
    if not spec:
        return None
    theme = mods["windows"][sel["windows"]["use"]]
    env = {"VARIANT": variant, "THEMEDIR": str(theme_dir(theme["set"][variant]["theme"])), **theme["palette"][variant],
           **by_variant(m.get("vars", {}), variant), **derived(m, xfce_options(m, sel[slot], variant))}
    env.pop("use", None)
    if not Expr(env).eval(spec["when"]):
        return None
    env.update({k: Expr(env).eval(v) for k, v in spec.get("set", {}).items()})
    svg = render((m["dir"] / spec["svg"]).read_text(encoding="utf-8"), env, f"{slot}/{m['id']}/strip")
    start = {k: Expr(env).eval(v) for k, v in spec.get("start", {}).items()}
    return svg, int(Expr(env).eval(spec["edge"])), int(Expr(env).eval(spec.get("inset", "0"))), start


def xfce_external(sel):
    """{plugin id: its widget's name} of the look's plugins that run in a window of their own."""
    whisker = not (sel["start-menu"]["use"] == "launcher" or launchpad_xfce(sel, None) or xfce_menu_launcher(sel))
    return {**{i: f"{kind}-{i}" for i, kind in XFCE_EXTERNAL.items()},
            **({XFCE_ITEMS["start"]: f"whiskermenu-{XFCE_ITEMS['start']}"} if whisker else {})}


def xfce_strips(mods, sel, variant, panels, width=None):
    """{index in panels: wallimg.strip()'s pictures} for each bar that shows a strip on Xfce (xfce_strip_spec), the
    whole one width px wide (None: without it). None without xfwm4's compositor: the panel's see-through edges would
    be black, the bars stay as they are without the options."""
    import wallimg
    import xfce
    out = {}
    if not xfce.compositing():
        return out
    for n, p in enumerate(panels):
        if p["length"] != 100 or p.get("struts") is False:
            continue
        spec = xfce_strip_spec(mods, sel, variant, p["slot"])
        made = spec and wallimg.strip(spec[0], width, spec[1])
        if made:
            out[n] = {**made, "inset": spec[2], "start": spec[3]}
    return out


def xfce_user_gtk(gtk, look):
    """The look's ~/.config/gtk-3.0/gtk.css on Xfce (apply.user_gtk): its GTK CSS, and XFCE_WRAPPER_PLAIN while a bar
    shows a strip. One line that never changes with the colours: open apps read the file again only when a strip
    comes or goes."""
    import apply
    return apply.MARK + "\n" + gtk + (XFCE_WRAPPER_PLAIN if look.get("strips") else "")


def xfce_strip_panels(mods, sel, variant, panels):
    """panels with the strip as the background of those that show one (xfce_strips): {"image": the picture as wide
    as the screen}."""
    import xfce
    made = xfce_strips(mods, sel, variant, panels, xfce.screen_width())
    return [{**p, "background": {"image": str(made[n]["full"])}} if made.get(n, {}).get("full") else p
            for n, p in enumerate(panels)]


# docklike draws its marks at the panel's edge, below a strip off the screen's edge: there the look draws them in CSS
# instead (xfce_strip_css), inside the button's tile; docklike's are off (xfce_look's "dock").
XFCE_MARK = '<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="3"><rect width="{w}" height="3" rx="1.5" ' \
    'fill="{colour}"/></svg>'
XFCE_MARK_WIDTH = {"pill": 14, "dot": 4, "arrow": 4}


def xfce_dock_marks(mods, sel, variant, panels):
    """{"active", "open": (the drawing of docklike's mark, its width)} when the look draws them (a strip off the screen's edge
    holds the dock), else None."""
    made = xfce_strips(mods, sel, variant, panels)

    def held(n):  # the bar's plugins, and those of its middle in a panel of its own over it (xfce_layout)
        return panels[n]["plugins"] + [i for p in panels if p["slot"] == panels[n]["slot"] and p.get("struts") is False
                                       for i in p["plugins"]]
    if not any(made[n]["inset"] and XFCE_ITEMS["tasks"] in held(n) for n in made):
        return None
    import wallimg
    palette = mods["windows"][sel["windows"]["use"]]["palette"][variant]
    marks = {"indicator": sel["taskbar"].get("indicator", "dot"), "color": palette["ACCENT"],
             "inactive": palette["SUBTEXT"], **xfce_marks(mods["taskbar"][sel["taskbar"]["use"]], sel["taskbar"])}
    out = {}
    for key, style, colour in (("active", marks["indicator"], marks["color"]),
                               ("open", marks.get("inactive_indicator", marks["indicator"]), marks["inactive"])):
        if style not in XFCE_MARK_WIDTH:
            continue
        svg = XFCE_MARK.format(w=XFCE_MARK_WIDTH[style], colour=colour)
        import hashlib
        f = wallimg.CACHE / f"mark-{hashlib.sha256(svg.encode()).hexdigest()[:12]}.svg"
        if not f.is_file():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(svg, encoding="utf-8")
        out[key] = f, XFCE_MARK_WIDTH[style]
    return out


# The marks under running apps in Cinnamon's drawings (blocks/h-f.svg.in, h-r.svg.in): (width, height, shape) of the
# app in use's and of the others'.
XFCE_APP_MARKS = {
    "pill": ((16, 3, '<rect width="16" height="3" rx="1.5" fill="{c}"/>'),
             (6, 3, '<rect width="6" height="3" rx="1.5" fill="{c}"/>')),
    "dot": ((5, 5, '<circle cx="2.5" cy="2.5" r="2.5" fill="{c}"/>'),) * 2,
    "arrow": ((8, 4, '<path d="M0 4 L4 0 L8 4 Z" fill="{c}"/>'),) * 2,
}


def xfce_css_marks(mods, given, variant, panels):
    """Cinnamon's marks under running apps for the bar's, the shelf's and the Dock's CSS on Xfce (acceptance B26):
    {"MARK_ACTIVE", "MARK_OPEN": the app in use's drawing, the others'; "MARK_ACTIVE_W", "MARK_OPEN_W", "MARK_H"};
    None for a taskbar not at the bottom, drawn as none of them, or without marks. docklike's own are off then
    (xfce_look), the strip's too (xfce_strip_css): QA 20/12, both off Cinnamon's in size and place."""
    tm = mods["taskbar"].get(given.get("taskbar", {}).get("use"), {})
    o = given.get("taskbar", {})
    if "blocks" not in tm or o.get("position", "bottom") != "bottom" or o.get("apps_indicator") not in XFCE_APP_MARKS:
        return None
    sel = legacy_sel(mods, given, variant)
    if sel["taskbar"]["use"] not in ("bar", "shelf", "dock") or sel["taskbar"].get("style", "shelf") != "shelf":
        return None  # the shelf's "Ba cụm" too: CaramOS's islands, docklike's marks
    palette = mods["windows"][given["windows"]["use"]]["palette"][variant]
    vars_ = by_variant(tm.get("vars", {}), variant)
    lay = {m_["slot"]: lay for _s, m_, _o, lay in bars(mods, given)}.get("taskbar", {})
    env = {**palette, **vars_, **blocks_env(o, lay, palette, vars_, variant)}
    import hashlib
    import wallimg
    out = {}
    for key, (w, h, shape), colour in zip(("MARK_ACTIVE", "MARK_OPEN"), XFCE_APP_MARKS[o["apps_indicator"]],
                                          (env["MARKC"], env["APPS_INK"] if o["apps_indicator"] == "dot" else
                                           env["SUBTEXT"])):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">' + shape.format(c=colour)
               + "</svg>")
        f = wallimg.CACHE / f"mark-{hashlib.sha256(svg.encode()).hexdigest()[:12]}.svg"
        if not f.is_file():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(svg, encoding="utf-8")
        # the CSS gives the size: GTK draws an SVG without one far larger
        out[key], out[key + "_W"], out["MARK_H"] = str(f), w, h
    return out


def xfce_strip_start(made, where, picture, repeat):
    """Whisker's button on a strip (made: xfce_strips()'s): Whisker has no box of its own round its button, so the
    button paints the strip under the whole plugin. Its margins become a see-through border the strip is painted
    under; its patch when pointed at is a layer over the strip, inside that border."""
    s = made["start"]
    v, h = int(s.get("v", 0)), int(s.get("h", 0))
    left = made["inset"] + 4 if where == "left" and made["inset"] else int(s.get("left", h))
    right = made["inset"] + 4 if where == "right" and made["inset"] else h
    under = f'url("file://{picture}")'
    return f"""#whiskermenu-1 button {{
  margin: 0;
  border: {v}px solid transparent;
  border-left-width: {left}px;
  border-right-width: {right}px;
  border-radius: 0;
  background-color: transparent;
  background-image: {under};
  background-clip: border-box;
  background-origin: border-box;
  background-repeat: {repeat};
  background-position: {where or "left"} top;
}}

#whiskermenu-1 button:hover,
#whiskermenu-1 button:checked {{
  background-color: transparent;
  background-image: linear-gradient({s.get("hover", "transparent")}, {s.get("hover", "transparent")}), {under};
  background-clip: padding-box, border-box;
  background-origin: padding-box, border-box;
  background-repeat: no-repeat, {repeat};
  background-position: center, {where or "left"} top;
}}
"""


def xfce_strip_css(mods, sel, variant, panels, strip_marks=True):
    """The theme layer's CSS that paints the strip under the plugins in a window of their own (XFCE_STRIP_UNDER), ""
    without a strip. strip_marks: the marks under running apps inside the strip (xfce_dock_marks), when the taskbar's
    CSS does not draw them as Cinnamon's (xfce_css_marks)."""
    external = xfce_external(sel)
    parts = []
    for n, made in xfce_strips(mods, sel, variant, panels).items():
        ids = [i for i in panels[n]["plugins"] if not XFCE_SEPARATORS <= i < XFCE_SEPARATORS + 100]
        # The first and the last plugin's button inside the strip, as Cinnamon's see-through border keeps them.
        for i, side in ((ids[0], "left"), (ids[-1], "right")) if ids and made["inset"] else ():
            if i in XFCE_STRIP_ENDS and i not in external:
                parts.append(f"{XFCE_STRIP_ENDS[i]} {{\n  margin-{side}: {made['inset'] + 4}px;\n}}\n")
        for i in ids:
            if i not in external:
                continue
            where = "left" if i == ids[0] else "right" if i == ids[-1] else None
            picture, repeat = made[where or "column"], "no-repeat" if where else "repeat-x"
            if i == XFCE_ITEMS["start"]:
                parts.append(xfce_strip_start(made, where, picture, repeat))
                continue
            parts.append(XFCE_STRIP_UNDER.format(name=external[i], picture=picture, repeat=repeat,
                                                 where=where or "left"))
    marks = xfce_dock_marks(mods, sel, variant, panels) if strip_marks else None
    for key, cls in (("open", "open_group"), ("active", "active_group")):
        if marks and key in marks:
            parts.append(f"#docklike-plugin button.{cls} {{\n  background-image: url(\"file://{marks[key][0]}\");\n"
                         f"  background-size: {marks[key][1]}px 3px;\n"
                         "  background-repeat: no-repeat;\n  background-position: center bottom;\n}\n")
    return "/* ===== The strip under the plugins in a window of their own ===== */\n" + "\n".join(parts) if parts else ""


def compose_xfce(mods, sel, variant, labels=None, pins=None, fit=True):
    """The CSS the modules make for Xfce (the template named by their "xfce": {"css"}, GTK 3 CSS for the panel and its
    plugins), for the theme layer of xfce.py, and the desktop's labels for the wallpaper (labels: 'light' or 'dark',
    as compose()). Run compose() first: the templates use the drawings it builds (@ASSETS@). fit: a dock between two
    corners as small as this screen needs; not where sel has the size it was given then (bar_as_it_stands())."""
    given, sel = sel, legacy_sel(mods, sel, variant)  # Xfce draws the taskbar in blocks as the nearest style before them
    theme = mods["windows"][sel["windows"]["use"]]
    palette, tset = theme["palette"][variant], theme["set"][variant]
    panels = xfce_layout(mods, sel, pins, xfce_trays(mods, given))
    if fit:
        panels = xfce_fitted(panels, sel, pins)
    strips = xfce_strips(mods, sel, variant, panels)
    parts = [XFCE_DESKTOP_LABELS.format(**XFCE_LABEL_COLOURS[labels or variant]), XFCE_NO_ICON_GLOW]
    # Cinnamon's bar (blocks_env), for what Xfce draws as it: the tiles behind the apps (and the Start button beside
    # them), their corners, and the bar's line, already laid over the bar's colour (xfce4-panel draws it beside the
    # bar, over the wallpaper: taskbar/blocks/gtk.css).
    tm = mods["taskbar"].get(given.get("taskbar", {}).get("use"), {})
    benv = blocks_env(given["taskbar"], {m_["slot"]: lay for _s, m_, _o, lay in bars(mods, given)}.get("taskbar", {}),
                      palette, by_variant(tm.get("vars", {}), variant), variant) if "blocks" in tm else None
    cinnamon_bar = {"APPS_R": 10, "START_WITH_APPS": False, "START_MID": False, "TILE_H": 33, "BAR_H": 48, "TILE_W": 32, "TILE_TOP": 8,
                    "TILE_BOTTOM": 7, "BAR_LINE": None, "TRAY_R": 6, "TRAY_HOVER": palette["HOVER"],
                    "APPS_HOVER": palette["HOVER"]}
    if benv:
        bl = 0 if benv["BLINE"] == "none" else 1  # Cinnamon's line is inside its bar, Xfce's above its plugins
        # Xfce's panel of a joined bar is the bar and its "Cách mép màn hình" above and below (the shelf's and the
        # Windows bar's height in their module.json): the tiles sit that much further from the panel's sides.
        edge = int(given["taskbar"].get("float", 0)) if given["taskbar"].get("joined") else 0
        # The lit part of Cinnamon's T px tile (blocks/h-h.svg): T - 6 px in its middle, round the icon in the middle
        # of the tile (QA 20/12: the icon sat 6 px from its top and 1 from its bottom on Cinnamon, and 2.5 px above
        # everything else on the bar on Xfce).
        top = (benv["H"] - bl - benv["T"]) // 2 + bl + edge + 3
        bar = Expr.rgba(benv["BAR"], benv["BALPHA"])
        cinnamon_bar = {"APPS_R": benv["PLATE_R"], "START_WITH_APPS": benv["START_WITH_APPS"],
                        "START_MID": benv["START_MID"], "TILE_H": benv["T"] - 6,
                        "TRAY_R": benv["TRAY_R"], "TRAY_HOVER": benv["TRAY_HOVER"], "APPS_HOVER": benv["APPS_HOVER"],
                        "BAR_H": benv["H"], "TILE_W": int(given["taskbar"]["apps_icon"]) + 8, "TILE_TOP": top,
                        "TILE_BOTTOM": benv["H"] + 2 * edge - top - (benv["T"] - 6),
                        "BAR_LINE": bar if not bl else over_colour(benv["BLINE"], bar)}
    cinnamon_bar.update(island_geometry(mods, given, variant, panels) if benv else {})
    # APPS_LINE: the apps' block's "Viền" as Cinnamon draws it (blocks_zones LINEC: "none" for none), when picked
    # (not "Tự động"): the Dock's shelf (dock/xfce.css) keeps its own line otherwise. "" when not picked.
    cinnamon_bar["APPS_LINE"] = ""
    if benv and given["taskbar"].get("apps_border", AUTO) != AUTO:
        zones = blocks_zones(given["taskbar"], {m_["slot"]: lay for _s, m_, _o, lay in bars(mods, given)}
                             .get("taskbar", {}), {**palette, **by_variant(tm.get("vars", {}), variant), **benv}, variant)
        cinnamon_bar["APPS_LINE"] = next((z["LINEC"] for _z, z in zones if z["LEAD"] == "apps"), "")
    cinnamon_bar.setdefault("ISLES", False)
    # MARKS: the marks under running apps drawn by the bar's, the shelf's or the Dock's CSS as on Cinnamon
    marks = xfce_css_marks(mods, given, variant, panels)
    cinnamon_bar.update(MARKS=bool(marks), **(marks or {"MARK_ACTIVE": "", "MARK_OPEN": "", "MARK_ACTIVE_W": 16,
                                                        "MARK_OPEN_W": 6, "MARK_H": 3}))
    for slot in SLOTS:
        m = mods[slot][sel[slot]["use"]]
        if "css" not in m.get("xfce", {}):
            continue
        # HAS_START, HAS_TRAY...: whether the module's own bar holds that plugin (a top bar may take some).
        held = {i for p in panels if p["slot"] == slot for i in p["plugins"]}
        has = {f"HAS_{name.upper().replace('-', '_')}": pid in held for name, pid in XFCE_ITEMS.items()}
        # START_ICON: the icon size of the panel that holds the Start button (the Start button's "Cỡ" scales from it).
        has["START_ICON"] = next((p["icon"] for p in panels if XFCE_ITEMS["start"] in p["plugins"]), 0)
        # START_SIZE: the size Cinnamon draws it at; Xfce draws it bigger (start-button/khe/xfce.css) in a place as big as
        # START_ICON, and the patch round it is that much wider on Cinnamon.
        has["START_SIZE"] = xfce_start_size(mods, given)
        # TRAY_ICON: the tray's icon size on the panel that holds it (xfce.write_panels puts it in the systray's
        # icon-size), for its buttons to be as wide as Cinnamon's patch round them.
        has["TRAY_ICON"] = next((p.get("tray", 16) for p in panels if XFCE_ITEMS["tray"] in p["plugins"]), 16)
        # APPS_SPACING: docklike puts its panel's size / 10 between two apps' buttons (Dock.cpp, gtk_box_set_spacing),
        # where Cinnamon's buttons touch: the bars' xfce.css take it off each button, an app every icon + gap px.
        has["APPS_SPACING"] = next((p["size"] // 10 for p in panels if XFCE_ITEMS["tasks"] in p["plugins"]), 4)
        # TRASH_W: the width of "Thùng rác" (a launcher: xfce4-panel makes it a square as wide as its panel is high),
        # that the dock's shelf is drawn on under (dock/xfce.css).
        has["TRASH_W"] = next((p["size"] for p in panels if XFCE_TRASH in p["plugins"]), 0)
        # HELP_PLUGIN: Feedback & Help is xfce4-caramos-plugin's (feedback-1): its icon is drawn at its size, not
        # scaled down from the panel's as the launcher's.
        has["HELP_PLUGIN"] = "feedback-1" in plugin_features()
        has.update(cinnamon_bar)
        # The window list of "Hiện tên cửa sổ" and its pins: GTK 3 matches the panel's plugins by their names only
        # (launcher-201), never by their kind. QUICK: the pins' selectors, each with a comma after it: every number a pin
        # can have, as refresh_layer() writes the CSS again from the apps installed then, the panel keeps its plugins.
        quick = range(XFCE_QUICK, XFCE_QUICK + XFCE_QUICK_MAX) if XFCE_TASKLIST in held else ()
        has.update(HAS_TASKLIST=XFCE_TASKLIST in held, HAS_MIDDLE_CLOCK=XFCE_CLOCK in held,
                   MC_KIND=xfce_center_clock(sel)[0], MC_LUNAR=sel["clock"]["format"] == "date-lunar", MC_BUTTON=XFCE_CLOCK_CSS[xfce_center_clock(sel)[0]][0],
                   MC_LABEL=XFCE_CLOCK_CSS[xfce_center_clock(sel)[0]][1], HAS_TRASH=XFCE_TRASH in held,
                   HAS_APPNAME=XFCE_APPNAME in held, HAS_TODAY=XFCE_TODAY in held,
                   WS_ITEM="workspaces-1" in plugin_features(), CSS_FALLBACK="css-fallback" in plugin_features(), START_LABEL=start_label(sel) is not None and "launcher-2" in plugin_features(), QUICK="".join(f"#launcher-{i} button,\n" for i in quick),
                   QUICK_HOVER="".join(f"#launcher-{i} button:hover,\n" for i in quick),
                   STRIP=any(panels[n]["slot"] == slot for n in strips))
        # The drawings compose() made; at login (refresh_layer) the folder it made when the look was applied.
        drawn = ASSETS_NOW.get((slot, m["id"])) or build_assets(slot, m, {
            "VARIANT": variant, "THEMEDIR": str(theme_dir(tset["theme"])), **palette,
            **by_variant(m.get("vars", {}), variant), **{k: v for k, v in derived(m, sel[slot]).items() if k != "use"}},
            build=False)
        env = {"VARIANT": variant, "ASSETS": str(drawn), "THEMEDIR": str(theme_dir(tset["theme"])),
               **has, **palette, **by_variant(m.get("vars", {}), variant), **derived(m, xfce_options(m, sel[slot], variant))}
        env.pop("use", None)
        if slot == "start-button":
            env["size"] = xfce_start_size(mods, given)  # as Cinnamon draws it (build_look): the top bar's, the apps' size
        css = render((m["dir"] / m["xfce"]["css"]).read_text(encoding="utf-8"), env, f"{slot}/{m['id']}/xfce")
        if css.strip():  # nothing for the options picked (the clock without seconds): no heading either
            parts.append(f"/* ===== {slot}: {m['id']} ===== */\n{css}")
    # A bar on the left edge runs the screen's height, under a top bar: its first plugin starts below that bar.
    top = next((p for p in panels if p["position"] == XFCE_EDGES["top"] and p["length"] == 100), None)
    left = next((p for p in panels if p["vertical"] and p["plugins"]), None)
    if top and left and left["plugins"][0] in XFCE_WIDGETS:
        parts.append(XFCE_BELOW_TOP.format(XFCE_WIDGETS[left["plugins"][0]], top["size"]))
    holder = next((p for p in panels if XFCE_ITEMS["clock"] in p["plugins"]), None)
    # Only under a bar xfce4-panel paints itself (a colour in its settings): a bar the layer's CSS paints (background
    # "theme": the shelf, the Windows bar) shows through the Control Center as through every other plugin, and a fill
    # there painted the bar's colour twice, a square box behind the clock and the status (owner, 15/12).
    if holder and any(panels[n] is holder for n in strips):
        pass  # on a strip (xfce_strips): the panel's picture shows through, as under the theme's bars
    elif holder and holder["background"] != "theme" and holder["background"][3] > 0:
        r, g, b, a = holder["background"]
        # A see-through bar's colour is under them already: painted again it made a darker box behind the tray and
        # the clock (the macOS top bar's film, 18/12). They are then clear.
        a = a if a >= 0.99 else 0
        parts.append(XFCE_CC_FILL.format(round(r * 255), round(g * 255), round(b * 255), f"{round(a, 3):g}"))
    elif holder and holder["background"] == "theme" and holder["fill"][3] > 0:
        # The Python Control Center (xfce4-caramos-plugin 1.x, CaramOS up to 1.5.4.x) draws in a window of its own,
        # see-through: under the shelf it was a hole where the wallpaper showed. Only what that window holds takes the
        # bar's colour, as see-through as the bar; the C Control Center (2.0) has no such window and gets nothing.
        r, g, b, a = holder["fill"]
        parts.append(XFCE_CC_PLUG_FILL.format(round(r * 255), round(g * 255), round(b * 255), f"{round(a, 3):g}"))
    # Blocks apart: the pills in the tray's own colour (pill_tones of the taskbar in blocks), as on Cinnamon; the
    # nearest style (legacy_sel) has one colour for every island, the first block's that has one.
    tones = pill_tones(tm, given["taskbar"], variant)[:2] if benv and not given["taskbar"].get("joined") else None
    if right_split_xfce_css(mods, sel, variant, cinnamon_bar, tones):
        parts.append(right_split_xfce_css(mods, sel, variant, cinnamon_bar, tones))
    if xfce_block_islands(mods, given, variant, panels):
        parts.append(xfce_block_islands(mods, given, variant, panels))
    if xfce_strip_css(mods, sel, variant, panels, not marks):
        parts.append(xfce_strip_css(mods, sel, variant, panels, not marks))
    css = "\n".join(parts)
    if "feedback-1" in plugin_features():  # Feedback & Help is the plugin's button, not the launcher's (xfce_layout)
        css = css.replace("#launcher-6", XFCE_HELP)
    return css


# The names under the desktop's icons (xfdesktop), as DESKTOP_LABELS for Nemo's desktop on Cinnamon. xfdesktop 4.18
# styles its icons itself only while the theme never names XfdesktopIconView: these are all of its own rules (as
# CaramOS's panel-islands.css has them), with the names' colour for the wallpaper.
XFCE_LABEL_COLOURS = {tone: {"fg": "#ffffff", "shadow": LABEL_SHADOW}
                      for tone in ("light", "dark")}  # white on any picture, as DESKTOP_LABELS (owner 19/12)
# Cinnamon draws an applet's icon as it is when pointed at or open; the GTK themes under the look's layer brighten a
# button's icon then (button:hover { -gtk-icon-effect: highlight }), which lit up the Unity launcher's apps on Xfce
# (21/12). The panel's own buttons and those of the plugins in a window of their own (docklike: XFCE_EXTERNAL).
XFCE_NO_ICON_GLOW = """/* ===== No brighter icon on the bars when pointed at, pressed or open, as on Cinnamon ===== */
.xfce4-panel button:hover,
.xfce4-panel button:active,
.xfce4-panel button:checked,
#XfcePanelWindowWrapper button:hover,
#XfcePanelWindowWrapper button:active,
#XfcePanelWindowWrapper button:checked {
  -gtk-icon-effect: none;
}
"""

XFCE_DESKTOP_LABELS = """/* ===== The desktop's labels ===== */
XfdesktopIconView.view {{
  background: transparent;
  color: @theme_selected_fg_color;
  border-radius: 6px;
}}

XfdesktopIconView.view:active {{
  background: @theme_selected_bg_color;
  text-shadow: 0 1px 1px black;
}}

XfdesktopIconView.view.label {{
  color: {fg};
  text-shadow: {shadow};
}}

XfdesktopIconView.view.label:active,
XfdesktopIconView.view.label:selected {{
  color: @theme_selected_fg_color;
  text-shadow: 0 1px 1px black;
}}

XfdesktopIconView .rubberband {{
  background: alpha(@theme_selected_bg_color, 0.2);
  border: 1px solid @theme_selected_bg_color;
  border-radius: 0;
}}

XfdesktopIconView:active {{
  color: @theme_selected_bg_color;
}}
"""

# CSS selectors of the plugins that may come first on a bar: widgets that take a CSS margin (the plugin itself, an
# event box, does not), so the bar gives the plugin that much more room.
XFCE_WIDGETS = {1: "whiskermenu-1 button, #caramos-launcher-1 button", 2: "docklike-plugin"}
XFCE_BELOW_TOP = """/* ===== The left bar starts below the top bar ===== */
#{} {{
  margin-top: {}px;
}}
"""

# The Control Center's clock and button are drawn by the Control Center, in a window that xfce4-panel shows but does
# not paint under (a socket): they take the colour of the panel that holds them, as a piece of the strip. Not on a bar
# the layer paints (compose_xfce).
XFCE_CC_FILL = """/* ===== Control Center: the colour of its panel ===== */
#caramos-cc-indicator,
#clock-button {{
  background-color: rgba({}, {}, {}, {});
  background-image: none;
}}
"""

# The Python Control Center's window is see-through by its own rule, above the theme's (PLUG_CSS in caramos-ota's
# caramos_xfce_cc/app.py): the box it holds, as big as the window, takes the colour.
XFCE_CC_PLUG_FILL = """/* ===== Control Center (Python): its window takes the bar's colour ===== */
window.caramos-cc-plug > box {{
  background-color: rgba({}, {}, {}, {});
  background-image: none;
}}
"""


def panel_expr(spec, env):
    ex = Expr(env)
    return [int(ex.eval(v)) if isinstance(v, str) else int(v) for v in spec]


def derived(m, o):
    """A part's options as its drawings read them: those of its "derive" ({option: expr}) worked out from the rest.
    The top bar's "Chiều cao" grows to hold its "Cỡ biểu tượng" (owner 18/12): 26 px holds 16 px icons."""
    if not m.get("derive"):
        return o
    ex = Expr({k: v for k, v in o.items() if k != "use"})
    return {**o, **{k: int(ex.eval(v)) for k, v in m["derive"].items()}}


# "Thứ tự góc phải" (gap doc 3.1): the status pill (the Control Center) first, or the clock last as on Windows; "caramos"
# keeps each bar's own order (its module.json). Xfce: the clock sits inside the Control Center's plugin.
RIGHT_ORDERS = {"status_first": ["control-center", "tray", "printers", "notifications", "clock", "help", "show-desktop"],
                "clock_last": ["tray", "printers", "notifications", "control-center", "help", "clock", "show-desktop"]}


def bars(mods, sel):
    """The look's bars: [(side, module, its options, {zone: items})], the taskbar first."""
    tb = mods["taskbar"][sel["taskbar"]["use"]]
    tbo = sel["taskbar"]
    top = mods["topbar"][sel["topbar"]["use"]]
    topo = sel["topbar"]
    trash = tbo.get("apps_trash", tbo.get("trash", False))
    have = {"today": sel["today"]["use"] == "today",
            "show-desktop": tbo.get("tray_show_desktop", tbo.get("show_desktop", False)),
            # the line between the apps and the trash; no apps ("Ứng dụng trên thanh" off), no line
            "separator": trash and tbo.get("tasks", True), "launchers": trash,
            "appname": topo.get("appname", False), "tasks": tbo.get("tasks", True)}

    def wanted(item):
        return have.get(item, True)

    panels = [(tbo.get("position") or tb.get("layout", {}).get("panel", "bottom"), tb, tbo)]
    if "layout" in top:
        panels.append(("top", top, topo))
    claimed = set()
    zones_of = {}
    for _, m, o in reversed(panels):           # the top bar claims its items first
        if "blocks" in m:
            lay = blocks_lay(o, wanted, claimed)
            for z in lay.values():
                claimed.update(z)
            zones_of[m["slot"]] = lay
            continue
        skip = {i for k, items in m.get("moves", {}).items() if not o.get(k, True) for i in items}
        lay = {z: [i for i in m["layout"].get(z, []) if wanted(i) and i not in claimed and i not in skip]
               for z in ("left", "center", "right")}
        if o.get("align") == "left":
            lay["right"] = [i for i in lay["left"] if i == "today"] + lay["right"]
            lay["left"] = [i for i in lay["left"] if i != "today"] + lay["center"]
            lay["center"] = []
        place = o.get("start_place")
        if place and any("start" in z for z in lay.values()):
            # "Chỗ nút Start": beside the apps, or alone in the left or the right corner, wherever "align" put the apps.
            for z in lay.values():
                if "start" in z:
                    z.remove("start")
            apps = next((z for z in lay.values() if "tasks" in z), None)
            if place == "apps" and apps is not None:
                apps.insert(apps.index("tasks"), "start")
            elif place == "right":
                right = lay["right"]
                right.insert(right.index("show-desktop") if "show-desktop" in right else len(right), "start")
            else:
                lay["left"].insert(0, "start")
        if o.get("clock_place") == "center" and any("clock" in z for z in lay.values()):
            # "Đồng hồ ở giữa thanh": the clock alone in the middle; what was there (Start and the apps of a Windows
            # bar) goes to the left, after what is there.
            lay = {z: [i for i in items if i != "clock"] for z, items in lay.items()}
            lay["left"] += lay["center"]
            lay["center"] = ["clock"]
        ws = o.get("workspaces_place", "none") if "workspaces" not in claimed else "none"  # one switcher, the top bar's
        if ws == "left" and any("start" in z for z in lay.values()):
            # "Không gian làm việc: Cạnh nút Start": right after it.
            z = next(z for z in lay.values() if "start" in z)
            z.insert(z.index("start") + 1, "workspaces")
        elif ws == "left":
            lay["left"].insert(0, "workspaces")
        elif ws == "right":
            # "Bên phải": before the tray, in the zone that holds it.
            z = next((z for z in lay.values() if "tray" in z), lay["right"])
            z.insert(z.index("tray") if "tray" in z else 0, "workspaces")
        order = RIGHT_ORDERS.get(o.get("right_order", "caramos"))
        if order:
            # "Thứ tự góc phải": the zone that holds the clock or the Control Center, its known items in that order;
            # what is not in the order (workspaces before the tray) keeps its place before them, or after.
            z = next((z for z in lay.values() if "control-center" in z or "clock" in z and z != ["clock"]), None)
            if z:
                known = [i for i in z if i in order]
                first = z.index(known[0])
                z[:] = ([i for i in z[:first] if i not in order] + sorted(known, key=order.index)
                        + [i for i in z[first:] if i not in order])
        for z in lay.values():
            claimed.update(z)
        zones_of[m["slot"]] = lay
    return [(side, m, o, zones_of[m["slot"]]) for side, m, o in panels]


# ---------------------------------------------------------------- the taskbar in blocks

# Owner (17/12): "đừng chọn kiểu kệ nữa tất cả là module mà… mỗi cái là 1 cục riêng, mỗi cái cài như nhau thôi". The
# taskbar "blocks" (docs/superpowers/specs/2026-12-17-taskbar-blocks-design.md) is three blocks, Start, the apps and
# the tray, each in a zone of the panel ("X_place"), each with the same options; the five styles before it are values
# it starts from (blocks_from_style), no longer parts of their own.
BLOCKS = ("start", "apps", "tray")
# "Thứ tự trong Khay": the order of each style the tray had before ("caramos": the islands' and the shelf's, "windows":
# Dải liền's, "mac": the Dock's, Unity's and the top bar's), and the two of "Thứ tự góc phải" (RIGHT_ORDERS).
TRAY_ORDERS = {"caramos": ["tray", "printers", "notifications", "clock", "control-center", "help"],
               "windows": ["tray", "printers", "control-center", "clock", "notifications", "help"],
               "mac": ["tray", "printers", "notifications", "control-center", "clock", "help"],
               **{k: [i for i in v if i != "show-desktop"] for k, v in RIGHT_ORDERS.items()}}


def block_items(o, name):
    """The items of a block, before what the look leaves out (bars(): no trash, the top bar's)."""
    if name == "start":
        return ["start"]
    if name == "apps":
        return ["tasks", "separator", "launchers"]  # the trash after a line, at the end of the apps (Dock, Unity)
    tray = list(TRAY_ORDERS.get(o.get("tray_order"), TRAY_ORDERS["caramos"]))
    return (["today"] if o.get("today_place") == "tray" else []) + tray + ["show-desktop"]


def blocks_on_top(mods, sel):
    """The blocks of the taskbar in blocks that the top bar holds ("Nút Start ở thanh trên", "Khay, Control Center
    và giờ ở thanh trên"): the page greys their look there, says so and has "Đưa về thanh dưới". {block: option}."""
    top = mods["topbar"].get(sel["topbar"]["use"], {})
    if "blocks" not in mods["taskbar"].get(sel["taskbar"]["use"], {}) or "layout" not in top:
        return {}
    moves = top.get("moves", {})
    out = {}
    for block, key in (("start", "start_here"), ("tray", "tray_here")):
        if key in moves and sel["topbar"].get(key, True):
            out[block] = key
    return out


def blocks_lay(o, wanted, claimed):
    """{zone: items} of a taskbar in blocks (bars()). Each block goes to the zone of its "Chỗ trên thanh", blocks in
    one zone side by side in the order Start, apps, tray. "Hôm nay" at the left end ("Đầu bên trái thanh") comes after a
    Start block there, as the Windows bar had it with Start in its left corner."""
    def keep(items):
        return [i for i in items if wanted(i) and i not in claimed]
    lay = {"left": [], "center": [], "right": []}
    for name in BLOCKS:
        lay[o.get(f"{name}_place", "left")] += keep(block_items(o, name))
    if o.get("today_place") != "tray" and keep(["today"]):
        left = lay["left"]
        left.insert(1 if left[:1] == ["start"] else 0, "today")
    if o.get("tray_clock") == "center" and any("clock" in z for z in lay.values()):
        # "Đồng hồ ở giữa thanh": the clock alone in the middle; the blocks there go to the left, after what is there.
        lay = {z: [i for i in items if i != "clock"] for z, items in lay.items()}
        lay["left"] += lay["center"]
        lay["center"] = ["clock"]
    ws = o.get("workspaces", "none") if "workspaces" not in claimed else "none"  # one switcher, the top bar's
    if ws == "after-start" and any("start" in z for z in lay.values()):
        z = next(z for z in lay.values() if "start" in z)
        z.insert(z.index("start") + 1, "workspaces")
    elif ws == "after-start":
        lay["left"].insert(0, "workspaces")
    elif ws == "before-tray":
        # Before the tray block's first item (what "Hôm nay" in the tray is not), as "Bên phải" had it.
        z = next((z for z in lay.values() if "tray" in z), None)
        if z is None:
            lay["right"].insert(0, "workspaces")
        else:
            order = TRAY_ORDERS.get(o.get("tray_order"), TRAY_ORDERS["caramos"])
            z.insert(next(n for n, i in enumerate(z) if i in order), "workspaces")
    return lay


def blocks_of(o, lay):
    """{zone: [block names]} of a taskbar in blocks: the blocks with an item in each zone, in their order. The clock
    alone in the middle is the tray's."""
    out = {}
    for z, items in lay.items():
        here = set(items)
        out[z] = [b for b in BLOCKS if here & set(block_items(o, b) + {"apps": ["workspaces"], "tray": ["today"]}.get(b, []))]
        if items == ["clock"] and o.get("tray_clock") == "center":
            out[z] = ["tray"]
    return out


def block_icon(o, names):
    """(full-colour, symbolic) icon size of a zone that holds these blocks. The apps' size where they are; the tray's
    fixed 18/16 (owner 17/12, #227: "Cố định như trước") until "Cỡ biểu tượng" of the tray is bigger than that."""
    if not names:
        return 16, 16
    pills = o.get("tray_pill_color", AUTO) != NONE
    # Owner's machine (18/12): Start in the tray's corner took the zone to Start's 60 px, every tray icon with it.
    # A zone with the apps has their size; one with the tray (Hôm nay is the tray's) the tray's; Start alone, its own.
    if "apps" in names or names == ["start"]:
        icon = int(o.get("apps_icon" if "apps" in names else "start_icon", 32))
        # the symbolic ones as each style had them: 16 on a solid bar without pills (Windows, Unity), 20 elsewhere
        solid = (o.get("joined") and not pills) or o.get("position") == "left"
        return icon, 16 if solid else 20
    icon = int(o.get("tray_icon", 18))
    if pills:  # the date and status pills hold the status icons at the tray's size (the shelf's 18/18)
        return icon, icon
    return icon, 16 if icon <= 18 else icon - 2


def panel_size(m, o, lay):
    """(height, [6 zone icon sizes]) of a bar: Cinnamon's panels-height and panel-zone-icon-sizes (full-colour left,
    middle, right, then symbolic). A taskbar in blocks: its biggest icon, "Khoảng cách tới biểu tượng" above and
    below, "Cách mép màn hình" (both sides of a joined bar, the screen's side of blocks apart)."""
    if "blocks" in m:
        where = blocks_of(o, lay)
        sizes = {z: block_icon(o, where[z]) for z in ("left", "center", "right")}
        icon = max(s[0] for z, s in sizes.items() if where[z]) if any(where.values()) else 32
        h = icon + 2 * int(o.get("pad", 8)) + (2 if o.get("joined") else 1) * int(o.get("float", 0))
        return h, [sizes[z][0] for z in ("left", "center", "right")] + [sizes[z][1] for z in ("left", "center", "right")]
    env = {k: v for k, v in derived(m, o).items() if k != "use"}
    h = panel_expr([m["panel"]["height"]], env)[0]
    z = panel_expr(m["panel"]["zones"], env)
    if o.get("clock_place") == "center" and lay["center"] == ["clock"] and len(z) == 6:
        z[0], z[3] = z[1], z[4]  # the apps came to the left (bars()): their icon size with them
    return h, z


def caramos_own_help(mods=None):
    """Feedback & Help on CaramOS's own panels (CaramOS cổ điển: xfce.caramos_panels puts the system's back, never its
    plugins): [kind, settings] as xfce_layout gives it on that look, xfce4-caramos-plugin's caramos-feedback with
    feedback-1; None without it, the system's launcher."""
    if "feedback-1" not in plugin_features():
        return None
    mods = mods or load_modules()
    sel = resolve(mods, load_preset(CLASSIC)["modules"], "light")
    return next(([kind, settings] for p in xfce_layout(mods, sel) for i, kind, settings in p.get("own", [])
                 if i == XFCE_ITEMS["help"]), None)


def help_icon(m, o, lay, tray=None):
    """The size of Feedback & Help's icon on its bar, as Cinnamon draws it: the symbolic icon size of the zone that
    holds it (caramos-help is an IconApplet): tray, the tray's of a taskbar in blocks (xfce_trays: the look before
    legacy_sel), else panel_size's. xfce4-caramos-plugin's caramos-feedback draws it at that size (its "icon-size"):
    the launcher drew the panel's icon, which the bars' CSS scaled down to Cinnamon's."""
    if tray:
        return int(tray)
    _h, zones = panel_size(m, o, lay)
    where = next((z for z in ("left", "center", "right") if "help" in lay.get(z, ())), "right")
    return int(zones[3 + ("left", "center", "right").index(where)]) if len(zones) == 6 else 16


def block_line(o, prefix, palette, alpha):
    """The colour of a block's (or the bar's) "Viền", or "none": "auto" a hairline, none on a see-through block."""
    border = o.get(f"{prefix}_border", AUTO)
    if prefix == "bar" and border == AUTO:
        return "none"  # a joined bar's "Như kiểu này" is the shelf's: no line (the Windows bar's is "Viền mảnh")
    if border == "none" or (border in (AUTO, "hairline") and alpha <= 0):
        return "none"
    if border == "accent":
        return palette["ACCENT"]
    if border == "custom":
        return o.get(f"{prefix}_border_color", palette["LINE"])
    if border == AUTO and o.get(f"{prefix}_color") == AUTO and "ILINE" in palette:
        return palette["ILINE"]  # the islands' own colour: their own line, as "Ba cụm CaramOS" drew it
    return palette["LINE"]


def ink_on(colour, fg, palette, variant):
    """The text and icon colour that reads on a colour (None: the wallpaper, the theme's own ink)."""
    if fg != AUTO:
        return fg
    if colour is None or light_colour(colour) == (variant == "light"):
        return palette["TEXT"]
    return "#1b1b1b" if light_colour(colour) else "#ffffff"


def hover_on(ref, palette, variant):
    """The colour a patch on a block of colour ref lights in when pointed at: the theme's own, unless the block is dark
    in the light look or light in the dark one (QA 20/12: the Unity bar is dark in both, and the theme's black 6 % of
    the light look did not show on it)."""
    if ref is None or light_colour(ref) == (variant == "light"):
        return palette["HOVER"]
    return "rgba(0, 0, 0, 0.06)" if light_colour(ref) else "rgba(255, 255, 255, 0.08)"


def corners(value):
    """A block's "Bo góc" in px: "Tròn hẳn" as round as CSS takes it."""
    return 999 if value == PILL else int(value)


def blocks_env(o, lay, palette, vars_, variant):
    """The values style.css of the taskbar in blocks draws with, besides its options (compose())."""
    where = blocks_of(o, lay)
    vert = o["position"] == "left"
    h = panel_size({"blocks": BLOCKS}, o, lay)[0] - (2 if o["joined"] else 1) * int(o.get("float", 0))
    bar = o["bar_color"] if o["bar_color"] != AUTO else vars_["BAR"]
    balpha = 1 - int(o["bar_transparency"]) / 100

    def ref(name):
        """The colour a block's items stand on: its own, the joined bar's, else none (the wallpaper)."""
        c = o.get(f"{name}_color", NONE)
        if c not in (NONE, AUTO):
            return c
        if c == AUTO:
            return vars_["ISLAND"]
        return bar if o["joined"] else None
    tray_zone = next((z for z in ("right", "left", "center") if "tray" in where[z]), "right")
    apps_ref, tray_ref = ref("apps"), ref("tray")
    tone = "#ffffff" if variant == "light" else "#000000"
    return {"POS": o["position"], "VERT": vert, "H": h, "T": int(o["apps_icon"]) + 2 * int(o["pad"]) - 9,
            "BAR": bar, "BALPHA": round(balpha, 3), "BLINE": block_line(o, "bar", palette, balpha),
            "STRIP": bool(o["joined"] and not vert and (int(o["float"]) or o["bar_glass"] != "none")),
            # "Bo góc" of the whole bar, at most half its height: more cut strip.svg's nine parts across each other, a
            # second band along the bar (owner 19/12: "có 1 thanh dài ngoằng" at 32 px on a 48 px bar)
            "BAR_R": min(int(o["bar_radius"]), h // 2),
            "APPS_INK": ink_on(apps_ref, o["fg"], palette, variant), "APPS_REF": apps_ref or tone,
            "TRAY_REF": tray_ref or tone, "TRAY_ZONE": "panel" + tray_zone.capitalize(),
            "TRAY_HOVER": hover_on(tray_ref, palette, variant), "APPS_HOVER": hover_on(apps_ref, palette, variant),
            "TRAY_R": corners(o["tray_radius"]),
            "TRAY_MARGIN": 4 if corners(o["tray_radius"]) <= 8 else max(2, (h - 32) // 2),
            "PLATES": o["apps_active_color"] != NONE, "PLATE_R": corners(o["apps_radius"]),
            # The Start button in the apps' zone (the Windows look): lit as an app's tile (docs/design-system.md, mục 3)
            "START_WITH_APPS": any("start" in bs and "apps" in bs for bs in where.values()),
            # ... in the bar's middle: the group in the middle of the screen (acceptance B24)
            "START_MID": "start" in where["center"] and "apps" in where["center"],
            "FOCUSC": palette["FOCUS"] if o["apps_active_color"] in (AUTO, NONE) else o["apps_active_color"],
            # "Tự động": the accent's pill or arrow; a dot as the running ones (the Dock's and the bar's dots were)
            "MARKC": o["apps_mark_color"] if o["apps_mark_color"] != AUTO else
            ink_on(apps_ref, o["fg"], palette, variant) if o["apps_indicator"] == "dot" else palette["ACCENT"],
            "ACTIVE_V": o["apps_active_color"] if str(o["apps_active_color"]).startswith("#") else AUTO}


def blocks_zones(o, lay, env, variant):
    """[(zone, the values block.css draws it with)] for each zone of the taskbar in blocks that holds a block, its
    first block's colour, corners and outline. Not a zone that holds only the show-desktop corner (the top bar took
    the tray): no island round it."""
    out = []
    where = blocks_of(o, lay)
    joined = o["joined"]
    pad, flt = int(o["pad"]), int(o.get("float", 0))
    inner = min(4, max(1, pad - 4))
    outer = inner if joined or not flt else flt
    for zone in ("left", "center", "right"):
        names = where[zone]
        if not names or set(lay[zone]) <= {"show-desktop"}:
            continue
        lead = names[0]
        colour = o[f"{lead}_color"]
        if colour == AUTO:
            colour = env["ISLAND"]
        alpha = 1 - int(o[f"{lead}_transparency"]) / 100
        icon = block_icon(o, names)[0]
        island = env["H"] + (0 if joined else flt) - inner - outer
        r = corners(o[f"{lead}_radius"])
        out.append((zone, {**env, "Z": zone.capitalize(), "ZONE": zone, "LEAD": lead, "COLOR": colour,
                           "ALPHA": round(alpha, 3), "R": r, "RR": min(r, island // 2), "ICON": icon,
                           "LINEC": block_line(o, lead, env, alpha) if colour != NONE else "none",
                           "GLASS": o[f"{lead}_glass"], "INNER": inner, "OUTER": outer,
                           "INK": ink_on(None if colour == NONE else colour, o["fg"], env, variant)
                           if colour != NONE else (env["APPS_INK"] if lead == "apps" else
                                                   ink_on(env["BAR"] if joined else None, o["fg"], env, variant)),
                           "HAS_START": "start" in names, "HAS_APPS": "apps" in names, "HAS_TRAY": "tray" in names}))
    return out


# The tray's order each style had: "Thứ tự góc phải: Như kiểu này" of each.
STYLE_TRAY_ORDER = {"bar": "windows", "dock": "mac", "unity": "mac", "islands": "caramos", "shelf": "caramos"}
WORKSPACES_PLACE = {"none": "none", "left": "after-start", "right": "before-tray"}


def blocks_from_style(mods, use, options):
    """A taskbar of one of the five styles before the blocks (bar, dock, islands, shelf, unity) and its options as
    chosen (a look file's, a preset's: values left out take the style's defaults, light and dark both) -> the
    options of "blocks" that lay it out the same (bars(): the same items in the same zones) and draw it alike. Two
    differences, accepted in the design: Start in the right corner stands before the tray, not after it; Unity's trash
    is at the end of the apps, not with the tray."""
    m = mods["taskbar"][use]
    o = {x["key"]: x["default"] for x in m.get("options", [])}
    o.update({k: v for k, v in options.items() if k != "use"})
    for x in m.get("options", []):  # "was" (resolve()): the Windows bar's "Khoảng cách tới biểu tượng"
        if x.get("was") and x["key"] not in options:
            try:
                o[x["key"]] = clean(x, int(Expr({**o, **{k: by_variant(v, "light") for k, v in o.items()}})
                                            .eval(x["was"])), "light")  # within the style's own bounds, as resolve()
            except Exception:
                pass
    style = o.get("style") if use == "shelf" else None
    align = o.get("align", "center")
    apps_place = "left" if use == "unity" or align == "left" else "center"
    start = o.get("start_place", "left")
    if use == "unity":
        start = "left"
    if start == "apps":
        # Beside the apps; with no apps on the bar ("Ứng dụng trên thanh" off) it went to the left corner.
        start = apps_place if o.get("tasks", True) is not False else "left"
    icon = o.get("icon", 32)
    out = {
        "position": o.get("position", "left" if use == "unity" else "bottom"),
        "autohide": o.get("autohide", "false"),
        "fg": o.get("fg", AUTO),
        "start_place": start, "apps_place": apps_place, "tray_place": "right",
        "tasks": o.get("tasks", True),
        "apps_gap": o.get("gap", 16),
        "apps_active_color": o.get("active_color", AUTO),
        "apps_mark_color": o.get("mark_color", AUTO),
        "apps_labels": bool(o.get("labels", False)),
        "apps_trash": bool(o.get("trash", False)),
        "apps_indicator": o.get("indicator", "pill"),
        "apps_tile": bool(o.get("tile", False)) if use == "unity" else False,
        "apps_icon": icon,
        "workspaces": WORKSPACES_PLACE.get(o.get("workspaces_place", "none"), "none"),
        "workspaces_style": o.get("workspaces", "dots"),
        "tray_split": o.get("right_split", "one"),
        "tray_order": STYLE_TRAY_ORDER[use] if o.get("right_order", "caramos") == "caramos" else o["right_order"],
        "tray_clock": "center" if o.get("clock_place") == "center" else "here",
        "today_place": "tray" if use == "bar" and align == "left" else "left",
        "tray_show_desktop": bool(o.get("show_desktop", False)),
        "tray_pill_color": o.get("pill_color", AUTO),
    }
    none = {f"{b}_color": NONE for b in BLOCKS}
    # The apps' plates, marks and the tray's pills as each style drew them: "none" where it drew none (the Dock's
    # apps, the date and status pills but on the shelf), the shelf's own colours where its "auto" meant them.
    if use != "shelf":
        out["tray_pill_color"] = NONE
    if use == "bar":
        out.update(none, joined=True, bar_color=o["color"], bar_transparency=o["transparency"],
                   bar_radius=o["radius"], float=o["float"], bar_glass=o["glass"], pad=o["pad"], bar_border="hairline",
                   start_icon=24 if start != apps_place else icon, tray_icon=16, apps_radius=6, tray_radius=6)
    elif use == "dock":
        # Start in the right corner was at that zone's 18 px (dock/module.json "zones"), not the dock's icons.
        out.update(none, joined=False, apps_color=o["color"], apps_transparency=o["transparency"],
                   apps_radius=o["radius"], apps_glass=o["glass"], float=o["float"], pad=9,
                   start_icon=18 if start == "right" else icon,
                   tray_icon=18, tray_radius=6)
        if o.get("active_color", AUTO) == AUTO:
            out["apps_active_color"] = NONE  # as macOS: no plate under the icon pointed at, nor the one in use
    elif use == "unity":
        out.update(none, joined=True, bar_color=o["color"], bar_transparency=o["transparency"],
                   bar_glass=o["glass"], pad=8, start_icon=icon, tray_icon=18, apps_indicator=o["indicator"],
                   bar_border="custom", tray_radius=6,
                   bar_border_color={"light": "#444340", "dark": "#343331"})  # its line, white 10 % on its colour
    elif use == "islands" or style == "islands":
        # Three islands (the shelf's "Ba cụm": Start is the round khế, no island round it).
        colour = o["color"]  # "auto": the blocks' own, the islands' colours (vars ISLAND)
        islands = ("apps", "tray") if use == "shelf" else BLOCKS
        out.update(none, joined=False, pad=8, start_icon=icon, float=0,
                   tray_icon=max(18, int(icon) - 14))
        for b in islands:
            out.update({f"{b}_color": colour, f"{b}_transparency": o["transparency"], f"{b}_radius": PILL,
                        f"{b}_border": o.get("border", "auto")})
            if o.get("border") == "custom":
                out[f"{b}_border_color"] = o["border_color"]
        if use == "islands":
            out["apps_indicator"] = "dot"
        else:
            out.update(shelf_marks(o))
    else:
        # "Một thanh liền": one shelf, the tray's date and status as pills on it.
        border = o.get("border", AUTO)
        out.update(none, joined=True, bar_color=o["color"], bar_transparency=o["transparency"],
                   bar_radius=o["radius"], float=o["float"], bar_border=border, pad=8,
                   start_icon=24, tray_icon=max(18, int(icon) - 14), apps_radius=12, tray_radius=PILL,
                   **shelf_marks(o))
        if border == "custom":
            out["bar_border_color"] = o["border_color"]
    return out


def shelf_marks(o):
    """The shelf's plate under the app in use and its orange mark, where its "auto" meant them."""
    out = {}
    if o.get("active_color", AUTO) == AUTO:
        out["apps_active_color"] = {"light": "#d8e3db", "dark": "#2b322d"}
    if o.get("mark_color", AUTO) == AUTO:
        out["apps_mark_color"] = "#f9a825"
    return out


LEGACY_TRAY_ORDER = {v: "caramos" for v in STYLE_TRAY_ORDER.values()}


def style_from_blocks(mods, o):
    """The style before the blocks nearest a taskbar in blocks (o: its options, resolved) and that style's options:
    Xfce draws its bars from them until its panels go by blocks too (design, PR 4). For a look made from a style it is
    that style as it was (blocks_from_style the other way); for one changed by hand, the nearest."""
    if o["position"] == "left":
        use = "unity"
    elif o["joined"]:
        use = "bar" if o["tray_pill_color"] == NONE else "shelf"
    elif o["start_color"] == NONE and o["tray_color"] == NONE:
        use = "dock"
    elif o["start_color"] == NONE:
        use = "shelf"  # its "Ba cụm": the round khế, no island round it
    else:
        use = "islands"
    m = mods["taskbar"][use]
    keys = {x["key"]: x for x in m["options"]}
    # The islands' colour, corners and outline: the apps' block's, or the first block that has a colour (the Hyprland
    # look's apps have none: its islands took CaramOS's cream from panel-islands.css, not its own #eff1f5, QA 20/12).
    lead = next((b for b in ("apps", "start", "tray") if o[f"{b}_color"] != NONE), "apps") if not o["joined"] else None

    def pick(key, value):
        if key in keys:
            out[key] = value
    out = {"use": use}
    apps_left = o["apps_place"] == "left"
    pick("position", o["position"] if o["position"] != "left" else "bottom")
    pick("align", "left" if apps_left else "center")
    pick("start_place", "apps" if o["start_place"] == o["apps_place"] else o["start_place"]
         if o["start_place"] in ("left", "right") else "left")
    pick("clock_place", "center" if o["tray_clock"] == "center" else "right")
    pick("workspaces_place", {v: k for k, v in WORKSPACES_PLACE.items()}.get(o["workspaces"], "none"))
    pick("workspaces", o["workspaces_style"])
    pick("right_order", LEGACY_TRAY_ORDER.get(o["tray_order"], o["tray_order"]))
    pick("right_split", o["tray_split"])
    pick("show_desktop", o["tray_show_desktop"])
    pick("labels", o["apps_labels"])
    pick("trash", o["apps_trash"])
    pick("tasks", o["tasks"])
    pick("icon", o["apps_icon"])
    pick("indicator", o["apps_indicator"])
    pick("gap", o["apps_gap"])
    pick("autohide", o["autohide"])
    pick("fg", o["fg"])
    pick("tile", o["apps_tile"])
    pick("pad", o["pad"])
    pick("mark_color", o["apps_mark_color"])
    if o["apps_active_color"] not in (NONE,):
        pick("active_color", o["apps_active_color"])
    if o["joined"]:
        pick("color", o["bar_color"])
        pick("transparency", o["bar_transparency"])
        pick("radius", o["bar_radius"])
        pick("float", o["float"])
        pick("glass", o["bar_glass"])
        pick("style", "shelf")
        pick("border", o["bar_border"])
        pick("border_color", o["bar_border_color"])
    else:
        pick("style", "islands")
        pick("color", o[f"{lead}_color"])
        pick("transparency", o[f"{lead}_transparency"])
        pick("radius", 24 if o[f"{lead}_radius"] == PILL else o[f"{lead}_radius"])
        pick("float", o["float"])
        pick("glass", o[f"{lead}_glass"])
        pick("border", o[f"{lead}_border"])
        pick("border_color", o[f"{lead}_border_color"])
    if o["tray_pill_color"] != NONE:
        pick("pill_color", o["tray_pill_color"])
    return use, out


def legacy_sel(mods, sel, variant="light"):
    """sel with its taskbar in blocks as the nearest style before them (style_from_blocks): what Xfce draws."""
    tb = sel.get("taskbar", {})
    if tb.get("use") not in mods["taskbar"] or "blocks" not in mods["taskbar"][tb["use"]]:
        return sel
    _use, old = style_from_blocks(mods, tb)
    m = mods["taskbar"][old["use"]]
    cleaned = {x["key"]: clean(x, old.get(x["key"]), variant) for x in m["options"]}
    for x in m["options"]:  # a colour blocks_from_style wrote for the style's "auto" is its "auto" again
        own = {by_variant(x.get("tone"), variant), by_variant(m.get("vars", {}), variant).get("MARK")
               if x["key"] == "mark_color" else None} - {None}
        if x.get("auto") and cleaned[x["key"]] in own:
            cleaned[x["key"]] = AUTO
    if isinstance(old.get("icon"), int):
        # The size picked, not the biggest that style had (32 px the shelf, 40 the islands, 48 the bar): past it "Cỡ biểu
        # tượng" changed nothing on Xfce.
        cleaned["icon"] = old["icon"]
    return {**sel, "taskbar": {"use": old["use"], **cleaned}}


def blocks_look(mods, chosen):
    """A look's modules with a taskbar of a style before the blocks made "blocks" (blocks_from_style). "Hôm nay"
    stays on only where the taskbar showed it (Dải liền): the other styles had no place for it, though Ngày giờ said
    "Có", so the bar keeps what it showed and the page says what it shows."""
    tb = chosen.get("taskbar")
    if not isinstance(tb, dict) or tb.get("use") not in mods["taskbar"] or "blocks" in mods["taskbar"][tb["use"]]:
        return chosen
    out = dict(chosen)
    out["taskbar"] = {"use": "blocks", **blocks_from_style(mods, tb["use"], tb)}
    if tb["use"] != "bar" and isinstance(out.get("today"), dict) and out["today"].get("use") == "today":
        out["today"] = {**out["today"], "use": "none"}
    return out


# "Chọn nhanh" of the taskbar page: the five styles before the blocks, each a fill of the whole bar and its blocks.
QUICK_PICKS = ("bar", "dock", "islands", "shelf", "unity")
QUICK_KEEP = ("autohide",)  # how the bar behaves, not how it looks: a quick pick leaves it as it is


def quick_pick(mods, style, taskbar=None):
    """The taskbar a quick pick fills in: the style's options as blocks (a light and a dark value where the style has
    them), with what QUICK_KEEP names of the taskbar as it is."""
    out = {"use": "blocks", **blocks_from_style(mods, style, {})}
    for o in mods["taskbar"]["blocks"]["options"]:
        # the bar's and the blocks' own colour, light and dark, is their "Tự động" (vars BAR, ISLAND)
        if o["key"] in ("bar_color", "start_color", "apps_color", "tray_color") and o.get("tone") and \
                all(by_variant(out.get(o["key"]), v) == by_variant(o["tone"], v) for v in ("light", "dark")):
            out[o["key"]] = AUTO
    for key in QUICK_KEEP:
        if taskbar and key in taskbar:
            out[key] = taskbar[key]
    return out


def quick_match(mods, taskbar, variant):
    """The quick pick a taskbar (resolved) is exactly, else None: its tile has the picked border, the sidebar says its
    name; changed in anything, "Tùy chỉnh"."""
    for style in QUICK_PICKS:
        if resolve(mods, {"taskbar": quick_pick(mods, style, taskbar)}, variant)["taskbar"] == taskbar:
            return style
    return None


def shared_place(mods, taskbar):
    """{block: the block before it in the same place} of a taskbar (resolved): blocks sharing a zone share its
    background, the first one's (Start, the apps, the tray), so the later one's colour and shape do nothing."""
    m = mods["taskbar"]["blocks"]
    out, first = {}, {}
    for b in m["blocks"]:
        place = taskbar.get(f"{b}_place")
        if place in first:
            out[b] = first[place]
        else:
            first[place] = b
    return out


def layout(mods, sel):
    applets, heights, hide, zones, enabled = [], [], [], [], []
    for n, (side, m, o, lay) in enumerate(bars(mods, sel), start=1):
        enabled.append(f"{n}:0:{side}")
        h, z = panel_size(m, o, lay)
        heights.append(f"{n}:{h}")
        hide.append(f"{n}:{o.get('autohide', 'false')}")
        zones.append((n, *z))
        for z, items in lay.items():
            for order, item in enumerate(items):
                uuid, inst = ITEMS[item]
                applets.append(f"panel{n}:{z}:{order}:{uuid}:{inst}")
    return {"panels-enabled": enabled, "enabled-applets": applets, "panels-height": heights,
            "panels-autohide": hide, "zones": zones}


KEYBOARD = ("keyboard@cinnamon.org", 26)


def types_with_ibus():
    """Whether this account chose IBus (its engines are among Cinnamon's input sources) in place of Lotus. Lotus shows
    its V in the tray itself; for IBus the bars had nothing that says which engine is on."""
    import apply
    try:
        own = (HOME / ".config/caramos/input-method").read_text(encoding="utf-8").strip() == "own"
    except (OSError, ValueError):
        own = False
    try:
        own = own or re.search(r"(?m)^\s*run_im\s+ibus\b", (HOME / ".xinputrc").read_text(encoding="utf-8")) is not None
    except (OSError, ValueError):
        pass
    return own and "('ibus', " in apply.run("gsettings", "get", "org.cinnamon.desktop.input-sources", "sources")


def with_keyboard(applets):
    """enabled-applets with Cinnamon's own sign of the input method right after the tray. For an account with IBus alone:
    beside Lotus the applet would tell Cinnamon's tray that it stands for the input method."""
    out, order = [], {}
    for applet in applets:
        panel, zone, _, uuid, inst = applet.split(":")
        for item in [(uuid, inst)] + ([KEYBOARD] if uuid == ITEMS["tray"][0] else []):
            n = order[panel, zone] = order.get((panel, zone), -1) + 1
            out.append(f"{panel}:{zone}:{n}:{item[0]}:{item[1]}")
    return out


def luminance(hexcolor):
    h = hexcolor.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def start_bar_dark(mods, sel, variant):
    """Whether the bar with the Start button is dark: the top bar when it holds it, else the taskbar. Its text colour
    says it best (a see-through top bar is as dark as its text is light), then its own colour, then the look's light
    or dark (a bar in the theme's colours)."""
    top = sel["topbar"]
    on_top = top["use"] != "none" and "start" in (mods["topbar"][top["use"]].get("layout") or {}).get("left", []) \
        and top.get("start_here", True)
    slot = "topbar" if on_top else "taskbar"
    o = sel[slot]
    if isinstance(o.get("fg"), str) and o["fg"] != AUTO:
        return luminance(o["fg"]) > 0.5
    colour = o.get("color")
    if "start_color" in o:  # the taskbar in blocks: Start's own block, else the joined bar it stands on
        vars_ = by_variant(mods[slot][o["use"]].get("vars", {}), variant)
        colour = o["start_color"] if o["start_color"] != NONE else o["bar_color"] if o["joined"] else None
        colour = (vars_.get("ISLAND") if o["start_color"] == AUTO else vars_.get("BAR")) if colour == AUTO else colour
    if isinstance(colour, str) and colour != AUTO:
        return luminance(colour) < 0.5
    return variant == "dark"


def own_logo():
    """The person's own Start logo, if they picked one."""
    return next(iter(sorted(OWN_LOGO.glob("logo-custom-*.png"))), None) if OWN_LOGO.is_dir() else None


def save_own_logo(png):
    """Keep `png` (a 256 px PNG CaramOS Looks made from the picture picked) as the own Start logo. A new name for every
    picture: Cinnamon keeps the picture of a name it has shown."""
    import hashlib
    OWN_LOGO.mkdir(parents=True, exist_ok=True)
    path = OWN_LOGO / f"logo-custom-{hashlib.sha256(png).hexdigest()[:12]}.png"
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(png)
    tmp.replace(path)
    for old in OWN_LOGO.glob("logo-custom-*.png"):
        if old != path:
            old.unlink(missing_ok=True)
    return path


def start_logo(mods, sel, variant):
    """The khế module's logo: (its file, whether it turns on hover). A choice may name its picture, or one for a dark
    bar and one for a light bar (white and dark grey: either would vanish on the other). The own picture is the
    person's; without it (a look file from another computer, another account) the module's default."""
    sb = sel["start-button"]
    opt = next(o for o in mods["start-button"]["khe"]["options"] if o["key"] == "icon")
    c = next((c for c in opt["choices"] if c["value"] == sb["icon"]), {})
    if c.get("custom") or c.get("value") == "caramos":  # "Như CaramOS" is the account's own: never asked for here
        own = own_logo() if c.get("custom") else None
        if own:
            return own, False
        c = next(c for c in opt["choices"] if c["value"] == opt["default"])
    if "dark_bar" in c:
        stem = c["dark_bar"] if start_bar_dark(mods, sel, variant) else c["light_bar"]
    else:
        stem = c.get("picture", sb["icon"])
    found = next((HERE / "start").glob(f"{stem}.*"), None)
    if found is None:  # was a bare StopIteration from deep in apply (16/12, a VM copy without start/)
        raise MissingFile(HERE / "start" / f"{stem}.*")
    return found, bool(c.get("spin"))


class MissingFile(Exception):
    """A file CaramOS Looks comes with is not there: the copy in use is incomplete, and reinstalling it mends it."""


# Panel items on Xfce and the panel plugin behind each (CaramOS Xfce's xfce4-panel.xml); the others have none there.
# The Control Center's plugin holds the clock. Separators a look adds get ids from XFCE_SEPARATORS up.
# The clock's tooltip once a look has its own clock format. Cinnamon then reads "custom-tooltip-format", whose default
# "%A, %B %e, %H:%M" has no translation: "Thứ năm, Tháng 12 10, 17:30". The date as CaramOS writes it instead.
def clock_time(fmt, hours, seconds):
    """A clock format with "Kiểu giờ" and "Hiện giây": 12 hours is "9:41 AM" (%p; CaramOS's dates say AM and PM)."""
    time = "%H:%M:%S" if seconds else "%H:%M"
    if hours == "12":
        time = time.replace("%H", "%-I") + " %p"
    return fmt.replace("%H:%M", time)


TIME_PART = re.compile(r"%[-_0^#]?[OE]?[HIklMSpPrRTX]")
DATE_PART = re.compile(r"%[-_0^#]?[OE]?[aAbBcdeFhjmuwxyYD]")


def vertical_clock(fmt):
    """A clock format for a bar down the side, no line wider than the bar (owner's machine, 18/12: "8/12 10/1…"
    cut at both ends): each word of the time on its own line ("9:41" over "AM"), the day and month under it when the
    format shows a date. Cinnamon's own clock does the same there ("%H%n%M"), but not with a format of the look's."""
    parts = fmt.split()
    time = [w for w in parts if TIME_PART.search(w)]
    lines = time + (["%d/%m"] if any(DATE_PART.search(w) for w in parts if w not in time) else [])
    return "%n".join(lines) or fmt


def vertical_items(mods, sel):
    """The items on a bar down the side of the screen (the taskbar on the left), none without one."""
    return {i for side, _m, _o, lay in bars(mods, sel) if side in ("left", "right") for z in lay.values() for i in z}


CLOCK_TIP = {"vi": "%A, ngày %-e tháng %-m năm %Y", "en": "%A, %B %-e, %Y"}
XFCE_ITEMS = {"start": 1, "tasks": 2, "tray": 3, "control-center": 5, "clock": 5, "help": 6, "show-desktop": 15}
XFCE_SEPARATORS = 100
# "Hiện tên cửa sổ" on Xfce: docklike shows no names, so xfce4-panel's own window list takes its place, a button per
# window with its name after the icon, and the pinned apps sit before it as launchers, one each, as Quick Launch did
# on Windows XP (the window list holds no pins). The look writes these plugins itself, from 200 on.
XFCE_TASKLIST = 200
XFCE_QUICK = 201
XFCE_QUICK_MAX = 20
# "Thùng rác" of the dock and of Unity on Xfce: a launcher the look writes itself (xfce.TRASH_XFCE opens Thunar's trash),
# in the place of Cinnamon's panel launchers ("launchers" in the layout).
XFCE_TRASH = 230
XFCE_TRASH_FILE = pathlib.Path.home() / ".local/share/applications/caramos-trash-xfce.desktop"
# "Tên ứng dụng đang dùng" of the top bar on Xfce: xfce4-caramos-plugin's caramos-appname (appname-1), its "bold"
# the option "Tên ứng dụng chữ đậm".
XFCE_APPNAME = 260
# "Hôm nay" on Xfce: xfce4-caramos-plugin's caramos-today (today-1), at the start of the Windows bar. Its "lunar" and
# "weekday" are written under this id (xfce.write_today) only when they differ from the plugin's defaults.
XFCE_TODAY = 270
# "Đồng hồ ở giữa thanh" on Xfce: xfce4-caramos-plugin's caramos-clock (clock-2: the Control Center's clock, its lunar
# date and calendar, as a panel item), or Xfce's own clock plugin with an older plugin (no lunar date), alone in the
# middle. The Control Center hides its own clock while a panel holds either (cc-panelclock.c).
XFCE_CLOCK = 240
# The CSS's names for the middle clock's button and its time (xfce_center_clock): Xfce's clock, caramos-clock.
XFCE_CLOCK_CSS = {"clock": ("#clock-240 button", "#clock-240 label"),
                  "caramos-clock": ("#caramos-clock-240 #clock-button", "#caramos-clock-240 #clock-button label")}
# "Không gian làm việc" on Xfce: Xfce's pager, one row of buttons (the look's CSS draws them as dots).
XFCE_PAGER = 250
XFCE_PAGER_SETTINGS = {"rows": ["uint", 1], "miniature-view": ["bool", False]}
TASKLIST_SETTINGS = {"show-labels": ("bool", True), "grouping": ("uint", 0), "flat-buttons": ("bool", True),
                     "show-handle": ("bool", False), "sort-order": ("uint", 1), "include-all-workspaces": ("bool", False)}
XFCE_EDGES = {"bottom": 12, "top": 11, "left": 5}  # xfce4-panel's snap positions along a whole edge
XFCE_ISLANDS = (("left", 8), ("center", 10), ("right", 4))  # bottom left, middle, right: CaramOS's three panels
XFCE_ISLANDS_TOP = (("left", 6), ("center", 9), ("right", 2))  # the same along the top edge
# The room the tray, the status, the Control Center's clock ("Wednesday 10:06, 16 December") and Feedback & Help take
# in a corner, measured on the VM (xfce4-caramos-plugin 2.3.0): the dock with no top bar keeps clear of it
# (xfce.dock_fit).
XFCE_DOCK_SIDE = 420
# The same with the look's own short clock (xfce_clock, plugin 2.4.0): 271 px for "Wed 16 Dec  11:18" on the VM, and
# room for the Vietnamese "T4 16 thg 12  11:18" (some 35 px longer).
XFCE_DOCK_SIDE_SHORT = 310
XFCE_HIDE = {"false": 0, "intel": 1, "true": 2}  # autohide-behavior: never, when a window covers it, always


# Parts of a look that CaramOS Xfce has no counterpart for: CaramOS Looks does not show them there. Options are marked
# in module.json ("xfce": false); on Xfce they keep their defaults.
XFCE_SLOTS_OFF = ("control-center", "today", "clock", "status")
# What the installed xfce4-caramos-plugin can do, a word a line (docs/xfce-plugin-spec-status.md, section 1): a part
# above comes to Xfce once the plugin has it.
PLUGIN_FEATURES = pathlib.Path("/usr/share/xfce4-caramos-plugin/features")
XFCE_SLOT_FEATURES = {"clock": "clock-1", "status": "status-1", "control-center": "cc-tiles", "today": "today-1"}
# Parts whose page has no "Kiểu" on Xfce: none (owner 20/12, "xfce PHẢI GIỐNG CINNAMON"; tests/test_parity.py fails
# on one). The Control Center's styles reach the plugin through active.json (cc-look.c) and each style's gtk.css.
XFCE_NO_STYLES = ()
# An option or a choice marked "xfce": "<feature>" instead of false comes to Xfce with that feature (xfce_off), one of:
XFCE_FEATURES = ("clock-1", "appname-1", "launcher-1", "cc-tiles", "launcher-2", "status-2", "today-2",
                 "launchpad-1", "launcher-3", "appname-2", "start-hidden-1", "launcher-4",
                 "launcher-5", "launcher-6", "start-spin-1", "feedback-1", "hot-corner-1")


def plugin_features():
    """The words of xfce4-caramos-plugin's features file; none without the file (the plugin 1.x, Cinnamon)."""
    try:
        return set(PLUGIN_FEATURES.read_text(encoding="utf-8").split())
    except (OSError, UnicodeDecodeError):
        return set()


def xfce_slots_off():
    """XFCE_SLOTS_OFF without those the installed plugin has (XFCE_SLOT_FEATURES)."""
    have = plugin_features()
    return tuple(s for s in XFCE_SLOTS_OFF if XFCE_SLOT_FEATURES.get(s) not in have)


def xfce_clock(sel):
    """The clock settings of xfce4-caramos-plugin (clock-1, docs/xfce-plugin-spec-clock.md) for the look's "Đồng hồ":
    {property: (type, value)}. None for the plugin's own clock: CaramOS's, and the date pill of "Ngày và âm lịch", which
    the plugin draws itself under such a look (it reads active.json). None without clock-1: the plugin's clock as it
    is, the part hidden (xfce_slots_off)."""
    c = sel["clock"]
    if c["format"] in ("caramos", "date-lunar") or "clock-1" not in plugin_features():
        return None
    fmt_ = clock_time({"date": "%-d/%-m"}.get(c["format"], clock_format(c)), c.get("hours", "24"), c.get("seconds", False))
    return {"clock-format": ("string", fmt_ if words.TIME_LANG == "vi" else fmt_.replace(" thg %m", " %b")),
            "clock-seconds": ("bool", bool(c.get("seconds", False))), "clock-lunar": ("string", "none")}


def xfce_off(x, have=None):
    """An option's or a choice's "xfce": false, or a plugin feature (XFCE_SLOT_FEATURES) the installed plugin lacks."""
    v = x.get("xfce")
    return v is False or (isinstance(v, str) and v not in (plugin_features() if have is None else have))


def module_options(m):
    """A module's options as CaramOS Looks shows them: a shared one the module cannot do ("cannot": the Start menus'
    "Số cột" on the Windows 11 Start) with "cannot": the module's name, greyed out with it; the choices it cannot do
    ("cannot_choices") left out. Owner (17/12): nothing silently ineffective."""
    no, hide = set(m.get("cannot", [])), m.get("cannot_choices", {})
    out = []
    for o in m.get("options", []):
        if o["key"] in hide:
            o = {**o, "choices": [c for c in o["choices"] if c["value"] not in hide[o["key"]]]}
        out.append({**o, "cannot": m["name"]} if o["key"] in no else o)
    return out


def not_applying(o, chosen):
    """An option's "applies" ({option: [values]}: "Bo góc" only for "Một thanh nổi") that the part's chosen options do
    not meet: {option: [values]}, {} when it applies. CaramOS Looks greys such an option out (it changes nothing).
    "applies_not" ({option: [values]}: "Cỡ" of the Start button not with the logo "Như CaramOS") the same the other
    way: those it does not apply with, under the key ("not", option). "applies_not_all" the same when every one of
    its options has such a value, under its first: "Làm mờ ảnh" not with "Màu trơn" as Ảnh and as Ảnh khi dùng chế độ
    tối (or none). A value ending in "*" stands for every value starting so ("solid:*", any "Màu trơn")."""
    def among(value, values):
        return any(value == v or (v.endswith("*") and isinstance(value, str) and value.startswith(v[:-1]))
                   for v in values)
    out = {k: v for k, v in o.get("applies", {}).items() if chosen.get(k) not in v}
    out |= {("not", k): v for k, v in o.get("applies_not", {}).items() if among(chosen.get(k), v)}
    every = o.get("applies_not_all", {})
    if every and all(among(chosen.get(k), v) for k, v in every.items()):
        k = next(iter(every))
        out[("not", k)] = every[k]
    return out


# What CaramOS Looks calls a value that stands for many (not_applying's "*") when it says why an option is greyed out.
VALUE_NAMES = {"solid:*": tr("Màu trơn")}


def xfce_options(m, o, variant="light"):
    """A module's selected options as Xfce has them: those marked "xfce": false at their defaults, and so a choice
    picked among those marked "xfce": false (xfce_option: Xfce does not show them; a default is never one)."""
    have = plugin_features()

    def hidden(x):
        return xfce_off(x, have) or o.get(x["key"]) in [c["value"] for c in x.get("choices", []) if xfce_off(c, have)]
    off = {x["key"]: clean(x, None, variant) for x in m.get("options", []) if hidden(x)}
    return {**o, **off}


def xfce_description(m):
    """A style's "description_xfce" (what it is on Xfce where that is not what its name says: Whisker's grid), None
    once the plugin has its "until" feature (Launchpad with launchpad-1 is Launchpad)."""
    d = m.get("description_xfce")
    return None if not d or d.get("until") in plugin_features() else d


def xfce_option(o):
    """An option as Xfce shows it: without its choices marked "xfce": false (a Thanh trên in "Một thanh nổi" is only
    Cinnamon's), its slider only up to "xfce_max". The same option when it has neither."""
    have = plugin_features()
    if "xfce_max" in o:
        o = {**o, "max": o["xfce_max"]}
    if not any(xfce_off(c, have) for c in o.get("choices", [])):
        return o
    return {**o, "choices": [c for c in o["choices"] if not xfce_off(c, have)]}


def xfce_part(m, o, key, default):
    """A module's "xfce" {key}: a value, or one picked by an option ({"by": option, value: ...}: the shelf's "Kiểu
    kệ" is one bar or CaramOS's islands)."""
    v = m.get("xfce", {}).get(key, default)
    return v[str(o.get(v["by"]))] if isinstance(v, dict) and "by" in v else v


def xfce_trays(mods, sel):
    """{edge: (the tray's icon size, {zone: items})} of the taskbar in blocks, what the nearest style before the blocks
    (legacy_sel) does not carry: the tray's icons as Cinnamon draws them ("Cỡ biểu tượng" of Khay, #229, its tray
    zone's size), and where "Hôm nay" is (CaramOS's shelf had no place for it)."""
    return {side: (panel_size(m, o, lay)[1][5], lay) for side, m, o, lay in bars(mods, sel) if "blocks" in m}


def xfce_today(lay, blocks_lay):
    """lay (bars() of the nearest style) with "Hôm nay" where the taskbar in blocks has it (blocks_lay), when the
    style left it out: owner's check (18/12), CaramOS's look with Hôm nay on had none on Xfce."""
    if blocks_lay is None or any("today" in z for z in lay.values()):
        return lay
    for zone, items in blocks_lay.items():
        if "today" in items:
            lay = {z: list(i) for z, i in lay.items()}
            before = items[:items.index("today")]
            at = max((lay[zone].index(i) + 1 for i in before if i in lay[zone]), default=0)
            lay[zone].insert(at, "today")
    return lay


def xfce_layout(mods, sel, pins=None, trays=None):
    """The look's Xfce panels, in the order of bars(): [{"slot", "module", "position", "length", "size", "icon",
    "autohide", "vertical", "background", "plugins": [ids]}], and "own": [[id, type, {property: [type, value]}]] on
    a panel that holds plugins the look writes itself (the window list of "Hiện tên cửa sổ" and the pins before it,
    xfce_quick(pins)). A module's "xfce": {"panel"} says how its bar is laid
    out: "bar" (the default) a whole edge with its zones apart, "islands" a panel per zone as CaramOS has them, "dock"
    one panel in the middle of its edge, as long as what it holds. {"background"} says what paints it: "clear" (the
    default: the panel draws nothing, the module's CSS paints its plugins, as the islands), "theme" (the module's CSS
    paints the panel window; one such panel per look, the CSS cannot tell panels apart) or "color" (xfce4-panel
    paints it in the option "color", less "transparency" %): background [r, g, b, a] or "theme". "fill" [r, g, b, a] is
    the colour the panel shows, either way ([0, 0, 0, 0] when clear, unless {"fill": ["color"]} says the CSS paints
    the plugins in the option "color": the islands, once the person picked their colour). trays: xfce_trays() of the
    look before legacy_sel, for a sel already made the nearest style."""
    trays = xfce_trays(mods, sel) if trays is None else trays
    sel = legacy_sel(mods, sel)  # Xfce draws the taskbar in blocks as the nearest style before them
    seps = iter(range(XFCE_SEPARATORS, XFCE_SEPARATORS + 100))
    panels = []
    for side, m, o, lay in bars(mods, sel):
        o = xfce_options(m, o)
        if m["id"] == "unity" and any("tasks" in items for items in lay.values()):
            # Unity's trash at the end of the apps, after a thin line, as on Cinnamon (blocks_from_style; QA 20/12:
            # it sat at the bottom of the screen): the line and its place are taskbar/unity/xfce.css's.
            lay = {z: [i for i in items if i != "launchers"] for z, items in lay.items()}
            zone = next(z for z, items in lay.items() if "tasks" in items)
            lay[zone].insert(lay[zone].index("tasks") + 1, "launchers")
        if m["slot"] == "taskbar" and side in trays:
            lay = xfce_today(lay, trays[side][1])
        own = []
        if o.get("labels") and side != "left" and any("tasks" in items for items in lay.values()):
            quick = xfce_quick(pins)
            own = [[XFCE_QUICK + n, "launcher", {"items": ["string", [f]]}] for n, f in enumerate(quick)]
            own.append([XFCE_TASKLIST, "tasklist", {k: list(v) for k, v in TASKLIST_SETTINGS.items()}])

        if o.get("trash") and any("launchers" in items for items in lay.values()):
            own.append([XFCE_TRASH, "launcher", {"items": ["string", [str(XFCE_TRASH_FILE)]]}])

        if "clock" in lay["center"]:
            own.append([XFCE_CLOCK, *xfce_center_clock(sel)])

        if any("workspaces" in items for items in lay.values()):
            if "workspaces-1" in plugin_features():  # caramos-workspaces: the dot in use longer, as on Cinnamon
                own.append([XFCE_PAGER, "caramos-workspaces", {"style": ["string", o.get("workspaces", "dots")]}])
            else:
                own.append([XFCE_PAGER, "pager", {k: list(v) for k, v in XFCE_PAGER_SETTINGS.items()}])

        if any("appname" in items for items in lay.values()) and "appname-1" in plugin_features():
            appname = {"bold": ["bool", bool(o.get("bold", True))]}
            if "appname-2" in plugin_features():  # "Ẩn thanh tiêu đề khi phóng to": the window's buttons, left
                bare = max_titleless(mods, sel)
                appname.update({"buttons": ["string", "all" if bare else "none"],
                                "buttons-when": ["string", "maximised"], "buttons-side": ["string", "left"]})
            own.append([XFCE_APPNAME, "caramos-appname", appname])

        if any("today" in items for items in lay.values()) and "today-1" in plugin_features():
            # "Hôm nay": its options are xfce.write_today's (look["today-options"]), none here
            own.append([XFCE_TODAY, "caramos-today", {}])

        if any("help" in items for items in lay.values()) and "feedback-1" in plugin_features():
            # Feedback & Help as Cinnamon's applet (X8): the plugin's button as wide as its icon and CSS, and its menu,
            # in the place of xfce4-panel's launcher (a square as wide as the panel is high, opening the window). Its
            # icon at the size the launcher's was drawn to (the bars' xfce.css scaled the panel's icon down to it).
            tray = trays[side][0] if m["slot"] == "taskbar" and side in trays else None
            own.append([XFCE_ITEMS["help"], "caramos-feedback", {"icon-size": ["uint", help_icon(m, o, lay, tray)]}])

        def plugins_of(item):
            if item == "workspaces":
                return [XFCE_PAGER]
            if item == "tasks" and own and o.get("labels") and side != "left":
                return [i for i, _, _ in own
                        if i not in (XFCE_TRASH, XFCE_CLOCK, XFCE_PAGER, XFCE_APPNAME, XFCE_TODAY, XFCE_ITEMS["help"])]
            if item == "launchers":
                return [i for i, _, _ in own if i == XFCE_TRASH]
            if item == "clock" and "clock" in lay["center"]:
                return [XFCE_CLOCK]
            if item == "appname":
                return [i for i, _, _ in own if i == XFCE_APPNAME]
            if item == "today":
                return [i for i, _, _ in own if i == XFCE_TODAY]
            return [XFCE_ITEMS[item]] if item in XFCE_ITEMS else []
        ids = {z: list(dict.fromkeys(i for item in items for i in plugins_of(item))) for z, items in lay.items()}
        size, zones = panel_size(m, o, lay)
        base = {"slot": m["slot"], "module": m["id"], "size": size,
                "icon": int(o.get("icon", o.get("apps_icon", 16))),
                "autohide": XFCE_HIDE[str(o.get("autohide", "false"))],
                # the tray's icons as Cinnamon's on the same bar: its right zone's symbolic size (zones[5])
                "tray": trays[side][0] if m["slot"] == "taskbar" and side in trays else
                zones[5] if m.get("panel", {}).get("zones") or "blocks" in m else 16,
                "vertical": side == "left", **({"own": own} if own else {})}
        kind = xfce_part(m, o, "panel", "bar")
        paint = xfce_part(m, o, "background", "clear")
        colour = str(o.get("color", "#000000"))
        shown = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)] + [1 - int(o.get("transparency", 0)) / 100] \
            if colour.startswith("#") else None
        # A clear panel shows what the module's CSS paints: the islands' own colour once the person picked one.
        painted = paint != "clear" or "color" in m.get("xfce", {}).get("fill", [])
        base["fill"] = shown if shown and painted else [0.0, 0.0, 0.0, 0.0]
        base["background"] = "theme" if paint == "theme" else [0.0, 0.0, 0.0, 0.0] if paint == "clear" else base["fill"]
        if kind == "islands":
            # The right island's icons are the tray's, 16 px (CaramOS's panel-3); the top bar's its "Cỡ biểu tượng".
            panels += [{**base, "position": pos, "length": 1, "plugins": ids[z],
                        **({"icon": 16} if z == "right" and m["slot"] != "topbar" else {})}
                       for z, pos in (XFCE_ISLANDS_TOP if side == "top" else XFCE_ISLANDS) if ids[z]]
        elif kind == "dock" and side in ("bottom", "top") and (ids["left"] or ids["right"]):
            # With no top bar the Start button, the tray and the clock come down to the dock: on Cinnamon they sit at
            # the two ends of its see-through panel, the shelf in the middle. Here as CaramOS's islands: a see-through
            # panel in each corner, at the top bar's icon size (16 px), and the shelf alone in the middle, centred
            # (owner 16/12). "fit": the room the corners take at each side, so that xfce.py sizes the shelf's icons
            # down to the screen's width when they would run into the corners (docklike does not shrink).
            side_room = XFCE_DOCK_SIDE_SHORT if xfce_clock(sel) else XFCE_DOCK_SIDE
            for z, pos in (XFCE_ISLANDS_TOP if side == "top" else XFCE_ISLANDS):
                if ids[z]:
                    panels.append({**base, "position": pos, "length": 1, "plugins": ids[z],
                                   **({"fit": side_room} if z == "center" else {"icon": 16})})
        elif kind == "dock":
            panels.append({**base, "position": {"bottom": 10, "top": 9}.get(side, XFCE_EDGES[side]), "length": 1,
                           "plugins": ids["left"] + ids["center"] + ids["right"]})
        else:
            # xfce4-panel has no centred zone: with expanding separators the middle zone is off by half the
            # difference of the two sides' widths (owner 17/12: the CaramOS look's apps sat 120 px left of the middle,
            # the islands' did not). So the middle zone (the apps, or the clock of clock_place) is a see-through panel
            # of its own over the bar, in the middle of its edge, as the islands have it.
            # Not the window names' list (labels): it takes the room there is, a panel as long as its items would
            # squeeze it.
            middle = bool(ids["center"]) and side in ("bottom", "top") and XFCE_TASKLIST not in ids["center"]
            plugins = list(ids["left"])
            for z in ("center", "right") if not middle else ("right",):
                if ids[z]:
                    plugins += [next(seps)] + ids[z]
            panels.append({**base, "position": XFCE_EDGES[side], "length": 100, "plugins": plugins})
            if middle:
                here = [x for x in own if x[0] in ids["center"]]
                panels.append({**base, "position": {"bottom": 10, "top": 9}[side], "length": 1,
                               "plugins": ids["center"], "background": [0.0, 0.0, 0.0, 0.0],
                               "fill": [0.0, 0.0, 0.0, 0.0], "struts": False, **({"own": here} if here else {})})
                panels[-2]["own"] = [x for x in own if x[0] not in ids["center"]]
                if not panels[-2]["own"]:
                    del panels[-2]["own"]
    return panels


def xfce_center_clock(sel):
    """The plugin of "Đồng hồ ở giữa thanh" (XFCE_CLOCK) and its settings: (type, {property: [type, value]}).
    caramos-clock with clock-2: the look's format as the Control Center's clock takes it (clock-1's properties), "Như
    CaramOS" the Control Center's own words and "Ngày và âm lịch" the date with the short lunar one ("16/12 8/11 âm"),
    as on Cinnamon, the time before them: the Control Center takes it out of its status pill while caramos-clock is on
    a panel. Xfce's clock otherwise: the time only, "Ngày và âm lịch" the date without the lunar one, which it
    has not (the time is in the status pill then)."""
    c = sel["clock"]
    fmt_ = {"caramos": CLOCK_CARAMOS[words.TIME_LANG], "date-lunar": "%-d/%-m", "date": "%-d/%-m"}.get(
        c["format"], clock_format(c))
    fmt_ = clock_time(fmt_, c.get("hours", "24"), c.get("seconds", False))
    if words.TIME_LANG != "vi":
        fmt_ = fmt_.replace(" thg %m", " %b")
    if "clock-2" in plugin_features():
        if c["format"] in ("date-lunar", "date") and "status-2" not in plugin_features():
            # caramos-clock takes the time out of the status pill: it comes here (with status-2 it stays there,
            # xfce_status_time, and the date with the lunar one is here alone, as on Cinnamon)
            fmt_ = clock_time("%H:%M  %-d/%-m", c.get("hours", "24"), c.get("seconds", False))
        return "caramos-clock", {"clock-format": ["string", fmt_], "clock-seconds": ["bool", bool(c.get("seconds", False))],
                                 "clock-lunar": ["string", "short" if c["format"] == "date-lunar" else "none"]}
    return "clock", {"mode": ["uint", 2], "digital-layout": ["uint", 3], "digital-time-format": ["string", fmt_],
                     "digital-time-font": ["string", "Be Vietnam Pro Bold 10"],  # the Control Center's clock (its style.css)
                     "tooltip-format": ["string", CLOCK_TIP[words.TIME_LANG]]}


def xfce_status_time(mods, sel):
    """The Control Center's "status-time" (status-2) for the look: "keep" while caramos-clock in the middle of the bar is
    "Ngày và âm lịch", so the time stays in the status pill and the middle clock has the date and the lunar one, as on
    Cinnamon. "keep" too for "Ngày" without "Ngày âm lịch" (owner's check 18/12): the Control Center's clock shows the
    date (xfce_clock), and only the date pill of "Ngày và âm lịch" brings the time to the status pill by itself, so
    Xfce had "18/12" and no time where Cinnamon has "18/12" and "00:42". None otherwise: the plugin's own (it takes the
    time out while caramos-clock is on a panel)."""
    have = set(plugin_features())
    if sel["clock"]["format"] == "date" and "status-2" in have and "clock-1" in have:
        return "keep"
    if sel["clock"]["format"] not in ("date-lunar", "date") or not {"clock-2", "status-2"} <= have:
        return None
    centred = any("clock" in lay["center"] for _, _, _, lay in bars(mods, sel))
    return "keep" if centred else None


def xfce_clock_bold(mods, sel):
    """The Control Center's "clock-bold" (cc-clock-bold): False when the bar holding the clock has "clock_bold": false
    in its module's "xfce" (its time is not bold on Cinnamon, the module's xfce.css gives the weight). None otherwise:
    the plugin's bold time (CaramOS cổ điển), as with a plugin without cc-clock-bold."""
    if "cc-clock-bold" not in plugin_features():
        return None
    m = next((m for _, m, _, lay in bars(mods, sel) if any("clock" in z for z in lay.values())), None)
    return False if m and m.get("xfce", {}).get("clock_bold") is False else None


def xfce_clock_last(mods, sel):
    """The Control Center's "clock-last" (clock-last): True where the look's zone holding the clock has it after the
    Control Center, as Cinnamon draws it there ("mạng loa 23:59": the Windows bar, the top bar of the Dock and of
    Unity). The plugin packed its time before its status icons. None otherwise, and with a plugin without the
    feature: the plugin's own order (CaramOS's looks have the time first)."""
    if "clock-last" not in plugin_features():
        return None
    for _side, _m, _o, lay in bars(mods, sel):
        for items in lay.values():
            if "clock" in items and "control-center" in items:
                return True if items.index("clock") > items.index("control-center") else None
    return None


# The Control Center's own clock on Xfce (cc_time_label): "Thứ tư 10:09, 23 tháng 12".
CLOCK_CARAMOS = {"vi": "%A %H:%M, %-d tháng %-m", "en": "%A %H:%M, %-d %B"}


def font_pick(sel):
    """The look's "Phông chữ" and "Cỡ chữ" (page Phông chữ): {"family", "size"}, or None when both are "Như trong cài
    đặt": the account's own font stays, as the pointer size (a look never undoes bigger text someone needs)."""
    w = sel["fonts"]
    pick = {"family": w.get("font", "system"), "size": w.get("font_size", "system")}
    pick = {k: v for k, v in pick.items() if v != "system"}
    return pick or None


# "Làm mờ ảnh": the blur's radius in px, on the picture made 1080 px high (wallimg.processed).
BLUR = {"soft": 10, "strong": 28}
BLURRED_HEIGHT = 1080


def wallpaper_with_effects(sel, pic):
    """The picture the desktop shows for "Làm mờ ảnh" and "Làm tối ảnh" (Hình nền): made from pic once
    (wallimg.processed, kept in build/wall), pic itself with neither, or when it cannot be made."""
    wp = sel["wallpaper"]
    blur, dim = BLUR.get(wp.get("blur", "none"), 0), int(wp.get("dim", 0) or 0)
    if not pic or not (blur or dim) or slideshow(sel):
        return pic
    import wallimg
    wallimg.CACHE = BUILD / "wall"  # with the look's other made files
    made = wallimg.processed(pic, blur=blur, dim=dim, height=BLURRED_HEIGHT if blur else None)
    return made or pic


# "Cách đặt ảnh" (Hình nền): Cinnamon's picture-options, xfdesktop's image-style for each.
FIT = {"zoom": ("zoom", 5), "scaled": ("scaled", 4), "centered": ("centered", 1), "stretched": ("stretched", 3),
       "spanned": ("spanned", 6)}


# "Cỡ biểu tượng trên màn hình nền" (Hình nền): Nemo's zoom level of the desktop (its menu "Kích thước biểu tượng":
# Nhỏ, Bình thường, Lớn: 32, 48, 64 px), and xfdesktop's /desktop-icons/icon-size in px.
DESKTOP_ICON_SIZE = {"small": (2, 32), "normal": (3, 48), "large": (4, 64)}


# The CaramOS look's launcher (Menu Start "Bảng ứng dụng CaramOS"): its options as xfce4-caramos-plugin's launcher
# reads them (launcher-1, docs/xfce-plugin-spec-launcher.md), and launcher.js on Cinnamon (apply.LN_OPTIONS). Only
# those not at their default: none at all for the launcher as it was.
LN_DEFAULTS = {"view": "grid", "columns": 5, "icon-size": None, "place": "corner", "size": "normal",
               "show-recent": True, "groups": "folders", "opacity": 100}


# "Ghim ứng dụng hay dùng": the apps under "Đã ghim" at the top of the launcher, above the groups' folders (owner, 22/12:
# the square groups stay, "một số app tiêu biểu thì mình pin lên"); two rows of them there, all of them as the first
# group of "Cột nhóm bên trái". As WIN11_PINS: after a bar the app Xfce has instead; the ones not on the computer are
# left out.
LAUNCHER_PINS = (
    "nemo.desktop|thunar.desktop", "firefox.desktop|google-chrome.desktop|com.google.Chrome.desktop",
    "caramos-app-center.desktop", "cinnamon-settings.desktop|xfce-settings-manager.desktop",
    "onlyoffice-desktopeditors.desktop|org.onlyoffice.desktopeditors.desktop|libreoffice-startcenter.desktop",
    "xreader.desktop|org.gnome.Evince.desktop", "org.gnome.Calculator.desktop|galculator.desktop",
    "org.gnome.Calendar.desktop|org.x.clockenstein.Calendar.desktop",
    "xviewer.desktop|org.xfce.ristretto.desktop",
    "org.gnome.Screenshot.desktop|org.xfce.screenshooter.desktop|xfce4-screenshooter.desktop|"
    "cinnamon-screenshot.desktop",
    "caramos-customize.desktop", "caramos-driver-check.desktop", "caramos-update-center.desktop",
    "org.x.editor.desktop|org.xfce.mousepad.desktop",
    "io.github.celluloid_player.Celluloid.desktop|celluloid.desktop|parole.desktop",
    "caramos-help.desktop",
)


def start_label(sel):
    """The words of "Chữ trên nút" on the Start button (start-button option label), in the language of the desktop;
    None for none."""
    return {"start": tr("Bắt đầu"), "apps": tr("Ứng dụng")}.get(sel["start-button"].get("label", "none"))


# The Start menus' "Cỡ biểu tượng" (small, normal, large; shared since 17/12) on the launcher, by its view: the sizes
# launcher-1 takes. Pixel sizes a look saved before ("retired") are as they were.
LN_ICON = {"grid": {"small": 32, "normal": 48, "large": 64}, "list": {"small": 16, "normal": 24, "large": 32}}
LN_COLUMNS = (1, 8)  # what launcher.js and launcher-1 take; "Số cột" goes to 9 for Launchpad


def launcher_options(sel):
    """{launcher-1 property: value} of the launcher's options that are not at their default; {} for another menu.
    "system" (Mặc định của menu) is the launcher's own: a grid, normal size, "Mở gần đây" shown."""
    sm = sel["start-menu"]
    if sm["use"] != "launcher":
        return {}
    view = "list" if sm.get("view") == "list" else "grid"
    pinned = bool(sm.get("pinned")) and not sm.get("flat")
    icon = sm.get("icon_size", "system")
    icon = None if icon in ("system", "auto") else 0 if icon == "none" else LN_ICON[view][icon] if icon in \
        LN_ICON[view] else int(icon)
    out = {"view": view, "columns": max(LN_COLUMNS[0], min(LN_COLUMNS[1], int(sm.get("columns", 5)))),
           "icon-size": icon, "place": sm.get("place", "corner"),
           "size": "normal" if sm.get("size", "system") == "system" else sm["size"],
           # With the pinned apps over the folders "Mở gần đây" shows only when picked: they take its place.
           "show-recent": sm.get("recent", "system") != "hide" and not (
               pinned and sm.get("recent", "system") == "system" and sm.get("groups", "folders") == "folders"),
           "groups": "flat" if sm.get("flat") else sm.get("groups", "folders"),
           "opacity": 100 - int(sm.get("transparency", 0))}
    # A list: its columns always, as many as picked (1 unless picked, module.json's default_by): launcher-1's plugin
    # takes 5 when none is written, as a grid has.
    pins = {"pins": ",".join(LAUNCHER_PINS)} if pinned else {}
    return pins | {k: v for k, v in out.items() if v != LN_DEFAULTS[k] or (k == "columns" and out["view"] == "list")}


def launcher_js_options(sel):
    """launcher_options for launcher.js, with "power" False in the square frame (the Hyprland look): a search box over
    the apps, no power button. caramos-launcher on Xfce leaves it out by its own frame setting."""
    sm = sel["start-menu"]
    square = sm["use"] == "launcher" and sm.get("frame", "round") == "square"
    return launcher_options(sel) | ({"power": False} if square else {})


def launcher2_options(mods, sel, variant):
    """The launcher's "Mục đang chọn", "Viền bảng" and "Phông chữ" for caramos-launcher with launcher-2 on Xfce:
    {property: value} of those not at the plugin's defaults (select fill, border hairline, the theme's selection
    colour, the system font); "select-color" CaramOS green (LNMARK) when the outline or the border is green, as on
    Cinnamon (style.css)."""
    sm = sel["start-menu"]
    if sm["use"] != "launcher" or "launcher-2" not in plugin_features():
        return {}
    out = {}
    if sm.get("select", "fill") != "fill":
        out["select"] = sm["select"]
    if sm.get("border", "hairline") != "hairline":
        out["border"] = sm["border"]
    if out.get("select") == "outline" or out.get("border") == "accent":
        out["select-color"] = by_variant(mods["start-menu"]["launcher"]["vars"], variant)["LNMARK"]
    if sm.get("font", "system") != "system":
        out["font"] = sm["font"]
    # "Khung bảng: Vuông, viền tím" (the Hyprland look) with launcher-4: the square panel in the look's own colours,
    # as style.css draws it on Cinnamon (owner 20/12).
    if sm.get("frame", "round") == "square" and "launcher-4" in plugin_features():
        hy = by_variant(mods["start-menu"]["launcher"]["vars"], variant)
        out["frame"] = "square"
        out["frame-colors"] = ",".join(hy[k] for k in LAUNCHER_FRAME_COLOURS)
    return out


# frame-colors of caramos-launcher (launcher-4), in its order: ground, line, search line, words, faint words, search
# icon, pointed tile.
LAUNCHER_FRAME_COLOURS = ("HYBG", "HYLINE", "HYSEARCH", "HYTEXT", "HYSUB", "HYICON", "HYHOVER")


# Launchpad's and the Windows 11 Start's options, for launchpad.js and winstart.js (apply.LP_OPTIONS, WS_OPTIONS): only
# those not at their default, so that a look without them leaves no file.
LP_DEFAULTS = {"columns": 7, "rows": 5, "groups": "folders"}
WS_DEFAULTS = {"pin-rows": 3, "recommended": 6}


def launchpad_options(sel):
    """{launchpad.js option: value} of Launchpad's options not at their default; {} for another menu."""
    sm = sel["start-menu"]
    if sm["use"] != "launchpad":
        return {}
    # "Số cột" (1 to 9, shared by the Start menus since 17/12): Launchpad takes 5 to 9 (XFCE_PAD_COLUMNS)
    out = {"columns": max(5, int(sm.get("columns", 7))), "rows": int(sm.get("rows", 5)),
           "groups": "flat" if sm.get("flat") else "folders"}
    return {k: v for k, v in out.items() if v != LP_DEFAULTS[k]}


# Launchpad on Xfce: xfce4-caramos-plugin's caramos-launcher with launchpad-1 (layout=launchpad), Whisker's grid before.
XFCE_PAD_COLUMNS, XFCE_PAD_ROWS = (5, 9), (3, 6)  # what the plugin takes; launchpad.js takes more


def launchpad_xfce(sel, pic):
    """{caramos-launcher property: value} for Launchpad on Xfce with launchpad-1; {} for another menu or an older plugin
    (Whisker then). Columns and rows only when not 7 x 5, inside the plugin's ranges; "Bỏ nhóm" groups=flat;
    pad-background the picture on the desktop blurred and dimmed (wallimg.launchpad), made again for another one
    (none: CaramOS's own, whose blurred copy the plugin finds itself)."""
    if sel["start-menu"]["use"] != "launchpad" or "launchpad-1" not in plugin_features():
        return {}
    lp = launchpad_options(sel)
    out = {"layout": "launchpad"}
    if "columns" in lp:
        out["pad-columns"] = max(XFCE_PAD_COLUMNS[0], min(XFCE_PAD_COLUMNS[1], lp["columns"]))
    if "rows" in lp:
        out["pad-rows"] = max(XFCE_PAD_ROWS[0], min(XFCE_PAD_ROWS[1], lp["rows"]))
    if lp.get("groups") == "flat":
        out["groups"] = "flat"
    if pic:
        import wallimg
        wallimg.CACHE = BUILD / "wall"  # with the look's other made files
        made = wallimg.launchpad(pic)
        if made:
            out["pad-background"] = str(made)
    return {k: v for k, v in out.items() if not (k == "pad-columns" and v == 7 or k == "pad-rows" and v == 5)}


def menu_glass(sel, pics):
    """The Start menu's glass (owner, 20/12: the wallpaper under the menu, blurred, never what is behind it): with the
    launcher, wallimg.glass() of each picture in pics, the pictures the desktop may show with the look. launcher.js and
    caramos-launcher find them by name; without one the menu is solid. -> the glass pictures."""
    if (sel.get("start-menu") or {}).get("use") != "launcher":
        return []
    import wallimg
    wallimg.CACHE = BUILD / "wall"  # with the look's other made files
    return [g for g in (wallimg.glass(p) for p in dict.fromkeys(p for p in pics if p)) if g]


def winstart_options(sel):
    """{winstart.js option: value} of the Windows 11 Start's options not at their default; {} for another menu."""
    sm = sel["start-menu"]
    if sm["use"] != "win11":
        return {}
    out = {"pin-rows": int(sm.get("pin_rows", 3)), "recommended": int(sm.get("recommended", "6"))}
    return {k: v for k, v in out.items() if v != WS_DEFAULTS[k]}


def cc_hidden_tiles(m, o):
    """The Control Center's tiles a look switches off ("Ô trong bảng", option tiles): [] when every one is on."""
    opt = next((x for x in m.get("options", []) if x["key"] == "tiles"), None)
    if opt is None:
        return []
    return [c["value"] for c in opt["choices"] if c["value"] not in o.get("tiles", opt["default"])]


def right_split(mods, sel):
    """"Nền bo tròn ở góc phải" (option right_split) of the bar that holds the Control Center: (its side, its options, "one",
    "groups" or "each", its module); None when no bar holds it."""
    for side, m, o, lay in bars(mods, sel):
        if any("control-center" in z for z in lay.values()):
            return side, o, o.get("tray_split", o.get("right_split", "one")), m
    return None


def pill_tones(m, o, variant):
    """The pills of "Nền bo tròn ở góc phải" on a bar (module m, options o): (colour, colour pointed at, margin above and
    below in px). The islands' colour (islands: the pills sit on the wallpaper), the bar's own pill colour (shelf),
    else a shade of its text over the bar; as tall as the shelf's pills. The taskbar in blocks: the tray's block."""
    if "blocks" in m:
        vars_ = by_variant(m.get("vars", {}), variant)
        tray = o["tray_color"]
        bar = o["bar_color"] if o["bar_color"] != AUTO else vars_["BAR"]
        o = {"color": (vars_["ISLAND"] if tray == AUTO else tray) if tray != NONE else bar if o["joined"] else AUTO,
             "transparency": o["tray_transparency"] if tray != NONE else o["bar_transparency"],
             "pill_color": o["tray_pill_color"] if o["tray_pill_color"] != NONE else AUTO,
             "icon": max(int(o["apps_icon"]), int(o["start_icon"]), int(o["tray_icon"])), "pad": int(o["pad"])}
        m = {"vars": {"ISLAND": o["color"]}} if tray != NONE else {}
    colour = o.get("color", AUTO)
    light = light_colour(colour) if str(colour).startswith("#") else variant == "light"
    own = o.get("pill_color", AUTO)
    island = by_variant(m.get("vars", {}), variant).get("ISLAND")
    if island:
        base = colour if str(colour).startswith("#") else island
        r, g, b = (int(base[i:i + 2], 16) for i in (1, 3, 5))
        alpha = 1 - int(o.get("transparency", 0)) / 100
        pill = f"rgba({r}, {g}, {b}, {alpha:g})"
        # Owner (17/12): every hover a soft glow. A nearly opaque pill grew no more opaque, so nothing showed: the
        # colour itself goes 8 % towards white (6 % towards black on a light one) too.
        to, k = (0, 0.06) if light_colour(base) else (255, 0.08)
        r, g, b = (round(c + (to - c) * k) for c in (r, g, b))
        hover = f"rgba({r}, {g}, {b}, {min(1, alpha + 0.12):g})"
    elif str(own).startswith("#"):
        pill, hover = own, own
    elif light:
        pill, hover = "rgba(0, 0, 0, 0.07)", "rgba(0, 0, 0, 0.13)"
    else:
        pill, hover = "rgba(255, 255, 255, 0.12)", "rgba(255, 255, 255, 0.2)"
    # The Windows bar has no height of its own: the icons and "Khoảng cách tới biểu tượng" above and below them.
    if "pad" in o:
        height = int(o.get("icon", 24)) + 2 * int(o["pad"])
    else:
        height = int(o["height"]) if "height" in o else int(o.get("icon", 32)) + 16
    # Xfce's panel of the shelf and of the Windows bar is the bar and its "Cách mép màn hình" above and below (their
    # module.json): the pills that much further from the panel's sides, as tall as on Cinnamon (32 px, not 40).
    edge = int(o.get("float", 0)) if o.get("style") == "shelf" or "pad" in o else 0
    return pill, hover, max(2, (height - min(32, height - 8)) // 2) + edge


def right_split_css(mods, sel, variant):
    """Cinnamon's CSS of "Nền bo tròn ở góc phải" other than "one" (the bars as CaramOS has them): every applet at the right a
    pill, the Control Center's chunks too (its copy, apply._caramosChunks), no island round them. "" for "one"."""
    split = right_split(mods, sel)
    if not split or split[2] == "one":
        return ""
    side, o, _, m = split
    pill, hover, margin = pill_tones(m, o, variant)
    # The tray's "Bo góc" (the Hyprland look's 10 px): every pill as round as the tray's own icons are when lit
    # (blocks/style.css). At 999 px the Control Center's and Feedback & Help's were round and the tray's icons round
    # until pointed at (QA 20/12).
    r = corners(o.get("tray_radius", PILL))
    p = f".panel-{side}"
    return f"""/* ===== right_split: {split[2]} ===== */
{p} .panelRight {{
  background-color: transparent;
  box-shadow: none;
  spacing: 4px;
}}
{p} .panelRight .applet-box,
{p} .panelRight .applet-box.caramos-pill {{
  margin: {margin}px 2px;  /* 4 px between two pills, the tray's icons too, as on Xfce (the zone's spacing did not) */
  padding: 0 10px;
  border-radius: {r}px;
  background-color: {pill};
}}
{p} .panelRight .applet-box:hover,
{p} .panelRight .applet-box:checked,
{p} .panelRight .applet-box.caramos-pill:hover,
{p} .panelRight .applet-box.caramos-pill:checked {{
  background-color: {hover};
}}
/* The time's own space before the icons (the Control Center's one button) is no use in a pill of its own: it was 10 px
   from the pill's left and 16 from its right. */
{p} .caramos-cc-chunk .caramos-cc-panel-time {{
  padding-right: 0;
}}
{p} .panelRight .applet-box.caramos-cc-panel-button,
{p} .panelRight .applet-box.caramos-cc-panel-button:hover,
{p} .panelRight .applet-box.caramos-cc-panel-button:checked {{
  padding: 0;
  background-color: transparent;
}}
{p} .caramos-cc-indicator {{
  spacing: 4px;
}}
{p} .caramos-cc-chunk {{
  padding: 0 10px;
  border-radius: {r}px;
  background-color: {pill};
}}
{p} .caramos-cc-chunk-box {{
  spacing: 8px;
}}
{p} .caramos-cc-chunk:hover,
{p} .applet-box.caramos-cc-panel-button:checked .caramos-cc-chunk {{
  background-color: {hover};
}}
"""


def island_geometry(mods, given, variant, panels):
    """Cinnamon's blocks apart ("Cách mép màn hình" more than 0, not joined: the Hyprland look) as Xfce's islands
    draw them, from where they are on Cinnamon's screen: ISL_TOP, ISL_BOTTOM, an island's margins in Xfce's panel
    (Cinnamon's panel is its biggest icon, "Khoảng cách tới biểu tượng" both sides and the gap under the blocks; a
    block has the blocks' inner margin above it, blocks_zones INNER); PILL_TOP, PILL_BOTTOM, a pill's ("Viên ở góc
    phải", pill_tones' margin inside the island's height); MID_MARGIN, the middle clock's patch off its island's edges
    (the tray's, blocks_env TRAY_MARGIN); PILL_R, ISL_R, LEFT_R, the tray's, the middle clock's (the tray's block) and
    the left island's corners; FLOAT, the islands off the screen's edges; WS_STYLE, MARKC: the workspaces' style and
    the apps' mark colour (the one in use of "Chấm to"); ISLES: True. {} for any other bar."""
    o = given["taskbar"]
    if o.get("use") != "blocks" or o.get("joined") or not int(o.get("float", 0)) or o.get("position") != "bottom":
        return {}
    m = mods["taskbar"]["blocks"]
    lay = {m_["slot"]: lay for _s, m_, _o, lay in bars(mods, given)}.get("taskbar", {})
    held = next((p for p in panels if p["slot"] == "taskbar" and not p.get("vertical")), None)
    if not held:
        return {}
    cin = panel_size(m, o, lay)[0]
    inner, fl = min(4, max(1, int(o["pad"]) - 4)), int(o["float"])
    top = max(0, held["size"] - (cin - inner))
    margin = pill_tones(m, o, variant)[2]
    env = blocks_env(o, lay, mods["windows"][given["windows"]["use"]]["palette"][variant],
                     by_variant(m.get("vars", {}), variant), variant)
    return {"ISLES": True, "ISL_TOP": top, "ISL_BOTTOM": fl, "FLOAT": fl, "PILL_TOP": top + margin,
            "PILL_BOTTOM": fl + margin, "MID_MARGIN": env["TRAY_MARGIN"], "PILL_R": env["TRAY_R"], "ISL_R": env["TRAY_R"],
            "LEFT_R": corners(o["start_radius"]), "WS_STYLE": o["workspaces_style"], "MARKC": env["MARKC"]}


# The widget that paints a plugin's piece of a block's island on Xfce (xfce_block_islands), by the ids the looks give
# them, and the widgets inside it that painted a piece of their own before (CaramOS's panel-islands.css): cleared. The
# Start button's widget is caramos-launcher's box inside its button: the plugin paints the button itself at the
# application's priority, over the theme.
XFCE_PIECES = {
    XFCE_ITEMS["start"]: ("#caramos-launcher-1 #caramos-launcher-button > box", ()),
    XFCE_PAGER: ("#caramos-workspaces > box", ()),
    XFCE_ITEMS["tasks"]: ("#docklike-plugin", ()),
    XFCE_ITEMS["tray"]: ("#systray-3 > box", ()),
    XFCE_ITEMS["clock"]: ("#caramos-control-center", ("#caramos-control-center #clock-button",
                                                       "#caramos-control-center #caramos-cc-indicator")),
    XFCE_ITEMS["help"]: ("#launcher-6 button", ()),
    XFCE_CLOCK: (XFCE_CLOCK_CSS["caramos-clock"][0], ()),
}


def xfce_island_box(o, cin, size, side):
    """An island's margins in an Xfce panel size px thick on the side edge, where Cinnamon's is on the screen
    (blocks_zones): (towards the screen's middle, at the screen's edge). Cinnamon's panel is cin px; the island has
    the blocks' inner margin on the screen's middle side and "Cách mép màn hình" (else the inner margin) on the
    other."""
    inner = min(4, max(1, int(o["pad"]) - 4))
    outer = int(o.get("float", 0)) or inner
    return max(0, size - (cin - inner)), outer


def xfce_island_patches(ids, env, top, bottom, held, clock_hover=None):
    """The patches lit when pointed at in an island of xfce_block_islands (plugins ids, top and bottom its margins
    in the panel held), as Cinnamon's (blocks/style.css): TRAY_MARGIN px off the island's long edges, as round as
    the tray's corners, in the hover colour of the block they stand on (hover_on: TRAY_HOVER). The tray's icons
    centred in the island: the tray lays them out from the panel's thickness, not its box's. clock_hover: the clock in
    the middle's, when not TRAY_HOVER."""
    tm, r, hover = env["TRAY_MARGIN"], min(env["TRAY_R"], 16), env["TRAY_HOVER"]
    out = []
    if XFCE_ITEMS["tray"] in ids:
        # the tray lays its icons out from the panel's middle moved by its box's top margin, then by half the
        # buttons' (top less bottom): all of the island's margins under the buttons centres them in it, at the top
        # and the bottom alike (VM 21/12: mirrored, they sat 9 px low in a bar at the top)
        out.append(f"""#systray-3 button {{
  margin-top: {tm}px;
  margin-bottom: {top + bottom + tm}px;
  border-radius: {r}px;
}}
#systray-3 button:hover,
#systray-3 button:active,
#systray-3 button:checked {{
  background-color: {hover};
}}""")
    if XFCE_ITEMS["clock"] in ids:
        out.append(f"""#caramos-control-center #clock-button label,
#caramos-control-center #caramos-cc-indicator > box {{
  margin-top: {tm}px;
  margin-bottom: {tm}px;
  padding-top: 0;
  padding-bottom: 0;
  border-radius: {r}px;
}}
#caramos-control-center #clock-button:hover label,
#caramos-control-center #clock-button:checked label,
#caramos-control-center #caramos-cc-indicator:hover > box,
#caramos-control-center #caramos-cc-indicator:active > box,
#caramos-control-center #caramos-cc-indicator:checked > box {{
  background-color: {hover};
}}
/* open (its popup): the patch only, never the base theme's button:checked over the whole button */
#caramos-cc-indicator:checked,
#clock-button:checked {{
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}}""")
    if XFCE_ITEMS["help"] in ids:
        out.append(f"""#launcher-6 button image {{
  margin-top: {tm}px;
  margin-bottom: {tm}px;
  padding-top: 0;
  padding-bottom: 0;
  border-radius: {r}px;
}}
#launcher-6 button:hover image,
#launcher-6 button:checked image {{
  background-color: {hover};
}}""")
    if XFCE_CLOCK in ids:
        button = XFCE_CLOCK_CSS["caramos-clock"][0]
        out.append(f"""{button} > box {{
  margin: {tm}px {max(0, tm - 4)}px;
  padding: 0 8px;
  border-radius: {r}px;
}}
{button}:hover > box,
{button}:checked > box {{
  background-color: {clock_hover or hover};
}}""")
    if XFCE_ITEMS["start"] in ids:
        # caramos-launcher lights its button under the box (the plugin's CSS): a round patch over the island in its
        # place, as big as the plugin's (the panel's thickness less 4 px each side), round the icon.
        d = held["size"] - 8
        out.append(f"""#caramos-launcher-1 #caramos-launcher-button:hover > box,
#caramos-launcher-1 #caramos-launcher-button:checked > box {{
  background-image: radial-gradient(circle {d // 2}px at center, {hover} {d // 2 - 0.5}px, transparent {d // 2}px);
  background-origin: content-box;
  background-clip: border-box;
  background-size: {d}px {d}px;
  background-position: center;
  background-repeat: no-repeat;
}}""")
    return "\n".join(out)


def xfce_block_islands(mods, given, variant, panels):
    """The blocks apart of a taskbar in blocks along the bottom or the top ("Tách rời") as Cinnamon draws them
    (blocks_zones): each zone's island in its first block's own colour, "Độ trong suốt", "Bo góc" and "Viền", the
    zones with no colour clear. On Xfce each zone is a panel of its own (xfce_layout, "islands") and each plugin in it
    paints its piece of the island (XFCE_PIECES): the first its round start, the last its round end, all of them the
    island's height where Cinnamon's is. The tray's zone in pills ("Nền bo tròn ở góc phải" other than "one") has no
    island, its pills are right_split_xfce_css's. Before this, every island took one block's look (style_from_blocks:
    the apps', or the first block with a colour). "" for any other bar."""
    o = given.get("taskbar", {})
    tm = mods["taskbar"].get(o.get("use"), {})
    if "blocks" not in tm or o.get("joined") or o.get("position") not in ("bottom", "top"):
        return ""
    near = legacy_sel(mods, given, variant)["taskbar"]["use"]
    if near not in ("islands", "shelf"):
        return ""  # the Dock (no Start and no tray in a colour): taskbar/dock/xfce.css draws its shelf
    theme = mods["windows"][given["windows"]["use"]]
    palette, vars_ = theme["palette"][variant], by_variant(tm.get("vars", {}), variant)
    lay = {m_["slot"]: lay for _s, m_, _o, lay in bars(mods, given)}.get("taskbar", {})
    env = {**palette, **vars_, **blocks_env(o, lay, palette, vars_, variant)}
    cin = panel_size(tm, o, lay)[0]
    edges = dict(XFCE_ISLANDS_TOP if o["position"] == "top" else XFCE_ISLANDS)
    pills = o.get("tray_split", "one") != "one" and "status-2" in plugin_features()
    hidden = given.get("start-button", {}).get("button") == "hidden" and "start-hidden-1" in plugin_features()
    parts = []
    for zone, z in blocks_zones(o, lay, env, variant):
        held = next((p for p in panels if p["slot"] == "taskbar" and p["position"] == edges[zone]), None)
        if not held:
            continue
        ids = [i for i in held["plugins"] if i in XFCE_PIECES and not (hidden and i == XFCE_ITEMS["start"])]
        if not ids or (pills and set(ids) & {XFCE_ITEMS["tray"], XFCE_ITEMS["clock"], XFCE_ITEMS["help"]}):
            continue  # the tray's zone in pills: no island (right_split_xfce_css)
        if (z["COLOR"] == NONE or z["ALPHA"] <= 0) and z["LINEC"] == "none":
            # no island (the Start block of "Ba cụm"): nothing under its plugins, each as the nearest style draws it
            clear = [XFCE_PIECES[i][0] for i in ids if i != XFCE_ITEMS["start"]]
            if clear:
                parts.append(f"/* {zone}: {z['LEAD']}'s, no island */\n" + ",\n".join(clear) + """ {
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}""")
            continue
        middle, edge = xfce_island_box(o, cin, held["size"], o["position"])
        top, bottom = (middle, edge) if o["position"] == "bottom" else (edge, middle)
        colour = "transparent" if z["COLOR"] == NONE else Expr.rgba(z["COLOR"], z["ALPHA"])
        line = "transparent" if z["LINEC"] == "none" or z["COLOR"] == NONE else z["LINEC"]
        r = min(z["R"], (held["size"] - top - bottom) // 2)
        pad = 8 if z["LEAD"] == "apps" else 4
        fl = int(o.get("float", 0))
        parts.append(f"/* {zone}: {z['LEAD']}'s island */")
        for n, i in enumerate(ids):
            first, last = n == 0, n == len(ids) - 1
            sel_, inside = XFCE_PIECES[i]
            corners_ = f"{r if first else 0}px {r if last else 0}px {r if last else 0}px {r if first else 0}px"
            ring = ["inset 0 1px " + line, "inset 0 -1px " + line] + (["inset 1px 0 " + line] if first else []) + \
                (["inset -1px 0 " + line] if last else [])
            # the island off the screen's edge as far as Cinnamon's ("Cách mép màn hình", its panel's padding)
            left = fl if first and zone == "left" else 0
            right = fl if last and zone == "right" else 0
            if i == XFCE_ITEMS["start"]:
                # caramos-launcher's box is as wide as the icon, in the middle of a square button as wide as the panel
                # is thick (gap px each side), and is centred whatever its margins: its padding makes it the piece,
                # from the island's start (left) to the button's end (right), the icon where it was; the margins move
                # the centred box to its place (VM 21/12: a box grown by negative margins stayed as wide).
                size, gap = held["size"], (held["size"] - held["icon"]) // 2
                x0, x1 = left, size - right
                shift = x0 - (size - (x1 - x0)) // 2
                # at the top of the screen xfce4-panel gives the button 1 px less on every side (VM 21/12): the box
                # 1 px over it, the next piece 1 px under its end (no seam)
                k = 1 if o["position"] == "top" else 0
                margin = f"{top - k}px {max(0, -2 * shift)}px {bottom - k}px {max(0, 2 * shift) - k}px"
                padding = f"0 {x1 - gap - held['icon']}px 0 {gap - x0}px"
            else:
                # the switcher's own room inside the island as on Cinnamon (blocks/style.css: 6 px for "Chấm to")
                own = (6 if o.get("workspaces_style") == "big" else 4) if i == XFCE_PAGER else 0
                after_start = n == 1 and ids[0] == XFCE_ITEMS["start"] and o["position"] == "top"
                margin = f"{top}px {right}px {bottom}px {-1 if after_start else left}px"
                padding = f"0 {own + (pad if last else 0)}px 0 {own + (pad if first else 0)}px"
            # a button's own :hover and :checked too: the nearest style lights the whole clock in its one colour
            states = f",\n{sel_}:hover,\n{sel_}:checked" if i == XFCE_CLOCK else ""
            parts.append(f"""{sel_}{states} {{
  margin: {margin};
  padding: {padding};
  border-radius: {corners_};
  color: {z['INK']};
  background-color: {colour};
  background-image: none;
  box-shadow: {', '.join(ring) if line != 'transparent' else 'none'};
}}""")
            if inside:
                parts.append(",\n".join(inside) + f""" {{
  margin-top: 0;
  margin-bottom: 0;
  color: {z['INK']};
  background-color: transparent;
  background-image: none;
  box-shadow: none;
}}""")
        if z["INK"] != env["TEXT"]:
            # a block dark in the light look (or light in the dark one, or its own text colour): its words and
            # icons in the colour that reads on it, as Cinnamon's block.css; the theme colours the panel's labels
            sels = [f"{XFCE_PIECES[i][0]} {w}" for i in ids if i != XFCE_ITEMS["start"] for w in ("label", "image")]
            if sels:
                parts.append(",\n".join(sels) + f""" {{
  color: {z['INK']};
}}""")
        # the clock in the middle lit as the islands' style has it (8 % of its text over the island: the Hyprland
        # looks as before), its island now the zone's colour
        mix = f"mix({colour}, @caramos_island_fg, 0.08)" if near == "islands" and colour != "transparent" else None
        parts.append(xfce_island_patches(ids, env, top, bottom, held, mix))
    if not parts:
        return ""
    return "/* ===== The blocks apart, each zone's island in its own block's look (engine.xfce_block_islands) ===== */\n" \
        + "\n".join(parts) + "\n"


def isles_help(geo):
    """Feedback & Help in islands apart (the Hyprland look, island_geometry) as Cinnamon's: 40 px, 4 px after the
    Control Center's last pill, as far from the screen's edge as there (the islands' FLOAT, the zone's padding 4 and
    the applet's own 8 px, caramos-help@caramos/stylesheet.css: 18 px). xfce4-panel gives a panel's buttons 1 px of
    padding above the theme, and the launcher is a square as wide as the panel is high: the icon's margins make the
    pill 40 px (1 + 7 + 4 + 16 + 4 + 7 + 1), the button's margins push the panel's end out to the screen's edge (QA
    20/12: 47 px, the icon at its left, 2 px from the edge). "" for any other bar."""
    if not geo:
        return ""
    # xfce4-caramos-plugin's button (feedback-1) draws the icon at Cinnamon's 18 px (help_icon): 1 px less round it
    pad = 3 if "feedback-1" in plugin_features() else 4
    return f"""/* Islands apart: Feedback & Help 40 px, {geo['FLOAT'] + 12} px from the screen's edge, as on Cinnamon. */
#launcher-6 button {{
  margin: {geo['PILL_TOP']}px {geo['FLOAT'] + 12}px {geo['PILL_BOTTOM']}px 4px;
  padding: 0 1px;
  border-width: 0;
}}
#launcher-6 button image,
#launcher-6 button:hover image,
#launcher-6 button:active image {{
  margin: 0 7px;
  padding: {pad}px;
  background: none;
}}
"""


def right_split_xfce_css(mods, sel, variant, geo=None, tones=None):
    """Xfce's CSS of "Nền bo tròn ở góc phải" other than "one", with the plugin's status-2 (chunks): its pills
    (.caramos-cc-chunk), the clock's and Feedback & Help's as pills, and each icon of the tray that is a button
    (StatusNotifier: Lotus, most apps today), as Cinnamon makes every tray icon a pill in both modes. Not the old
    XEmbed icons (sockets: no CSS reaches them), nor one pill round the whole tray: it squeezed the icons (seen on the
    VM). The buttons are as wide as the chunks, their icon at Cinnamon's tray size (16 px of the tray's 20)."""
    split = right_split(mods, sel)
    if not split or split[2] == "one" or "status-2" not in plugin_features():
        return ""
    _side, o, mode, m = split
    pill, hover, margin = pill_tones(m, o, variant)
    if tones:  # the taskbar in blocks' own tray (its colour, "Độ trong suốt"), not the nearest style's one colour
        pill, hover = tones
    # Blocks apart (island_geometry): each pill where Cinnamon's is on the screen, as round as the tray's block.
    geo = geo if geo and geo.get("ISLES") else None
    margins = f"{geo['PILL_TOP']}px 2px {geo['PILL_BOTTOM']}px" if geo else f"{margin}px 2px"
    radius = min(geo["PILL_R"], 999) if geo else 999
    # The plugin's button (feedback-1) is as wide as its padding makes it: 40 px of patch, as Cinnamon's (QA 21/12: 38,
    # the island's other pills 2 px right of Cinnamon's). The launcher was made that wide by its square.
    help_pad = "\n  padding: 0 11px;" if "feedback-1" in plugin_features() else ""
    return f"""/* ===== right_split: {mode} ===== */
#caramos-cc-indicator.caramos-cc-chunks-{mode},
#caramos-cc-indicator.caramos-cc-chunks-{mode}:hover,
#caramos-cc-indicator.caramos-cc-chunks-{mode}:checked {{
  background: none;
  box-shadow: none;
  border: none;
  padding: 0;
  margin-top: 0;  /* panel-islands.css's island margins made its pills lower than the tray's (owner 19/12) */
  margin-bottom: 0;
}}
#caramos-cc-indicator.caramos-cc-chunks-{mode} > box,
#caramos-cc-indicator.caramos-cc-chunks-{mode}:hover > box,
#caramos-cc-indicator.caramos-cc-chunks-{mode}:checked > box {{
  background: none;
  box-shadow: none;
  padding: 0;
  margin: 0;
  border-spacing: 4px;
}}
/* The tray's island piece of panel-islands.css (Hyprland's islands on Xfce) under the pills: none, or it ended square
   where the pills began (owner 19/12). */
#systray-3 > box {{
  background: none;
}}
#systray-3 > box > :first-child {{
  padding-left: 0;
}}
#caramos-cc-indicator .caramos-cc-chunk,
#clock-button label,
#launcher-6 button,
#systray-3 button {{
  margin: {margins};
  padding: 0 10px;
  border: none;
  border-radius: {radius}px;
  background-color: {pill};
  background-image: none;
  box-shadow: none;
}}
#systray-3 button {{
  min-width: 36px;
  min-height: 0;
}}
#systray-3 button image {{
  -gtk-icon-transform: scale(0.8);
}}
/* As on Cinnamon (right_split_css): each status icon in a box 2 px wider than it on both sides (Cinnamon's 18 px icon
   in its 20 px box; the plugin's are 16 px), Feedback & Help 40 px wide. xfce4-panel makes the launcher's button
   the panel's height less 10 px wide whatever its padding (46 px on the CaramOS look's 56 px panel, seen on the VM):
   a see-through border at its sides, the patch inside it. */
#caramos-cc-indicator .caramos-cc-chunk .caramos-cc-panel-icon {{
  margin: 0 2px;
}}
/* The plugin keeps 8 px between its pills (its box's spacing, which GTK 3 takes from no CSS): 4 px as between all the
   others, as on Cinnamon (12 with their margins, seen on the VM). */
#caramos-cc-indicator > box > .caramos-cc-chunk + .caramos-cc-chunk {{
  margin-left: -6px;
}}
/* Its last pill 4 px from Feedback & Help's, as on Cinnamon: the launcher's patch starts 2 px into its button. */
#caramos-cc-indicator > box > .caramos-cc-chunk:last-child {{
  margin-right: 0;
}}
/* Feedback & Help's patch 12 px from the screen's edge as Cinnamon's last pill: 4 px of see-through border at the
   button's right end (the button 8 px from the screen's edge), the rest at its left. */
#launcher-6 button {{
  border-style: solid;
  border-color: transparent;
  border-width: 0 {min(4, max(0, 2 * margin - 18))}px 0 {max(0, 2 * margin - 18 - min(4, max(0, 2 * margin - 18)))}px;
  background-clip: padding-box;{help_pad}
}}
{isles_help(geo)}#clock-button,
#clock-button:hover,
#clock-button:checked {{
  padding: 0;
  background: none;
  box-shadow: none;
}}
#caramos-cc-indicator .caramos-cc-chunk-hover,
#clock-button:hover label,
#clock-button:checked label,
#launcher-6 button:hover,
#systray-3 button:hover {{
  background-color: {hover};
}}
"""


# Options of "Khay và trạng thái" that are not the Control Center's: the desktop's settings (status_look) and the
# notifications applet's (notify_choice; on Xfce the plugin's "notify-count", status_xfce).
STATUS_DESKTOP = ("notify_place", "notify_count", "notify_summary")
# "Thông báo hiện ở": Cinnamon's bottom-notifications (gsettings), xfce4-notifyd's /notify-location.
NOTIFY_PLACE = {"top": ("false", "top-right"), "bottom": ("true", "bottom-right")}


def status_choices(mods, sel):
    """"Khay và trạng thái" (slot status): {key: value} of the options the look has otherwise than CaramOS, {} for none
    (the Control Center as it is: no copy on Cinnamon, the plugin's defaults on Xfce)."""
    m = mods["status"][sel["status"]["use"]]
    return {o["key"]: sel["status"][o["key"]] for o in m.get("options", [])
            if o["key"] not in STATUS_DESKTOP and sel["status"][o["key"]] != o["default"]}


def status_look(sel):
    """"Thông báo hiện ở" (NOTIFY_PLACE's key) when picked; the account's own stays otherwise (apply.follow_setting)."""
    place = sel["status"].get("notify_place", "system")
    return {"notify-place": place} if place in NOTIFY_PLACE else {}


def notify_choice(sel):
    """"Thông báo mới trên thanh" other than the bell with its count, for Cinnamon's notifications applet
    (apply.notif_copy): {"mode": "pill" or "bell", "words": "%d thông báo mới" in the desktop's language}; None."""
    mode = sel["status"].get("notify_count", "system")
    return None if mode in ("system", "number") else {"mode": mode, "words": tr("%d thông báo mới")}


def max_titleless(mods, sel):
    """"Ẩn thanh tiêu đề khi phóng to": on, and a top bar with the app name to hold the window's buttons."""
    return bool(sel["topbar"].get("max_titleless", False)) and any(
        "appname" in items for _side, _m, _o, lay in bars(mods, sel) for items in lay.values())


def notify_summary(sel, variant):
    """"Thẻ nhỏ báo thông báo mới" on Cinnamon, for the extension (NOTIFY_SUMMARY): {"words": "%d thông báo mới" in the
    desktop's language, "dark": bool}; None when it is off."""
    if not sel["status"].get("notify_summary", False):
        return None
    return {"words": tr("%d thông báo mới"), "dark": variant == "dark"}


# The plugin's status-1 properties (docs/xfce-plugin-spec-status.md) for status_choices' keys: {key: [(property,
# type, value of the option -> value of the property)]}.
XFCE_STATUS = {
    "icons": [("show-network", "bool", lambda v: "network" in v), ("show-volume", "bool", lambda v: "volume" in v),
              ("show-vpn", "string", lambda v: "active" if "vpn" in v else "never"),
              ("show-mic", "string", lambda v: "active" if "mic" in v else "never")],
    "volume_percent": [("volume-percent", "bool", bool)],
    "battery_percent": [("battery-percent", "string", str)],
    "battery_charging": [("battery-charging", "string", str)],
    "battery_low": [("battery-low", "string", str)],
    "battery_low_at": [("battery-low-at", "uint", int)],
}
XFCE_STATUS_PROPS = [p for props in XFCE_STATUS.values() for p, _t, _f in props] + ["chunks", "notify-count", "notify-summary"]


def status_xfce(mods, sel):
    """{"cc-status": {property: (type, value)}} for xfce_look: the plugin's status-1 properties of status_choices and
    "notify-count"; {} without status-1 or with nothing to change (xfce.write_status unsets them)."""
    if "status-1" not in plugin_features():
        return {}
    props = {p: (typ, f(v)) for k, v in status_choices(mods, sel).items() for p, typ, f in XFCE_STATUS.get(k, [])}
    # "Thông báo mới trên thanh": "Như CaramOS" is the plugin's own (it counts nothing, CaramOS Xfce as it is); a
    # count it reads from xfce4-notifyd's log, which xfce.write_notify turns on.
    if sel["status"].get("notify_count", "system") != "system":
        props["notify-count"] = ("string", sel["status"]["notify_count"])
    if sel["status"].get("notify_summary", False):  # "Thẻ nhỏ báo thông báo mới": the plugin's card, from the same log
        props["notify-summary"] = ("bool", True)
    split = right_split(mods, sel)
    if split and split[2] != "one" and "status-2" in plugin_features():  # "Nền bo tròn ở góc phải"
        props["chunks"] = ("string", split[2])
    return {"cc-status": props} if props else {}


def cc_tiles_xfce(mods, sel):
    """{"cc-tiles": the tiles shown} for xfce_look when the look switches some off, else {} (the plugin's own: all)."""
    cc = mods["control-center"][sel["control-center"]["use"]]
    hidden = cc_hidden_tiles(cc, sel["control-center"])
    if not hidden:
        return {}
    return {"cc-tiles": [c for c in sel["control-center"].get("tiles", []) if c not in hidden]}


FILES_OPTIONS = ("view", "icon_size", "sidebar", "path")


def files_look(sel):
    """"Tệp": {option: pick} of those picked (not "system", Mặc định của máy); apply.set_files, xfce.set_files."""
    f = sel["files"]
    return {k: f[k] for k in FILES_OPTIONS if f.get(k, "system") != "system"}


# "Menu CaramOS" (Cinnamenu on Cinnamon, Whisker on Xfce): its options picked, "system" (Mặc định của máy) and "flat"
# off leave the account's own menu settings (apply.set_menu_options, xfce.set_menu_options).
CM_OPTIONS = ("view", "icon_size", "size", "recent", "flat")
CM_VALUES = {"view": ("grid", "list"), "icon_size": ("small", "normal", "large"), "size": ("small", "normal", "large"),
             "recent": ("show", "hide"), "flat": (True,)}


def cinnamenu_options(sel):
    """{option: pick} of Menu CaramOS's options picked; {} for none, or under another Start menu."""
    m = sel["start-menu"]
    if m["use"] != "cinnamenu":
        return {}
    # Only values Cinnamenu has: one it cannot do (the launcher's "Không có" icons or 32 px, carried over when the menu
    # changed) leaves its own setting.
    return {k: m[k] for k in CM_OPTIONS if m.get(k, "system") in CM_VALUES[k]}


# "Menu CaramOS" on Xfce with launcher-3 (2.16.0): caramos-launcher set out like Cinnamenu, a column of groups with
# their icons, "Tất cả ứng dụng" first and open, 4 columns of icons, the power buttons at the bottom. CaramOS cổ điển
# keeps Whisker (its hidden "xfce_menu": what Xfce has today). Its options as the launcher's; icon sizes as Cinnamenu's
# for a list (apps-list-icon-size), the plugin's 32-64 for a grid.
XFCE_CM_LAUNCHER = {"groups": "sidebar", "columns": 4, "group-icons": True, "start-group": "all", "power-buttons": True}
XFCE_CM_ICON = {"grid": {"small": 32, "normal": 48, "large": 64}, "list": {"small": 16, "normal": 24, "large": 32}}


def cinnamenu_xfce(sel):
    """{caramos-launcher property: value} for "Menu CaramOS" on Xfce with launcher-3; {} for Whisker (another menu, an
    older plugin, or CaramOS cổ điển)."""
    m = sel["start-menu"]
    if m["use"] != "cinnamenu" or m.get("xfce_menu") == "whisker" or "launcher-3" not in plugin_features():
        return {}
    out = dict(XFCE_CM_LAUNCHER)
    view = "list" if m.get("view") == "list" else "grid"
    if view == "list":
        out["view"] = "list"
        del out["columns"]  # a list: one column (launcher-3)
    if m.get("icon_size", "system") in XFCE_CM_ICON[view]:
        out["icon-size"] = XFCE_CM_ICON[view][m["icon_size"]]
    if m.get("size", "system") != "system":
        out["size"] = m["size"]
    if m.get("recent", "system") != "system":
        out["show-recent"] = m["recent"] == "show"
    if m.get("flat"):
        out["groups"] = "flat"
    return out


# "Start kiểu Windows 11" on Xfce with launcher-3 (owner 19/12, "windows cũng khác"): caramos-launcher as Windows 11
# sets its menu out, in the middle of the screen, every app in one grid of 6 columns, the recent ones above it, the
# power buttons at the bottom. Older plugins: Whisker's grid.
XFCE_WIN11_LAUNCHER = {"place": "center", "view": "grid", "columns": 6, "groups": "flat", "show-recent": True,
                       "power-buttons": True}


# The Windows 11 Start's pinned apps, winstart.js's PINS in its order (tests/test_xfce.py keeps them the same), each
# with the apps Xfce has instead after a bar: caramos-launcher (launcher-5) pins the first one it has, as winstart.js
# skips those Cinnamon does not have.
WIN11_PINS = (
    "firefox.desktop", "nemo.desktop|thunar.desktop", "caramos-app-center.desktop",
    "cinnamon-settings.desktop|xfce-settings-manager.desktop", "xviewer.desktop|org.xfce.ristretto.desktop",
    "io.github.celluloid_player.Celluloid.desktop|celluloid.desktop|parole.desktop",
    "org.x.editor.desktop|org.xfce.mousepad.desktop", "org.gnome.Calculator.desktop|galculator.desktop",
    "org.gnome.Calendar.desktop", "org.x.clockenstein.Calendar.desktop", "sticky.desktop",
    "org.gnome.Screenshot.desktop|org.xfce.screenshooter.desktop|xfce4-screenshooter.desktop",
    "cinnamon-screenshot.desktop", "org.gnome.Terminal.desktop|xfce4-terminal.desktop", "org.x.velocitty.desktop",
    "caramos-windows-transfer.desktop", "caramos-update-center.desktop", "org.x.Warpinator.desktop",
    "simple-scan.desktop", "xreader.desktop", "caramos-help.desktop",
)


def win11_xfce(sel):
    """{caramos-launcher property: value} for "Start kiểu Windows 11" on Xfce: with launcher-5 the plugin's own Windows
    11 Start (layout=win11), winstart.js's menu with its pins and its options not at their default (winstart_options);
    with launcher-3 only, the launcher's grid (XFCE_WIN11_LAUNCHER); {} otherwise."""
    if sel["start-menu"]["use"] != "win11":
        return {}
    if "launcher-5" in plugin_features():
        return {"layout": "win11", "pins": ",".join(WIN11_PINS), **winstart_options(sel)}
    if "launcher-3" not in plugin_features():
        return {}
    return dict(XFCE_WIN11_LAUNCHER)


def xfce_menu_launcher(sel):
    """caramos-launcher's layout for the Start menus Xfce draws with it since launcher-3 (Menu CaramOS, Windows 11)."""
    return cinnamenu_xfce(sel) or win11_xfce(sel)


TODAY_DEFAULTS = {"lunar": True, "weekday": "full", "moon": True}


def today_lunar(sel):
    """Whether Hôm nay shows the lunar date: "Ngày âm lịch" (Đồng hồ) on, and not in the clock already ("Ngày")."""
    c = sel["clock"]
    return bool(c.get("lunar", True)) and c["format"] != "date-lunar"


def lunar_unused(sel):
    """Why "Ngày âm lịch" (Đồng hồ) changes nothing now, None while it does: it shows in Hôm nay, or by the date
    ("Ngày"); with neither there is no place for it, and CaramOS Looks greys it out."""
    if sel["today"]["use"] != "none" or sel["clock"]["format"] in ("date", "date-lunar"):
        return None
    return tr("Chỉ dùng khi bật Hôm nay hoặc chọn Cách hiện: Ngày")


def today_options(sel):
    """"Hôm nay": its options not at their default (apply.today_options), {} for none. Its lunar date follows
    "Ngày âm lịch" (today_lunar)."""
    t = {**sel["today"], "lunar": today_lunar(sel)} if sel["today"]["use"] != "none" else sel["today"]
    return {k: t[k] for k, v in TODAY_DEFAULTS.items() if k in t and t[k] != v}


# "Thanh cuộn" (Cửa sổ): GTK's overlay scrolling, true while the bar shows only when scrolling (Cinnamon's
# gtk-overlay-scrollbars, Xfce's xsettings /Gtk/OverlayScrolling).
OVERLAY_SCROLLING = {"overlay": True, "always": False}


# "Góc nóng" (Cửa sổ), Cinnamon only: org.cinnamon hotcorner-layout, one "action:hover:delay" for each corner (top
# left, top right, bottom left, bottom right). The corner picked runs the action on hover; the others keep Cinnamon's
# own actions, off. "none": all four off.
HOT_CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
HOT_CORNER_OWN = ("expo", "scale", "scale", "desktop")  # Cinnamon's defaults


def hot_corner_xfce(sel):
    """Xfce's "Góc nóng": [place, action] for xfce4-caramos-plugin's caramos-hot-corner (hot-corner-1) when the corner
    does something; None for "Mặc định của máy" and "Tắt" (xfwm4 has no corner of its own) or without the plugin's."""
    w = sel["windows"]
    action = w.get("hot_corner", "system")
    if action in ("system", "none") or "hot-corner-1" not in plugin_features():
        return None
    return [w.get("hot_corner_place", "top-left"), action]


def hot_corner_look(sel):
    """{"hot-corners": the layout as gsettings prints it} when "Góc nóng" is picked; the account's own stays otherwise
    (apply.follow_setting)."""
    w = sel["windows"]
    action = w.get("hot_corner", "system")
    if action == "system":
        return {}
    place = HOT_CORNERS.index(w.get("hot_corner_place", "top-left")) if action != "none" else -1
    corners = [f"{action}:true:0" if i == place else f"{own}:false:0" for i, own in enumerate(HOT_CORNER_OWN)]
    return {"hot-corners": "[" + ", ".join(f"'{c}'" for c in corners) + "]"}


# The lock screen's date, by LC_TIME: "Thứ Tư, 16 tháng 12" (Cinnamon's own, "%A %B %-e", reads "Thứ Tư Tháng 12 16")
LOCK_DATE = {"vi": "%A, %-d tháng %-m", "en": "%A, %B %-e"}


def lock_time_format(c):
    """The lock screen clock's hours "Như đồng hồ trên thanh": the bar's 12 or 24 hours, with its seconds or not."""
    twelve = str(c.get("hours", "24")) == "12"
    return ("%-I:%M" if twelve else "%H:%M") + (":%S" if c.get("seconds") else "") + (" %p" if twelve else "")


def lock_screen_greeter(sel):
    """Xfce: the login screen's (slick-greeter's) part of Đồng hồ's lock screen options, for greeter.differs and the
    root helper (engine.py system greeter). light-locker locks with it, so it is the lock screen there."""
    import greeter
    return greeter.wanted(sel["clock"], lock_time_format(sel["clock"]))


def lock_screen_look(sel):
    """Cinnamon's lock screen (cinnamon-screensaver), from Đồng hồ: {"lock": {gsettings key: value as gsettings prints
    it}} for what is picked; the account's own stays for the rest (apply.follow_setting). "bar": the bar clock's hours
    and seconds, the date in Vietnamese; "hide": no clock."""
    from gi.repository import GLib
    c = sel["clock"]
    keys = {}
    pick = c.get("lock_clock", "system")
    if pick == "hide":
        keys["show-clock"] = "false"
    elif pick == "bar":
        keys.update({"show-clock": "true", "use-custom-format": "true",
                     "time-format": GLib.Variant("s", lock_time_format(c)).print_(False),
                     "date-format": GLib.Variant("s", LOCK_DATE[words.TIME_LANG]).print_(False)})
    if pick != "hide" and c.get("lock_still"):
        keys["floating-widgets"] = "false"
    if c.get("lock_message"):
        keys["default-message"] = GLib.Variant("s", c["lock_message"]).print_(False)  # cinnamon-screensaver escapes it
    return {"lock": keys} if keys else {}


def scrollbars_look(sel):
    """"Thanh cuộn" when picked ({"overlay-scrolling": bool}); the account's own stays otherwise (follow_setting)."""
    pick = sel["windows"].get("scrollbars", "system")
    return {"overlay-scrolling": OVERLAY_SCROLLING[pick]} if pick in OVERLAY_SCROLLING else {}


# "Mục trên màn hình nền" (Hình nền): each item's Nemo key (Cinnamon, org.nemo.desktop) and xfdesktop property (Xfce,
# xfce4-desktop /desktop-icons/file-icons/). CaramOS shows only the Trash on both.
DESKTOP_ITEMS = {"home": ("home-icon-visible", "show-home"), "trash": ("trash-icon-visible", "show-trash"),
                 "computer": ("computer-icon-visible", "show-filesystem"),
                 "drives": ("volumes-visible", "show-removable")}
DESKTOP_ITEMS_DEFAULT = ["trash"]


def desktop_items(sel):
    """{item: shown} for every DESKTOP_ITEMS when "Mục trên màn hình nền" is not CaramOS's (the Trash alone), else None:
    the account's own (apply.follow_setting). All four once any differs, so the desktop matches the ticks."""
    items = sel["wallpaper"].get("desktop_items", DESKTOP_ITEMS_DEFAULT)
    if sorted(items) == sorted(DESKTOP_ITEMS_DEFAULT):
        return None
    return {k: k in items for k in DESKTOP_ITEMS}


def desktop_look(sel):
    """What Hình nền picks besides the picture: "fit" (FIT's key), "desktop-icons" False and "desktop-icon-size"
    (DESKTOP_ICON_SIZE's key), only when picked; the account's own stays otherwise (apply.follow_setting)."""
    wp = sel["wallpaper"]
    return {**({"fit": wp["fit"]} if wp.get("fit", "system") != "system" else {}),
            **({"desktop-icons": False} if wp.get("icons", True) is False else {}),
            **({"desktop-icon-size": wp["icon_size"]} if wp.get("icon_size", "system") != "system" else {}),
            **({"slideshow": int(wp["slideshow"])} if slideshow(sel) else {}),
            **({"desktop-items": desktop_items(sel)} if desktop_items(sel) else {})}


def slideshow(sel):
    """"Tự đổi sang ảnh khác trong cùng thư mục" (Hình nền): every how many minutes the desktop shows the next picture of the
    folder of the picture picked; None when off. The desktop shows the pictures themselves then, so "Làm mờ ảnh" and
    "Làm tối ảnh" wait until it is off (wallpaper_with_effects)."""
    v = str(sel["wallpaper"].get("slideshow", "off"))
    return int(v) if v.isdigit() else None


# "Viền cửa sổ", "Góc cửa sổ", "Thanh tiêu đề" (Cửa sổ): frames.py makes the frame theme when the look is applied.
CORNER = {"square": 0, "round": 8, "rounder": 12}
# "Màu viền" Tự động: the style's accent on the window in use (CaramOS green where the accent is orange: orange is for
# the khế only), grey on the others.
FRAME_GREEN = {"light": "#2b6a44", "dark": "#327a50"}
FRAME_GREY = {"light": "#a3a3a3", "dark": "#5c5c5c"}


def frame_look(mods, sel, variant):
    """{"frame": frames.py's spec} when the look picks a frame of its own; {} keeps the theme's (all at default)."""
    w = sel["windows"]
    line = w.get("frame", "theme") == "line"
    corner, thin = CORNER.get(w.get("corner", "theme")), w.get("titlebar", "on") == "thin"
    if not line and corner is None and not thin:
        return {}
    mod = mods["windows"][w["use"]]
    accent = FRAME_GREEN[variant] if w["use"] == "caramos" else mod["palette"][variant]["ACCENT"]
    colour = w.get("frame_color", AUTO)
    return {"frame": {"width": int(w.get("frame_width", 1)) if line else 0,
                      "active": accent if colour == AUTO else colour, "inactive": FRAME_GREY[variant],
                      "corner": corner, "titlebar": "thin" if thin else "on",
                      "close": w["use"] == "caramos"}}  # Windows buttons: the close one fills the corner


# "Nút trên thanh tiêu đề": the buttons a window's title bar shows, in Cinnamon's order at the right.
TITLE_BUTTONS = {"all": ("minimize", "maximize", "close"), "min_close": ("minimize", "close"), "close": ("close",)}


def wm_buttons(w):
    """Cinnamon's button layout for the look's "Nút đóng, thu nhỏ" (side) and "Nút trên thanh tiêu đề" (which ones):
    at the left the close button comes first, as on macOS."""
    keep = TITLE_BUTTONS[w.get("title_buttons", "all")]
    if w["buttons"] == "left":
        return ",".join(["close", *(b for b in keep if b != "close")]) + ":"
    return ":" + ",".join(keep)


def cursor_size(sel):
    """The pointer size the look sets, or None: "Mặc định của máy" leaves the size the account has (Chuột in
    Cài đặt writes the same key), so a look never undoes a bigger pointer someone needs."""
    size = sel["cursor"].get("size", "mouse")
    return int(size) if str(size).isdigit() else None


def app_buttons(mods, sel, variant):
    """The GTK theme whose window buttons libadwaita apps take too (apply.user_gtk4), from a windows module with
    "app_buttons" (macOS, Windows); None: theirs, as with CaramOS's own look."""
    m = mods["windows"][sel["windows"]["use"]]
    return m["set"][variant]["theme"] if m.get("app_buttons") else None


def start_size(mods, sel):
    """The size Cinnamon draws the Start button's picture at (build_look): on the top bar as big as the bar's icons
    (top_start_size); among the apps as big as theirs (owner 17/12, "lệch size ở giữa": Windows, Unity); else its own
    "Cỡ". sel: the look's modules, the taskbar in blocks (not legacy_sel's)."""
    return top_start_size(mods, sel) or int(
        sel["taskbar"]["apps_icon"] if start_with_apps(sel) else sel["start-button"]["size"])


def start_with_apps(sel):
    """Whether the taskbar in blocks has the Start button among the apps: one of them, as big as they are."""
    tb = sel["taskbar"]
    return "apps_icon" in tb and tb.get("start_place") == tb.get("apps_place")


START_AIR = 8  # px: the bar leaves half of it over and under the Start button's picture, and its circle is that much wider


def start_room(tb, size, own):
    """The "start_icon" of the taskbar in blocks for a Start button of this size, by which the bar's height counts it
    (panel_size): the look's own while the other icons' bar holds it (36 px on the CaramOS look's 56 px bar), else what
    makes the bar high enough."""
    air = 2 * int(tb["pad"])
    if int(size) + START_AIR <= max(int(tb["apps_icon"]), int(tb["tray_icon"]), int(own)) + air:
        return own
    return int(size) + START_AIR - air


XFCE_START_MAX = 40  # xfce4-panel's button is as big as the bar's icons: a bigger picture is cut off (khe/xfce.css)


def xfce_start_size(mods, sel):
    """start_size() on Xfce, where a Start button apart from the apps has no room of its own."""
    size = start_size(mods, sel)
    return size if start_with_apps(sel) else min(size, XFCE_START_MAX)


def top_start_size(mods, sel):
    """The Start button's size on the top bar: its "Cỡ" grown or shrunk as much as the bar's "Cỡ biểu tượng" is from
    its default (owner 18/12: the top bar's icons bigger, the Start button with them). None: Start is not there."""
    for _side, m, o, lay in bars(mods, sel):
        if m["slot"] == "topbar" and any("start" in items for items in lay.values()):
            opt = next((x for x in m.get("options", []) if x["key"] == "icon"), None)
            size = next(x for x in mods["start-button"]["khe"]["options"] if x["key"] == "size")
            grow = int(o["icon"]) - int(opt["default"]) if opt else 0
            return max(size["min"], min(size["max"], int(sel["start-button"]["size"]) + grow))
    return None


def build_look(mods, sel, variant, orig, pins):
    import apply
    theme = mods["windows"][sel["windows"]["use"]]["set"][variant]
    look = layout(mods, sel)
    if types_with_ibus():
        look["enabled-applets"] = with_keyboard(look["enabled-applets"])
    look.update(theme=theme["theme"],
                icons=mods["icons"][sel["icons"]["use"]]["set"][variant],
                cursor=apply.own_cursor(mods["cursor"][sel["cursor"]["use"]]["set"]),
                **{"cursor-size": cursor_size(sel)},
                scheme="prefer-dark" if variant == "dark" else "prefer-light")
    look["app-buttons"] = app_buttons(mods, sel, variant)
    # Start button and menu: settings of the one Cinnamenu applet.
    menu = {k: orig["menu"].get(k) for k in apply.MENU_KEYS}
    sb = sel["start-button"]
    look["spin"] = menu.get("menu-icon") == CARAMOS_LOGO  # "Như CaramOS": the person's own logo, if it is CaramOS's
    if sb["icon"] != "caramos":  # "Như CaramOS": the account's own logo, as it is
        logo, look["spin"] = start_logo(mods, sel, variant)
        # Owner (17/12): "lệch size ở giữa". With the apps (start_place "apps", as on Windows 11) the Start button is
        # one of them: as big as their icons ("Cỡ biểu tượng"), not its own "Cỡ".
        size = start_size(mods, sel)
        menu.update({"menu-icon": str(logo), "menu-icon-size-custom": True, "menu-icon-size": size})
    sm = sel["start-menu"]["use"]
    menu.update({apply.START_KEY: False, apply.LP_KEY: sm == "launchpad", apply.WS_KEY: sm == "win11",
                 apply.LN_KEY: sm == "launcher"})
    # "Chữ trên nút": Cinnamenu's menu-label; none gives the account's own back (MENU_KEYS keeps it, for a look file
    # saved before it came: only when it is in orig).
    if start_label(sel) is not None:
        # a space between the icon and the words: Cinnamenu's label sits right against it (the themes give it none)
        menu["menu-label"] = " " + start_label(sel)
    elif "menu-label" not in orig["menu"]:
        menu.pop("menu-label", None)
    look["menu"] = menu
    if launcher_js_options(sel):
        look["launcher-options"] = launcher_js_options(sel)
    if launchpad_options(sel):
        look["launchpad-options"] = launchpad_options(sel)
    if winstart_options(sel):
        look["winstart-options"] = winstart_options(sel)
    if today_options(sel):
        look["today-options"] = today_options(sel)
    if cinnamenu_options(sel):
        look["menu-options"] = cinnamenu_options(sel)
    cc = mods["control-center"][sel["control-center"]["use"]]
    hooks = cc.get("hooks", [])
    look["cc-copy"] = "tahoe" if "cc-tahoe" in hooks else "quick" if "cc-quick" in hooks else \
        "win11" if "cc-win11" in hooks else None
    hidden = cc_hidden_tiles(cc, sel["control-center"])
    if hidden:  # "Ô trong bảng": the tiles switched off, which the Control Center's copy leaves out
        look["cc-tiles"] = hidden
    split = right_split(mods, sel)
    chunks = {"chunks": split[2]} if split and split[2] != "one" else {}
    # The clock alone in a bar's middle (the Hyprland look): the copy's own time goes. Only hidden by the CSS
    # (control-center/quick: CLOCK_MID), its empty pill still took the pills' 4 px spacing (8 px before the status
    # pill, QA 20/12).
    if any(b.get("center") == ["clock"] for _s, _m, _o, b in bars(mods, sel)):
        chunks["notime"] = True
    # A bar down the side (owner's machine, 18/12): the Control Center's icons one under another, not in a row wider
    # than the bar (the copy follows the bar's side itself, also when it moves).
    upright = {"vertical": True} if "control-center" in vertical_items(mods, sel) else {}
    if status_choices(mods, sel) or chunks or upright:  # "Khay và trạng thái", "Nền bo tròn ở góc phải": the Control Center's copy
        look["cc-status"] = {**status_choices(mods, sel), **chunks, **upright}
    if notify_choice(sel):  # "Thông báo mới trên thanh": the notifications applet's copy
        look["notify"] = notify_choice(sel)
    if max_titleless(mods, sel):  # "Ẩn thanh tiêu đề khi phóng to": the extension and the app name (TITLELESS)
        look["titleless"] = True
    if notify_summary(sel, variant):  # "Thẻ nhỏ báo thông báo mới": the extension's card (NOTIFY_SUMMARY)
        look["notify-summary"] = notify_summary(sel, variant)
    # No accent: the person's own stays, also one picked while a look is in use. On "auto" (the default) Control
    # Center takes the look's (cc["accent"]) itself. CaramOS's own look gives back the one from before (apply.GS).
    fmt_ = clock_format(sel["clock"])
    look["cal-lunar"] = fmt_ == "date-lunar"  # the date pill: the date here, the lunar day from apply.cal_copy
    if fmt_ in ("date-lunar", "date"):  # "Ngày", with "Ngày âm lịch" or without
        fmt_ = "%d/%m"
    hours, seconds = sel["clock"].get("hours", "24"), sel["clock"].get("seconds", False)
    if fmt_ == "caramos":
        look["calendar"] = orig["calendar"]
        if hours != "24" or seconds:  # Cinnamon's own clock: the desktop's settings (apply.CLOCK_GS)
            look["clock-use-24h"] = "true" if hours == "24" else "false"
            look["clock-show-seconds"] = "true" if seconds else "false"
    else:
        # "thg" (tháng) is Vietnamese: English dates show the month's short name, "Thu 10 Dec  09:41".
        fmt_ = clock_time(fmt_, hours, seconds)
        if "clock" in vertical_items(mods, sel):
            fmt_ = vertical_clock(fmt_)
        look["clock"] = fmt_ if words.TIME_LANG == "vi" else fmt_.replace(" thg %m", " %b")
        look["clock-tip"] = CLOCK_TIP[words.TIME_LANG]
    w = sel["windows"]
    look["buttons"] = wm_buttons(w)
    look.update(scrollbars_look(sel))
    look.update(hot_corner_look(sel))
    look.update(lock_screen_look(sel))
    f = sel["fonts"]
    if f.get("mono_font", "system") != "system":
        look["mono-font"] = f["mono_font"]
    if f["title"] != "caramos":
        look["wm-font"] = f["title"]
    if w["shadow"] != "caramos":
        look["shadows"] = apply.shadow_table(*SHADOWS[w["shadow"]])
    elif "shadows" in orig:  # none before the desktop starts (apply.LIVE): Muffin's own then
        look["shadows"] = orig["shadows"]
    files = mods["files"][sel["files"]["use"]]
    if "nemo" in files:
        look["nemo"] = {tuple(k.split(" ")): v for k, v in files["nemo"].items()}
    if files_look(sel):
        look["files"] = files_look(sel)
    wp = sel["wallpaper"]["file"]
    look["bg"] = None if wp == "caramos" else wp if wp.startswith("/") else f"{apply.WALLS}/{wp}"
    look.update(desktop_look(sel))
    look.update(status_look(sel))
    look.update(frame_look(mods, sel, variant))
    look["pins"] = own_programs(pins) or own_programs(orig["pins"]) or orig["pins"]
    look["gwl"] = dict(apply.GWL_NAMES) if sel["taskbar"].get("apps_labels") else orig.get("gwl", {})
    if font_pick(sel):
        look["font"] = font_pick(sel)
    if sel["taskbar"].get("apps_trash"):
        look["launchers"] = ["caramos-trash.desktop"]
    return look


# ---------------------------------------------------------------- apply

def same_files(src, dst):
    return dst.is_dir() and all((dst / f.name).is_file() and (dst / f.name).read_bytes() == f.read_bytes()
                                for f in src.iterdir())


def extension_files():
    """Where Cinnamon finds the stylesheet loader. CaramOS installs it for everyone; this app run from another tree
    (while developing) puts its own copy in the user's folder, which shadows that one. A copy the user's folder kept
    from an older version is taken away once the installed one is the same as this app's. True when Cinnamon should
    load it again."""
    import apply
    if same_files(EXT_SRC, EXT_SYS):
        if EXT_DST.exists():
            apply.remove_tree(EXT_DST)
            return True
        return False
    if same_files(EXT_SRC, EXT_DST):
        return False
    if EXT_DST.exists():
        apply.remove_tree(EXT_DST)
    apply.copy_in(EXT_SRC, EXT_DST)
    return True


def ensure_extension():
    """The stylesheet loader in place, and switched on (once)."""
    import apply
    changed = extension_files()
    cur = subprocess.run(["gsettings", "get", "org.cinnamon", "enabled-extensions"], capture_output=True, text=True).stdout
    on = re.findall(r"'([^']+)'", cur)
    if EXT_UUID not in on:
        subprocess.run(["gsettings", "set", "org.cinnamon", "enabled-extensions", json.dumps(on + [EXT_UUID]).replace('"', "'")],
                       check=True)
    elif changed:
        apply.dbus("ReloadXlet", "(ss)", (EXT_UUID, "EXTENSION"))


def write_css(css):
    CONF.mkdir(parents=True, exist_ok=True)
    tmp = CSS_OUT.with_suffix(".tmp")
    tmp.write_text(css, encoding="utf-8")
    tmp.replace(CSS_OUT)


def progress(done, total):
    """For CaramOS Looks, which reads it to show how far the download is."""
    print(f"download {done} {total}", flush=True)


# Changes that move or replace the bars: besides a whole new look, CaramOS Looks asks "Giữ giao diện này?" after them.
BIG = (("taskbar", "use"), ("topbar", "use"), ("taskbar", "align"), ("taskbar", "autohide"), ("taskbar", "position"),
       ("topbar", "start_here"), ("topbar", "tray_here"))


def classic(look):
    """A look record with CaramOS's look before 1.6.0 under its name of now: an older engine wrote
    {"preset": "caramos", "restore": true}, and "caramos" is the new CaramOS look now."""
    if isinstance(look, dict) and look.get("restore") and look.get("preset") != CLASSIC:
        return {**look, "preset": CLASSIC}
    return look


def as_shown(look):
    """A look record with the half the desktop shows. CaramOS's own look turns dark and light in Control Center too,
    which writes no record: its half is that of the theme in use."""
    if not isinstance(look, dict) or not look.get("restore"):
        return look
    if desktop() == "xfce":
        import xfce
        try:
            theme = xfce.get("xsettings", "/Net/ThemeName")
        except OSError:  # no xfconf-query
            theme = None
    else:
        import apply
        theme = apply.gs_now("org.cinnamon.desktop.interface", "gtk-theme")
    half = next((v for v in VARIANTS if theme == own_set(v == "dark")["theme"]), None)
    return {**look, "variant": half} if half else look


def preset_for(fam, variant):
    """The preset of a look's family in light or dark: mac -> mac-light, mac-dark; caramos -> caramos (light) and
    caramos-dark. None when the family has no such half."""
    if (PRESETS / f"{fam}-{variant}.json").exists():
        return f"{fam}-{variant}"
    try:
        return fam if load_preset(fam).get("variant") == variant else None
    except (OSError, ValueError):
        return None


def family(look):
    """The look's preset without its light or dark: mac-light and mac-dark are one look, with the same bars (an edited
    mac-light stays mac-light when it turns dark)."""
    p = classic(look).get("preset") or ""
    return next((p[:-len(end)] for end in ("-light", "-dark") if p.endswith(end)), p)


def edited(mods, look):
    """Whether the look's parts differ from its preset's own (CaramOS Looks's "(đã chỉnh)")."""
    try:
        p = load_preset(classic(look).get("preset") or "")
    except (OSError, ValueError):
        return False
    v = look.get("variant", "light")
    return not p.get("restore") and resolve(mods, p["modules"], v) != resolve(mods, look.get("modules") or {}, v)


def with_variant(mods, look, variant):
    """The same look in light or dark (CaramOS Looks's "Sáng hay tối", Control Center's dark mode). It takes its pair's
    parts (mac-light -> mac-dark: the dark wallpaper, the white Start logo), with what the user changed on top: an
    edited Windows look with the taskbar on the left keeps it on the left, but gets the dark wallpaper unless the
    user picked another one. The options whose default differs between light and dark (colours) go back to the new
    default, but for one of a bar's five colours, which keeps its colour in the other tone."""
    new = json.loads(json.dumps({k: look[k] for k in LOOK_KEYS if k in look}))
    pair = preset_for(family(look), variant)
    try:
        own = load_preset(classic(look).get("preset") or "")
    except (OSError, ValueError):
        own = None
    if pair and pair != look.get("preset") and own and not own.get("restore"):
        v = look.get("variant", "light")
        mine, base = resolve(mods, look.get("modules") or {}, v), resolve(mods, own["modules"], v)
        modules = blocks_look(mods, json.loads(json.dumps(load_preset(pair)["modules"])))
        for slot, chosen in mine.items():
            if chosen["use"] != base[slot]["use"]:  # another part than the look's: the user's, as it is
                modules[slot] = dict(chosen)
                continue
            changed = {k: val for k, val in chosen.items() if k != "use" and val != base[slot].get(k)}
            ours = modules.setdefault(slot, {"use": chosen["use"]})
            if changed and ours.get("use", chosen["use"]) == chosen["use"]:
                ours.update(changed)
        new.update(preset=pair, modules=modules)
    was = look.get("variant", "light")
    paired = blocks_look(mods, load_preset(pair)["modules"]) if pair else {}
    if "modules" in new:
        new["modules"] = blocks_look(mods, new["modules"] or {})
    parts = list((new.get("modules") or {}).items())
    under = (new.get("modules") or {}).get("topbar", {}).get("under")
    if isinstance(under, dict):
        parts.append(("topbar", under))  # the top bar a taskbar on top took: in the new tone when it comes back
    for slot, chosen in list(parts):
        if isinstance(chosen.get(OFF), dict):
            parts.append((slot, chosen[OFF]))  # a part switched off: in the new tone when switched on
    for slot, chosen in parts:
        m = mods.get(slot, {}).get(chosen.get("use"))
        turned = set()
        if m and "blocks" in m:
            # The taskbar in blocks: a value its nearest style has in light and dark (the Dock's white glass, deep in
            # dark) is that style's in the new tone, as the style itself turned.
            style = style_from_blocks(mods, resolve(mods, {slot: chosen}, was)[slot])[0]
            for key, pair in blocks_from_style(mods, style, {}).items():
                if isinstance(pair, dict) and key in chosen and chosen[key] == by_variant(pair, was):
                    chosen[key] = by_variant(pair, variant)
                    turned.add(key)
        for o in (m or {}).get("options", []):
            if o["key"] in turned:
                continue
            if o["key"] in chosen and (isinstance(o["default"], dict) or o.get("swatches")):
                # One of the five colours: the same one in the other tone. Another colour: the new variant's own,
                # where the default differs between light and dark; "auto" and the colour picked stay otherwise.
                name = next((n for n, v in swatches(o, was).items() if v == str(chosen[o["key"]]).lower()), None)
                if name:
                    chosen[o["key"]] = swatches(o, variant)[name]
                elif isinstance(o["default"], dict):
                    chosen.pop(o["key"])
                    # the look's own value in the new tone where it has one (a taskbar in blocks holds them all)
                    theirs = paired.get(slot, {})
                    if theirs.get("use") == chosen.get("use") and o["key"] in theirs:
                        chosen[o["key"]] = theirs[o["key"]]
    new["variant"] = variant
    return new


def switch_variant(variant):
    """engine.py variant: the look in use, in light or dark. False for CaramOS's own look, which Control Center
    switches with Cinnamon's theme styles as before."""
    a = without_gone_picture(json.loads(ACTIVE.read_text(encoding="utf-8")))
    if a.get("restore"):
        return False
    if a.get("variant") != variant:
        new = with_variant(load_modules(), a, variant)
        run(new["modules"], variant, new.get("pins"), preset_id=new.get("preset"), partial=True, css_late=True)
    return True


def apply_look(a, hand):
    """engine.py apply: the look CaramOS Looks sends. Its "auto" (Sáng hay tối: Tự động, autodark.py) is turned on or
    off with it, and then the look comes in the variant the hour wants; a record without "auto" leaves it as it is."""
    import autodark
    variant = a.get("variant", "light")
    picked = autodark.clean(a.get("auto")) if not a.get("restore") else None
    if picked and autodark.now_and_next(picked)[0] != variant:  # the hour turned while CaramOS Looks was open
        a = {**a, **with_variant(load_modules(), a, autodark.now_and_next(picked)[0])}
        variant = a["variant"]
    run(a.get("modules", {}), variant, a.get("pins"), a.get("restore", False), preset_id=a.get("preset"), hand=hand)
    if picked:
        autodark.on(CONF, picked)
    elif "auto" in a or a.get("restore"):
        autodark.off(CONF)


def auto_dark_now():
    """engine.py auto-dark (auto-dark.sh, once a switch is due): the look in the variant the hour wants, then the time
    of the next switch. Never while another look change runs: the next check, 5 minutes later, tries again."""
    import autodark
    import fcntl
    import time
    picked = autodark.settings(CONF)
    if picked is None or not ACTIVE.exists():
        autodark.off(CONF)
        return
    CONF.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if not autodark.due(CONF):  # done meanwhile (the login check and the timer at once)
            return
        want, when = autodark.now_and_next(picked)
        try:
            if not switch_variant(want):  # CaramOS's own look: it has its own light and dark
                autodark.off(CONF)
                return
        except Exception:
            autodark.write_next(CONF, time.time() + autodark.RETRY)
            raise
        autodark.write_next(CONF, when)


def set_option(slot, key, value):
    """engine.py set: one option of the look in use, as CaramOS Looks would change it. False for CaramOS's own look;
    None when the part in use has no such option or it cannot take that value."""
    a = without_gone_picture(json.loads(ACTIVE.read_text(encoding="utf-8")))
    if a.get("restore"):
        return False
    mods, variant = load_modules(), a.get("variant", "light")
    if slot not in SLOTS:
        return None
    slot = moved(mods, slot).get(key, slot)  # set windows.font_size=12, from before Phông chữ had a page of its own
    sel = resolve(mods, a.get("modules") or {}, variant)
    if slot == "taskbar" and key == "align" and "blocks" in mods[slot][sel[slot]["use"]]:
        # Control Center's Taskbar tile (Centre/Left) names the styles' "align": the apps' and Start's places now.
        if value not in ("center", "left"):
            return None
        tb = with_align(mods, (a.get("modules") or {}).get("taskbar") or sel[slot], value)
        if resolve(mods, {**(a.get("modules") or {}), "taskbar": tb}, variant)[slot] != sel[slot]:
            new = json.loads(json.dumps(a.get("modules") or {}))
            new["taskbar"] = tb
            run(new, variant, a.get("pins"), preset_id=a.get("preset"), partial=True)
        return True
    opt = next((o for o in mods[slot][sel[slot]["use"]].get("options", []) if o["key"] == key), None)
    if opt is not None and opt["type"] == "choice" and not isinstance(value, str):
        value = json.dumps(value)  # set cursor.size=48: the choices are words ("48"), the command line read a number
    if opt is None or clean(opt, value, variant) != value:
        return None
    if sel[slot][key] != value:
        new = blocks_look(mods, json.loads(json.dumps(a.get("modules") or {})))
        new.setdefault(slot, {"use": sel[slot]["use"]})[key] = value
        run(new, variant, a.get("pins"), preset_id=a.get("preset"), partial=True)
    return True


def on_screen(mods, look):
    """A look record (active.json, CaramOS Looks's state) as the screen shows it: preset, variant and every part."""
    v = look.get("variant", "light")
    return {"preset": look.get("preset"), "variant": v, "modules": resolve(mods, look.get("modules") or {}, v)}


def same_on_screen(mods, a, b):
    """Whether two look records give the same desktop: preset, variant, every part and the apps pinned to the bar.
    A .caramos-look file of the look in use (one just saved, opened again) has nothing to apply."""
    if a.get("restore") and b.get("restore"):
        # CaramOS's own look, both (a record of an older engine may hold other parts, or none): light or dark
        return a.get("variant", "light") == b.get("variant", "light")
    return on_screen(mods, a) == on_screen(mods, b) and (a.get("pins") or None) == (b.get("pins") or None)


# ---------------------------------------------------------------- the first login (firstrun.py)

def first_run_wanted():
    """Whether "Bạn quen dùng máy nào?" (firstrun.py) has anything to ask. A look already in use (CaramOS Looks opened
    before) or one for every account (a computer lab) takes the mark away: the App Center's and Driver Check's
    first-login windows wait while the mark is there and the chooser is not up yet."""
    if not FIRST_RUN.exists() or beside():  # there the mark waits for the first login of CaramOS's own desktop
        return False
    if SYSTEM_LOOK.exists():
        FIRST_RUN.unlink(missing_ok=True)
        return False
    try:
        a = json.loads(ACTIVE.read_text(encoding="utf-8"))
        if not a.get("restore") and not first_look_on(a):
            FIRST_RUN.unlink(missing_ok=True)
            FIRST_LOOK.unlink(missing_ok=True)
            return False
    except (OSError, ValueError, AttributeError):
        pass
    return True


def first_look_on(a):
    """Whether the look in use (active record a) is still the one first_login() put there."""
    try:
        return FIRST_LOOK.read_text(encoding="utf-8").strip() == a.get("preset")
    except OSError:
        return False


def first_login():
    """Before the desktop starts (CaramOS's Xsession hook, after its classic settings are in place): a new account
    gets CaramOS's look in dark, so its first session opens in it instead of changing a few seconds in. Offline: the
    sets are CaramOS's own (packaged). Nothing waits for, asks or starts a part of the desktop (apply.LIVE). Only for
    the first-run mark of a new account (not an update's invitation), with no look in use and no look for every
    account. -> whether it applied."""
    if not FIRST_RUN.exists() or invited() or ACTIVE.exists() or SYSTEM_LOOK.exists():
        return False
    import apply
    apply.LIVE = False
    p = load_preset(FIRST_LOOK_PRESET)
    try:
        locked(run)(json.loads(json.dumps(p["modules"])), p["variant"], p.get("pins"), False, preset_id=p["id"],
                    hand=(), partial=True)
    finally:
        apply.gs_settle()
    FIRST_LOOK.write_text(p["id"], encoding="utf-8")
    return True


def desktop():
    """'xfce' in an Xfce session, else 'cinnamon' (the engine's own desktop, also with no session at all)."""
    return "xfce" if "XFCE" in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") else "cinnamon"


def xfce_beside():
    """An Xfce session on a computer without CaramOS's own Xfce (xfce.parts_here()): `apt install xfce4` on CaramOS
    Cinnamon. Its bar and the rest of its desktop are not ours to change, and the look in use, the first-run mark and a
    question left open are those of the account's Cinnamon session: they wait for it (main())."""
    if desktop() != "xfce":
        return False
    import xfce
    return not xfce.parts_here()


def cinnamon_beside():
    """The other way round: a Cinnamon session on CaramOS Xfce (`apt install cinnamon`), without CaramOS's Start menu,
    which only caramos-settings-cinnamon has. A look's bar had no Start button there. Only where the session says that
    it is Cinnamon: root's commands (pkexec) name no desktop."""
    if "X-Cinnamon" not in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") or any((d / ESSENTIAL[0]).is_dir() for d in applet_dirs()):
        return False
    import xfce
    return xfce.parts_here()


def beside():
    """Whether this session is of a desktop installed beside CaramOS's own: nothing of it is changed."""
    return xfce_beside() or cinnamon_beside()


def beside_words():
    """What the person is told there, in CaramOS Looks's window (customize.Beside): the line on top, also on stderr with
    NO_CARAMOS_XFCE; why; and where a look can be changed, when the computer has that desktop."""
    if desktop() == "cinnamon":
        return (tr("CaramOS Looks chưa dùng được trong Cinnamon"),
                tr("Máy chưa cài các gói của CaramOS bản Cinnamon, nên thanh tác vụ và giao diện Cinnamon vẫn giữ nguyên."),
                tr("Muốn đổi giao diện, bạn đăng nhập vào Xfce rồi mở CaramOS Looks."))
    return (tr("CaramOS Looks chưa dùng được trong Xfce"),
            tr("Thanh tác vụ và màn hình nền ở đây là của Xfce, không phải của CaramOS, nên vẫn giữ nguyên."),
            tr("Muốn đổi giao diện, bạn đăng nhập vào Cinnamon rồi mở CaramOS Looks."))


# The commands that change no desktop, and `system`'s that an administrator runs for the whole computer.
# refresh() looks for itself.
ANYWHERE = {"-h", "--help", "list", "css", "export", "refresh"}


def not_here(argv):
    """Whether this command would change the desktop in a session where it must not (beside())."""
    return bool(argv) and argv[0] not in ANYWHERE and (argv[0] != "system" or argv[1:2] == ["login"]) and beside()


def own_align():
    """'left' when CaramOS's own taskbar has its apps next to Start, as the Taskbar tile of Control Center (CaramOS 1.3
    to 1.5) could put them, else None. Before any look CaramOS Looks shows CaramOS's parts: their "align" must say where the
    apps are, or the next change of a part would move them back to the middle."""
    try:
        if desktop() == "xfce":
            import xfce
            types = xfce.plugin_types()
            # The tile moved the dock into the menu's panel (panel-1), after the menu.
            held = {types.get(i) for i in xfce.panels_now().get(1, [])}
            return "left" if "docklike" in held and held & {"whiskermenu", xfce.LAUNCHER} else None
        import apply
        for entry in re.findall(r"'([^']+)'", apply.run("gsettings", "get", "org.cinnamon", "enabled-applets")):
            p = entry.split(":")
            if len(p) >= 5 and p[0] == "panel1" and p[3] == ITEMS["tasks"][0]:
                return "left" if p[1] == "left" else None
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def own_modules(preset_modules):
    """CaramOS's own parts as CaramOS Looks shows them before any look: the preset's, with the apps where they are now."""
    modules = json.loads(json.dumps(preset_modules))
    if own_align() == "left":
        modules["taskbar"] = with_align(load_modules(), modules.get("taskbar", {"use": "islands"}), "left")
    return modules


def with_align(mods, taskbar, align):
    """A taskbar's options with its apps in the middle or at the left ("align" of the styles before the blocks: the
    Taskbar tile of Control Center). Start beside the apps stays beside them; Start in its own corner stays there."""
    tb = {"use": "blocks", **blocks_from_style(mods, taskbar["use"], taskbar)} \
        if taskbar.get("use") != "blocks" else dict(taskbar)
    o = resolve(mods, {"taskbar": tb}, "light")["taskbar"]
    place = "left" if align == "left" else "center"
    if o["start_place"] == o["apps_place"]:
        tb["start_place"] = place
    tb["apps_place"] = place
    return tb


def own_set(dark):
    """CaramOS's own GTK theme, icons and cursor in light or dark, from the CaramOS style in Cinnamon's styles.d
    (the Xfce edition's Control Center reads the same file)."""
    import apply
    found = {k: v for _, k, v in own_variant(dark)}
    return {"theme": found.get("gtk-theme", "Cinnamon-Delight-Dark" if dark else "Cinnamon-Delight"),
            "icons": found.get("icon-theme", "Tela-circle-dark" if dark else "Tela-circle-light"),
            "cursor": apply.own_cursor(found.get("cursor-theme", apply.CARAMOS_CURSOR))}


# Whisker's view (/view-mode: 0 icons, 1 list, 2 tree) for each Start menu; None keeps CaramOS's list. The CaramOS
# look's launcher is xfce4-caramos-plugin's caramos-launcher (xfce.start_button); Whisker only stands in for it where
# that is not installed, in its icon grid then (xfce.LAUNCHER_VIEW).
XFCE_VIEW = {"launchpad": 0, "win11": 0}
# Whisker's /menu-opacity: the CaramOS look's launcher is see-through (xfwm4's compositor); CaramOS's own menus are
# 99 (round corners need less than 100: the xfce round-menus migration). Whisker fades its whole window, text and
# icons too, so the windows behind showed through the labels at 88 (VM, 15/12): the launcher keeps 99 and its card
# is see-through in its own CSS (start-menu/launcher/xfce.css), so only the card's colour lets the wallpaper through.
XFCE_OPACITY = {}
# "Menu CaramOS" on Xfce is Whisker: its "Kiểu menu" is Whisker's /view-mode (xfce.set_menu_options for the rest).
XFCE_CM_VIEW = {"grid": 0, "list": 1}
# Whisker set out like the CaramOS look's launcher on Cinnamon (owner, 15/12: Whisker in its icon grid, with the
# groups): search on top, no name or buttons above it (power is in quick settings), "Recently Used" first, 48 px icons
# in a 624 x 656 window, and the groups in the menu's own order (CaramOS first: xfce.MENU_ORDER) instead of by name.
XFCE_WHISKER = {"launcher": {"position-search-alternate": False, "show-command-settings": False,
                             "show-command-lockscreen": False, "show-command-logout": False, "profile-shape": 2,
                             "default-category": 1, "launcher-icon-size": 4, "menu-width": 624, "menu-height": 656,
                             "sort-categories": False}}
# Pins of the looks that are Cinnamon's own programs, and Xfce's for them; other pins stay if Xfce has them.
XFCE_PINS = {"cinnamon-settings.desktop": "xfce-settings-manager.desktop",
             "org.gnome.Terminal.desktop": "xfce4-terminal.desktop"}
# The same on Cinnamon: programs of Linux Mint 22 that Mint 27 has others for (tools/build/dropped-packages.tsv). Only
# where the old one is not installed, so on CaramOS 1.x nothing changes. An account that comes from 1.x has them among
# its pins and the pins it had before its first look.
NEWER_PROGRAMS = {"org.gnome.Terminal.desktop": "org.x.velocitty.desktop",
                  "org.gnome.Calendar.desktop": "org.x.clockenstein.Calendar.desktop",
                  "org.gnome.SystemMonitor.desktop": "org.x.superlight.desktop",
                  "org.gnome.Screenshot.desktop": "cinnamon-screenshot.desktop",
                  "org.gnome.FileRoller.desktop": "org.x.unfold.desktop"}
APP_DIRS = (HOME / ".local/share/applications", pathlib.Path("/usr/local/share/applications"),
            pathlib.Path("/usr/share/applications"), pathlib.Path("/var/lib/flatpak/exports/share/applications"))


def own_programs(pins):
    """A look's pinned apps with the programs that this Linux Mint has in the place of older ones (NEWER_PROGRAMS)."""
    def there(name):
        return any((d / name).is_file() for d in APP_DIRS)
    return [NEWER_PROGRAMS[p] if p in NEWER_PROGRAMS and not there(p) and there(NEWER_PROGRAMS[p]) else p
            for p in pins or []]


def xfce_fitted(panels, sel, pins):
    """The panels as xfce.write_panels() writes them: the dock between a panel in each corner (no top bar) with its
    icons as small as the screen needs (xfce.fitted), its panel that much lower. compose_xfce() takes its sizes from
    them: docklike's room between two apps, the width of the trash's square."""
    if not any(p.get("fit") for p in panels):
        return panels
    import xfce
    return xfce.fitted(panels, {"icon": int(sel["taskbar"].get("icon", 32)), "pins": xfce_pins(pins),
                                "gap": int(sel["taskbar"].get("gap", 16))})[0]


def xfce_pins(pins):
    """A look's pinned apps as the Xfce edition has them; None (keep the account's own) without any."""
    if not pins:
        return None
    out = []
    for p in pins:
        p = own_programs([XFCE_PINS.get(p, p)])[0]
        if p not in out and any((d / p).is_file() for d in APP_DIRS):
            out.append(p)
    return out or None


def xfce_own_pins(orig):
    """The account's dock pins from before the first look (xfce.save_orig(): docklike's "pinned"), as a look's pins:
    a look without pins of its own (CaramOS cổ điển) has these, never those the look before it left (as
    build_look() does on Cinnamon). None without any."""
    import xfce
    return xfce.pin_ids((orig or {}).get("pins")) or None


def look_pins(pins, orig):
    """The apps a look with these pins (None: without any) puts on the bar of this desktop, by itself."""
    if desktop() == "xfce":
        return xfce_pins(pins or xfce_own_pins(orig)) or []
    return own_programs(pins) or own_programs((orig or {}).get("pins"))


def active_record():
    """active.json, {} without one that can be read."""
    try:
        a = json.loads(ACTIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return a if isinstance(a, dict) else {}


def bar_desk():
    """The module that reads this desktop's bar."""
    if desktop() == "xfce":
        import xfce as desk
    else:
        import apply as desk
    return desk


def unfinished_pins():
    """The file a change of look keeps until its end: {desktop: {"own": the person's list or None, "bar": the lists the
    bar may have while it runs}}. active.json names the new look before the bar has its apps, so after a change that
    failed or was killed the two do not fit, and the look's apps would pass for the person's."""
    return ACTIVE.with_name("unfinished-pins.json")


def pins_by_hand(orig):
    """The apps on the bar when the person changed them (pinned one, took one away, moved one), else None. Such a list is
    theirs: no change in CaramOS Looks writes over it, not of a size nor of the whole look. A list nobody touched is the
    look's, and goes with it. active.json has for each desktop ("pins-bar") what the look put there ("put") and which
    apps of it were not installed ("missing"); before the first look, and in CaramOS's own (restore), it is what CaramOS
    pins by itself. A look without the window list keeps the person's list there ("away"): Cinnamon deletes the
    applet's settings with the applet, and CaramOS's own apps are in them when they are made again."""
    desk, a = bar_desk(), active_record()
    now, default = desk.pins_now(), desk.pins_default()
    try:
        cut = json.loads(unfinished_pins().read_text(encoding="utf-8"))[desktop()]
        lists = [[p for p in own_programs(pins) if installed_at(p)] for pins in (now, default, *cut["bar"])]
        return cut["own"] if now is None or lists[0] in lists[1:] else now
    except (OSError, ValueError, KeyError, TypeError):
        pass
    bar = (a.get("pins-bar") or {}).get(desktop()) or {}
    if "away" in bar:
        return bar["away"]
    if now is None or now == default and not desk.pins_shown():
        return None
    if "put" in bar:
        put, missing = bar["put"], bar.get("missing") or []
    elif not a or a.get("restore"):
        put, missing = default, []
    else:  # a record from before CaramOS Looks kept track says which pins the look has, not what was installed then
        put = look_pins(a.get("pins"), orig)
        missing = [p for p in own_programs(put) if p not in default and installed_since(p, ACTIVE)]
    # An app of the look that was not installed never came to the bar, or the bar dropped it.
    now_, put = own_programs(now), own_programs(put)
    gone = {p for p in put if not installed_at(p) or p in missing and p not in now_}
    return None if [p for p in now_ if p not in gone] == [p for p in put if p not in gone] else now


def installed_at(app):
    return [d / app for d in APP_DIRS if (d / app).is_file()]


def installed_since(app, record):
    """Whether the app's file came after the record was written, by an installation or an update: the two look the same,
    so an app that the person took away and that was updated since passes for one that was not there."""
    try:
        return all(f.lstat().st_ctime >= record.stat().st_mtime for f in installed_at(app))
    except OSError:
        return False


def xfce_quick(pins):
    """The files of the apps pinned before the window list of "Hiện tên cửa sổ" (xfce_layout()): the look's pins, or
    the account's dock pins (docklike's, kept while the window list is in its place); those installed, at most
    XFCE_QUICK_MAX."""
    names = xfce_pins(pins)
    if names is None:
        import xfce
        rc = xfce.read_rc(xfce.DOCKLIKE) or xfce.docklike_defaults()
        names = [p if p.endswith(".desktop") else f"{p}.desktop" for p in rc.get("pinned", "").split(";") if p.strip()]
    out = []
    for name in names:
        f = next((d / name for d in APP_DIRS if (d / name).is_file()), None)
        if f is not None and str(f) not in out:
            out.append(str(f))
    return out[:XFCE_QUICK_MAX]


def xfce_lotus(panels, variant, top_fg=None):
    """Lotus's "Icon Color" for the bar that holds the tray, as apply.lotus_icons_for() on Cinnamon: Lotus picks its
    black or white V by the mode, and the dark top bar of the light Unity look got the black V. A bar that lets the
    wallpaper through (under half opaque) leaves it to the mode: Auto; a see-through top bar, to its text colour
    (top_fg, white_on_see_through: the macOS bar's white words got the black V beside them, 18/12)."""
    import apply
    holder = next((p for p in panels if XFCE_ITEMS["tray"] in p["plugins"]), None)
    if holder is None:
        return "Auto"
    if holder["fill"][3] < 0.5:
        if holder["slot"] != "topbar" or not isinstance(top_fg, str) or not top_fg.startswith("#"):
            return "Auto"
        want = "Dark" if apply.luminance(bytes.fromhex(top_fg[1:7])) > 0.18 else "Light"
        return "Auto" if want == ("Dark" if variant == "dark" else "Light") else want
    want = "Dark" if apply.luminance([round(c * 255) for c in holder["fill"][:3]]) < 0.18 else "Light"
    return "Auto" if want == ("Dark" if variant == "dark" else "Light") else want


def xfce_look(mods, sel, variant, orig, css, pins=None):
    """The look for xfce.apply(): what build_look() is for Cinnamon."""
    given, sel = sel, legacy_sel(mods, sel, variant)  # Xfce draws the taskbar in blocks as the nearest style before them
    import apply
    pins = xfce_own_pins(orig) if pins is None else pins  # []: the account's dock as it is
    theme = mods["windows"][sel["windows"]["use"]]["set"][variant]
    tb = mods["taskbar"][sel["taskbar"]["use"]]
    panels = xfce_layout(mods, sel, pins, xfce_trays(mods, given))
    w, sb = sel["windows"], sel["start-button"]
    pic = wallpaper_path(sel, orig) if sel["wallpaper"]["file"] != "caramos" else None
    files = mods["files"][sel["files"]["use"]]
    return {"theme": theme["theme"], "app-buttons": app_buttons(mods, sel, variant),
            "icons": mods["icons"][sel["icons"]["use"]]["set"][variant],
            "cursor": apply.own_cursor(mods["cursor"][sel["cursor"]["use"]]["set"]), "cursor-size": cursor_size(sel),
            **({"font": font_pick(sel)} if font_pick(sel) else {}),
            "buttons": w["buttons"], "title": None if sel["fonts"]["title"] == "caramos" else sel["fonts"]["title"],
            **({"title-buttons": w["title_buttons"]} if w.get("title_buttons", "all") != "all" else {}),
            **({"mono-font": sel["fonts"]["mono_font"]} if sel["fonts"].get("mono_font", "system") != "system" else {}),
            **desktop_look(sel), **scrollbars_look(sel), **status_look(sel), **frame_look(mods, sel, variant),
            "shadow": None if w["shadow"] == "caramos" else w["shadow"], "dark": variant == "dark",
            "own-theme": own_set(variant == "dark")["theme"],
            "css": css, "islands": variant if xfce_part(tb, sel["taskbar"], "panel", "bar") == "islands" else None,
            "bg": str(pic) if pic else None,
            "logo": str(start_logo(mods, sel, variant)[0]) if sb["icon"] != "caramos" else None,  # Whisker: never turns
            "view": XFCE_CM_VIEW.get(cinnamenu_options(sel).get("view"), XFCE_VIEW.get(sel["start-menu"]["use"])),
            # the Start button: caramos-launcher for the CaramOS launcher, and for Launchpad with launchpad-1; Whisker
            "launcher": sel["start-menu"]["use"] == "launcher" or bool(launchpad_xfce(sel, None)
                                                                     or xfce_menu_launcher(sel)),
            **({"launcher-options": {**launcher_options(sel), **launcher2_options(mods, sel, variant),
                                     **launchpad_xfce(sel, pic), **xfce_menu_launcher(sel)}}
               if launcher_options(sel) or launcher2_options(mods, sel, variant) or launchpad_xfce(sel, None)
               or xfce_menu_launcher(sel) else {}),
            **({"start-label": start_label(sel)} if start_label(sel) and "launcher-2" in plugin_features() else {}),
            # "Khế động": caramos-launcher turns its star fruit as the Cinnamon extension does (start-spin-1); with
            # "Như CaramOS" its own logo is CaramOS's star fruit, which turns on Cinnamon too
            **({"start-spin": True} if (sb["icon"] == "caramos" or start_logo(mods, sel, variant)[1])
               and "start-spin-1" in plugin_features() else {}),
            # "Nút Start: Ẩn": caramos-launcher without its button (start-hidden-1); Whisker keeps its own
            **({"start-hidden": True} if sel["start-button"].get("button") == "hidden"
               and "start-hidden-1" in plugin_features() else {}),
            **cc_tiles_xfce(mods, sel),
            "hot-corner": hot_corner_xfce(sel),
            **({"today-options": today_options(sel)} if sel["today"]["use"] == "today" and today_options(sel) else {}),
            **status_xfce(mods, sel),
            "opacity": XFCE_OPACITY.get(sel["start-menu"]["use"]),
            **({"menu-options": cinnamenu_options(sel)} if cinnamenu_options(sel) and not cinnamenu_xfce(sel) else {}),
            "whisker": XFCE_WHISKER.get(sel["start-menu"]["use"]),
            "nemo": files.get("nemo", {}), **({"files": files_look(sel)} if files_look(sel) else {}),
            "panels": xfce_strip_panels(mods, sel, variant, panels), "lotus": xfce_lotus(panels, variant, sel.get("topbar", {}).get("fg")),
            "strips": bool(xfce_strips(mods, sel, variant, panels)),
            "clock": xfce_clock(sel),
            "status-time": xfce_status_time(mods, sel),
            "clock-bold": xfce_clock_bold(mods, sel),
            "clock-last": xfce_clock_last(mods, sel),
            # "Ẩn thanh tiêu đề khi phóng to": xfwm4's titleless_maximize, with caramos-appname's buttons (appname-2)
            **({"titleless": True} if "appname-2" in plugin_features() and max_titleless(mods, sel) else {}),
            # The pager shows the workspaces' names: "Số" names them; caramos-workspaces draws its numbers itself.
            "workspace-numbers": "workspaces-1" not in plugin_features() and any(
                "workspaces" in z and o.get("workspaces") == "numbers" for _, _, o, lay in bars(mods, sel)
                for z in lay.values()),
            "dock": {"icon": int(sel["taskbar"].get("icon", 32)), "indicator": sel["taskbar"].get("indicator", "dot"),
                     "color": dock_colour(mods["windows"][sel["windows"]["use"]]["palette"], variant, "ACCENT"),
                     "inactive": dock_colour(mods["windows"][sel["windows"]["use"]]["palette"], variant, "SUBTEXT"),
                     "vertical": tb["layout"].get("panel") == "left",
                     "top": sel["taskbar"].get("position") == "top",
                     "pins": xfce_pins(pins),
                     "gap": int(sel["taskbar"].get("gap", 16)),
                     "fit": next((p["fit"] for p in panels if p.get("fit")), None),
                     # A taskbar's own marks (the shelf: an orange bar under the focused app, a dot under the others).
                     **xfce_marks(tb, sel["taskbar"]),
                     # the look draws them: as Cinnamon's (xfce_css_marks), else on a strip off the screen's edge
                     # (xfce_dock_marks)
                     **({"indicator": "none", "inactive_indicator": "none"}
                        if xfce_css_marks(mods, given, variant, panels)
                        or xfce_dock_marks(mods, sel, variant, panels) is not None else {})}}


def xfce_marks(m, o):
    """docklike's marks a taskbar module asks for: its "xfce" {"dock"}, a value of which may be picked by an option as
    in xfce_part() (the shelf's "Dấu ứng dụng đang mở"), then the option "mark_color" when the person picked one."""
    dock = {k: v[str(o.get(v["by"]))] if isinstance(v, dict) and "by" in v else v
            for k, v in m.get("xfce", {}).get("dock", {}).items()}
    if str(o.get("mark_color", AUTO)).startswith("#"):
        dock["color"] = o["mark_color"]
    return dock


def dock_colour(palette, variant, key):
    """A colour of docklike's marks, the same in light and dark (halfway between them): docklike reads its colours only
    when it starts, so a colour of its own for each would restart xfce4-panel at every light/dark switch. A colour that
    is not #rrggbb in both is the variant's own (docklike_values() writes only #rrggbb)."""
    light, dark = (str((palette.get(v) or {}).get(key, "")) for v in ("light", "dark"))
    if not all(re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in (light, dark)):
        return palette[variant][key]
    return "#" + "".join(f"{(int(light[i:i + 2], 16) + int(dark[i:i + 2], 16) + 1) // 2:02x}" for i in (1, 3, 5))


def own_variant(dark):
    """The keys of CaramOS's own look in its light or dark half, in the order Control Center writes them: the colour
    scheme, then the set of the CaramOS style in Cinnamon's styles.d (GTK, icons, shell, cursor). Control Center moves
    the wallpaper along (Sage Mist and Indigo Night)."""
    import apply
    keys = [("org.x.apps.portal", "color-scheme", "prefer-dark" if dark else "prefer-light")]
    for f in sorted(STYLES.glob("*.styles")):
        try:
            styles = json.loads(f.read_text(encoding="utf-8"))["styles"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        for s in styles:
            sets = s.get("dark" if dark else "light") if isinstance(s, dict) and s.get("name") == "CaramOS" else None
            if sets:
                v = next((x for x in sets if x.get("default") == "true"), sets[0])
                return keys + [("org.cinnamon.desktop.interface", "gtk-theme", v["gtk"]),
                               ("org.cinnamon.desktop.interface", "icon-theme", v["icons"]),
                               ("org.cinnamon.theme", "name", v["cinnamon"]),
                               ("org.cinnamon.desktop.interface", "cursor-theme", apply.own_cursor(v["cursor"]))]
    return keys


# ---------------------------------------------------------------- .caramos-look files

VARIANTS = ("light", "dark")
LOOK_FILE_MAX = 20 << 20  # bytes of a .caramos-look file (design 7.17)
LOOK_JSON_MAX = 1 << 20   # bytes of its look.json, unpacked
LOOK_FILE_KIND = "caramos-look"
# look.json's fields (schema/look-1.json); "award" is the contest's (design 7.17), read only in the official list
LOOK_FILE_FIELDS = ("schema", "kind", *LOOK_KEYS, "award")
PIN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\.desktop")


class LookFileError(Exception):
    """A .caramos-look file that cannot be opened; the message is for the person (Vietnamese)."""


def export_look(look, path):
    """Write `look` (as in active.json) to `path` as a .caramos-look file: a zip with look.json only. The record
    holds part and option names, never a computer's name, a person's name or a path in their home."""
    import zipfile
    data = json.loads(json.dumps({"schema": 1, "kind": LOOK_FILE_KIND, **{k: look[k] for k in LOOK_KEYS if k in look}}))
    topbar = (data.get("modules") or {}).get("topbar")
    if isinstance(topbar, dict):
        topbar.pop("under", None)  # the top bar a taskbar on top took: of this computer's past, not of the look
    for part in (data.get("modules") or {}).values():
        if isinstance(part, dict):
            part.pop(OFF, None)  # what a part switched off had: of this computer's past too
    wallpaper = (data.get("modules") or {}).get("wallpaper")
    if isinstance(wallpaper, dict) and str(wallpaper.get("file", "")).startswith("/"):
        # A picture of the user's own ("Ảnh khác…"): its path is in their home. Opened, the file has its look's.
        data["modules"].pop("wallpaper")
    path = pathlib.Path(path)
    tmp = path.with_name(f".{path.name}.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("look.json", json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(path)


def read_look_file(path, mods):
    """A .caramos-look file -> (look as in active.json, names of the parts left out). The file comes from anyone:
    nothing but look.json, sizes capped, every part and option checked against the modules of this computer
    (read_look_json)."""
    import zipfile
    path = pathlib.Path(path)
    try:
        if path.stat().st_size > LOOK_FILE_MAX:
            raise LookFileError(tr("Tệp kiểu lớn quá 20 MB."))
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if names != ["look.json"]:
                raise LookFileError(tr("Tệp kiểu có những tệp lạ, nên không mở."))
            info = z.getinfo("look.json")
            if info.file_size > LOOK_JSON_MAX:
                raise LookFileError(tr("Tệp kiểu lớn quá mức."))
            raw = z.read(info)
    except (OSError, zipfile.BadZipFile, KeyError) as e:
        if isinstance(e, LookFileError):
            raise
        raise LookFileError(tr("Không đọc được tệp này. Tệp kiểu phải có đuôi .caramos-look.")) from None
    return read_look_json(raw, mods)


def read_look_json(raw, mods):
    """The look.json of a .caramos-look file (or /etc/caramos/look/system.json) -> (look as in active.json, names of
    the parts left out). Parts this computer does not have fall back to the look's own (or CaramOS's). Fields and
    options it does not know (a newer CaramOS Looks's, a hand-made file's) are left out and logged (design 7.2)."""
    if len(raw) > LOOK_JSON_MAX:
        raise LookFileError(tr("Tệp kiểu lớn quá mức."))
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise LookFileError(tr("Tệp kiểu bị hỏng.")) from None
    if not isinstance(data, dict) or data.get("kind") != LOOK_FILE_KIND:
        raise LookFileError(tr("Đây không phải tệp kiểu của CaramOS Looks."))
    if data.get("schema") != 1:
        raise LookFileError(tr("Tệp kiểu này của bản CaramOS Looks mới hơn. Hãy cập nhật CaramOS rồi mở lại."))
    if data.get("restore") is True:
        return dict(OWN), []
    variant = data.get("variant") if data.get("variant") in VARIANTS else "light"
    preset = data.get("preset") if isinstance(data.get("preset"), str) and \
        re.fullmatch(r"[a-z0-9-]+", data["preset"]) and (PRESETS / f"{data['preset']}.json").exists() else None
    base = json.loads(json.dumps(load_preset(preset or CLASSIC)["modules"]))
    dropped = []
    unknown = [str(k)[:40] for k in data if k not in LOOK_FILE_FIELDS]
    given = migrate(mods, data.get("modules") if isinstance(data.get("modules"), dict) else {})
    for slot, chosen in given.items():
        if slot not in SLOTS or not isinstance(chosen, dict) or chosen.get("use") not in mods[slot]:
            dropped.append(str(slot)[:40])
            continue
        opts = mods[slot][chosen["use"]].get("options", [])
        keys = {o["key"] for o in opts}
        # the options an option took the place of ("was": the top bar's "float" before "gap"): resolve() reads them
        was = {k for o in opts if isinstance(o.get("was"), str) for k in re.findall(r"[a-z_]+", o["was"])} - keys
        base[slot] = {"use": chosen["use"], **{k: v for k, v in chosen.items() if k in keys | was}}
        unknown += [f"{slot}.{str(k)[:40]}" for k in chosen if k != "use" and k not in keys | was]
    if unknown:
        print(f"look-file: left out {', '.join(unknown[:20])}", file=sys.stderr)
    sel = resolve(mods, base, variant)
    own = resolve(mods, load_preset(preset or CLASSIC)["modules"], variant)
    for slot, chosen in sel.items():  # a picture not among the looks' (one of the sender's own) is not in the file
        for o in mods[slot][chosen["use"]].get("options", []):
            v = chosen[o["key"]]
            if o["type"] == "file" and v != "caramos" and not (v == "" and o.get("same")) and not solid_colour(v) and (
                    not isinstance(v, str) or "/" in v or v.startswith(".") or not (HERE / o["folder"] / v).is_file()):
                sel[slot] = own[slot]
                dropped.append(slot)
                break
    look = {"preset": preset, "restore": False, "variant": variant, "modules": sel}
    pins = data.get("pins")
    if isinstance(pins, list) and pins and all(isinstance(x, str) and PIN_RE.fullmatch(x) for x in pins[:30]):
        look["pins"] = pins[:30]
    return look, dropped


# ---------------------------------------------------------------- a look for every account (design 7.18)

def is_admin():
    """Whether this account may run things as root (CaramOS's first account, and those made administrators). The
    lock is for the others: an admin gets the look for every account once, and may change it after."""
    import grp
    names = set()
    for g in os.getgroups():
        try:
            names.add(grp.getgrgid(g).gr_name)
        except KeyError:
            pass
    return bool(names & {"sudo", "admin", "wheel"})


def system_look():
    """(the look for every account as in a .caramos-look file, or None; whether it is locked). CaramOS Looks shows it."""
    try:
        data = json.loads(SYSTEM_LOOK.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, False
    return (data if isinstance(data, dict) else None), SYSTEM_LOCK.exists()


def system_set(raw, lock):
    """As root: the look in raw (look.json of a .caramos-look file) for every account. Its sets go where every account
    finds them; parts this computer lacks fall back as when a file is opened. -> the parts left out."""
    import download
    mods = load_modules()
    look, dropped = read_look_json(raw, mods)
    if not look["restore"]:
        download.ensure(download.wanted(mods, look["modules"]), progress, system=True)
    SYSTEM_DIR.mkdir(parents=True, exist_ok=True)
    SYSTEM_DIR.chmod(0o755)
    data = {"schema": 1, "kind": LOOK_FILE_KIND, **{k: look[k] for k in LOOK_KEYS if k in look}}
    tmp = SYSTEM_DIR / ".system.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o644)
    if lock:
        SYSTEM_LOCK.touch()
        SYSTEM_LOCK.chmod(0o644)
    else:
        SYSTEM_LOCK.unlink(missing_ok=True)
    tmp.replace(SYSTEM_LOOK)  # last: a login in between sees the old look with the old lock, or the new with the new
    return dropped


def system_clear():
    """As root: no look for every account. Each account keeps the look it has, and the sets stay."""
    SYSTEM_LOOK.unlink(missing_ok=True)
    SYSTEM_LOCK.unlink(missing_ok=True)


def boot_screen():
    """(the boot screen in use: "khe", "still", or None for another one or none; those this computer has)."""
    link = PLYMOUTH / "default.plymouth"
    now = os.path.realpath(link) if os.path.lexists(link) else ""
    have = [k for k, path in BOOT_SCREENS.items() if (PLYMOUTH / path).is_file()]
    return next((k for k in have if now == str(PLYMOUTH / BOOT_SCREENS[k])), None), have


def system_boot(which):
    """As root: the boot screen "khe" or "still". update-alternatives, then update-initramfs -u, because Plymouth
    starts from the initramfs: up to a minute on a slow computer. When the initramfs cannot be written, the boot screen
    goes back to the one before. -> None, or why not in Vietnamese."""
    now, have = boot_screen()
    if which not in have:
        return tr("Chưa cài màn khởi động đó.")
    if now == which:
        return None
    link, name = PLYMOUTH / "default.plymouth", "default.plymouth"
    path = str(PLYMOUTH / BOOT_SCREENS[which])
    before = os.path.realpath(link) if os.path.lexists(link) else None
    listed = subprocess.run(["update-alternatives", "--list", name], capture_output=True, text=True).stdout.split()
    if path not in listed:  # below the ISO's "caramos" (300): only a choice (--set) makes it the boot screen
        subprocess.run(["update-alternatives", "--install", str(link), name, path, "100"], check=True)
    subprocess.run(["update-alternatives", "--set", name, path], check=True)
    r = subprocess.run(["update-initramfs", "-u"], capture_output=True, text=True)
    if r.returncode == 0:
        return None
    if before in listed:
        subprocess.run(["update-alternatives", "--set", name, before])
    print(r.stderr[-400:], file=sys.stderr)
    if "No space left" in r.stdout + r.stderr:
        return tr("Ổ /boot đã đầy, nên chưa đổi được màn khởi động.")
    return tr("Chưa đổi được màn khởi động: update-initramfs báo lỗi.")


def live_keys():
    """The SYSTEM_KEYS as they are now (gsettings get), to see at the next login whether one was changed; on Xfce,
    xfce.live_keys()."""
    if desktop() == "xfce":
        import xfce
        return xfce.live_keys()
    out = {}
    import apply
    for schema, key in SYSTEM_KEYS:
        r = subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True)
        out[f"{schema} {key}"] = r.stdout.strip() if r.returncode == 0 else None
        if (schema, key) == (apply.BACKGROUND, "picture-uri") and r.returncode == 0:
            out[f"{schema} {key}"] = apply.gs_shown(schema, key)  # Cinnamon 6.8: the first of picture-uri-list
    return out


CURSOR_KEYS = ("org.cinnamon.desktop.interface cursor-theme", "xsettings /Gtk/CursorThemeName")


def same_keys(was, now):
    """live_keys() then and now alike, CaramOS's own pointer and Bibata's own counting as one (caramos-ota moves the
    accounts from one to the other: that is no change by hand)."""
    import apply

    def plain(keys):
        if not isinstance(keys, dict):
            return keys
        return {k: v.replace(apply.CARAMOS_CURSOR, apply.BIBATA_CURSOR) if k in CURSOR_KEYS and isinstance(v, str)
                else v for k, v in keys.items()}
    return plain(was) == plain(now)


def system_done_here():
    """This account already has the look for every account (the admin who set it from the look in use): the next
    login has nothing to apply."""
    import hashlib
    try:
        raw = SYSTEM_LOOK.read_bytes()
        mine = json.loads(ACTIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    look, _ = read_look_json(raw, load_modules())
    if same_look(mine, look) or (look["restore"] and mine.get("restore")):
        CONF.mkdir(parents=True, exist_ok=True)
        SYSTEM_DONE.write_text(json.dumps({"look": hashlib.sha256(raw).hexdigest(), "keys": live_keys()},
                                          ensure_ascii=False, indent=1), encoding="utf-8")


def system_login():
    """At login, once Cinnamon or Xfce is up (CaramOS's autostart entry): the look for every account, the first time this
    account logs in after it was set, and again at a login after a change while it is locked (not for an admin).
    -> whether it applied. Without /etc/caramos/look/system.json it reads nothing else."""
    import hashlib
    try:
        raw = SYSTEM_LOOK.read_bytes()
    except OSError:
        return False
    stamp = hashlib.sha256(raw).hexdigest()
    try:
        done = json.loads(SYSTEM_DONE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        done = {}
    if not isinstance(done, dict):
        done = {}
    if done.get("look") == stamp and (not SYSTEM_LOCK.exists() or is_admin() or
                                      same_keys(done.get("keys"), live_keys())):
        return False
    look, _ = read_look_json(raw, load_modules())
    FIRST_RUN.unlink(missing_ok=True)  # a look for every account: no "Bạn quen dùng máy nào?"
    try:
        OPEN_MARK.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass
    try:
        locked(run)(look["modules"], look["variant"], look.get("pins"), look["restore"], preset_id=look["preset"],
                    hand=(), own_pins=not SYSTEM_LOCK.exists() or is_admin())  # the look for every account, all of it
    finally:
        OPEN_MARK.unlink(missing_ok=True)
    CONF.mkdir(parents=True, exist_ok=True)
    SYSTEM_DONE.write_text(json.dumps({"look": stamp, "keys": live_keys()}, ensure_ascii=False, indent=1),
                           encoding="utf-8")
    return True


def applet_dirs():
    data = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [HOME / ".local/share/cinnamon/applets",
            *(pathlib.Path(d) / "cinnamon/applets" for d in data.split(":") if d)]


def broken(panels, applets, dirs=None):
    """Why the bars are broken (design 7.16), or None: no bar, or the Start button or the window list is on no bar
    that is on, or its applet is gone from the disk. Anything else is the person's own change."""
    on = {p.split(":")[0] for p in panels}
    if not on:
        return "no-panel"
    dirs = applet_dirs() if dirs is None else dirs
    for uuid, what in zip(ESSENTIAL, ("no-start", "no-tasks")):
        if what == "no-tasks" and NO_TASKS.exists():
            continue
        if not any(len(f := a.split(":")) >= 4 and f[3] == uuid and f[0].removeprefix("panel") in on for a in applets):
            return what
        if not any((d / uuid).is_dir() for d in dirs):
            return what
    return None


def panel_keys():
    """PANEL_KEYS as gsettings prints them; None for a key that cannot be read."""
    out = {}
    for key in PANEL_KEYS:
        r = subprocess.run(["gsettings", "get", "org.cinnamon", key], capture_output=True, text=True)
        out[key] = r.stdout.strip() if r.returncode == 0 else None
    return out


def strv(text):
    """A gsettings string array as printed ("@as []", "['a', 'b']") -> list."""
    return re.findall(r"'([^']*)'", text or "")


def bars_broken():
    keys = panel_keys()
    return broken(strv(keys["panels-enabled"]), strv(keys["enabled-applets"])), keys


def repair():
    """The bars of the look in use again, when they are broken. -> whether it repaired. One try: when the look itself
    does not bring them back, no more tries until the next look."""
    if REPAIR_OFF.exists() or not ACTIVE.exists():
        return False
    if desktop() == "xfce":
        import xfce
        check = xfce.bars_broken
    else:
        check = bars_broken
    reason, before = check()
    if not reason:
        return False
    try:
        a = as_shown(json.loads(ACTIVE.read_text(encoding="utf-8")))
        chosen, variant = a["modules"], a["variant"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    hand = HAND
    if desktop() == "xfce" and xfce.set_aside_at_removal():
        # CaramOS was removed since: the theme, icons and pointer of that time went with the bars (Mint's are in use),
        # so the look sets them again, but for what the person has picked since.
        hand = xfce.picked_since_removal()
        if reason == xfce.SET_ASIDE:
            xfce.drop_favourites()
    run(chosen, variant, a.get("pins"), a.get("restore", False), preset_id=a.get("preset"), keep=False, partial=True,
        hand=hand)
    if check()[0]:
        REPAIR_OFF.write_text(reason, encoding="utf-8")
        return False
    REPAIRED.write_text(json.dumps(before, ensure_ascii=False, indent=1), encoding="utf-8")
    subprocess.Popen([sys.executable, "-I", str(HERE / "engine.py"), "repair-notice"], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def current_fonts():
    """The interface and monospace font names the account's settings hold now: {"font", "mono"} ("" when unset)."""
    if desktop() == "xfce":
        import xfce
        return {"font": xfce.get("xsettings", "/Gtk/FontName") or "",
                "mono": xfce.get("xsettings", "/Gtk/MonospaceFontName") or "",
                "title": xfce.get("xfwm4", "/general/title_font") or ""}
    def gs(schema, key):
        r = subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True, check=False)
        return r.stdout.strip().strip("'") if r.returncode == 0 else ""
    return {"font": gs("org.cinnamon.desktop.interface", "font-name"),
            "mono": gs("org.gnome.desktop.interface", "monospace-font-name"),
            "title": gs("org.cinnamon.desktop.wm.preferences", "titlebar-font")}


def own_value(kind):
    """What "Mặc định của máy" keeps, said by name (owner 19/12): kind "font-family", "font-size", "mono-family" or
    "title-family" (the window titles' font, "Như CaramOS") of
    the account's own font, the one a look's pick replaced while one is on (apply.follow_font's mark), else the
    settings' now. "" when it cannot tell."""
    which, part = {"font-family": ("font", "family"), "font-size": ("font", "size"),
                   "mono-family": ("mono", "family"), "title-family": ("title", "family")}.get(kind, (None, None))
    if not which:
        return ""
    import apply
    now = current_fonts().get(which, "")
    try:
        mark = json.loads({"font": apply.FONT_MARK, "mono": apply.MONO_MARK}[which].read_text(encoding="utf-8"))
    except (KeyError, OSError, ValueError):  # the window titles' font: the one the look's window style set, as it is
        mark = None
    name = (mark.get("before") or now) if mark and mark.get("wrote") == now else now
    m = re.match(r"^(.*?)\s+(\d+(?:\.\d+)?)$", name.strip())
    family, size = (m.group(1), m.group(2)) if m else (name.strip(), "")
    if family.lower() in FONT_ALIASES:
        family = fc_family(family)
    return family if part == "family" else size


FONT_ALIASES = {"sans", "sans serif", "sans-serif", "serif", "monospace", "mono"}  # fontconfig's "the default one"


def fc_family(name):
    """The family fontconfig gives for a name ("Monospace": "DejaVu Sans Mono"); the name itself when it cannot tell."""
    try:
        r = subprocess.run(["fc-match", "-f", "%{family[0]}", name], capture_output=True, text=True, timeout=5,
                           check=False)
    except (OSError, subprocess.TimeoutExpired):
        return name
    return r.stdout.strip() or name


def session():
    """Xfce, at the start of a session (CaramOS's autostart entry): what the extension does when Cinnamon starts. A
    big change still waiting for "Giữ" goes back; else broken bars are built again. Quick when there is nothing to
    do, and leaves no process behind but xfce.panel_above_soon's short wait for the panel."""
    if PENDING.exists():
        undo(pending=True)
    else:
        locked(repair)()
    if desktop() == "xfce":  # the apps' panel in the middle above the bar's (owner 19/12), once xfce4-panel is up
        import xfce
        xfce.panel_above_soon()
        xfce.session_start()  # "Góc nóng": caramos-hot-corner, xfwm4 has none


def repair_notice():
    """The notice of a repair, in its own process; Hoàn tác puts the bars from before back."""
    # Xfce's notices go after 10 s, and the button with them: this one stays 30 s there.
    longer = ["--expire-time=30000"] if desktop() == "xfce" else []
    try:
        r = subprocess.run(["notify-send", "--app-name=" + tr("CaramOS Looks"), "--icon=caramos-customize",
                            *longer, "--action=undo=" + tr("Hoàn tác"), tr("Đã dựng lại thanh tác vụ"),
                            tr("Thanh tác vụ bị hỏng nên CaramOS đã dựng lại theo kiểu bạn chọn.")],
                           capture_output=True, text=True, check=False, timeout=NOTICE_WAIT)
    except (OSError, subprocess.TimeoutExpired):  # nobody answered (motion.NOTICE_WAIT): the bars stay repaired
        return
    if r.stdout.strip() == "undo":
        locked(repair_undo)()


def repair_undo():
    """Back to the bars from before the last repair, as they were; no repair until the next look."""
    try:
        before = json.loads(REPAIRED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    CONF.mkdir(parents=True, exist_ok=True)
    REPAIR_OFF.write_text("undo", encoding="utf-8")
    if desktop() == "xfce":
        import xfce
        xfce.put_bars_back(before)
        REPAIRED.unlink(missing_ok=True)
        return True
    import apply
    for key in PANEL_KEYS:
        value = before.get(key) if isinstance(before, dict) else None
        if isinstance(value, str) and value:
            apply.calendar_can_go()  # at each: the first change may have made the calendar anew
            subprocess.run(["gsettings", "set", "org.cinnamon", key, value], check=False)
    REPAIRED.unlink(missing_ok=True)
    return True


def big_change(old, new):
    """Whether going from look `old` to `new` (as in active.json) moves or replaces the bars."""
    if family(old) != family(new):
        return True
    om, nm = old.get("modules") or {}, new.get("modules") or {}
    return any((om.get(slot) or {}).get(key) != (nm.get(slot) or {}).get(key) for slot, key in BIG)


def history():
    return sorted(HISTORY.glob("*.json")) if HISTORY.is_dir() else []


def same_look(a, b):
    return all(a.get(k) == b.get(k) for k in LOOK_KEYS)


def remember(new, own_wallpaper=False):
    """Keep the look in use before `new` replaces it, for Hoàn tác (HISTORY_KEEP of them). own_wallpaper: the person's
    own picture was on the desktop in place of the look's and `new` takes it away: Hoàn tác brings that back."""
    try:
        cur = as_shown(json.loads(ACTIVE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        cur = as_shown(OWN)  # no look yet: the account may be dark all the same
    if same_look(cur, new) and not own_wallpaper:
        return
    HISTORY.mkdir(parents=True, exist_ok=True)
    have = history()
    n = int(have[-1].stem) + 1 if have and have[-1].stem.isdigit() else 1
    import apply
    apply.write_whole(HISTORY / f"{n:06d}.json", json.dumps(
        {**{k: cur[k] for k in LOOK_KEYS if k in cur}, **({"own-wallpaper": True} if own_wallpaper else {})},
        ensure_ascii=False, indent=1))
    for old in history()[:-HISTORY_KEEP]:
        old.unlink()


def locked(fn):
    """One look change at a time: CaramOS Looks, a command and the extension's undo after a login may overlap."""
    def inner(*args, **kw):
        import fcntl
        CONF.mkdir(parents=True, exist_ok=True)
        with open(LOCK, "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            return fn(*args, **kw)
    return inner


def notify(title, body):
    import shutil
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=" + tr("CaramOS Looks"), "--icon=caramos-customize", title, body],
                       check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def undo(pending=False, quiet=False):
    """Back to the look in use before the last one. pending: only if a big change still waits for "Giữ", once the
    question has had its time (CaramOS Looks may still be asking)."""
    import time
    if pending:
        try:
            since = json.loads(PENDING.read_text(encoding="utf-8")).get("since", 0)
        except (OSError, ValueError):
            return
        time.sleep(max(0.0, min(PENDING_WAIT, since + PENDING_WAIT - time.time())))
        if not PENDING.exists():
            return
    return locked(back)(pending, quiet)


def back(pending, quiet=False):
    if pending and not PENDING.exists():  # CaramOS Looks answered while this waited for the lock
        return
    a = None
    while a is None:
        entries = history()
        if not entries:
            PENDING.unlink(missing_ok=True)
            sys.exit(NOTHING_TO_UNDO)
        try:
            a = json.loads(entries[-1].read_text(encoding="utf-8"))
        except ValueError:
            pass
        if not isinstance(a, dict):  # cut off by a full disk or a crash: Hoàn tác goes to the look before it
            a = None
            entries[-1].unlink()
    try:
        run(a.get("modules", {}), a.get("variant", "light"), a.get("pins"), a.get("restore", False),
            preset_id=a.get("preset"), keep=False, partial=True,
            **({"own_wallpaper": True} if a.get("own-wallpaper") else {}))
    finally:  # failed or not, once: else every login would try again
        PENDING.unlink(missing_ok=True)
    entries[-1].unlink()
    if pending and not quiet:  # quiet: CaramOS Looks says it in its own window
        notify(tr("Giao diện đã trở lại như trước"), tr("Bạn chưa bấm Giữ sau lần đổi giao diện vừa rồi."))


# ---------------------------------------------------------------- parts changed by hand (design 7.16)

# Parts people change outside CaramOS Looks (Cài đặt, the desktop's menu). A look keeps what they set there while other
# parts change (Control Center's dark mode, another taskbar), until they pick that part again in CaramOS Looks.
HAND = ("icons", "cursor", "wallpaper", "windows")  # "windows": the GTK theme, on Cinnamon (Cài đặt > Giao diện)


def look_parts(look):
    """{part: value} of HAND as the look (build_look(), xfce_look()) sets it, as live_parts() reads it; None: the
    look leaves that part as it is."""
    import apply
    import frames
    bg = look.get("bg")
    if bg and desktop() != "xfce":
        bg = (apply.wallpapers() / bg).as_uri()
    # The GTK theme, Cinnamon's only: Xfce's is a layer of the look's own (xfce.LAYERS). With a frame, one of the
    # frame's copies (frames.gtk): <theme>-CaramOS-Looks-*.
    theme = look.get("theme") if desktop() != "xfce" else None
    if theme and look.get("frame"):
        theme += frames.MARK + "*"
    return {"icons": look.get("icons"), "cursor": look.get("cursor"), "wallpaper": bg or None, "windows": theme}


def live_parts():
    """{part: value} of HAND as they are now."""
    if desktop() == "xfce":
        import xfce
        pics = sorted({p for p in xfce.wallpapers().values() if p})
        return {"icons": xfce.get("xsettings", "/Net/IconThemeName"),
                "cursor": xfce.get("xsettings", "/Gtk/CursorThemeName"),
                "wallpaper": pics[0] if len(pics) == 1 else json.dumps(pics, ensure_ascii=False)}

    def get(schema, key):
        r = subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True)
        return r.stdout.strip().strip("'") if r.returncode == 0 else None

    def wallpaper_now():  # Cinnamon 6.8: the first of picture-uri-list (apply.gs_shown)
        import apply
        if get(apply.BACKGROUND, "picture-uri") is None:
            return None
        return apply.gs_shown(apply.BACKGROUND, "picture-uri").strip("'")
    i = "org.cinnamon.desktop.interface"
    return {"icons": get(i, "icon-theme"), "cursor": get(i, "cursor-theme"),
            "wallpaper": wallpaper_now(), "windows": get(i, "gtk-theme")}


def applying():
    """Whether a run() is under way (APPLYING holds its pid): active.json already names the new look, and its
    settings are not all on screen yet."""
    try:
        pid = int(APPLYING.read_text(encoding="utf-8"))
        os.kill(pid, 0)
    except PermissionError:  # alive, another account's: not ours to know about, but alive
        return True
    except (OSError, ValueError):  # no run, or one that died before it cleaned up
        return False
    return True


def by_hand(a=None):
    """{part: its value now} of the HAND parts changed outside CaramOS Looks since the look in use set them (a: the look
    in use, active.json). Nothing for CaramOS's own look, or a look applied before CaramOS Looks kept track."""
    if a is None:
        try:
            a = json.loads(ACTIVE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    want = a.get("set") if isinstance(a, dict) and not a.get("restore") else None
    want = {p: v for p, v in want.items() if p in HAND and v} if isinstance(want, dict) else {}
    if not want:
        return {}
    import apply
    import frames
    now = live_parts()
    shows = slideshow({"wallpaper": (a.get("modules") or {}).get("wallpaper") or {}})
    return {p: now[p] for p, v in want.items()
            if now.get(p) and now[p] != v and not (p == "cursor" and apply.same_cursor(now[p], v))
            and not (p == "wallpaper" and shows and same_folder(now[p], v))
            and not (p == "wallpaper" and daily_moved_on(a, now[p]))
            and not (p == "windows" and frames.is_copy_of(now[p], v))
            and not (p == "icons" and now[p] in (f"{v}-tray-white", f"{v}-tray-black"))}  # apply.tray_icon_theme: the look's own


def unfinished():
    """The file with the pictures of the looks a change took away without coming to its end (it failed or was killed):
    active.json names the new look then, and the desktop may still show one of them."""
    return ACTIVE.with_name("unfinished-wallpapers.json")


def unfinished_wallpapers():
    try:
        return [p for p in json.loads(unfinished().read_text(encoding="utf-8")) if isinstance(p, str)]
    except (OSError, ValueError, TypeError):
        return []


def own_wallpapers(a, orig, now=None):
    """{key: value} of the wallpapers on the desktop now that the person chose themself since orig was kept: on
    Cinnamon the picture-uri, on Xfce the last-image of each monitor and workspace of its own. The rest is what
    CaramOS Looks or Control Center put there: the look's picture (a["set"], a: active.json), the next one of its
    slideshow, the day's photo, or, where the look leaves the wallpaper, orig's in either half. now: those of the
    desktop (read when not given)."""
    # No record, one that cannot be read, or one from before looks kept what they set: orig says what was there before
    # (the same as now, when it was kept just now), and a picture that only looks have is never the person's.
    unsure = not isinstance(a, dict) or not a.get("restore") and not isinstance(a.get("set"), dict)
    a = a if isinstance(a, dict) else {"restore": True}
    xf = "gs" not in orig
    if now is None:
        if xf:
            import xfce
            now = xfce.wallpapers()
        else:
            import apply
            now = {OWN_WALLPAPER_KEY: apply.gs_shown(*OWN_WALLPAPER_KEY.split(" "))}  # Cinnamon 6.8: picture-uri-list
    kept = orig.get("wallpapers", {}) if xf else orig["gs"]
    looks = None if a.get("restore") else (a.get("set") or {}).get("wallpaper")
    shows = not a.get("restore") and slideshow({"wallpaper": (a.get("modules") or {}).get("wallpaper") or {}})
    before = [one_picture(p) for p in unfinished_wallpapers()]
    unsure = unsure or bool(before) or APPLYING.exists()  # or a change that died halfway: a picture of the look before it
    out = {}
    for key, value in now.items():
        plain = str(value or "").strip("'")
        pic = one_picture(plain)
        if pic is None or pic in before or \
                unsure and (pic.parent.name == LOOKS_WALLPAPERS or pic.parent in (BUILD / "wall", DAILY_DIR)):
            continue
        if looks:
            theirs = one_picture(looks)
            if pic == theirs or shows and same_folder(plain, looks) or daily_moved_on(a, plain) or \
                    theirs and pic.parent.name == theirs.parent.name == LOOKS_WALLPAPERS and pic.name == theirs.name:
                continue
            if key not in kept and (str(pic.parent) in OWN_WALLPAPER_DIRS or str(pic).startswith(XFCE_BACKDROPS)):
                continue  # a monitor or workspace new under the look: the picture xfdesktop gives it, nobody's choice
        else:
            was = one_picture(str(kept.get(key) or "").strip("'"))
            if pic == was or was and pic in (own_wallpaper_in(was, True), own_wallpaper_in(was, False)):
                continue
        out[key] = value
    return out


def keep_own_wallpaper(orig):
    """orig (save_orig()) with the wallpapers the person chose since it was kept, written down before a look puts its
    own there: "the user's own wallpaper" is the one from before this change, not the one from before the first look
    ever (24/12: a new account's first look comes before the person has any picture, so their own was lost for good
    once they tried a look). Its other settings (Cách đặt ảnh, the slideshow) follow apply.follow_setting()."""
    xf = "gs" not in orig
    try:
        a = json.loads(ACTIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        a = None
    kept = orig.setdefault("wallpapers", {}) if xf else orig["gs"]
    new = own_wallpapers(a, orig)
    for key in kept if xf else (OWN_WALLPAPER_KEY,):
        value = new.get(key, kept.get(key))
        pic = one_picture(str(value or "").strip("'"))
        if pic is not None and pic.parent == DAILY_DIR and not pic.exists():  # the daily service keeps the newest only
            photo = daily_picture()
            if photo:
                new[key] = str(photo) if xf else f"'{photo.as_uri()}'"
    if new:
        import apply
        kept.update(new)
        edition = apply
        if xf:
            import xfce as edition
        apply.write_whole(edition.ORIG, json.dumps(orig, ensure_ascii=False, indent=1))
    return orig


def one_picture(value):
    """The picture path of a wallpaper as live_parts() reads it (a URI, a path, Xfce's JSON list of paths: its first);
    None without one."""
    import urllib.parse
    v = str(value or "")
    if v.startswith("["):
        try:
            v = str((json.loads(v) or [""])[0])
        except ValueError:
            return None
    if v.startswith("file://"):
        v = urllib.parse.unquote(v[len("file://"):])
    return pathlib.Path(v) if v.startswith("/") else None


def daily_moved_on(a, now):
    """Whether the wallpaper now is a photo of "Việt Nam mỗi ngày" and the look shows that (DAILY): the daily service
    put the day's new photo there, nobody changed it by hand."""
    wp = (a.get("modules") or {}).get("wallpaper") or {}
    if DAILY not in (wp.get("file"), wp.get("dark_file")):
        return False
    pic = one_picture(now)
    return pic is not None and pic.parent == DAILY_DIR


def daily_photo():
    """engine.py daily-photo (caramos-daily-wallpaper, once it put the day's photo of "Việt Nam mỗi ngày" on the
    desktop): the look again, in the same variant, when it shows that photo and the new one needs other text on the
    top bar (white_on_see_through) or the desktop (wallpaper_tone) than the photo the look was applied with. Owner
    (18/12): a bright photo kept yesterday's white text on a see-through top bar. Always the new photo's glass under
    the Start menu (menu_glass; 20/12: without it the menu was solid all day)."""
    try:
        a = json.loads(ACTIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(a, dict) or a.get("restore"):
        return
    variant = a.get("variant", "light")
    wp = (a.get("modules") or {}).get("wallpaper") or {}
    shown = wp.get("dark_file") if variant == "dark" and wp.get("dark_file") else wp.get("file")
    photo = daily_picture()
    if shown != DAILY or photo is None:
        return
    was = one_picture((a.get("set") or {}).get("wallpaper"))
    if was == photo:
        return
    menu_glass(a.get("modules") or {}, [photo])  # the launcher lies on the glass of what the desktop shows
    if was is not None and was.exists() and wallpaper_top_tone(was) == wallpaper_top_tone(photo) \
            and wallpaper_tone(was) == wallpaper_tone(photo):
        return
    run(a["modules"], variant, a.get("pins"), preset_id=a.get("preset"), partial=True, css_late=True)


def same_folder(now, was):
    """Whether the wallpaper now (live_parts(): a URI, a path, or Xfce's JSON list of paths) is in the folder of the
    one the look set: "Tự đổi sang ảnh khác trong cùng thư mục" moved on, nobody changed it by hand."""
    def folders(v):
        try:
            pics = json.loads(v) if v.startswith("[") else [v]
        except ValueError:
            pics = [v]
        return {str(p).removeprefix("file://").rsplit("/", 1)[0] for p in pics}
    return folders(now) <= folders(was)


def hand_picture(value):
    """The picture of a wallpaper changed by hand (by_hand()), for the desktop labels' colour; None if many."""
    from urllib.parse import unquote, urlparse
    if value.startswith("file://"):
        return pathlib.Path(unquote(urlparse(value).path))
    return pathlib.Path(value) if value.startswith("/") else None


def keep_by_hand(look, kept):
    """The look with the parts in kept (by_hand()) left as they are."""
    for part in ("icons", "cursor"):
        if part in kept:
            look[part] = kept[part]
    if "wallpaper" in kept:
        look["bg"] = None
        look["keep-bg"] = True
    if "windows" in kept:  # the GTK theme picked in Cài đặt > Giao diện, without the look's frame
        look["keep-theme"] = kept["windows"]
    return look


def without_missing_sets(mods, sel, variant):
    """sel, with CaramOS's own module in each part whose sets are not on the computer (a look picked with no network,
    design 7.5), and the wallpaper from before for a missing set of wallpapers -> (sel, [those parts])."""
    import download
    own = resolve(mods, load_preset(CLASSIC)["modules"], variant)
    out = json.loads(json.dumps(sel))
    parts = [slot for slot, keys in download.wanted_by_part(mods, sel).items()
             if not all(download.here(k) for k in keys)]
    for slot in parts:
        if slot == "wallpaper":
            out["wallpaper"] = {**out["wallpaper"], "file": "caramos", "dark_file": ""}
        elif slot == "fonts":  # a font not downloaded yet is the account's own meanwhile
            for key, k in download.font_sets(mods, sel).items():
                if not download.here(k):
                    out["fonts"][key] = "system"
        else:
            out[slot] = {**out[slot], "use": own[slot]["use"]}  # options of the same name stay (window buttons)
    return resolve(mods, out, variant), [s for s in SLOTS if s in parts]


# The parts a look picked with no network waits for (missing_parts()), as CaramOS Looks and the chooser name them.
MISSING_NAMES = {"windows": tr("theme cửa sổ"), "fonts": tr("phông chữ"), "icons": tr("bộ biểu tượng"),
                 "cursor": tr("con trỏ chuột"), "wallpaper": tr("hình nền")}


def missing_names(parts):
    return [MISSING_NAMES[p] for p in parts if p in MISSING_NAMES]


def missing_parts():
    """The parts of the look in use still waiting for their sets (run() with partial), in SLOTS order."""
    try:
        return list(json.loads(ACTIVE.read_text(encoding="utf-8")).get("missing") or [])
    except (OSError, ValueError, AttributeError):
        return []


def xfce_tray_icons(mods, sel, icons):
    """Xfce: the icon set for the tray (apply.tray_icon_theme), by the text the look gives the bar holding the tray;
    the set itself when that bar's text follows the mode ("auto"). Xfce has no running bar to ask, as Cinnamon has."""
    import apply
    for _side, _m, o, lay in bars(mods, sel):
        if any("tray" in items for items in lay.values()):
            fg = o.get("fg")
            if not (isinstance(fg, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", fg)):
                return icons
            return apply.tray_icon_theme(icons, "Dark" if apply.luminance(bytes.fromhex(fg[1:7])) > 0.18 else "Light")
    return icons


def apply_xfce(look, orig, gtk_text):
    """The look into the Xfce session, ~/.config/gtk-3.0/gtk.css first: xfce.apply() starts the panel again, and the
    new panel (the Control Center in it) reads gtk.css once. Written after, the Control Center's card kept the other
    mode's colours until the panel started again. A gtk.css of the person's own stops the look as before, once the rest
    of it is in place."""
    import apply
    import xfce
    apply.user_gtk4(look.get("app-buttons"))
    try:
        icons_before = xfce.get("xsettings", "/Net/IconThemeName")
    except OSError:  # no xfconf-query
        icons_before = None
    try:
        changed = apply.user_gtk(gtk_text)
    except SystemExit:
        xfce.apply(look, orig)
        raise
    # A look that keeps the panels (CaramOS to CaramOS tối, Chế độ tối) does not start the panel again: the one running
    # keeps the old gtk.css (GTK 3 reads it once) and the Control Center the other mode's colours.
    before = xfce.panel_pid() if changed and xfce.live() else None
    xfce.apply(look, orig)
    if before is not None and xfce.panel_pid() == before:
        xfce.stop_panel()
        xfce.start_panel()
    # Flameshot reads its tray icon when it starts (apply.TRAY_APPS)
    apply.tray_apps_again(icons_before or "", look.get("icons") or icons_before or "")


def run(chosen, variant, pins=None, restore=False, dry=False, preset_id=None, keep=True, hand=HAND, partial=False,
        css_late=False, own_wallpaper=False, own_pins=True):
    """Apply a look. keep: remember the look it replaces, for Hoàn tác (not when going back to one). hand: the parts
    that stay as they are when they were changed outside CaramOS Looks (by_hand()); () when the look sets every part.
    partial: when its sets cannot be downloaded, apply the rest (without_missing_sets()); active.json then names the
    parts still "missing", and CaramOS Looks offers to finish (the first login, Control Center, a repair, Hoàn tác).
    css_late (light/dark, the layout as it was): the look's stylesheet is written right after Cinnamon's theme is set,
    so the extension loads it once, after Cinnamon's theme, not also once before (each load restyles the shell).
    own_wallpaper: the person's own picture in place of the look's, as it was before the look now going (Hoàn tác).
    own_pins: the apps the person pinned stay (pins_by_hand()); False for a look an administrator locked, and for
    "Khôi phục giao diện CaramOS" (preset --look-pins)."""
    import apply
    import download
    mods = load_modules()
    if restore:
        # CaramOS's own look, whatever came back to it: Hoàn tác to the desktop before any look (OWN) has no parts,
        # and resolve() would fill each with its first module (Dải liền, Thanh trên, Sóng sáng) for CaramOS Looks to show.
        chosen = load_preset(CLASSIC)["modules"]
    sel = resolve(mods, chosen, variant)
    shown, missing = None, []
    if not dry and not restore:
        # Before anything changes: without its sets a look would come out half applied.
        try:
            download.ensure(download.wanted(mods, sel), progress)
        except download.DownloadError as e:
            if not partial:
                raise
            shown, missing = without_missing_sets(mods, sel, variant)
            shown = for_mode(shown, variant)
            if not missing:
                raise
            print(f"download-error {e}", file=sys.stderr)
    if shown is None:  # after the download: for_mode looks in the wallpapers it brings
        shown = for_mode(sel, variant)
    xf = desktop() == "xfce"
    if xf:
        import xfce
    orig = (xfce.save_orig() if xf else apply.save_orig()) if not dry else None
    changed = {} if dry else by_hand()
    if orig:
        orig = keep_own_wallpaper(orig)
    bar_pins, put = pins or None, []
    if not dry:
        if not own_pins and restore and not orig.get("pins"):  # an empty bar before the first look: CaramOS's own apps
            orig = {**orig, "pins": xfce.docklike_defaults().get("pinned") if xf else apply.pins_default()}
        put = look_pins(pins, orig)
        own_bar = pins_by_hand(orig) if own_pins else None
        if own_bar is not None:
            # As if the account had them before its first look and the look had none. Xfce: docklike's file stays.
            orig, bar_pins = {**orig, "pins": None if xf else own_programs(own_bar)}, [] if xf else None
    kept = {} if restore else {p: v for p, v in changed.items() if p in hand}
    own_back = own_wallpaper and not restore and orig is not None and "wallpaper" not in kept
    if own_back:  # as if it had stayed; the picture itself comes from orig
        mine = wallpaper_path({"wallpaper": {"file": "caramos"}}, orig)
        own_back = mine is not None
        if own_back:
            kept["wallpaper"] = mine.as_uri()
    pic = wallpaper_path(shown, orig, variant) if orig else None
    if "wallpaper" in kept:
        pic = hand_picture(kept["wallpaper"])
    labels = wallpaper_tone(pic) if pic else None
    shown = white_on_see_through(mods, shown, variant, wallpaper_top_tone(pic) if pic else None)
    css, gtk = compose(mods, shown, variant, build=not dry, labels=labels)
    if dry:
        print(json.dumps({"variant": variant, "selection": sel, "layout": layout(mods, sel)}, ensure_ascii=False, indent=1))
        print(css)
        return
    CONF.mkdir(parents=True, exist_ok=True)
    spin = False
    summary = None
    titleless = False
    if xf:
        look = ({**xfce.caramos_look(own_set(variant == "dark"), variant == "dark"), "help": caramos_own_help(mods)}
                if restore else
                xfce_look(mods, shown, variant, orig,
                          compose_xfce(mods, shown, variant, labels, xfce_own_pins(orig) if bar_pins is None else bar_pins),
                          bar_pins))
        if own_bar and own_programs(own_bar) != own_bar and "dock" in look:  # Mint 27 has another one
            look["dock"]["pins"] = own_programs(own_bar)
        if not restore and look.get("icons"):
            apply.drop_mac_app_tiles(look["icons"])
            apply.mac_solid_tray()
            apply.round_app_icons()
            apply.solid_flameshot_tray()
            look["icons"] = xfce_tray_icons(mods, shown, look["icons"])
    elif not restore:
        look = build_look(mods, shown, variant, orig, bar_pins)
        apply.drop_mac_app_tiles(look.get("icons") or "")
        apply.mac_solid_tray()
        apply.round_app_icons()
        apply.solid_flameshot_tray()
        spin = look.pop("spin")  # the Start logo turns on hover: the extension reads SPIN
        summary = look.pop("notify-summary", None)  # the extension reads NOTIFY_SUMMARY
        titleless = look.pop("titleless", False)  # the extension and the app name read TITLELESS
        own_bg = own_half_uri(shown, orig, pic) if "wallpaper" not in kept else None
        if own_bg:
            look["own-bg"] = own_bg
        look["user-gtk-text"] = apply.MARK + "\n" + gtk
    if not restore and "wallpaper" not in kept:
        shown_pic = wallpaper_with_effects(shown, pic)
        if shown_pic != pic:  # the blurred or darkened copy, in place of the picture (or CaramOS's own half)
            look["bg"] = str(shown_pic)
            look.pop("own-bg", None)
    if not restore:
        # The Start menu's glass: of the picture on the desktop (its blurred or darkened copy), and of both halves of
        # CaramOS's own wallpaper, which the Control Center swaps when the mode changes.
        shown_pic = wallpaper_with_effects(shown, pic) if pic and "wallpaper" not in kept else pic
        halves = [wallpaper_path(shown, orig, v) for v in ("light", "dark")] \
            if shown["wallpaper"]["file"] == "caramos" and "wallpaper" not in kept else []
        menu_glass(shown, [shown_pic, pic, *halves])
    new = {"schema": 1, "preset": preset_id, "restore": restore, "variant": variant, "modules": sel, "labels": labels,
           **({"pins": pins} if pins else {}), **({} if restore else {"set": look_parts(look)}),
           **({"missing": missing} if missing else {})}
    bars = {k: v for k, v in (active_record().get("pins-bar") or {}).items() if k != desktop()}
    if not xf and not restore and not any(f":{apply.GWL[0]}:{apply.GWL[1]}" in x for x in look["enabled-applets"]):
        bars[desktop()] = {"away": own_bar}  # no window list on any bar: they wait for a look that has one
    elif not restore:
        bars[desktop()] = {"put": put, "missing": [p for p in own_programs(put) if not installed_at(p)]}
    new["pins-bar"] = bars
    if not restore:
        keep_by_hand(look, kept)
        if own_back:
            del look["keep-bg"]  # the desktop has another picture now: orig's is written
    else:
        import autodark
        autodark.off(CONF)  # CaramOS's own look keeps its own light and dark: no "Tự động"
    if keep:
        remember(new, "wallpaper" in changed and "wallpaper" not in kept)
    try:
        shown_before = (json.loads(ACTIVE.read_text(encoding="utf-8")).get("set") or {}).get("wallpaper")
    except (OSError, ValueError, AttributeError):
        shown_before = None
    apply.write_whole(unfinished(), json.dumps(list(dict.fromkeys(
        [*unfinished_wallpapers(), *([shown_before] if shown_before else [])]))))
    apply.write_whole(unfinished_pins(), json.dumps(
        {desktop(): {"own": own_bar, "bar": [p for p in (bar_desk().pins_now(), put, own_bar) if p is not None]}}))
    ACTIVE.write_text(json.dumps(new, ensure_ascii=False, indent=1))
    ENGINE_MARK.write_text(str(HERE / "engine.py"), encoding="utf-8")
    REPAIR_OFF.unlink(missing_ok=True)  # a new look: its bars may be repaired again
    if not restore and sel["taskbar"].get("tasks", True) is False:
        NO_TASKS.touch()
    else:
        NO_TASKS.unlink(missing_ok=True)
    if not restore and not xf and sel["start-button"].get("button") == "hidden":
        START_HIDDEN.touch()
    else:
        START_HIDDEN.unlink(missing_ok=True)
    APPLYING.write_text(str(os.getpid()), encoding="utf-8")
    try:
        if xf:
            apply_xfce(look, orig, None if restore else xfce_user_gtk(gtk, look))
        elif restore:
            ensure_extension()
            write_css("")
            if (orig.get("menu") or {}).get("menu-icon") == CARAMOS_LOGO:
                SPIN.touch()
            else:
                SPIN.unlink(missing_ok=True)
            dark = variant == "dark"
            apply.apply(apply.caramos(orig, own_set(dark), dark, own_half_uri(shown, orig, pic)))
        else:
            ensure_extension()
            if css_late:
                apply.BEFORE_THEMES = lambda: write_css(css)
            else:
                write_css(css)
            if spin:
                SPIN.touch()
            else:
                SPIN.unlink(missing_ok=True)
            try:
                apply.apply(look)
            finally:
                if apply.BEFORE_THEMES:  # apply() stopped before the themes: the stylesheet all the same
                    apply.BEFORE_THEMES = None
                    write_css(css)
        if summary and not xf:  # after the applets: the extension finds the notifications applet as it is now
            NOTIFY_SUMMARY.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
        else:
            NOTIFY_SUMMARY.unlink(missing_ok=True)
        if titleless and not xf:
            TITLELESS.touch()
        else:  # the extension gives every window it took the title bar from its frame back
            TITLELESS.unlink(missing_ok=True)
        unfinished_pins().unlink(missing_ok=True)
        unfinished().unlink(missing_ok=True)  # only here: a change that failed leaves the look's picture before it
    finally:
        APPLYING.unlink(missing_ok=True)
    if restore:
        # Back to CaramOS's own look, which needs none of them: the themes and icons the looks downloaded go, about
        # 140 MB after the macOS look (owner, 17/12). Hoàn tác to a look downloads them again.
        download.prune()
    apply.STATE.mkdir(parents=True, exist_ok=True)
    if not xf:
        apply.HEIGHTS_SEEN.touch()  # apply.set_bars() wrote them: from here on another height is the person's
    apply.REFRESHED.touch()


def cinnamon_wrote(mods, look, now):
    """Whether the bars' heights and hiding `now` are what Cinnamon left of the look's (layout()) up to 1.6.0. The look
    set "panels-enabled" first; for each bar it did not have, Cinnamon wrote both lists as they were before the look,
    its own 40 px and "false" for the new bar at their end, over the look's (panel.js, _getProperty; apply.set_bars). The
    lists before were those of another look, CaramOS's or one this account had (HISTORY). Only both together: one of
    them alone is also what a person gets by changing one thing in Cài đặt, and a height no look has is theirs. And only
    a bar that holds the look's applets, most of them, for one may be taken off: active.json also names a look that was
    picked on Xfce, and a bar that the person adds by hand on Cinnamon gets the same 40 px and "false"."""
    keys = ("panels-height", "panels-autohide")
    if now["panels-enabled"] != look["panels-enabled"] or now["panels-height"] == look["panels-height"]:
        return False

    def applets(layout, bar):
        fields = [applet.split(":") for applet in layout["enabled-applets"]]
        return {parts[3] for parts in fields if len(parts) > 3 and parts[0] == f"panel{bar}"}
    before = [load_preset(p.stem) for p in sorted(PRESETS.glob("*.json"))]  # CaramOS's own (restore) is CLASSIC
    for entry in history():
        try:
            before.append(json.loads(entry.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    for old in before:
        try:
            had = layout(mods, resolve(mods, old["modules"], old["variant"]))
        except Exception:  # a broken record
            continue
        bars = [{bar.split(":")[0] for bar in bars["panels-enabled"]} for bars in (had, look)]
        new = sorted(bars[1] - bars[0])
        if any(2 * len(applets(look, bar) & applets(now, bar)) <= len(applets(look, bar)) for bar in new):
            continue
        if new and [now[key] for key in keys] == [had[key] + [f"{bar}:{value}" for bar in new]
                                                  for key, value in zip(keys, ("40", "false"))]:
            return True
    return False


def hiding_lost(look, now):
    """Whether the hiding of the look's bars never came: the look has two, and the account's list names one of them or
    none ("1:false" under the macOS look of 1.6.0.1, whose Dock then never hid). Cài đặt keeps an entry for every bar,
    so a list like that is nobody's choice."""
    bars, listed = ({entry.split(":")[0] for entry in layout["panels-autohide"]} for layout in (look, now))
    return (now["panels-enabled"] == look["panels-enabled"] and now["panels-height"] == look["panels-height"]
            and len(bars) > 1 and listed < bars)


def heights_again():
    """Before Cinnamon starts, once per account: the look's own heights and hiding for its bars, where Cinnamon wrote
    its own over them (cinnamon_wrote()). The macOS look's Dock stood a third below the edge of the screen and never
    hid, until the next change of look."""
    import apply
    if apply.HEIGHTS_SEEN.exists() or apply.SET_ASIDE.is_file():  # set aside: these bars are not the look's yet
        return
    a = json.loads(ACTIVE.read_text(encoding="utf-8")) if ACTIVE.exists() else OWN
    if not a.get("restore"):
        mods = load_modules()
        look = layout(mods, resolve(mods, a["modules"], a["variant"]))
        dump = subprocess.run(["dconf", "dump", "/"], capture_output=True, text=True, check=True).stdout
        own = apply.dconf_values(dump)
        keys = ("panels-height", "panels-autohide", "panels-enabled", "enabled-applets")
        now = {key: strv(own.get(("org/cinnamon", key))) for key in keys}
        if cinnamon_wrote(mods, look, now) or hiding_lost(look, now):
            text = "[org/cinnamon]\n" + "".join(f"{key}={look[key]}\n" for key in keys[:2])
            subprocess.run(["dconf", "load", "/"], input=text, text=True, check=True)
    apply.STATE.mkdir(parents=True, exist_ok=True)
    apply.HEIGHTS_SEEN.touch()


MINT_INFO = pathlib.Path("/etc/linuxmint/info")


def cinnamon_edition():
    """Whether Linux Mint's own file says that this is a computer of the Cinnamon edition."""
    try:
        text = MINT_INFO.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return re.search(r"""^\s*EDITION\s*=\s*["']?Cinnamon["']?\s*$""", text, re.MULTILINE | re.IGNORECASE) is not None


def mend_beside():
    """Before an Xfce that is not CaramOS's own starts (xfce_beside()): Xfce's own bars again where 1.6.0 or 1.6.0.1 laid
    out a look's, which had no Start button, tray or clock there. Looked at once: only bars that are just what a look
    this account had wrote (xfce.left_by_look), the one in use or those before it (Cinnamon has the same).
    Never on the Xfce edition: its bars are right, and only caramos-settings-xfce is away for a while (removed, not
    purged)."""
    import xfce
    if not xfce.PANELS_MARK.exists() or not cinnamon_edition():
        return
    try:
        mods, now = load_modules(), xfce.xml_channel(xfce.PANEL)
        for file in (ACTIVE, *reversed(history())):
            try:
                a = json.loads(file.read_text(encoding="utf-8"))
                if a.get("restore"):
                    continue
                sel = resolve(mods, a["modules"], a["variant"])
                near = legacy_sel(mods, sel, a["variant"])
                panels = xfce_fitted(xfce_layout(mods, near, a.get("pins"), xfce_trays(mods, sel)), near, a.get("pins"))
            except Exception:  # a broken record, or a part this version no longer has
                continue
            if xfce.left_by_look(panels, now):
                xfce.bars_of_xfce()
                break
    finally:
        xfce.PANELS_MARK.unlink(missing_ok=True)


# Below this a home folder has no room for the applet copies and stylesheets of a look (some 10 MB), and Cinnamon itself
# soon has none for its settings.
REFRESH_ROOM = 64 * 1024 * 1024


def refresh():
    """At login, after an update changed what the look is made from (caramos-ota, before Cinnamon starts): the applet
    copies and the stylesheets again, from the code installed now, so fixes reach looks applied before. Changes no
    setting, but for those that a purge set aside and, once, the heights of a look's bars that Cinnamon wrote over
    (heights_again()), and talks to no running desktop. Prints what it had to drop. In an Xfce that is not CaramOS's own
    it only mends (mend_beside()): the rest waits for the account's next Cinnamon login. On a full drive it changes
    nothing and leaves no mark, so the next login tries again: a copy that cannot be written whole is taken away
    (apply.refresh_copies()), and the look's Start menu was gone for good."""
    import apply
    try:
        room = os.statvfs(apply.HOME)
        full = room.f_bavail * room.f_frsize < REFRESH_ROOM
    except OSError:  # a home that cannot be asked: as before the question
        full = False
    if full:
        print("the drive is full: the look stays as it is, the next login makes it again", file=sys.stderr)
        return
    if xfce_beside():
        mend_beside()
        return
    if cinnamon_beside():
        return
    if desktop() == "xfce":
        import xfce
        try:
            xfce.put_back_set_aside()
        except (OSError, ValueError) as e:
            print(f"the bars set aside at the removal stay there: {e!r}", file=sys.stderr)
    else:
        try:
            apply.put_back_set_aside()
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print(f"the look set aside at the removal stays there: {e!r}", file=sys.stderr)
        try:
            heights_again()
        except Exception as e:  # active.json may be broken too
            print(f"the heights of the look's bars stay as they are: {e!r}", file=sys.stderr)
    try:
        lost = apply.refresh_copies()
        extension_files()
        for theme in apply.MAC_SETS:  # the grey tiles of 18-20/12 go (apply.drop_mac_app_tiles)
            apply.drop_mac_app_tiles(theme)
        apply.mac_solid_tray()
        apply.round_app_icons()  # an app's icon updated since
        try:
            a = json.loads(ACTIVE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            a = {"restore": True}
        else:  # a look from before the extension repaired bars: it needs to know where this engine is
            ENGINE_MARK.write_text(str(HERE / "engine.py"), encoding="utf-8")
        if not a.get("restore"):
            try:
                mods = load_modules()
                sel = resolve(mods, a["modules"], a["variant"])
                css, gtk = compose(mods, sel, a["variant"], labels=a.get("labels"))
            except Exception as e:  # a module this version no longer has: keep the stylesheets as they are
                lost.append(f"stylesheet ({e!r})")
            else:
                write_css(css)
                if desktop() == "xfce":
                    gtk = refresh_layer(mods, sel, a) or gtk
                if apply.USER_GTK.exists() and apply.USER_GTK.read_text().startswith(apply.MARK):
                    # Xfce's line for a bar's strip stays while the look has one (xfce_user_gtk)
                    plain = XFCE_WRAPPER_PLAIN if XFCE_WRAPPER_PLAIN in apply.USER_GTK.read_text() else ""
                    apply.USER_GTK.write_text(apply.MARK + "\n" + gtk + plain)
                if desktop() == "xfce":
                    apply.sleep_icon()  # the moon of "Ngủ" (caramos-launcher): before, only a change of look wrote it
                else:
                    apply.launcher_options(launcher_js_options(sel))  # launcher.js takes "power" from here
                refresh_glass(sel, a)
        for name in lost:
            print(f"dropped {name}", file=sys.stderr)
    finally:
        # Once per update, even when something failed: a login must not try again and again.
        apply.STATE.mkdir(parents=True, exist_ok=True)
        apply.REFRESHED.touch()


def refresh_glass(sel, a):
    """The Start menu's glass again (menu_glass): of the picture the look put on the desktop, of both halves of
    CaramOS's own, and of every picture of CaramOS that has one: a look that left the wallpaper ("Xong" in the first-run
    window) notes none. launcher.js and caramos-launcher take no copy older than its picture, and the wallpapers of a
    package get a new time with every release: after the handover of CaramOS 1.x to the packages the menu was solid."""
    import wallimg
    pic = one_picture((a.get("set") or {}).get("wallpaper"))
    had = [p for folder in OWN_WALLPAPER_DIRS for p in sorted(pathlib.Path(folder).glob("*"))
           if (BUILD / "wall" / wallimg.glass_name(p)).exists()]
    menu_glass(sel, [pic, own_wallpaper_in(pic, False), own_wallpaper_in(pic, True), *had])


def bar_as_it_stands(mods, sel, a):
    """Xfce, before the desktop starts: (sel, whether compose_xfce() has to fit the dock to the screen) for a stylesheet
    that belongs to the bar on the screen. A login writes no setting of the panel, so the bar keeps the size that the
    last change of look gave it. That is not always the one picked: up to CaramOS 1.7.0.3 the apps grew no further than
    their style's limit (32 px in the CaramOS look), and a dock between two corners is as small as its screen needed.
    A stylesheet for the size picked shrank the Start button and the pills of such a bar. What was picked stays in
    active.json, and the next change of look gives the bar and the stylesheet that size together. docklike's own size
    counts only where more of the panels fit it than the size picked: alone, it may be a person's change."""
    import xfce
    tb = sel.get("taskbar", {})
    size = xfce.read_rc(xfce.DOCKLIKE).get("iconSize", "")
    if "apps_icon" not in tb or not re.fullmatch(r"[0-9]{1,3}", size):
        return sel, True
    if int(size) == int(tb["apps_icon"]):
        return sel, False
    values = xfce.xml_channel(xfce.PANEL)

    def fits(one):
        """How many sizes of the bars in the panel's file are those of this look."""
        near = legacy_sel(mods, one, a["variant"])
        return sum(values.get(f"/panels/panel-{n}/{key}") == str(p[at])
                   for n, p in enumerate(xfce_layout(mods, near, a.get("pins"), xfce_trays(mods, one)), start=1)
                   for key, at in (("size", "size"), ("icon-size", "icon")) if p["slot"] == "taskbar")
    drawn = {**sel, "taskbar": {**tb, "apps_icon": int(size)}}
    return (drawn, False) if fits(drawn) > fits(sel) else (sel, True)


def refresh_layer(mods, sel, a):
    """Xfce: the theme layer of the look in use again, under its own name (the session has not read it yet), for the bar
    as it stands (bar_as_it_stands()). From xfconf's files, never xfconfd: an xfconfd started this early would lack the
    session's XDG_CONFIG_DIRS, with CaramOS's panel defaults in it, and the panel starting next would drop every plugin
    it found without a type. -> gtk.css for that bar (compose()), None when it is the one of sel."""
    import xfce
    current = xfce.xml_channel("xsettings").get("/Net/ThemeName")
    if current not in xfce.LAYERS:
        return None
    shown, fit = bar_as_it_stands(mods, sel, a)
    gtk = None if shown is sel else compose(mods, shown, a["variant"], labels=a.get("labels"))[1]
    look = xfce_look(mods, shown, a["variant"], {},
                     compose_xfce(mods, shown, a["variant"], a.get("labels"), a.get("pins"), fit=fit), a.get("pins"))
    xfce.write_layer(look["theme"], look["css"], current, look.get("islands"), same=True)
    return gtk


def parse_changes(args, chosen):
    for i, a in enumerate(args):
        if a == "--use":
            slot, mid = args[i + 1].split("=", 1)
            chosen[slot] = {"use": mid}
        elif a == "--set":
            k, v = args[i + 1].split("=", 1)
            slot, key = k.split(".", 1)
            try:
                chosen.setdefault(slot, {})[key] = json.loads(v)
            except ValueError:
                chosen.setdefault(slot, {})[key] = v
    return chosen


def main(argv):
    import apply
    import download
    apply.SKIP_SAME = True  # a setting already so is not written again, nor waited for (apply.gs_same)
    if not_here(argv):
        print(beside_words()[0], file=sys.stderr)
        sys.exit(NO_CARAMOS_XFCE)
    try:
        commands(argv)
    except download.DownloadError as e:
        print(f"download-error {e}", file=sys.stderr)
        sys.exit(DOWNLOAD_FAILED)
    except MissingFile as e:
        print(f"missing-file {e}", file=sys.stderr)
        sys.exit(MISSING_FILE)


def commands(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd = argv[0]
    if cmd == "list":
        mods = load_modules()
        print(json.dumps({"slots": SLOTS,
                          "modules": {s: {i: {k: v for k, v in m.items() if k != "dir"} for i, m in ms.items()}
                                      for s, ms in mods.items()},
                          "presets": [load_preset(p.stem) for p in sorted(PRESETS.glob("*.json"))]},
                         ensure_ascii=False))
    elif cmd == "css":
        p = load_preset(argv[1])
        mods = load_modules()
        print(compose(mods, resolve(mods, p["modules"], p["variant"]), p["variant"], build=False)[0])
    elif cmd == "preset":
        p = load_preset(argv[1])
        chosen = json.loads(json.dumps(p["modules"]))
        changes = argv[2:]
        chosen = parse_changes(changes, chosen)
        restore = p.get("restore", False) and not any(a in ("--use", "--set") for a in changes)
        locked(run)(chosen, p["variant"], p.get("pins"), restore, "--dry" in changes, p["id"], hand=(),
                    partial="--partial" in changes, own_pins="--look-pins" not in changes)
    elif cmd == "first-login":
        first_login()
    elif cmd == "refresh":
        refresh()
    elif cmd == "export":
        export_look(json.loads(ACTIVE.read_text(encoding="utf-8")) if ACTIVE.exists() else OWN, argv[1])
    elif cmd == "active":
        a = without_gone_picture(json.loads(ACTIVE.read_text(encoding="utf-8")))
        restore = a.get("restore", False)
        locked(run)(a["modules"], a["variant"], a.get("pins"), restore, "--dry" in argv, a.get("preset"), keep=False,
                    partial=True)
    elif cmd == "apply":
        a = json.loads(sys.stdin.read())
        follow = a.get("follow", HAND)  # the parts picked in CaramOS Looks: the look sets them even if changed by hand
        locked(apply_look)(a, hand=tuple(p for p in HAND if p not in follow))
    elif cmd == "auto-dark":
        auto_dark_now()
    elif cmd == "undo":
        undo(pending="--pending" in argv, quiet="--quiet" in argv)
    elif cmd == "variant":
        if argv[1:2] not in (["light"], ["dark"]):
            sys.exit("engine.py variant light|dark")
        if not locked(switch_variant)(argv[1]):
            sys.exit(NOT_A_LOOK)
    elif cmd == "system":
        system_command(argv[1:])
    elif cmd == "frames-unused":
        import frames

        def unused():
            import apply
            now = apply.run("gsettings", "get", "org.cinnamon.desktop.interface", "gtk-theme").strip("'")
            if not now:
                return
            frames.unused(now)
            # The window theme named the copy (Cài đặt changes only gtk-theme): the GTK theme's name again, as a look
            # sets it.
            wm = "org.cinnamon.desktop.wm.preferences"
            was = apply.run("gsettings", "get", wm, "theme").strip("'")
            if was != now and frames.MARK in was and not (frames.THEMES / was).is_dir():
                apply.gset(wm, "theme", now)
        locked(unused)()
    elif cmd == "repair":
        locked(repair)()
    elif cmd == "daily-photo":
        locked(daily_photo)()
    elif cmd == "session":
        session()
    elif cmd == "panel-above":  # xfce.panel_above_soon
        import xfce
        xfce.keep_middle_above()
    elif cmd == "repair-notice":
        repair_notice()
    elif cmd == "repair-undo":
        locked(repair_undo)()
    elif cmd == "set":
        if len(argv) != 2 or not re.fullmatch(r"[a-z-]+\.[a-z_]+=.*", argv[1]):
            sys.exit("engine.py set SLOT.KEY=VALUE")
        (slot, values), = parse_changes(["--set", argv[1]], {}).items()
        (key, value), = values.items()
        done = locked(set_option)(slot, key, value)
        if done is None:
            sys.exit(NO_SUCH_OPTION)
        if not done:
            sys.exit(NOT_A_LOOK)
    else:
        sys.exit(f"unknown command {cmd}")


def system_sets():
    """Design 7.8: the sets installed for every account (download.SYSTEM_FOLDERS, by Mọi tài khoản), downloaded again when
    the release has a new archive of them. Only caramos-* folders; CaramOS's own sets are never touched. No network
    when there are none. -> the sets updated."""
    import download
    if not download.installed(system=True):
        return []
    sets = download.manifest()["sets"]
    return download.update(download.outdated(sets, system=True), sets, system=True)


def system_command(argv):
    sub = argv[0] if argv else ""
    if sub == "login":
        system_login()
        return
    if sub not in ("set", "clear", "boot", "sets", "greeter") or \
            (sub == "boot" and argv[1:] not in (["khe"], ["still"])) or (sub == "greeter" and argv[1:]):
        sys.exit("engine.py system set [--lock] | clear | boot khe|still | sets | greeter | login")
    if os.geteuid() != 0:
        print(tr("Cần quyền quản trị."), file=sys.stderr)
        sys.exit(NOT_ROOT)
    if sub == "sets":
        for key in system_sets():
            print(key, flush=True)
        return
    if sub == "boot":
        why = system_boot(argv[1])
        if why:
            print(why, file=sys.stderr)
            sys.exit(BOOT_FAILED)
        return
    if sub == "clear":
        system_clear()
        return
    if sub == "greeter":  # Xfce's lock screen options, on stdin (greeter.request)
        import greeter
        try:
            greeter.apply(greeter.check(sys.stdin.buffer.read(4097)))
        except greeter.Invalid as e:
            print(f"greeter: {e}", file=sys.stderr)
            sys.exit(BAD_LOOK)
        return
    try:
        dropped = system_set(sys.stdin.buffer.read(LOOK_JSON_MAX + 1), "--lock" in argv[1:])
    except LookFileError as e:
        print(str(e), file=sys.stderr)
        sys.exit(BAD_LOOK)
    for name in dropped:
        print(f"dropped {name}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
