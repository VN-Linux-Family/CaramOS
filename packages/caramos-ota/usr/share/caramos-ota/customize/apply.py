#!/usr/bin/python3
"""Switch the Cinnamon session to a look that engine.py built (panels, applets, settings, themes).

The first run saves the user's own values to ~/.local/share/caramos/look/orig.json; caramos() puts them back.
"""
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import time

from words import tr

HOME = pathlib.Path.home()
# The look files (modules, applets, small copies of the wallpapers): a copy of dist/look while trying them, the
# read-only /usr/share/caramos-ota/customize once installed. Nothing is written here; what belongs to the user goes to STATE
# and ~/.config, and the wallpapers, downloaded (download.py), to WALLPAPERS.
HERE = pathlib.Path(__file__).resolve().parent
STATE = HOME / ".local/share/caramos/look"
ORIG = STATE / "orig.json"
WALLPAPERS = STATE / "caramos-wallpapers"  # "Hình nền giao diện" and Launchpad's "blur", from the release
SYSTEM_WALLPAPERS = pathlib.Path("/usr/share/caramos/look/caramos-wallpapers")  # for every account (computer labs)
# When the applet copies and stylesheets were last made. CaramOS (caramos-ota) leaves a mark when an update changes
# what they are made from, and at the next login, if the mark is newer, runs `engine.py refresh` before Cinnamon starts.
REFRESHED = STATE / "refreshed"
# The heights of the look's bars on Cinnamon are the look's or the person's, not Cinnamon's own (engine.heights_again):
# looked at once, or a look set since set_bars() writes them first.
HEIGHTS_SEEN = STATE / "bar-heights-seen"
# CaramOS's own pointer: Bibata black with a busy pointer that turns evenly (caramos-ota, H-1269). It holds only the
# busy pointers and takes the rest from Bibata's own, which a CaramOS from before it still uses: there a look keeps
# Bibata's own. Both are CaramOS's own pointer when CaramOS Looks reads what the desktop has.
CARAMOS_CURSOR = "Bibata-Modern-Classic-CaramOS"
BIBATA_CURSOR = "Bibata-Modern-Classic"
CARAMOS_CURSOR_DIR = pathlib.Path("/usr/share/icons") / CARAMOS_CURSOR


def own_cursor(name=CARAMOS_CURSOR):
    """The pointer theme to write for name: Bibata's own in place of CaramOS's when that is not installed yet."""
    return BIBATA_CURSOR if name == CARAMOS_CURSOR and not CARAMOS_CURSOR_DIR.is_dir() else name


def same_cursor(a, b):
    """Whether two pointer themes are the same for CaramOS Looks: CaramOS's own counts as Bibata's own."""
    own = (CARAMOS_CURSOR, BIBATA_CURSOR)
    return a == b or (a in own and b in own)


def copy_in(src, dst):
    """Copies a file or folder into the user's home. The copy gets the user's default permissions, not those of the
    source: from a read-only install (or a read-only system file) a copy kept the read-only bits, and the next look
    could not replace it."""
    import shutil
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        for p in src.iterdir():
            copy_in(p, dst / p.name)
    else:
        if dst.is_symlink() or dst.exists():
            dst.unlink()
        shutil.copyfile(src, dst)


def remove_tree(path):
    """rmtree that also takes away copies an older version left read-only."""
    import os
    import shutil

    def writable_then_again(func, p, *_):
        os.chmod(os.path.dirname(p), 0o700)
        if os.path.isdir(p) and not os.path.islink(p):
            os.chmod(p, 0o700)
        func(p)
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=writable_then_again)
    else:
        shutil.rmtree(path, onerror=writable_then_again)
SPICES = HOME / ".config/cinnamon/spices"
APPLETS = (HOME / ".local/share/cinnamon/applets", pathlib.Path("/usr/share/cinnamon/applets"))
# False while a look is set before the desktop starts (engine.first_login: a new account's first login, from
# CaramOS's Xsession hook): Cinnamon is not up yet and reads every setting and file when it starts, so nothing waits
# for it, asks it anything or starts a part of the desktop (nemo-desktop, fcitx5) ahead of the session.
LIVE = True


def settle(seconds):
    """Give the running desktop time to take a change in (nothing to wait for before it starts)."""
    if LIVE:
        trace(f"settle {seconds}")
        time.sleep(seconds)


TRACE_START = time.monotonic()
# engine.py's own runs: a gsettings write that changes nothing is left out (Cinnamon may reload its theme for it), and
# so is the wait after it. Off for code calling apply.py's functions on its own (the tests).
SKIP_SAME = False
BEFORE_THEMES = None  # engine.run(css_late): called once, right after Cinnamon's theme is set


def tree_files(path):
    """{relative path: bytes} of an applet copy's files ({} without one): to tell whether rewriting it changed it."""
    path = pathlib.Path(path)
    if not path.is_dir():
        return {}
    return {str(f.relative_to(path)): f.read_bytes() for f in sorted(path.rglob("*")) if f.is_file()}


def copy_changed(path, make):
    """make() rewrites the applet copy at path; its result, but False when its files came out as they were: nothing
    for Cinnamon to reload, and nothing to wait for (back-to-back reloads crashed Cinnamon 6.6, so every real one
    keeps its settle)."""
    if not SKIP_SAME:
        return make()
    before = tree_files(path)
    result = make()
    changed = bool(result and tree_files(path) != before)
    if changed:
        trace(f"reload {pathlib.Path(path).name}")
    return changed


def gs_now(schema, key):
    """A setting's value now (as Python: str, list, int, bool), read in-process; None when it cannot be read."""
    try:
        from gi.repository import Gio
        source = Gio.SettingsSchemaSource.get_default()
        found = source.lookup(schema, True) if source else None
        if found is None or not found.has_key(key):
            return None
        return Gio.Settings.new(schema).get_value(key).unpack()
    except Exception:
        return None


def gs_same(schema, key, value):
    """Whether gset(schema, key, value) would change nothing (only on engine.py's runs, SKIP_SAME)."""
    if not (SKIP_SAME and LIVE):
        return False
    now = gs_now(schema, key)
    if now is None:
        return False
    if isinstance(now, str) and isinstance(value, str):
        if now == value:  # a bare string, as gsettings takes it
            return True
        try:  # a string setting holding JSON (the panel zones), in other spacing
            if json.loads(now) == json.loads(value):
                return True
        except ValueError:
            pass
    if isinstance(value, str):
        try:
            from gi.repository import GLib
            value = GLib.Variant.parse(None, value, None, None).unpack()
        except Exception:
            return False
    return now == value


def trace(step):
    """CARAMOS_LOOK_TRACE=1: each step of apply() with the seconds since the engine started, on stderr."""
    if os.environ.get("CARAMOS_LOOK_TRACE"):
        print(f"trace {time.monotonic() - TRACE_START:6.2f} {step}", file=sys.stderr, flush=True)


def cinnamon_version():
    out = subprocess.run(["cinnamon", "--version"], capture_output=True, text=True).stdout
    return tuple(int(n) for n in re.findall(r"\d+", out)[:3]) or (99,)


def xlet_dir(uuid):
    """The folder Cinnamon loads an applet from: the user's copy first, and for a multiversion applet the highest
    version folder not newer than Cinnamon."""
    for root in APPLETS:
        d = root / uuid
        if not (d / "metadata.json").is_file():
            continue
        try:
            multi = json.loads((d / "metadata.json").read_text(encoding="utf-8")).get("multiversion")
        except ValueError:
            multi = False
        if multi:
            have = cinnamon_version()
            folders = [(tuple(int(n) for n in f.name.split(".")), f) for f in d.iterdir()
                       if f.is_dir() and re.fullmatch(r"\d+(\.\d+)*", f.name)]
            folders = [x for x in folders if x[0] <= have]
            if folders:
                return max(folders)[1]
        return d
    return None


def spice_file(uuid, instance):
    """The applet's settings file (~/.config/cinnamon/spices/UUID/INSTANCE.json). A new account has none before
    Cinnamon first loads the applet: then it is made here from the applet's settings-schema.json (and its
    settings-override.json), every key at its default, as Cinnamon makes it (settings.js _doInstall). Without the
    schema's checksum Cinnamon takes the file as an older one and fills it in at load, keeping the values written."""
    f = SPICES / uuid / f"{instance}.json"
    if f.exists():
        return f
    d = xlet_dir(uuid)
    schema = d / "settings-schema.json" if d else None
    if schema is None or not schema.is_file():
        return f  # nothing to make it from: reading it fails as before
    data = json.loads(schema.read_text(encoding="utf-8"))
    override = d / "settings-override.json"
    if override.is_file():
        for key, props in json.loads(override.read_text(encoding="utf-8")).items():
            if "override-props" in props:
                data.setdefault(key, {}).update({k: v for k, v in props.items() if k != "override-props"})
            else:
                data[key] = props
    for props in data.values():
        if isinstance(props, dict) and "type" in props and "default" in props:
            props["value"] = props["default"]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
    return f

# CaramOS itself gives the Control Center instance 0, the Start menu's: here it gets an id of its own (see first_step).
RIGHT = [
    "right:0:systray@cinnamon.org:2",
    "right:1:caramos-printers@caramos:10",
    "right:3:notifications@cinnamon.org:5",
    "right:5:calendar@cinnamon.org:7",
    "right:6:caramos-control-center@caramos:24",
    "right:7:caramos-help@caramos:8",
    "right:8:cornerbar@cinnamon.org:9",
]
MENU = ("Cinnamenu@json", "0")
GWL = ("grouped-window-list@cinnamon.org", "1")
CAL = ("calendar@cinnamon.org", "7")
WS = ("workspace-switcher@cinnamon.org", "25")  # "Không gian làm việc" (engine.ITEMS["workspaces"])
# The taskbar's button labels: "Hiện tên cửa sổ" (taskbar "Thanh liền") sets them, other looks give back the user's.
GWL_KEYS = ("title-display", "group-apps")
GWL_NAMES = {"title-display": 3, "group-apps": False}  # the window's title, one button per window
CAL_KEYS = ("use-custom-format", "custom-format", "custom-tooltip-format")
MENU_KEYS = ["show-categories", "apps-grid-icon-size", "custom-menu-width", "custom-menu-height",
             "menu-icon", "menu-icon-size-custom", "menu-icon-size", "description-placement",
             "sidebar-placement", "all-apps-old-style", "sidebar-icon-size", "menu-label"]
GS = [
    ("org.nemo.preferences", "disable-menu-warning"),
    ("org.nemo.window-state", "start-with-menu-bar"),
    ("org.nemo.window-state", "side-pane-view"),
    ("net.vietnamlinuxfamily.caramos.control-center", "accent-color"),
    ("org.x.apps.portal", "color-scheme"),
    ("org.gnome.desktop.interface", "color-scheme"),
    ("org.cinnamon.desktop.background", "picture-uri"),
    ("org.nemo.window-state", "start-with-status-bar"),
    ("org.nemo.preferences", "show-up-icon-toolbar"),
    ("org.nemo.preferences", "show-compact-view-icon-toolbar"),
    ("org.nemo.preferences", "show-edit-icon-toolbar"),
    ("org.cinnamon.desktop.wm.preferences", "titlebar-font"),
    ("org.cinnamon.desktop.interface", "clock-use-24h"),
    ("org.cinnamon.desktop.interface", "clock-show-seconds"),
]
# The clock "Như CaramOS" is Cinnamon's own: "Kiểu giờ" and "Hiện giây" are the desktop's settings then. CLOCK_SET
# marks that a look wrote them: a look that does not gives back the account's own, once, and leaves alone what the
# person changes in Cinnamon's settings after that.
CLOCK_GS = ("clock-use-24h", "clock-show-seconds")
CLOCK_SET = STATE / "clock-set"
# Finder: no status bar, no up / compact view / edit-location buttons.
MAC_NEMO = {("org.nemo.window-state", "start-with-status-bar"): "false",
            ("org.nemo.preferences", "show-up-icon-toolbar"): "false",
            ("org.nemo.preferences", "show-compact-view-icon-toolbar"): "false",
            ("org.nemo.preferences", "show-edit-icon-toolbar"): "false"}


# Nemo under every look (CaramOS's own look gives the account's own back, apply.GS): no menu bar (without the
# warning, every open Nemo window pops up "the main menu is now hidden" when it goes) and the places in the side
# pane. Xfce sets the same (xfce.apply): round 3 (20/12) found Nemo there with its menu bar and the folder tree.
NEMO_LOOK = (("org.nemo.preferences", "disable-menu-warning", "true"),
             ("org.nemo.window-state", "start-with-menu-bar", "false"),
             ("org.nemo.window-state", "side-pane-view", "places"))


def caramos(orig, own=None, dark=False, picture=None):
    """CaramOS's own look, "CaramOS cổ điển". own: its themes, icons and pointer in light or dark (engine.own_set());
    picture: the URI of CaramOS's own wallpaper of that half, in place of the other half's (engine.own_half_uri())."""
    own = own or {"theme": "Cinnamon-Delight", "icons": "Tela-circle-light", "cursor": own_cursor()}
    gs = dict(orig["gs"])
    for key in ("org.x.apps.portal color-scheme", "org.gnome.desktop.interface color-scheme"):
        if dark:
            gs[key] = "'prefer-dark'"
        elif "prefer-dark" in str(gs.get(key)):  # the account was dark before its first look
            gs[key] = "'default'"
    if picture:
        gs["org.cinnamon.desktop.background picture-uri"] = f"'{picture}'"
    return {
        "panels-enabled": ["1:0:bottom"],
        "enabled-applets": ["panel1:left:0:Cinnamenu@json:0", "panel1:center:0:grouped-window-list@cinnamon.org:1"]
        + ["panel1:" + a for a in RIGHT],
        "panels-height": ["1:48"],
        "panels-autohide": ["1:false"],
        "zones": [(1, 32, 32, 18, 20, 20, 16)],
        "theme": own["theme"],
        "icons": own["icons"],
        "cursor": own["cursor"],
        "buttons": ":minimize,maximize,close",
        "menu": {"description-placement": 0, **orig["menu"]},
        "pins": orig["pins"],
        "calendar": orig["calendar"],
        "gwl": orig.get("gwl", {}),
        "gs": gs,
        **({"shadows": orig["shadows"]} if "shadows" in orig else {}),
    }


def run(*args, **kw):
    if args[0] == "gsettings":
        gs_settle()
    return subprocess.run(list(args), capture_output=True, text=True, **kw).stdout.strip()


BACKGROUND = "org.cinnamon.desktop.background"


def listed_wallpapers():
    """The pictures of Cinnamon 6.8's picture-uri-list (Linux Mint 27, CaramOS 2.x), one per entry; [] on Cinnamon 6.6
    (CaramOS 1.x), which has no such key, and before Cinnamon 6.8 has started once. The list says what is on screen:
    Cinnamon's Backgrounds page writes it alone, and picture-uri keeps an older picture, or the default. Only a
    program's "set as wallpaper" writes picture-uri; Cinnamon carries it into the list and empties it."""
    text = run("gsettings", "get", BACKGROUND, "picture-uri-list")
    # A text with an apostrophe is printed in double quotes.
    found = re.findall(r"""'picture-uri': <('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")>""", text)
    return [re.sub(r"\\(.)", r"\1", uri[1:-1]) for uri in found]


def gs_shown(schema, key, **kw):
    """`gsettings get`, but for the wallpaper what the desktop shows: on Cinnamon 6.8 the first picture of its list.
    kw goes to run(): with the defaults' backend (save_orig) what the desktop shows is a look's, so it is not asked."""
    if (schema, key) == (BACKGROUND, "picture-uri") and not kw:
        shown = next((uri for uri in listed_wallpapers() if uri), None)
        if shown:
            return "'" + shown.replace("'", "%27") + "'"  # the same URI, and every reader strips the quotes
    return run("gsettings", "get", schema, key, **kw)


def before_wallpaper(value):
    """Before a write of picture-uri: on Cinnamon 6.8 the key can still hold this very value while the desktop shows
    another picture (listed_wallpapers), and writing the same value again tells Cinnamon nothing. '' tells it nothing
    either, and makes the write that follows a change."""
    if listed_wallpapers() and run("gsettings", "get", BACKGROUND, "picture-uri").strip("'\"") == value.strip("'\""):
        subprocess.run(["gsettings", "set", BACKGROUND, "picture-uri", "''"], check=False)


def wallpaper_taken(seconds=3.0):
    """After a write of picture-uri: until Cinnamon 6.8 has carried it into its list (it empties the key then), so that
    gs_shown() says the new picture. Nothing to wait for on Cinnamon 6.6."""
    if not LIVE or not listed_wallpapers():
        return
    end = time.monotonic() + seconds
    while run("gsettings", "get", BACKGROUND, "picture-uri") not in ("", "''") and time.monotonic() < end:
        time.sleep(0.05)


WM = "org.cinnamon.desktop.wm.preferences"
FONT_MARK = STATE / "font.json"  # the font a look's pick replaced, and the one it wrote (follow_font)
MONO_MARK = STATE / "mono-font.json"  # the same for the monospace font (set_mono_font)
LOOK_SET = STATE / "look-set.json"  # other settings a look's pick changed: {name: {"before", "wrote"}} (follow_setting)
# The words of a Pango font name after its family: "Be Vietnam Pro Bold 10" is Be Vietnam Pro, bold, 10 pt.
FONT_STYLES = {"Thin", "Hairline", "ExtraLight", "UltraLight", "Light", "SemiLight", "Book", "Regular", "Normal",
               "Medium", "SemiBold", "DemiBold", "Bold", "ExtraBold", "UltraBold", "Black", "Heavy", "ExtraBlack",
               "Italic", "Oblique", "Condensed", "SemiCondensed", "Expanded", "SemiExpanded", "Small-Caps"}


def split_font(name):
    """A Pango font name -> (family, [style words], size or None)."""
    words = str(name or "").split()
    size = float(words.pop()) if words and re.fullmatch(r"\d+(\.\d+)?", words[-1]) else None
    styles = []
    while len(words) > 1 and words[-1] in FONT_STYLES:
        styles.insert(0, words.pop())
    return " ".join(words), styles, size


# The window titles' fonts (CaramOS's, the "Chữ tiêu đề" choices) go with 10 pt text: a text size moves them as much.
TITLE_BASE = 10.0


def with_font(name, family=None, size=None, base=None):
    """The font name `name` ("Be Vietnam Pro Bold 10") in another family and/or size, its style words kept. With
    `base` (pt), a size moves `name` by as much as it moves `base`: a window title 0.5 pt smaller stays so."""
    fam, styles, now = split_font(name)
    if size is not None:
        now = float(size) + (now - base if now is not None and base is not None else 0)
    sz = f"{now:g}" if now is not None else "10"
    return " ".join([family or fam or "Be Vietnam Pro", *styles, sz])


def follow_font(pick, now, write, mark_file=None):
    """The interface font for the look's pick ("Phông chữ", "Cỡ chữ"; {"family", "size"} or None). A pick changes the
    font the account had before the first one (FONT_MARK keeps it): a family picked alone keeps that size. No pick
    ("Mặc định của máy") puts it back, unless the font was changed by hand since (Cài đặt > Phông chữ), when it is
    the account's own and stays. now: the font name now (None when unset); write(name), None to unset it."""
    mark_file = mark_file or FONT_MARK
    try:
        mark = json.loads(mark_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        mark = None
    if mark and mark.get("wrote") != now:
        mark = None  # changed by hand since the last pick
    if pick:
        before = mark["before"] if mark else now
        new = with_font(before, pick.get("family"), pick.get("size"))
        if new != now:
            write(new)
        mark_file.parent.mkdir(parents=True, exist_ok=True)
        mark_file.write_text(json.dumps({"before": before, "wrote": new}, ensure_ascii=False), encoding="utf-8")
        return
    if mark and mark["before"] != now:
        write(mark["before"])
    mark_file.unlink(missing_ok=True)


def title_font(pick, now):
    """The window titles' font for a font pick, from the one the look's "Chữ tiêu đề" just set (`now`)."""
    return with_font(now, pick.get("family"), pick.get("size"), TITLE_BASE)


def set_font(pick):
    """Cinnamon: the interface's font (Cinnamon's, and GNOME's for GTK 4 apps), then the window titles'."""
    i = "org.cinnamon.desktop.interface"

    def write(name):
        for schema in (i, "org.gnome.desktop.interface"):
            if name:
                gset(schema, "font-name", name)
            else:
                subprocess.run(["gsettings", "reset", schema, "font-name"], check=False)
    follow_font(pick, run("gsettings", "get", i, "font-name").strip("'") or None, write)
    if pick:
        gset(WM, "titlebar-font", title_font(pick, run("gsettings", "get", WM, "titlebar-font").strip("'")))


def follow_setting(name, want, now, write):
    """A setting only a look's pick changes ("Cách đặt ảnh", "Biểu tượng trên màn hình nền"), as follow_font: want
    (None: the account's own) is written over the value from before the first pick, which comes back once nothing is
    picked, unless it was changed by hand since. now(): the value now, read only when needed (nothing picked and
    nothing to give back reads nothing); write(value)."""
    try:
        marks = json.loads(LOOK_SET.read_text(encoding="utf-8"))
        if not isinstance(marks, dict):
            marks = {}
    except (OSError, ValueError):
        marks = {}
    if want is None and name not in marks:
        return
    now = now()
    mark = marks.get(name)
    if mark and mark.get("wrote") != now:
        mark = None  # changed by hand since the last pick
    if want is not None:
        if want != now:
            write(want)
        marks[name] = {"before": mark["before"] if mark else now, "wrote": want}
    else:
        if mark and mark["before"] != now:
            write(mark["before"])
        marks.pop(name, None)
    if marks:
        LOOK_SET.parent.mkdir(parents=True, exist_ok=True)
        LOOK_SET.write_text(json.dumps(marks, ensure_ascii=False), encoding="utf-8")
    else:
        LOOK_SET.unlink(missing_ok=True)


NEMO_DESKTOP = HOME / ".config/nemo/desktop-metadata"  # GKeyFile: [desktop-monitor-N] for each screen, then the icons
ZOOM = "nemo-icon-view-zoom-level"  # in [desktop-monitor-N]; none: Bình thường (3)


def desktop_zooms(known=False):
    """{[desktop-monitor-N]: Nemo's zoom level of that screen's desktop, None for its default}; the first screen's
    default when nemo-desktop has not written any yet, unless known (only the screens in the file)."""
    try:
        lines = NEMO_DESKTOP.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = []
    out, group = {}, None
    for line in lines:
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            group = t[1:-1] if t[1:-1].startswith("desktop-monitor-") else None
            if group:
                out[group] = None
        elif group and t.startswith(ZOOM + "="):
            out[group] = t[len(ZOOM) + 1:]
    return out or ({} if known else {"desktop-monitor-0": None})


def set_desktop_zooms(values):
    """Nemo's zoom levels as values says ({group: level, None to unset}), the rest of the file as it is; a group not
    there yet goes at the start. nemo-desktop reads it when it starts (apply() starts it again)."""
    try:
        lines = NEMO_DESKTOP.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    out, group, seen = [], None, set()

    def end_group():
        if group in values and values[group] is not None and group not in seen:
            out.append(f"{ZOOM}={values[group]}")
    for line in lines:
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            end_group()
            group = t[1:-1]
            out.append(line)
            continue
        if group in values and t.startswith(ZOOM + "="):
            seen.add(group)
            if values[group] is not None:
                out.append(f"{ZOOM}={values[group]}")
            continue
        out.append(line)
    end_group()
    have = set(desktop_zooms(known=True))
    new = [f"[{g}]\n{ZOOM}={v}\n" for g, v in values.items() if v is not None and g not in have]
    NEMO_DESKTOP.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(new) + "\n".join(out) + ("\n" if out else "")
    tmp = NEMO_DESKTOP.with_name(NEMO_DESKTOP.name + ".caramos")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, NEMO_DESKTOP)


def set_desktop_icon_size(look):
    """"Cỡ biểu tượng trên màn hình nền": Nemo's zoom level on every screen, only while picked (follow_setting);
    before nemo-desktop starts again."""
    import engine
    size = look.get("desktop-icon-size")
    want = None
    if size in engine.DESKTOP_ICON_SIZE:
        level = str(engine.DESKTOP_ICON_SIZE[size][0])
        want = {g: level for g in desktop_zooms()}
    follow_setting("desktop-icon-size", want, desktop_zooms, set_desktop_zooms)


def set_scrollbars(look):
    """Cinnamon: "Thanh cuộn" (Cửa sổ), gtk-overlay-scrollbars (xsettings' Gtk/OverlayScrolling), only while picked."""
    key = "org.cinnamon.desktop.interface"
    want = look.get("overlay-scrolling")
    follow_setting("overlay-scrolling", None if want is None else ("true" if want else "false"),
                   lambda: run("gsettings", "get", key, "gtk-overlay-scrollbars"),
                   lambda v: gset(key, "gtk-overlay-scrollbars", v))


def set_hot_corners(look):
    """Cinnamon: "Góc nóng" (Cửa sổ), org.cinnamon hotcorner-layout (engine.hot_corner_look), only while picked."""
    follow_setting("hot-corners", look.get("hot-corners"), lambda: run("gsettings", "get", "org.cinnamon", "hotcorner-layout"),
                   lambda v: gset("org.cinnamon", "hotcorner-layout", v))


LOCK_KEYS = ("show-clock", "use-custom-format", "time-format", "date-format", "floating-widgets", "default-message")


def set_lock_screen(look):
    """Cinnamon: the lock screen's settings Đồng hồ picks (engine.lock_screen_look), each only while picked."""
    schema = "org.cinnamon.desktop.screensaver"
    picked = look.get("lock") or {}
    for key in LOCK_KEYS:
        follow_setting(f"lock {key}", picked.get(key), lambda key=key: run("gsettings", "get", schema, key),
                       lambda v, key=key: gset(schema, key, v))


def set_notify_place(look):
    """Cinnamon: "Thông báo hiện ở" (Khay và trạng thái), the corner of Cinnamon's notifications, only while picked."""
    import engine
    key = "org.cinnamon.desktop.notifications"
    place = engine.NOTIFY_PLACE.get(look.get("notify-place"))
    follow_setting("notify-place", place[0] if place else None,
                   lambda: run("gsettings", "get", key, "bottom-notifications"),
                   lambda v: gset(key, "bottom-notifications", v))


def set_desktop(look):
    """Cinnamon: "Cách đặt ảnh" (picture-options) and "Biểu tượng trên màn hình nền" (Nemo's desktop-layout)."""
    import engine
    bg, nemo = "org.cinnamon.desktop.background", "org.nemo.desktop"
    follow_setting("fit", engine.FIT[look["fit"]][0] if look.get("fit") else None,
                   lambda: run("gsettings", "get", bg, "picture-options").strip("'"),
                   lambda v: gset(bg, "picture-options", v))
    # Nemo 6 draws the desktop's icons by desktop-layout ("on the main screen::on the others"); show-desktop-icons is
    # no longer read (VM 1.5.4, 16/12).
    follow_setting("desktop-icons", "false::false" if look.get("desktop-icons") is False else None,
                   lambda: run("gsettings", "get", nemo, "desktop-layout").strip("'"),
                   lambda v: gset(nemo, "desktop-layout", v))
    # "Mục trên màn hình nền": Nemo's own keys, each while the items are picked.
    items = look.get("desktop-items") or {}
    for item, (key, _xfce) in engine.DESKTOP_ITEMS.items():
        follow_setting(f"desktop-{item}", None if item not in items else "true" if items[item] else "false",
                       lambda key=key: run("gsettings", "get", nemo, key), lambda v, key=key: gset(nemo, key, v))
    # "Tự đổi sang ảnh khác trong cùng thư mục": Cinnamon's slideshow over the folder of the picture just set (picture-uri).
    show = "org.cinnamon.desktop.background.slideshow"
    every = look.get("slideshow")
    folder = None
    if every:
        uri = gs_shown(bg, "picture-uri").strip("'")
        folder = "directory://" + uri[len("file://"):].rsplit("/", 1)[0] if uri.startswith("file://") else None
    for key, want in (("image-source", folder), ("delay", str(every) if folder else None),
                      ("slideshow-enabled", "true" if folder else None)):
        follow_setting(f"slideshow-{key}", want, lambda key=key: run("gsettings", "get", show, key).strip("'"),
                       lambda v, key=key: gset(show, key, v))


# "Tệp" (Cách xem, Cỡ biểu tượng, Thanh bên, Đường dẫn): Nemo's setting for each pick, on both desktops; "system"
# (Mặc định của máy) leaves the account's own. Nemo's zoom levels by view: list rows are smaller than icons.
FILES_NEMO = (
    ("view", "org.nemo.preferences", "default-folder-viewer",
     {"icon": "icon-view", "list": "list-view", "compact": "compact-view"}),
    ("icon_size", "org.nemo.icon-view", "default-zoom-level", {"small": "small", "normal": "standard", "large": "large"}),
    ("icon_size", "org.nemo.list-view", "default-zoom-level", {"small": "smallest", "normal": "smaller", "large": "small"}),
    ("icon_size", "org.nemo.compact-view", "default-zoom-level",
     {"small": "small", "normal": "standard", "large": "large"}),
    ("sidebar", "org.nemo.window-state", "start-with-sidebar", {"show": "true", "hide": "false"}),
    ("path", "org.nemo.preferences", "show-location-entry", {"buttons": "false", "entry": "true"}),
)


def set_files(files):
    """"Tệp" ({option: pick}, engine.files_look) on Nemo: each setting only while picked, the account's own again
    after, unless changed by hand since (follow_setting). Xfce also has Thunar's (xfce.set_files)."""
    files = files or {}
    for opt, schema, key, values in FILES_NEMO:
        follow_setting(f"files {schema} {key}", values.get(files.get(opt)),
                       lambda schema=schema, key=key: run("gsettings", "get", schema, key).strip("'"),
                       lambda v, schema=schema, key=key: gset(schema, key, v))


MONO = "org.gnome.desktop.interface monospace-font-name"  # Cài đặt > Phông chữ "Phông chữ đều" writes this one too


def set_mono_font(family):
    """The look's "Phông chữ đều" (Terminal, code): another family at the account's own size; None puts the account's
    own back, unless it was changed by hand since (follow_font)."""
    schema, key = MONO.split(" ")

    def write(name):
        if name:
            gset(schema, key, name)
        else:
            subprocess.run(["gsettings", "reset", schema, key], check=False)
    follow_font({"family": family} if family else None, run("gsettings", "get", schema, key).strip("'") or None,
                write, MONO_MARK)


GS_ON_THE_WAY = False  # settings gs_write has handed to dconf without waiting for them


def gs_settle():
    """Wait until the settings written before the desktop starts are on the disk, once for all of them. dconf-service
    makes two fsync calls for every change it is asked to finish. Eight changes of a first login on Xfce, one after
    the other, held it for 0.2 s on a quiet disk and for up to 30 s on one that others kept busy (24/12)."""
    global GS_ON_THE_WAY
    if GS_ON_THE_WAY:
        from gi.repository import Gio
        Gio.Settings.sync()
        GS_ON_THE_WAY = False


def gs_write(schema, key, value):
    """gset in-process (engine.py's runs): no gsettings to start, ~60 ms each on a slow machine. False when the value
    does not parse for the key's type: gsettings then, as before. Before the desktop starts nobody but this run reads
    the settings: they wait for the disk at its end, and before a gsettings that reads one (gs_settle)."""
    global GS_ON_THE_WAY
    try:
        from gi.repository import Gio, GLib
        source = Gio.SettingsSchemaSource.get_default()
        found = source.lookup(schema, True) if source else None
        if found is None or not found.has_key(key):
            return False
        kind = found.get_key(key).get_value_type()
        text = value if isinstance(value, str) else json.dumps(value).replace('"', "'")
        try:
            v = GLib.Variant.parse(kind, text, None, None)
        except GLib.Error:
            if kind.dup_string() != "s":
                return False
            v = GLib.Variant("s", text)  # a bare string, as gsettings takes it
        settings = Gio.Settings.new(schema)
        if not settings.set_value(key, v):
            return False
        if LIVE:
            Gio.Settings.sync()  # written before the next step, as gsettings would have
        else:
            GS_ON_THE_WAY = True
        return True
    except Exception:
        return False


def gset(schema, key, value):
    if gs_same(schema, key, value):
        return
    trace(f"gset {schema} {key}")
    if schema == "org.cinnamon" and key in ("enabled-applets", "panels-enabled"):
        calendar_can_go()
    if SKIP_SAME and LIVE and gs_write(schema, key, value):
        return
    if not isinstance(value, str):
        value = json.dumps(value).replace('"', "'")
    subprocess.run(["gsettings", "set", schema, key, value], check=True)


def set_clock_gs(look):
    if any(k in look for k in CLOCK_GS):
        for key in CLOCK_GS:
            gset("org.cinnamon.desktop.interface", key, look[key])
        CLOCK_SET.parent.mkdir(parents=True, exist_ok=True)
        CLOCK_SET.touch()
    elif CLOCK_SET.exists():
        for key in CLOCK_GS:
            gset("org.cinnamon.desktop.interface", key, save_orig()["gs"][f"org.cinnamon.desktop.interface {key}"])
        CLOCK_SET.unlink()


def applet_value(uuid, instance, key):
    d = json.loads(spice_file(uuid, instance).read_text())
    return d.get(key, {}).get("value")


def pins_now():
    """The apps pinned to the taskbar as they are now; None when that cannot be read."""
    try:
        pins = applet_value(*GWL, "pinned-apps")
    except (OSError, ValueError, AttributeError):
        return None
    return pins if isinstance(pins, list) else None


def pins_default():
    """The apps CaramOS itself pins (the applet's settings-override.json, which its settings file has as the default)."""
    try:
        return json.loads(spice_file(*GWL).read_text(encoding="utf-8"))["pinned-apps"].get("default") or []
    except (OSError, ValueError, KeyError, AttributeError):
        return []


def pins_shown():
    """Whether the taskbar is on a bar. When it is not, its settings file is one made anew (spice_file)."""
    applets = re.findall(r"'([^']*)'", gs_shown("org.cinnamon", "enabled-applets") or "")
    return any(tuple(a.split(":")[3:5]) == GWL for a in applets)


def gwl_labels():
    """The taskbar's GWL_KEYS as the user has them; None for one its settings file does not have (or no file)."""
    try:
        return {k: applet_value(*GWL, k) for k in GWL_KEYS}
    except (OSError, ValueError):
        return dict.fromkeys(GWL_KEYS)


def write_whole(path, text):
    """text into the file at path, all of it or none: a full disk or a crash in the middle leaves the file as it was.
    For what the account cannot get back any other way (ORIG: its own wallpaper, menu and pinned apps)."""
    new = path.with_name(path.name + ".new")
    try:
        with open(new, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, path)
    except OSError:
        new.unlink(missing_ok=True)
        raise


def read_orig():
    """orig.json; None without one, or when it is no whole record. Up to 1.7.0 a full disk or a crash could cut it off,
    and every change of look stopped at it from then on. Such a file is set aside (orig.json.broken)."""
    try:
        orig = json.loads(ORIG.read_text(encoding="utf-8"))
        if all(isinstance(orig[part], dict) for part in ("gs", "menu", "calendar")) and "pins" in orig:
            return orig
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError):
        pass
    print("orig.json is not whole: set aside, the settings before the first look are the defaults now", file=sys.stderr)
    os.replace(ORIG, ORIG.with_name(ORIG.name + ".broken"))
    return None


def save_orig():
    lost = ORIG.exists()  # with no whole record in it: what the settings are now is a look's
    orig = read_orig()
    if orig is not None:
        # Keys added to GS later: their current value is still the user's own (no look has changed them yet).
        missing = {f"{s} {k}": gs_shown(s, k) for s, k in GS if f"{s} {k}" not in orig["gs"]}
        missing_menu = {k: applet_value(*MENU, k) for k in MENU_KEYS if k not in orig["menu"]}
        missing_cal = {k: applet_value(*CAL, k) for k in CAL_KEYS if k not in orig["calendar"]}
        new_shadows = "shadows" not in orig and LIVE  # no look had touched the shadows before this key came
        if new_shadows:
            orig["shadows"] = get_shadows()
        new_lotus = "lotus-icons" not in orig  # the same for Lotus's icon colour
        if new_lotus:
            orig["lotus-icons"] = lotus_icons()
        missing_gwl = {k: v for k, v in gwl_labels().items() if k not in orig.setdefault("gwl", {})}
        orig["gwl"].update(missing_gwl)
        if missing or missing_menu or missing_cal or new_shadows or new_lotus or missing_gwl:
            orig["gs"].update(missing)
            orig["menu"].update(missing_menu)
            orig["calendar"].update(missing_cal)
            write_whole(ORIG, json.dumps(orig, ensure_ascii=False, indent=1))
        return orig
    defaults = {"env": {**os.environ, "GSETTINGS_BACKEND": "memory"}} if lost else {}
    orig = {
        "menu": {k: applet_value(*MENU, k) for k in MENU_KEYS},
        "pins": applet_value(*GWL, "pinned-apps"),
        "calendar": {k: applet_value(*CAL, k) for k in CAL_KEYS},
        "gs": {f"{s} {k}": gs_shown(s, k, **defaults) for s, k in GS},
        **({"shadows": get_shadows()} if LIVE else {}),
        "lotus-icons": lotus_icons(),
        "gwl": gwl_labels(),
    }
    ORIG.parent.mkdir(parents=True, exist_ok=True)
    write_whole(ORIG, json.dumps(orig, ensure_ascii=False, indent=1))
    return orig


TRASH = HOME / ".local/share/applications/caramos-trash.desktop"
TRASH_TEXT = """[Desktop Entry]
Type=Application
Name=Trash
Name[vi]=Thùng rác
Exec=nemo trash:///
Icon=user-trash
NoDisplay=true
"""
LAUNCHERS = ("panel-launchers@cinnamon.org", "22")
USER_GTK = HOME / ".config/gtk-3.0/gtk.css"
MARK = "/* caramos-look-preview */"  # marks a gtk.css we wrote; kept as is so older files are still ours

GWL_SYS = pathlib.Path("/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org")
GWL_USER = HOME / ".local/share/cinnamon/applets/grouped-window-list@cinnamon.org"
# CaramOS's line of the stock taskbar, as caramos-settings-cinnamon writes it now (Cinnamon 6.6 and 6.8), and as 1.x,
# 1.7.0 and 1.7.0.1 did (its icons were cut off at 200 %).
GWL_FIXED = ("this.iconSize = this.state.isHorizontal ? 32 : iconSize;",
             "this.iconSize = this.state.isHorizontal ? 32 * global.ui_scale : iconSize;")
# The stock taskbar makes a button the icon and 16 px wide on a horizontal panel, and sets its padding to none itself:
# the copy takes the width from the look's CSS (-caramos-gap, "Khoảng cách giữa icon"), 16 px without it.
# iconNaturalSize up to Cinnamon 6.6, iconWidth in 6.8.
GWL_WIDTH = "alloc.natural_size = %s + 16 * global.ui_scale;"
GWL_GAP = "alloc.natural_size = %s + (this.actor.get_theme_node().get_length('-caramos-gap') || 16 * global.ui_scale);"
# A button the icon and 14 px tall, as the stock taskbar's 40 px for its 26 px icons; owner (17/12): with 40 px icons on
# the Windows look's 52 px bar it was 54 px and the 4 px above and below the bars' CSS gives it, taller than the bar,
# so the whole middle row (the Start button too) sat 6 px low. No taller than the bar less those 8 px and its 1 px
# line, never less than the icon. A look that knows its buttons' height says it on the taskbar (-caramos-tile: the
# Windows bar's icon and "Khoảng cách tới biểu tượng" twice, less those 9 px), so the mark under an open app, drawn
# from that height, stays inside its button (owner, 17/12: it was cut off under the bar).
# A new look's CSS comes after the panel's new height: the buttons take their height again when their style changes.
GWL_HEIGHT = ("this.actor.height = this.state.appletActor.get_theme_node().get_length('-caramos-tile') || "
              "Math.max(this.iconSize, Math.min(this.iconSize + 14 * global.ui_scale, "
              "panelHeight - 9 * global.ui_scale)); "
              "if (!this._caramosTile) this._caramosTile = this.actor.connect('style-changed', () => { "
              "const tile = this.state.appletActor.get_theme_node().get_length('-caramos-tile'); "
              "if (tile && this.actor.height !== tile) this.actor.height = tile; });")


def gwl_copy(on):
    """The stock taskbar draws 32 px icons on any horizontal panel; the copy follows the panel zone size."""
    import shutil
    if GWL_USER.exists():
        remove_tree(GWL_USER)
    if on:
        copy_in(GWL_SYS, GWL_USER)
        f = GWL_USER / "appGroup.js"
        t = f.read_text()
        fixed_height = "this.actor.height = 40 * global.ui_scale;"
        fixed_size = next((line for line in GWL_FIXED if line in t), None)
        assert fixed_size and fixed_height in t
        t = t.replace(fixed_size, "this.iconSize = iconSize;")
        # Without the width line (a later Cinnamon), only the gap stays as it is.
        for icon in ("iconNaturalSize", "iconWidth"):
            t = t.replace(GWL_WIDTH % icon, GWL_GAP % icon)
        f.write_text(t.replace(fixed_height, GWL_HEIGHT))


CMENU_SYS = pathlib.Path("/usr/share/cinnamon/applets/Cinnamenu@json")
CMENU_USER = HOME / ".local/share/cinnamon/applets/Cinnamenu@json"
START_KEY = "caramos-start-layout"
START_DISPLAY = [
    ("""        this.bottomPane = new St.BoxLayout({});
        if (this.applet.settings.showSidebar && (sidebarPlacement === SidebarPlacement.TOP ||""",
     """        this.bottomPane = new St.BoxLayout({});
        // CaramOS looks: Windows 11 Start, search across the top, user and power along the bottom.
        this.startLayout = this.applet.settings.caramosStartLayout && this.applet.settings.showSidebar &&
                           sidebarPlacement === SidebarPlacement.BOTTOM;
        if (this.startLayout) {
            this.searchView.searchEntry.hint_text = imports.gi.GLib.get_language_names()[0].startsWith('vi')
                ? 'Tìm ứng dụng, cài đặt và tệp' : 'Search for apps, settings and files';
            this.topPane = new St.BoxLayout({style_class: 'caramos-start-top'});
            this.topPane.add(this.searchView.searchBox, {expand: true, x_fill: true, y_fill: false,
                                                         y_align: St.Align.MIDDLE});
            this.bottomPane.add_style_class_name('caramos-start-bottom');
            this.bottomPane.add(this._startUser(), {expand: true, x_fill: false, y_fill: false,
                                                    x_align: St.Align.START, y_align: St.Align.MIDDLE});
            this.bottomPane.add(this.sidebar.sidebarOuterBox, {expand: false, x_fill: false, y_fill: false,
                                                               x_align: St.Align.END, y_align: St.Align.MIDDLE});
        } else {
        if (this.applet.settings.showSidebar && (sidebarPlacement === SidebarPlacement.TOP ||"""),
    ("""        });

        //=================middlePane======================""",
     """        });
        }

        //=================middlePane======================"""),
    ("""        if (sidebarPlacement === SidebarPlacement.TOP && this.applet.settings.showSidebar) {
            this.mainBox.add(this.bottomPane);""",
     """        if (this.startLayout) {
            this.mainBox.add(this.topPane);
        }
        if (sidebarPlacement === SidebarPlacement.TOP && this.applet.settings.showSidebar) {
            this.mainBox.add(this.bottomPane);"""),
    ("        let appsHeight = newHeight - this.bottomPane.height;",
     "        let appsHeight = newHeight - this.bottomPane.height - (this.topPane ? this.topPane.height : 0);"),
    ("        this.bottomPane.destroy();",
     "        this.bottomPane.destroy();\n        if (this.topPane) {\n            this.topPane.destroy();\n        }"),
    ("""    updateMouseTracking() {""",
     """    _startUser() {
        const GLib = imports.gi.GLib;
        const Gio = imports.gi.Gio;
        const Util = imports.misc.util;
        const button = new St.Button({style_class: 'caramos-start-user', reactive: true, can_focus: true,
                                      track_hover: true});
        const box = new St.BoxLayout({});
        const icon = new St.Icon({style_class: 'caramos-start-avatar', icon_size: 28});
        const face = GLib.build_filenamev([GLib.get_home_dir(), '.face']);
        if (GLib.file_test(face, GLib.FileTest.EXISTS)) {
            icon.gicon = new Gio.FileIcon({file: Gio.File.new_for_path(face)});
        } else {
            icon.icon_name = 'avatar-default';
        }
        box.add(icon, {y_fill: false, y_align: St.Align.MIDDLE});
        box.add(new St.Label({text: GLib.get_real_name() || GLib.get_user_name(), style_class: 'caramos-start-name'}),
                {y_fill: false, y_align: St.Align.MIDDLE});
        button.set_child(box);
        button.connect('clicked', () => {
            this.applet.menu.close();
            Util.spawnCommandLine('cinnamon-settings user');
        });
        return button;
    }

    updateMouseTracking() {"""),
    ("""                    !this.applet.settings.showSidebar) {
            //set left padding of searchBox to match right padding""",
     """                    !this.applet.settings.showSidebar || (this.applet.display && this.applet.display.startLayout)) {
            //set left padding of searchBox to match right padding"""),
]
START_APPLET = ("        { key: 'sidebar-placement',         value: 'sidebarPlacement',      cb: refreshDisplay },",
                "        { key: 'sidebar-placement',         value: 'sidebarPlacement',      cb: refreshDisplay },\n"
                "        { key: 'caramos-start-layout',      value: 'caramosStartLayout',    cb: refreshDisplay },")


LP_KEY = "caramos-launchpad"
LP_APPLET = [
    ("const {Display} = require('./display');",
     "const {Display} = require('./display');\nconst {Launchpad} = require('./launchpad');"),
    ("        this.apps = new Apps(this.appSystem);",
     "        this.apps = new Apps(this.appSystem);\n        this.launchpad = new Launchpad(this);"),
    ("""                    if (Main.overview.visible || Main.expo.visible) return;
""",
     """                    if (Main.overview.visible || Main.expo.visible) return;
                    if (this.settings.caramosLaunchpad) {
                        this.launchpad.toggle();
                        return;
                    }
"""),
    ("""    on_applet_clicked() {
""",
     """    on_applet_clicked() {
        if (this.settings.caramosLaunchpad) {
            this.launchpad.toggle();
            return;
        }
"""),
    ("        Main.keybindingManager.removeHotKey('overlay-key-' + this.instance_id);",
     "        Main.keybindingManager.removeHotKey('overlay-key-' + this.instance_id);\n"
     "        if (this.launchpad) {\n            this.launchpad.destroy();\n        }"),
    ("        { key: 'sidebar-placement',         value: 'sidebarPlacement',      cb: refreshDisplay },",
     "        { key: 'sidebar-placement',         value: 'sidebarPlacement',      cb: refreshDisplay },\n"
     "        { key: 'caramos-launchpad',         value: 'caramosLaunchpad',      cb: null },"),
]


WS_KEY = "caramos-winstart"
WS_APPLET = [(a, b.replace("{Launchpad} = require('./launchpad')", "{WinStart} = require('./winstart')")
                  .replace("this.launchpad = new Launchpad(this)", "this.winstart = new WinStart(this)")
                  .replace("this.launchpad", "this.winstart").replace("caramosLaunchpad", "caramosWinstart")
                  .replace("caramos-launchpad", "caramos-winstart"))
             for a, b in LP_APPLET]


LN_KEY = "caramos-launcher"
# The launcher's options (engine.launcher_options), for launcher.js: none for the launcher as it was.
LN_OPTIONS = HOME / ".config/caramos/look/launcher.json"
LN_APPLET = [(a, b.replace("{Launchpad} = require('./launchpad')", "{Launcher} = require('./launcher')")
                  .replace("this.launchpad = new Launchpad(this)", "this.launcher = new Launcher(this)")
                  .replace("this.launchpad", "this.launcher").replace("caramosLaunchpad", "caramosLauncher")
                  .replace("caramos-launchpad", "caramos-launcher"))
             for a, b in LP_APPLET]


# The Windows key stays with the menu while its applet loads again (menukey.js says why).
KEY_KEPT = [
    ("const {Display} = require('./display');",
     "const {Display} = require('./display');\nconst {takeKey, leaveKey} = require('./menukey');"),
    ("""            Main.keybindingManager.addHotKey(
                'overlay-key-' + this.instance_id,
                this.settings.overlayKey,
                () => {
""",
     """            takeKey(
                this,
                () => {
"""),
    ("        Main.keybindingManager.removeHotKey('overlay-key-' + this.instance_id);", "        leaveKey(this);"),
]


def sleep_icon():
    """The moon of "Ngủ" (SLEEP_ICON of launcher.js and winstart.js, ln_sleep_icon of caramos-launcher on Xfce): the icon
    themes have none."""
    STATE.mkdir(parents=True, exist_ok=True)
    copy_in(HERE / "ws-sleep-symbolic.svg", STATE / "ws-sleep-symbolic.svg")


def launcher_options(options, path=None):
    """LN_OPTIONS for launcher.js: the launcher's options not at their default, no file when there are none. The same
    for Launchpad's (LP_OPTIONS) and the Windows 11 Start's (WS_OPTIONS) with path."""
    path = path or LN_OPTIONS
    if options:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(options, sort_keys=True), encoding="utf-8")
    else:
        path.unlink(missing_ok=True)


# Launchpad's and the Windows 11 Start's options (engine.launchpad_options, winstart_options), read at each opening.
LP_OPTIONS = HOME / ".config/caramos/look/launchpad.json"
WS_OPTIONS = HOME / ".config/caramos/look/winstart.json"


def start_copy(start, launchpad, winstart=False, launcher=False):
    """The menu variants the stock Cinnamenu cannot do: the Windows 11 Start (search across the top, user and power
    along the bottom) and the macOS Launchpad (a full-screen app grid, launchpad.js). The look runs a patched copy
    from the user's applet folder (it shadows the system one) behind new switches; the real looks would carry the same
    code in CaramOS's own Cinnamenu. The CaramOS look's launcher (launcher.js) is a bubble over the shelf. Returns
    True when the menu code changed and needs a reload."""
    import shutil
    existed = CMENU_USER.exists()
    if existed:
        remove_tree(CMENU_USER)
    if not (start or launchpad or winstart or launcher):
        return existed
    copy_in(CMENU_SYS, CMENU_USER)
    d = CMENU_USER / "5.8"
    schema_file = d / "settings-schema.json"
    schema = json.loads(schema_file.read_text())

    def add_switch(key, description):
        schema[key] = {"type": "switch", "default": False, "description": description}
        for v in schema.values():
            if isinstance(v, dict) and "sidebar-placement" in v.get("keys", []):
                v["keys"].insert(v["keys"].index("sidebar-placement") + 1, key)

    def patch(name, pairs):
        f = d / name
        t = f.read_text()
        for a, b in pairs:
            assert t.count(a) == 1, (name, a[:60])
            t = t.replace(a, b)
        f.write_text(t)

    if start:
        patch("display.js", START_DISPLAY)
        patch("applet.js", [START_APPLET])
        add_switch(START_KEY, "Windows 11 Start: search on top, user and power at the bottom")
    if launchpad:
        copy_in(HERE / "launchpad.js", d / "launchpad.js")
        patch("applet.js", LP_APPLET)
        add_switch(LP_KEY, "Full-screen app grid (Launchpad)")
    if winstart:
        copy_in(HERE / "winstart.js", d / "winstart.js")
        sleep_icon()
        patch("applet.js", WS_APPLET)
        add_switch(WS_KEY, "Windows 11 Start menu (pinned, recommended, all apps)")
    if launcher:
        copy_in(HERE / "launcher.js", d / "launcher.js")
        copy_in(HERE / "recent.js", d / "recent.js")  # its "Mở gần đây" row
        sleep_icon()
        patch("applet.js", LN_APPLET)
        add_switch(LN_KEY, "CaramOS launcher (recently opened, all apps)")
    copy_in(HERE / "menukey.js", d / "menukey.js")
    patch("applet.js", KEY_KEPT)
    if launchpad or winstart or launcher:
        # Their folders are the classic menu's groups, CaramOS's own first (menugroups.js).
        copy_in(HERE / "menugroups.js", d / "menugroups.js")
        # Their search: the classic Start Menu's (caramos-ota's start_menu_search), with the App Center's apps.
        copy_in(HERE / "caramosSearch.js", d / "caramosSearch.js")
        # and the files of the home folder (owner 20/12)
        copy_in(HERE / "homesearch.js", d / "homesearch.js")
        # the small menu of a right click on an app: its keys, and its entries but for launcher.js, which has its own
        copy_in(HERE / "appmenu.js", d / "appmenu.js")
        # Ctrl and the mouse wheel: bigger and smaller icons
        copy_in(HERE / "iconsize.js", d / "iconsize.js")
    schema_file.write_text(json.dumps(schema, indent=4, ensure_ascii=False))
    return True


CC_SYS = pathlib.Path("/usr/share/cinnamon/applets/caramos-control-center@caramos")
CC_USER = HOME / ".local/share/cinnamon/applets/caramos-control-center@caramos"
CC_APPLET = [
    # Split tiles hand back their two actions, so the Tahoe layout can put them on the badge and the label.
    ("    mainButton.connect('clicked', onToggle);",
     "    const toggleId = mainButton.connect('clicked', onToggle);"),
    ("""        iconSlot: iconSlot.slot,
        normalIconName: iconName,
        enabled: true,
    };
}

function createSimpleTile(""",
     """        iconSlot: iconSlot.slot,
        normalIconName: iconName,
        enabled: true,
        toggleId,
        onToggle,
        onExpand,
    };
}

function createSimpleTile("""),
    ("        this._container = container;\n",
     "        this._container = container;\n        this._caramosTahoe();\n"),
    ("    _buildOverlay() {", r"""    // CaramOS looks: the macOS Tahoe layout. Toggles first, as glass capsules whose round badge switches and
    // whose label opens the details; then one glass module per slider, its name on top; the round buttons last.
    _caramosTahoe() {
        const c = this._container;
        this.menu.actor.add_style_class_name('caramos-cc-tahoe');
        const toEnd = actor => {
            const parent = actor.get_parent();
            if (parent) parent.remove_child(actor);
            c.add_child(actor);
        };
        const endIcon = (row, name) => {
            const icon = new St.Icon({ icon_name: name, icon_type: St.IconType.SYMBOLIC,
                                       style_class: 'caramos-cc-slider-end-icon', y_align: Clutter.ActorAlign.CENTER });
            if (row.detailsButton) row.actor.insert_child_below(icon, row.detailsButton);
            else row.actor.add_child(icon);
        };
        const title = text => new St.Label({ text, style_class: 'caramos-cc-module-title' });
        // Apple: no number beside the slider.
        [this._volumeRow, this._micRow, this._brightnessRow].forEach(row => row.valueLabel.hide());
        endIcon(this._volumeRow, 'audio-volume-high-symbolic');
        endIcon(this._micRow, 'microphone-sensitivity-high-symbolic');
        endIcon(this._brightnessRow, 'display-brightness-symbolic');
        const vi = GLib.get_language_names()[0].startsWith('vi');
        [[this._audioOutputGroup, vi ? 'Âm thanh' : 'Sound'], [this._audioInputGroup, 'Mic']].forEach(([group, text]) => {
            group.add_style_class_name('caramos-cc-module');
            group.insert_child_at_index(title(text), 0);
        });
        // The brightness row hides itself when there is no backlight: its module follows it.
        const brightness = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-module', x_expand: true });
        brightness.add_child(title(vi ? 'Màn hình' : 'Display'));
        this._brightnessRow.actor.get_parent().remove_child(this._brightnessRow.actor);
        brightness.add_child(this._brightnessRow.actor);
        brightness.visible = this._brightnessRow.actor.visible;
        this._brightnessRow.actor.connect('notify::visible', a => { brightness.visible = a.visible; });
        for (const tile of [this._ethernetTile, this._wifiTile, this._vpnTile, this._bluetoothTile, this._powerModeTile]) {
            if (!tile || !tile.toggleId) continue;
            tile.mainButton.disconnect(tile.toggleId);
            tile.mainButton.connect('clicked', tile.onExpand);
            const toggle = new St.Button({ style_class: 'caramos-cc-tile-toggle', reactive: true, can_focus: true,
                                           track_hover: true, y_align: Clutter.ActorAlign.CENTER });
            const row = tile.iconSlot.get_parent();
            row.remove_child(tile.iconSlot);
            toggle.set_child(tile.iconSlot);
            row.insert_child_at_index(toggle, 0);
            toggle.connect('clicked', tile.onToggle);
            tile.button = toggle;
            tile.arrowButton.hide();
        }
        // Tahoe keeps the battery in the menu bar.
        this._batteryPill.visible = false;
        this._batteryPill.connect('notify::visible', a => { if (a.visible) a.visible = false; });
        const spacer = this._header.get_children().find(a => a.constructor === St.Widget && a.x_expand);
        if (spacer) spacer.destroy();
        this._header.x_align = Clutter.ActorAlign.CENTER;
        [this._audioOutputGroup, this._audioInputGroup, brightness, this._ddcGroup, this._header].forEach(toEnd);
    }

    _buildOverlay() {"""),
]


# Quick settings of the CaramOS look (control-center/quick): the status pill shows the time before its icons; the
# popup keeps the Control Center's tile rows first, moves the sliders after them and ends with today's date and the
# lunar date (lunar.js, the lunar block of CaramOS's calendar, as "Hôm nay" has it). Only the Control Center's own
# rows move: one that hides itself (no backlight, no DDC monitor) stays hidden, and the inline panels still open
# under the rows they know.
# Owner (17/12): the taskbar moved from the top edge to the bottom one, and the quick settings lost their look (grey
# text on grey, thin sliders): Cinnamon's PopupMenu.setOrientation sets the popup's classes anew ("menu menu-bottom"),
# which drops caramos-cc-popup and the look's caramos-cc-quick. The copy keeps its caramos-* classes through that.
CC_KEEP_CLASSES = [
    ("        this.menu.actor.add_style_class_name('caramos-cc-popup');\n",
     "        this.menu.actor.add_style_class_name('caramos-cc-popup');\n"
     "        const caramosRestyle = this.menu._updateStyleClassName.bind(this.menu);\n"
     "        this.menu._updateStyleClassName = () => {\n"
     "            const keep = (this.menu.actor.get_style_class_name() || '').split(' ').filter(c => c.startsWith('caramos-'));\n"
     "            caramosRestyle();\n"
     "            keep.forEach(c => this.menu.actor.add_style_class_name(c));\n"
     "        };\n"),
]
CC_QUICK = [
    # The accent picked in the Control Center (owner, 17/12: red picked, the tiles stayed green). Orange gets its class
    # too, so the quick look's style.css knows it from green.
    ("        } else if (key !== 'orange' && key !== 'custom') {\n",
     "        } else if (key !== 'custom') {\n"),
    # A colour of one's own ("Màu khác…"): the applet's stylesheet for it ranks under the theme's quick tiles (St puts
    # a stylesheet an applet loads under the theme's, whatever its selectors), so the tile takes the colour itself.
    ("            `caramos-cc-split-tile${active ? ' caramos-cc-tile-active' : ''}${loading ? ' caramos-cc-loading' : ''}${tile.enabled === false ? ' caramos-cc-disabled' : ''}`\n        );\n",
     "            `caramos-cc-split-tile${active ? ' caramos-cc-tile-active' : ''}${loading ? ' caramos-cc-loading' : ''}${tile.enabled === false ? ' caramos-cc-disabled' : ''}`\n        );\n"
     "        tile.tile.set_style(active && this._customAccentClass ? `background-color: ${this._customAccentColor()};` : null);\n"),
    ("            `caramos-cc-simple-tile${active ? ' caramos-cc-tile-active' : ''}${loading ? ' caramos-cc-loading' : ''}${tile.enabled === false ? ' caramos-cc-disabled' : ''}`\n        );\n",
     "            `caramos-cc-simple-tile${active ? ' caramos-cc-tile-active' : ''}${loading ? ' caramos-cc-loading' : ''}${tile.enabled === false ? ' caramos-cc-disabled' : ''}`\n        );\n"
     "        tile.tile.set_style(active && this._customAccentClass ? `background-color: ${this._customAccentColor()};` : null);\n"),
    # ... and the tiles already on when the menu was built, each time it opens. The sliders' round end too
    # (quick/style.css has it for the Control Center's own colours): inline, the only style that beats the theme.
    ("    _applyAccentClass(actor) {\n",
     "    _caramosPaintTiles() {\n"
     "        if (!this.menu) return;\n"
     "        const color = this._customAccentClass ? this._customAccentColor() : null;\n"
     "        const walk = actor => {\n"
     "            if (actor.has_style_class_name && (actor.has_style_class_name('caramos-cc-split-tile') ||\n"
     "                                               actor.has_style_class_name('caramos-cc-simple-tile'))) {\n"
     "                actor.set_style(color && actor.has_style_class_name('caramos-cc-tile-active') ? `background-color: ${color};` : null);\n"
     "            }\n"
     "            if (actor.has_style_class_name && actor.has_style_class_name('popup-slider-menu-item')) {\n"
     "                actor.set_style(color ? `-slider-handle-radius: 14px; color: ${color}; -slider-active-background-color: ${color};` : null);\n"
     "            }\n"
     "            actor.get_children().forEach(walk);\n"
     "        };\n"
     "        walk(this.menu.actor);\n"
     "    }\n\n"
     "    _applyAccentClass(actor) {\n"
     "        if (!this._caramosPaintId && this.menu) {\n"
     "            this._caramosPaintId = this.menu.connect('open-state-changed', (_m, open) => { if (open) this._caramosPaintTiles(); });\n"
     "        }\n"),
    # The popup stops 8 px from the screen's edge and 8 px above the bar, as in mockups 05 and 06 (the Control
    # Center's own popup sits on the bar, at the edge).
    ("const POPUP_EDGE_MARGIN = 0;\n",
     "// CaramOS Looks: the CaramOS look's quick settings stop 8 px from the screen's edge and above the bar.\n"
     "const POPUP_EDGE_MARGIN = 8;\n"),
    ("        const y = Math.max(y1, Math.min(sourceY - menuHeight, y2 - menuHeight));\n",
     "        const y = Math.max(y1, Math.min(sourceY - menuHeight, y2 - menuHeight) - POPUP_EDGE_MARGIN);\n"),
    # The colour "theo chủ đề" of the CaramOS look's window theme (caramos-light/dark) is its green, not the orange
    # the Control Center gives a theme without a colour in its name: the tile says so ("Xanh lá · theo chủ đề").
    ("    if ((active && active.style.name === 'CaramOS') || /^cinnamon-delight/i.test(gtk)) return 'orange';\n",
     "    // CaramOS Looks: the CaramOS look's window theme is green.\n"
     "    if (/^caramos-(light|dark)$/i.test(gtk)) return 'green';\n"
     "    if ((active && active.style.name === 'CaramOS') || /^cinnamon-delight/i.test(gtk)) return 'orange';\n"),
    ("const Pango = imports.gi.Pango;\n",
     "const Pango = imports.gi.Pango;\nconst CinnamonDesktop = imports.gi.CinnamonDesktop;\n"
     "// CaramOS Looks: the lunar date at the end of the quick settings.\n"
     "const CaramosLunar = (() => { try { return require('./lunar'); } catch (e) { return null; } })();\n"),
    ("        box.add_child(this._panelQuietIcon);\n",
     """        // CaramOS Looks: the status pill, the time before the icons.
        this.actor.add_style_class_name('caramos-pill');
        this._caramosTime = new St.Label({ style_class: 'caramos-cc-panel-time', y_align: Clutter.ActorAlign.CENTER });
        box.add_child(this._caramosTime);
        this._caramosWallClock = new CinnamonDesktop.WallClock();
        this._caramosWallClockId = this._caramosWallClock.connect('notify::clock', () => this._caramosTickTime());
        this._caramosTickTime();
        box.add_child(this._panelQuietIcon);
"""),
    ("    on_applet_removed_from_panel() {\n",
     """    on_applet_removed_from_panel() {
        if (this._caramosWallClockId) {
            this._caramosWallClock.disconnect(this._caramosWallClockId);
            // Kept for good, once a minute: freed while a setting changes, it ends Cinnamon (apply.calendar_can_go).
            (global._caramosClocks = global._caramosClocks || new Set()).add(this._caramosWallClock);
            try { this._caramosWallClock.set_format_string('%H:%M'); } catch (e) {}
            this._caramosWallClockId = 0;
        }
"""),
    ("        this._container = container;\n",
     "        this._container = container;\n        this._caramosQuick();\n"),
    ("    _buildOverlay() {", r"""    _caramosTickTime() {
        if (this._caramosTime) this._caramosTime.text = this._caramosWallClock.get_clock_for_format('%H:%M');
    }

    // CaramOS Looks: the quick settings of the CaramOS look. The tile rows stay first, the sliders go after them,
    // today's date and the lunar date end the popup.
    _caramosQuick() {
        const c = this._container;
        this.menu.actor.add_style_class_name('caramos-cc-quick');
        const toEnd = actor => {
            const parent = actor.get_parent();
            if (parent) parent.remove_child(actor);
            c.add_child(actor);
        };
        [this._audioOutputGroup, this._audioInputGroup, this._brightnessRow.actor, this._ddcGroup].forEach(toEnd);
        const footer = new St.BoxLayout({ vertical: true, style_class: 'caramos-cc-quick-footer', x_expand: true });
        this._caramosDate = new St.Label({ style_class: 'caramos-cc-quick-date' });
        this._caramosLunarDate = new St.Label({ style_class: 'caramos-cc-quick-lunar' });
        footer.add_child(this._caramosDate);
        footer.add_child(this._caramosLunarDate);
        c.add_child(footer);
        if (!this._caramosQuickOpenId)
            this._caramosQuickOpenId = this.menu.connect('open-state-changed', (_menu, open) => {
                if (open) this._caramosQuickDate();
            });
        this._caramosQuickDate();
    }

    _caramosQuickDate() {
        const now = new Date();
        const language = String(GLib.get_language_names()[0]);
        const vi = language.startsWith('vi');
        const today = GLib.DateTime.new_now_local();
        const weekday = today.format('%A');
        this._caramosDate.text = vi ? `${weekday.charAt(0).toUpperCase()}${weekday.slice(1)}, ${now.getDate()} tháng ${now.getMonth() + 1}`
            : today.format('%A, %B %-d');
        const lunar = CaramosLunar && typeof CaramosLunar.caramosLunarText === 'function'
            ? CaramosLunar.caramosLunarText(now, language) : '';
        this._caramosLunarDate.text = lunar;
        this._caramosLunarDate.visible = lunar !== '';
    }

    _buildOverlay() {"""),
]


# "Ô trong bảng" (control-center option tiles): the tiles a look switches off stay out of the popup, whatever the
# Control Center does with them later (the wired network shows itself when a cable comes); a row with no tile left
# goes too. The others keep their rows, so the details still open under the row of their tile.
CC_TILES_MARK = "        this._caramosTiles("
CC_TILES_METHOD = r"""    // CaramOS Looks: the tiles of the Control Center the look leaves out ("Ô trong bảng").
    _caramosTiles(hidden) {
        // The ids of the plugin's Control Center on Xfce (its "tiles"); the last tile is CaramOS Looks' in this
        // applet, where the taskbar's was.
        const tiles = { 'wired': this._ethernetTile, 'wifi': this._wifiTile, 'vpn': this._vpnTile,
                        'bluetooth': this._bluetoothTile, 'dark': this._darkModeTile, 'night-light': this._nightLightTile,
                        'power-mode': this._powerModeTile, 'accent': this._accentTile, 'dnd': this._dndTile,
                        'taskbar': this._lookTile || this._taskbarTile };
        const rows = [this._networkRow, this._connectionsRow, this._displayRow, this._powerRow, this._notificationsRow];
        const fit = row => { row.visible = row.get_children().some(a => a.visible); };
        for (const id of hidden) {
            const tile = tiles[id];
            if (!tile || !tile.actor) continue;
            tile.actor.hide();
            tile.actor.connect('notify::visible', a => { if (a.visible) a.hide(); });
        }
        for (const row of rows) {
            if (!row) continue;
            row.get_children().forEach(a => a.connect('notify::visible', () => fit(row)));
            fit(row);
        }
    }

    _buildOverlay() {"""


# "Khay và trạng thái" (slot status, gap doc 4.1 and 4.2): the icons on the bar, the volume's percentage and how the
# battery shows, a call with the look's choices (engine's "cc-status", only those not as CaramOS has them).
CC_STATUS_MARK = "        this._caramosStatus("
CC_STATUS_METHODS = r"""    // CaramOS Looks: the status icons on the bar ("Khay và trạng thái").
    _caramosStatus(s) {
        this._caramosStatusSet = s;
        const off = actor => {
            actor.hide();
            actor.connect('notify::visible', a => { if (a.visible) a.hide(); });
        };
        // The clock alone in a bar's middle: no second time here, and no empty pill for it (engine "notime").
        if (s.notime && this._caramosTime) off(this._caramosTime);
        const icons = s.icons || ['network', 'volume', 'vpn', 'mic'];
        if (!icons.includes('network')) off(this._panelNetworkIcon);
        if (!icons.includes('volume')) off(this._panelVolumeIcon);
        if (!icons.includes('vpn')) off(this._panelVpnIcon);
        if (!icons.includes('mic')) off(this._panelMicIcon);
        if (s.volume_percent) {
            // The percentage after the volume icon, as the battery's (the plugin's caramos-cc-panel-volume on Xfce).
            this._caramosVolume = new St.Label({ text: '', style_class: 'caramos-cc-panel-volume',
                                                 y_align: Clutter.ActorAlign.CENTER });
            this._panelVolumeIcon.get_parent().insert_child_above(this._caramosVolume, this._panelVolumeIcon);
        }
        if (s.battery_charging === 'bolt' || s.battery_charging === 'green_bolt') {
            // A small bolt after the number while charging, as on macOS; the battery icon then has none.
            this._caramosBolt = new St.Icon({ icon_name: 'caramos-cc-bolt-symbolic', style_class: 'caramos-cc-panel-bolt',
                                              y_align: Clutter.ActorAlign.CENTER });
            this._caramosBolt.hide();
            this._panelBattery.add_child(this._caramosBolt);
        }
        if (s.chunks) this._caramosChunks(s.chunks);
        this._caramosVertical();
    }

    // CaramOS Looks: on a bar down the side of the screen the panel icons stand one under another (the time, the
    // status icons, the battery over its number), inside the bar's width: in a row they were wider than the bar and
    // stood over the window beside it (owner's machine, 18/12). In a row again when the bar goes back to an edge.
    _caramosVertical() {
        const box = this._panelBattery && this._panelBattery.get_parent();
        if (!box) return;
        const vertical = this._orientation === St.Side.LEFT || this._orientation === St.Side.RIGHT;
        box.vertical = vertical;
        this._panelBattery.vertical = vertical;
        box.get_children().forEach(c => {
            if (c.has_style_class_name && c.has_style_class_name('caramos-cc-chunk-box')) c.vertical = vertical;
        });
        if (vertical) box.add_style_class_name('caramos-cc-vertical');
        else box.remove_style_class_name('caramos-cc-vertical');
    }

    on_orientation_changed(orientation) {
        if (super.on_orientation_changed) super.on_orientation_changed(orientation);
        this._caramosVertical();
    }

    // CaramOS Looks: "Góc phải tách thành viên" (right_split): the status button as pills, the look's CSS paints
    // .caramos-cc-chunk. "groups": the time, the status icons, the battery; "each": every icon. Clicking any opens
    // the same panel (the chunks only track the pointer for their own :hover). No signal on the icons: a handler
    // that touched them while the applet was destroyed crashed Cinnamon in cjs's toggle queue (seen on the VM).
    _caramosChunks(mode) {
        const box = this._panelBattery.get_parent();
        const chunk = (actor, name) => {
            actor.add_style_class_name('caramos-cc-chunk');
            actor.add_style_class_name(`caramos-cc-chunk-${name}`);
            actor.reactive = true;
            actor.track_hover = true;
        };
        const wrap = (actors, name) => {
            const w = new St.BoxLayout({ vertical: false, style_class: 'caramos-cc-chunk-box' });
            box.insert_child_below(w, actors[0]);
            for (const a of actors) {
                box.remove_child(a);
                w.add_child(a);
            }
            chunk(w, name);
            return w;
        };
        // a box: the pill takes the bar's height
        if (this._caramosTime && this._caramosTime.visible) wrap([this._caramosTime], 'time');
        const volume = [this._panelVolumeIcon, ...(this._caramosVolume ? [this._caramosVolume] : [])];
        if (mode === 'each') {
            chunk(this._panelQuietIcon, 'quiet');
            chunk(this._panelNetworkIcon, 'network');
            chunk(this._panelVpnIcon, 'vpn');
            chunk(this._panelMicIcon, 'mic');
            wrap(volume, 'volume');
        } else {
            wrap([this._panelQuietIcon, this._panelNetworkIcon, this._panelVpnIcon, this._panelMicIcon, ...volume],
                 'status');
        }
        chunk(this._panelBattery, 'battery');
    }

    // CaramOS Looks: the battery as the look has it (number, colour, bolt), after the Control Center drew it.
    _caramosBattery(battery) {
        const s = this._caramosStatusSet;
        const at = s.battery_low_at || 20;
        const percent = battery.percent, charging = battery.charging;
        const number = s.battery_percent || 'always';
        this._panelBatteryLabel.visible = number === 'always' || number === 'only'
            || (number === 'low' && (percent < at || charging));
        this._panelBatteryIcon.visible = number !== 'only';
        const how = s.battery_charging || 'icon';
        const bolt = charging && (how === 'bolt' || how === 'green_bolt');
        if (bolt) this._panelBatteryIcon.set_gicon(Gio.icon_new_for_string(battery.icon.replace('-charging', '')));
        if (this._caramosBolt) this._caramosBolt.visible = bolt;
        const box = this._panelBattery;
        ['caramos-cc-battery-charging', 'caramos-cc-battery-bolt', 'caramos-cc-battery-low',
         'caramos-cc-battery-critical'].forEach(c => box.remove_style_class_name(c));
        if (charging && (how === 'green' || how === 'green_bolt')) box.add_style_class_name('caramos-cc-battery-charging');
        if (bolt) box.add_style_class_name('caramos-cc-battery-bolt');
        const low = s.battery_low || 'none';
        if (low !== 'none' && !charging && percent < at)
            box.add_style_class_name(low === 'red' && percent < at / 2 ? 'caramos-cc-battery-critical' : 'caramos-cc-battery-low');
    }

    _buildMenu() {"""
CC_STATUS_PATCHES = [
    ("                percentText: `${percent}%`,\n",
     "                percent, charging,  // CaramOS Looks: for _caramosBattery\n"
     "                percentText: `${percent}%`,\n"),
    ("            this._panelBattery.show();\n",
     "            this._panelBattery.show();\n"
     "            if (this._caramosStatusSet) this._caramosBattery(battery);\n"),
    ("        this._panelVolumeIcon.set_icon_name(this._volumeIconName(volume, output && output.is_muted));\n",
     "        this._panelVolumeIcon.set_icon_name(this._volumeIconName(volume, output && output.is_muted));\n"
     "        if (this._caramosVolume) this._caramosVolume.text = `${volume}%`;  // CaramOS Looks: 0 while muted\n"),
    ("    _buildMenu() {", CC_STATUS_METHODS),
]
# The colours of the battery: green while charging, CaramOS orange when low, red when nearly empty (gap doc 4.2), on
# the bar's light and dark alike. The Control Center's copy adds them to its stylesheet (the module's xfce.css on Xfce).
CC_STATUS_CSS = """
/* CaramOS Looks: "Khay và trạng thái" */
.caramos-cc-panel-volume {
  font-weight: normal;  /* owner 19/12: the tray's words regular in every look */
  font-size: 0.86em;
  line-height: 22px;
}
.caramos-cc-panel-bolt {
  icon-size: 10px;
}
/* A bar down the side: the time and the numbers centred under their icons. */
.caramos-cc-vertical .caramos-cc-panel-time,
.caramos-cc-vertical .caramos-cc-panel-battery,
.caramos-cc-vertical .caramos-cc-panel-volume {
  text-align: center;
}
.caramos-cc-panel-battery-box.caramos-cc-battery-charging .caramos-cc-panel-icon,
.caramos-cc-panel-battery-box.caramos-cc-battery-charging .caramos-cc-panel-battery,
.caramos-cc-panel-battery-box.caramos-cc-battery-charging .caramos-cc-panel-bolt {
  color: #3a9c5b;
}
.caramos-cc-panel-battery-box.caramos-cc-battery-low .caramos-cc-panel-icon,
.caramos-cc-panel-battery-box.caramos-cc-battery-low .caramos-cc-panel-battery {
  color: #e8930c;
}
.caramos-cc-panel-battery-box.caramos-cc-battery-critical .caramos-cc-panel-icon,
.caramos-cc-panel-battery-box.caramos-cc-battery-critical .caramos-cc-panel-battery {
  color: #e5484d;
}
"""
CC_BOLT = HERE / "cc-status" / "caramos-cc-bolt-symbolic.svg"  # the plugin's own on Xfce (xfce4-caramos-plugin)
CC_BOLT_USER = HOME / ".local/share/icons/hicolor/scalable/status/caramos-cc-bolt-symbolic.svg"


def cc_status(path):
    """The look's status choices in the Control Center's copy at `path` (cc_copy's `status`), {} for none."""
    t = (path / "applet.js").read_text()
    if CC_STATUS_MARK not in t:
        return {}
    start = t.index(CC_STATUS_MARK) + len(CC_STATUS_MARK)
    return json.loads(t[start:t.index(");\n", start)])


# The Windows look's Control Center (control-center/win11): its style.css keys on the blue accent's class, which the
# Control Center gives "theo chủ đề" only to a window theme with a colour word in its name. The look's theme
# (caramos-fluent-*) has none: round 3 (20/12) found the Windows look's Control Center orange and in none of the
# look's shapes on Cinnamon (Xfce's plugin had it blue). The copy names the look's theme blue, as Windows 11's.
CC_WIN11_MARK = "    // CaramOS Looks: the Windows look's window theme is blue.\n"
CC_WIN11 = [
    ("    if ((active && active.style.name === 'CaramOS') || /^cinnamon-delight/i.test(gtk)) return 'orange';\n",
     CC_WIN11_MARK + "    if (/^caramos-fluent-/i.test(gtk)) return 'blue';\n"
     "    if ((active && active.style.name === 'CaramOS') || /^cinnamon-delight/i.test(gtk)) return 'orange';\n"),
]


def cc_kind(path):
    """The kind of Control Center copy at `path` ("tahoe", "quick", "win11", or None for a copy that only leaves tiles
    out), from what its patch wrote."""
    t = (path / "applet.js").read_text()
    return "quick" if "this._caramosQuick();" in t else "tahoe" if "this._caramosTahoe();" in t else \
        "win11" if CC_WIN11_MARK in t else None


def cc_tiles(path):
    """The tiles the Control Center's copy at `path` leaves out (cc_copy's `hidden`)."""
    t = (path / "applet.js").read_text()
    if CC_TILES_MARK not in t:
        return []
    start = t.index(CC_TILES_MARK) + len(CC_TILES_MARK)
    return json.loads(t[start:t.index(");\n", start)])


def cc_copy(kind, hidden=(), status=None):
    """A patched copy of CaramOS's Control Center in the user's applet folder (it shadows the system one): "tahoe"
    (macOS Tahoe; True, from older callers, means it too), its stylesheet followed by the Tahoe rules, or "quick"
    (the CaramOS look's quick settings, its rules in the look's CSS); None: no copy, unless `hidden` names tiles
    to leave out ("Ô trong bảng") or `status` has choices for the status icons ("Khay và trạng thái"). Returns True
    when the applet changed and needs a reload."""
    existed = CC_USER.exists()
    if existed:
        remove_tree(CC_USER)
    if not kind and not hidden and not status:
        return existed
    kind = "tahoe" if kind is True else kind
    copy_in(CC_SYS, CC_USER)
    f = CC_USER / "applet.js"
    t = f.read_text()
    patches = CC_KEEP_CLASSES + (CC_QUICK if kind == "quick" else CC_APPLET if kind == "tahoe" else
                                 CC_WIN11 if kind == "win11" else [])
    if hidden:
        call = CC_TILES_MARK + json.dumps(list(hidden)) + ");\n"
        patches = patches + [("        this._container = container;\n", "        this._container = container;\n" + call),
                             ("    _buildOverlay() {", CC_TILES_METHOD)]
    if status:
        call = CC_STATUS_MARK + json.dumps(status, ensure_ascii=False, sort_keys=True) + ");\n"
        patches = patches + CC_STATUS_PATCHES + [("        this.actor.add_child(box);\n",
                                                  "        this.actor.add_child(box);\n" + call)]
        if status.get("battery_charging") in ("bolt", "green_bolt"):
            CC_BOLT_USER.parent.mkdir(parents=True, exist_ok=True)
            CC_BOLT_USER.write_bytes(CC_BOLT.read_bytes())
    for a, b in patches:
        if (a, b) in CC_KEEP_CLASSES and a not in t:
            continue  # a Control Center from before its popup had the class: nothing to keep
        assert t.count(a) == 1, ("cc", a[:60])
        t = t.replace(a, b)
    f.write_text(t)
    if status:
        css = CC_USER / "stylesheet.css"
        css.write_text(css.read_text() + CC_STATUS_CSS)
    if kind not in ("quick", "tahoe"):
        return True
    if kind == "quick":
        lunar = CAL_JS.read_text()
        start = lunar.index("// CARAMOS_LUNAR_START")
        (CC_USER / "lunar.js").write_text(lunar[start:lunar.index("// CARAMOS_LUNAR_END", start)])
        return True
    src = HERE / "cc-tahoe"
    copy_in(src / "glass", CC_USER / "glass")
    css = CC_USER / "stylesheet.css"
    # St resolves url("glass/…") from the applets folder, not this applet's (the "@" in its name?): absolute paths.
    tahoe = (src / "tahoe.css").read_text().replace('url("glass/', f'url("file://{CC_USER}/glass/')
    css.write_text(css.read_text() + "\n" + tahoe)
    return True


TODAY_USER = HOME / ".local/share/cinnamon/applets/caramos-today@caramos"
CAL_JS = pathlib.Path("/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js")


CAL_USER = HOME / ".local/share/cinnamon/applets/calendar@cinnamon.org"
# The date pill of the new look (clock "date-lunar"): CaramOS's lunar calendar, its applet a pill (.caramos-pill, the
# shelf's CSS) that shows the date and the lunar day after it, lighter; mùng 1 and rằm in orange there and in the
# month grid. It needs CaramOS's lunar block (calendar.js, CARAMOS_LUNAR_START): without it no copy, the stock clock.
# The words of the clock, then the lunar day after them; %s is the label they stand in: CAL_LABELS says which one the
# installed Cinnamon has, by the line that writes it.
CAL_LUNAR = """        // CaramOS Looks: the date pill, "15/12" and the lunar day after it, lighter ("7/11 âm"), mùng 1 and rằm in
        // orange.
        if (typeof Calendar.caramosLunar === 'function') {
            let now = new Date();
            let l = Calendar.caramosLunar(now.getDate(), now.getMonth() + 1, now.getFullYear());
            let vi = String(GLib.get_language_names()[0]).startsWith('vi');
            let mark = (l.day === 1 || l.day === 15) ? 'foreground="#e8930c"' : 'alpha="62%%"';
            // On a bar down the side the lunar day goes under the date, without "âm": in one line it was wider than
            // the bar, cut at both ends ("8/12 10/1…", owner's machine, 18/12).
            let vertical = this.orientation == St.Side.LEFT || this.orientation == St.Side.RIGHT;
            let markup = `${GLib.markup_escape_text(label_string, -1)}${vertical ? '\\n' : '  '}<span ${mark}>${l.day}/${l.month}${vi && !vertical ? ' âm' : ''}</span>`;
            // Twice: the first, right after set_applet_label changed the words, draws them without the span's alpha
            // or colour (Cinnamon 6.6, VM 20/12: the lunar date as dark as the date every minute, mùng 1 and rằm not
            // orange); the same markup again keeps them.
            %s.clutter_text.set_markup(markup);
            %s.clutter_text.set_markup(markup);
        }
"""
CAL_LABELS = [
    ("        this.set_applet_label(label_string);\n", "this._applet_label"),    # up to Cinnamon 6.6
    ("            this._clockLabel.set_text(label_string);\n", "this._clockLabel"),  # Cinnamon 6.8: a label of its own
]
CAL_APPLET = [
    ("        this.setAllowedLayout(Applet.AllowedLayout.BOTH);\n",
     "        this.setAllowedLayout(Applet.AllowedLayout.BOTH);\n"
     "        this.actor.add_style_class_name('caramos-pill');  // CaramOS Looks: the date pill\n"),
    ("        this._calendar.setDate(new Date(), true);\n",
     """        // CaramOS Looks: the month grid is drawn again only when the day changed since it was drawn (or another day
        // is selected): drawing its 42 days with their lunar dates holds Cinnamon for about 100 ms on a 2016 laptop.
        let today = new Date().toDateString();
        this._calendar.setDate(new Date(), this._caramosGridDay !== today);
        this._caramosGridDay = today;
"""),
    ("        this.events_manager.start_events();\n        this._resetCalendar();\n",
     """        this.events_manager.start_events();
        this._resetCalendar();
        // CaramOS Looks: the first opening after the applet loads (at login, at every change of look) held Cinnamon
        // 150 to 220 ms on a 2016 laptop, later ones 30 to 60: Cinnamon maps the popup's 300 widgets for the first
        // time and styles them all again for its size limit (setMaxHeight) and for :focus. Shown once, fully
        // transparent, and hidden again in the same turn of the main loop while Cinnamon is idle: nothing is painted
        // in between. Below the bar first, where opening puts it: as the last actor of Main.uiGroup it has
        // :last-child, and the next popup added there would take that away and have the whole popup styled again.
        // Again after a new theme or a new class on Main.uiGroup (the look's), which style every closed popup again.
        if (!this._caramosWarm) {
            this._caramosWarm = () => {
                if (this._caramosWarmId) return;
                this._caramosWarmId = GLib.idle_add(GLib.PRIORITY_LOW, () => {
                    this._caramosWarmId = 0;
                    let actor = this.menu.actor;
                    if (this.menu.isOpen || actor.visible || !actor.get_stage()) return GLib.SOURCE_REMOVE;
                    let opacity = actor.opacity;
                    try {
                        let panel = this.menu.getPanel();
                        if (panel && panel.get_parent() === Main.uiGroup) Main.uiGroup.set_child_below_sibling(actor, panel);
                        this.menu.setMaxHeight();
                        actor.opacity = 0;
                        actor.show();
                        actor.add_style_pseudo_class('focus');
                        actor.remove_style_pseudo_class('focus');
                        actor.get_preferred_size();
                    } catch (e) {
                        global.logError(e);
                    }
                    actor.hide();
                    actor.opacity = opacity;
                    return GLib.SOURCE_REMOVE;
                });
            };
            let context = St.ThemeContext.get_for_stage(global.stage);
            this._caramosWarmSignals = [[context, context.connect('changed', this._caramosWarm)],
                [Main.uiGroup, Main.uiGroup.connect('notify::style-class', this._caramosWarm)]];
        }
        this._caramosWarm();
"""),
    ('        Main.keybindingManager.removeXletHotKey(this, "calendar-open");\n',
     """        Main.keybindingManager.removeXletHotKey(this, "calendar-open");
        // CaramOS Looks: the popup's warm-up (on_applet_added_to_panel)
        if (this._caramosWarmId) GLib.source_remove(this._caramosWarmId);
        this._caramosWarmId = 0;
        (this._caramosWarmSignals || []).forEach(([object, id]) => object.disconnect(id));
        this._caramosWarmSignals = null;
        this._caramosWarm = null;
"""),
]
# Red from caramos-ota up to 1.5.4.12; orange since its migration 20261220120000_lunar_mark_orange (owner 20/12).
CAL_CALENDAR = [("' color: #d1493f;'", "' color: #e8930c;'")]


def cal_copy(on):
    """The date pill: a patched copy of CaramOS's calendar applet in the user's applet folder (it shadows the system
    one). Returns True when an applet that was running from there changed."""
    existed = CAL_USER.exists()
    if existed:
        remove_tree(CAL_USER)
    if not on:
        return existed
    src = CAL_JS.parent
    texts = {name: (src / name).read_text() for name in ("applet.js", "calendar.js")}
    label = [(a, a + CAL_LUNAR % (name, name)) for a, name in CAL_LABELS if texts["applet.js"].count(a) == 1]
    applet = CAL_APPLET + label
    fits = "// CARAMOS_LUNAR_START" in texts["calendar.js"] and len(label) == 1 and \
        all(texts["applet.js"].count(a) == 1 for a, _ in CAL_APPLET) and \
        all(texts["calendar.js"].count(a) == 1 or texts["calendar.js"].count(b) == 1 for a, b in CAL_CALENDAR)
    if not fits:
        return existed
    copy_in(src, CAL_USER)
    for name, patches in (("applet.js", applet), ("calendar.js", CAL_CALENDAR)):
        t = texts[name]
        for a, b in patches:
            t = t.replace(a, b)
        (CAL_USER / name).write_text(t)
    return existed


NOTIF_JS = pathlib.Path("/usr/share/cinnamon/applets/notifications@cinnamon.org/applet.js")
NOTIF_USER = HOME / ".local/share/cinnamon/applets/notifications@cinnamon.org"
# "Thông báo mới trên thanh" (status notify_count) other than the bell with its count: a patched copy of Cinnamon's notifications
# applet. "pill": the words "3 thông báo mới" in a pill instead of the bell and the count; "bell": the bell alone.
# The choice and the words (in the desktop's language, engine.notify_choice) sit in the copy as NOTIF_MARK's line.
NOTIF_MARK = "const CARAMOS_NOTIFY = "
NOTIF_PATCHES = [
    ('const PANEL_EDIT_MODE_KEY = "panel-edit-mode";\n',
     'const PANEL_EDIT_MODE_KEY = "panel-edit-mode";\n' + NOTIF_MARK + "{};\n"),
    ("            this.menu_label.label.set_text(stringify(count));\n",
     "            this._caramosNotify(count);  // CaramOS Looks: notify_count\n"
     "            this.menu_label.label.set_text(stringify(count));\n"),
    ("    _clear_all() {",
     """    // CaramOS Looks: notify_count: "pill" shows the words in a pill (.caramos-notify-pill, stylesheet.css) instead of
    // the bell and the count; "bell" the bell alone.
    _caramosNotify(count) {
        const pill = CARAMOS_NOTIFY.mode === 'pill' && count > 0;
        if (pill) {
            this.actor.add_style_class_name('caramos-notify-pill');
            this.set_applet_label(CARAMOS_NOTIFY.words.replace('%d', String(count)));
            this._applet_icon_box.hide();
            return;
        }
        this.actor.remove_style_class_name('caramos-notify-pill');
        this._applet_icon_box.show();
        if (CARAMOS_NOTIFY.mode === 'bell')
            this.set_applet_label('');
    }

    _clear_all() {"""),
]
NOTIF_CSS = """/* CaramOS Looks: notify_count "pill", the count in words in a pill; #panel outweighs the look's bar rules. */
#panel .applet-box.caramos-notify-pill {
  margin: 6px 2px;
  padding: 0 10px;
  border-radius: 999px;
  background-color: rgba(58, 156, 91, 0.18);
}

#panel .applet-box.caramos-notify-pill:hover,
#panel .applet-box.caramos-notify-pill:checked {
  background-color: rgba(58, 156, 91, 0.28);
}

#panel .applet-box.caramos-notify-pill .applet-label {
  font-weight: 600;
}
"""


def notif_copy(choice):
    """"Thông báo mới trên thanh": a patched copy of Cinnamon's notifications applet in the user's applet folder (it shadows the
    system one) for choice {"mode": "pill" or "bell", "words": "%d …"}; None: no copy, the bell with its count.
    Returns True when an applet that was running from there changed."""
    existed = NOTIF_USER.exists()
    if existed:
        remove_tree(NOTIF_USER)
    if not choice:
        return existed
    text = NOTIF_JS.read_text()
    if not all(text.count(a) == 1 for a, _ in NOTIF_PATCHES):
        return existed
    copy_in(NOTIF_JS.parent, NOTIF_USER)
    for a, b in NOTIF_PATCHES:
        text = text.replace(a, b)
    text = text.replace(NOTIF_MARK + "{};", NOTIF_MARK + json.dumps(choice, ensure_ascii=False, sort_keys=True) + ";")
    (NOTIF_USER / "applet.js").write_text(text)
    css = NOTIF_USER / "stylesheet.css"
    css.write_text((css.read_text() + "\n" if css.exists() else "") + NOTIF_CSS)
    return existed


def notif_choice(path):
    """The choice a copy of the notifications applet was made with (notif_copy), None when it holds none."""
    for line in (path / "applet.js").read_text().splitlines():
        if line.startswith(NOTIF_MARK):
            return json.loads(line[len(NOTIF_MARK):].rstrip(";")) or None
    return None


TODAY_OPTIONS = HOME / ".config/caramos/look/today.json"


def today_options(options):
    """TODAY_OPTIONS for the "Hôm nay" applet ("Ngày âm lịch", "Thứ"): those not at their default, no file when there
    are none. The applet reads it when it starts (apply() reloads it)."""
    if options:
        TODAY_OPTIONS.parent.mkdir(parents=True, exist_ok=True)
        TODAY_OPTIONS.write_text(json.dumps(options, sort_keys=True), encoding="utf-8")
    else:
        TODAY_OPTIONS.unlink(missing_ok=True)


def today_copy(on):
    """"Hôm nay" (Windows taskbar, left end): the look's own applet, with the lunar block of CaramOS's calendar applet
    copied in as lunar.js. Returns True when an applet that was running changed."""
    import shutil
    existed = TODAY_USER.exists()
    if existed:
        remove_tree(TODAY_USER)
    if not on:
        return existed
    copy_in(HERE / "caramos-today", TODAY_USER)
    t = CAL_JS.read_text()
    start = t.index("// CARAMOS_LUNAR_START")
    end = t.index("// CARAMOS_LUNAR_END", start)
    (TODAY_USER / "lunar.js").write_text(t[start:end])
    return existed


# The names of the look's own applets and extension, where Cinnamon shows them: the Applets and Extensions lists in
# System Settings, and "Remove 'Today'" in the panel's menu. metadata.json holds them in English; Cinnamon finds the
# Vietnamese in a catalog named after the applet, in ~/.local/share/locale (the panel looks nowhere else).
XLET_NAMES = HERE / "xlet-names.json"
LOCALE = HOME / ".local/share/locale"


def mo_bytes(catalog):
    """A gettext catalog (.mo) of {msgid: msgstr}, with the header that says UTF-8."""
    import struct
    entries = {"": "Content-Type: text/plain; charset=UTF-8\n", **catalog}
    keys = sorted(entries, key=lambda k: k.encode())  # gettext searches the msgids in byte order
    ids = [k.encode() for k in keys]
    strs = [entries[k].encode() for k in keys]
    head = 7 * 4
    id_table, str_table = head, head + 8 * len(keys)
    data_start = head + 16 * len(keys)
    table, blob = [], b""
    for chunk in (ids, strs):
        for s in chunk:
            table += [len(s), data_start + len(blob)]
            blob += s + b"\0"
    return (struct.pack("<7I", 0x950412DE, 0, len(keys), id_table, str_table, 0, 0)
            + struct.pack(f"<{len(table)}I", *table) + blob)


def xlet_names():
    """Writes the Vietnamese catalogs of the look's applets and extension where Cinnamon reads them, when they
    changed. An English name is no reason to stop a look: errors are ignored."""
    try:
        names = json.loads(XLET_NAMES.read_text(encoding="utf-8"))
        for uuid, fields in names.items():
            data = mo_bytes({f["en"]: f["vi"] for f in fields.values()})
            mo = LOCALE / "vi" / "LC_MESSAGES" / f"{uuid}.mo"
            if mo.is_file() and not mo.is_symlink() and mo.read_bytes() == data:
                continue
            mo.parent.mkdir(parents=True, exist_ok=True)
            if mo.is_symlink() or mo.exists():
                mo.unlink()
            mo.write_bytes(data)
    except (OSError, ValueError, KeyError):
        pass


WALLS = "Hình nền giao diện"
BG_FOLDERS = HOME / ".config/cinnamon/backgrounds/user-folders.lst"


def wallpapers():
    """Where the looks' wallpapers are: the account's own download, or the copy for every account."""
    return WALLPAPERS if (WALLPAPERS / WALLS).is_dir() or not (SYSTEM_WALLPAPERS / WALLS).is_dir() else SYSTEM_WALLPAPERS


def pictures():
    """The account's Pictures folder ("Ảnh" in Vietnamese, "Pictures" in English), from XDG_PICTURES_DIR: what
    Backgrounds lists before user-folders.lst exists."""
    try:
        for line in (HOME / ".config/user-dirs.dirs").read_text(encoding="utf-8").splitlines():
            if line.startswith("XDG_PICTURES_DIR="):
                return pathlib.Path(line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(HOME)))
    except OSError:
        pass
    return HOME / "Ảnh"


def walls_folder(on):
    """List (or unlist) the looks' wallpaper folder in System Settings > Backgrounds, next to the user's own,
    once it has been downloaded."""
    folder = str(wallpapers() / WALLS)
    lines = BG_FOLDERS.read_text().splitlines() if BG_FOLDERS.exists() else [str(pictures())]
    # The look's own folder holds only small copies now: it was the one listed (from STATE, where the look was
    # tried) before the wallpapers came from the release.
    lines = [line for line in lines if line not in (folder, str(HERE / WALLS), str(STATE / WALLS),
                                                    str(WALLPAPERS / WALLS), str(SYSTEM_WALLPAPERS / WALLS))]
    lines += [folder] if on and (wallpapers() / WALLS).is_dir() else []
    BG_FOLDERS.parent.mkdir(parents=True, exist_ok=True)
    BG_FOLDERS.write_text("\n".join(lines) + "\n")


# How long a call to Cinnamon may wait. Cinnamon can stop answering for a while right after a theme change: on
# CaramOS up to fcitx5 5.1.7-1build3+caramos1, fcitx5 kept the X server grabbed until a D-Bus call of Lotus timed
# out, 25 s. A look must not stop half applied for that.
CINNAMON_TIMEOUT_MS = 60000


def cinnamon_call(method, sig, args):
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    return bus.call_sync("org.Cinnamon", "/org/Cinnamon", "org.Cinnamon", method, GLib.Variant(sig, args),
                         None, Gio.DBusCallFlags.NONE, CINNAMON_TIMEOUT_MS, None)


def dbus(method, sig, args):
    if LIVE:
        if method == "ReloadXlet" and args[0] in (CAL[0], CC_USER.name):
            calendar_can_go()
        cinnamon_call(method, sig, args)


def cinnamon_eval(js):
    ok, out = cinnamon_call("Eval", "(s)", (js,)).unpack()
    if not ok:
        raise RuntimeError(out)
    return json.loads(out) if out else None


# Cinnamon 6.8 loads an applet through `imports[uuid]`, and that keeps the folder it found first. A look moves applets
# between the package's copy and one in the user's folder, so the applet was looked for in the folder it had left
# ("No JS module 'applet' found in search path"): a change of look ended without a clock, or without a taskbar. Before
# each load the importer is pointed at the folder of today (forgetting it does not do: `delete` and clearCache leave it).
# Once per start of Cinnamon; up to 6.6 there is no such function.
FRESH_IMPORTS = """
(function() {
    const ext = imports.ui.extension;
    if (!ext.installXletImporter || ext.caramosFreshImports) return false;
    const point = (importer, dir) => {
        if (importer.searchPath[0] === dir.get_path()) return;
        importer.searchPath = [dir.get_path()];
        Object.getOwnPropertyNames(importer).filter(name => !/^(__.*|searchPath|toString|clearCache)$/.test(name))
            .forEach(name => importer.clearCache(name));
    };
    const install = ext.installXletImporter;
    ext.installXletImporter = function(xlet) {
        const top = /^[0-9]/.test(xlet.dir.get_basename()) ? xlet.dir.get_parent() : xlet.dir;
        if (Object.getOwnPropertyNames(imports).includes(top.get_basename())) point(imports[top.get_basename()], top);
        install(xlet);
        point(xlet.imports, xlet.dir);
    };
    ext.caramosFreshImports = true;
    return true;
})()"""


def fresh_imports():
    """Before the applets of a look load; not a reason to stop the look when Cinnamon refuses it."""
    if not LIVE:
        return
    from gi.repository import GLib
    try:
        cinnamon_eval(FRESH_IMPORTS)
    except (GLib.Error, RuntimeError, ValueError) as e:
        trace(f"fresh imports: {e}")


def calendar_can_go():
    """Before Cinnamon puts its calendar applet away: finish the applet's UPowerGlib.Client. The applet makes it with
    `new`, which leaves it without its connection to UPower, and libupower-glib 1.90 reads that when the client is
    freed: once the Calendar app had been opened, every change of look crashed Cinnamon (CaramOS 1.6.0, VM 24/12).
    Once per client, and never one made whole already (an applet with Client.new()): a second init() makes a second
    connection and loses the first, which outlives the client, and the next word from UPower (the charger pulled out,
    the lid) crashed Cinnamon then. An init() that fails is enough too.
    Its clock is kept for good (global._caramosClocks): cinnamon-desktop's WallClock (6.6.2) does not leave its settings
    when it is freed, and a change of org.cinnamon.desktop.interface on its way to it then, as the theme's right after
    the bars, ended Cinnamon in update_clock (1.7.0.1, VM 25/12). A kept clock still wakes up, once a second when the
    clock shows seconds: once its applet is gone it is set to a format without seconds, once a minute. The clock of the
    CaramOS look's quick settings is kept here too: at the first change after an update the applet that runs is still the
    old copy (CC_QUICK of 1.7.0), which lets its clock go. Whatever happens to the clocks, the client gets its init()."""
    if not LIVE:
        return
    try:
        cinnamon_eval("const all = uuid => imports.ui.appletManager.getRunningInstancesForUuid(uuid),"
                      f" running = all({json.dumps(CAL[0])});"
                      " try { const kept = global._caramosClocks = global._caramosClocks || new Set(),"
                      " on = new Set([...running.map(a => a.clock),"
                      f" ...all({json.dumps(CC_USER.name)}).map(a => a._caramosWallClock)].filter(c => c));"
                      " kept.forEach(k => { if (!on.has(k) && k.format_string !== '%H:%M')"
                      " try { k.set_format_string('%H:%M'); } catch (e) {} });"
                      " on.forEach(c => kept.add(c)); } catch (e) {}"
                      " running.forEach(a => {"
                      " let c = a._upClient; if (!c || c._caramosWhole) return; c._caramosWhole = true;"
                      " if (!String(a.constructor).includes('new UPowerGlib.Client(')) return;"
                      " try { c.init(null); } catch (e) {} }); 1")
    except Exception as e:  # no Cinnamon, or it is starting again: the change goes on as before
        trace(f"calendar_can_go: {e}")


SHADOW_CLASSES = ["normal", "dialog", "modal_dialog"]


def tray_shows(wm_class):
    """Whether Cinnamon's tray has an icon of that program (an XEmbed tray icon)."""
    js = ("let found = false; (function walk(n) { if (n.constructor.name.indexOf('TrayIcon') >= 0 && "
          f"n.wm_class === {json.dumps(wm_class)}) found = true; n.get_children().forEach(walk); }})(global.stage); found;")
    return cinnamon_eval(js) is True


def srgb_to_linear(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb):
    r, g, b = (srgb_to_linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def tray_text_colour():
    """The text colour of the bar the tray sits in (#rrggbb): the other tray icons are drawn in it. None without a tray,
    or before the desktop starts."""
    if not LIVE:
        return None
    js = ("let a = imports.ui.appletManager.getRunningInstancesForUuid('systray@cinnamon.org');"
          " a.length ? a[0].actor.get_theme_node().get_foreground_color().to_string().slice(0, 7) : ''")
    return cinnamon_eval(js) or None


LOTUS_CONF = HOME / ".config/fcitx5/conf/lotus.conf"
LOTUS_DRAWN_WITH = ("org.cinnamon.desktop.interface icon-theme", "org.x.apps.portal color-scheme")
LOTUS_LIB = "/usr/lib/*/fcitx5/liblotus.so"
LOTUS_ICONS = re.compile(r'^IconTheme=.*$', re.M)


def lotus_icons():
    """Lotus's "Icon Color" (IconTheme in its settings): Auto follows the light or dark mode, Light is the black V,
    Dark the white V."""
    m = LOTUS_ICONS.search(LOTUS_CONF.read_text(encoding="utf-8")) if LOTUS_CONF.exists() else None
    return m.group(0).split("=", 1)[1].strip('"') if m else "Auto"


# CaramOS's two icon themes draw Lotus's V in their own colour whatever name Lotus asks for (caramos-ota migration
# 20261124170000, ticket H-1211): Tela-circle-light has the black V under fcitx-lotus-default too, Tela-circle-dark the
# white V under fcitx-lotus-default-black. "Icon Color" alone then changed nothing there: a deep bar in the light look
# kept the black V. Links of the account's own, in the same folder of the same theme under ~/.local/share/icons (looked
# at before /usr/share/icons), give both names the V the bar needs.
LOTUS_THEMES = ("Tela-circle-light", "Tela-circle-dark")
LOTUS_FOLDER = "symbolic/status"
LOTUS_BASES = ("fcitx-lotus", "fcitx-lotus-off", "fcitx-lotus-emoji")
LOTUS_PICTURES = pathlib.Path("/usr/share/icons/hicolor/scalable/status")
SYSTEM_ICONS = pathlib.Path("/usr/share/icons")
USER_ICONS = HOME / ".local/share/icons"


def lotus_links_for(value):
    """{link: picture} of the account's links for Lotus's V: Light the black V, Dark the white V, none for Auto."""
    if value not in ("Light", "Dark"):
        return {}
    links = {}
    for theme in LOTUS_THEMES:
        if not (SYSTEM_ICONS / theme / "index.theme").is_file():
            continue
        for base in LOTUS_BASES:
            picture = LOTUS_PICTURES / f"{base}-default{'-black' if value == 'Light' else ''}.svg"
            if picture.is_file():
                for name in (f"{base}-default", f"{base}-default-black"):
                    links[USER_ICONS / theme / LOTUS_FOLDER / f"{name}.svg"] = picture
    return links


def set_lotus_links(value):
    """Makes the account's links for Lotus's V what value needs, and takes away the ones it no longer needs (only
    links to Lotus's pictures: anything else there is the person's own). Whether a link changed. The folders stay,
    empty: a theme folder that went away under a running xfce4-panel left its icons blank (GTK 3 keeps the folders
    it found), until the panel started again. An empty folder without index.theme changes nothing: GTK reads the
    theme's index in /usr/share/icons and finds every other icon there."""
    want = lotus_links_for(value)
    changed = False
    for theme in LOTUS_THEMES:
        folder = USER_ICONS / theme / LOTUS_FOLDER
        for link in folder.glob("fcitx-lotus*.svg") if folder.is_dir() else []:
            if link.is_symlink() and pathlib.Path(link.readlink()).parent == LOTUS_PICTURES and link not in want:
                link.unlink()
                changed = True
    for link, picture in want.items():
        if link.is_symlink() and pathlib.Path(link.readlink()) == picture:
            continue
        if link.exists() and not link.is_symlink():
            continue  # the person's own picture
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(picture)
        changed = True
    return changed


def set_lotus_icons(value, own=False):
    """Writes Lotus's "Icon Color", and the links that make CaramOS's icon themes draw it; whether either changed.
    own: the account's own colour again (CaramOS's own look): no link stays, the icon themes draw the V as without
    Looks (a light bar, the black V: H-1211). Nothing without Lotus."""
    import glob
    if not glob.glob(LOTUS_LIB):
        return False
    linked = set_lotus_links("Auto" if own else value)
    if lotus_icons() == value:
        return linked
    text = LOTUS_CONF.read_text(encoding="utf-8") if LOTUS_CONF.exists() else ""
    line = f"IconTheme={value}"
    if LOTUS_ICONS.search(text):
        text = LOTUS_ICONS.sub(line, text)
    else:
        text += ("\n" if text and not text.endswith("\n") else "") + line + "\n"
    LOTUS_CONF.parent.mkdir(parents=True, exist_ok=True)
    tmp = LOTUS_CONF.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(LOTUS_CONF)
    return True


def lotus_icons_for(text_colour, scheme):
    """Lotus picks its black or white V by the light or dark mode, not by the bar: a dark top bar in a light look
    (Unity) got the black V. The V takes the colour of the tray's other icons; Auto when the mode gives it anyway."""
    want = "Dark" if luminance(bytes.fromhex(text_colour[1:7])) > 0.18 else "Light"
    return "Auto" if want == ("Dark" if scheme == "prefer-dark" else "Light") else want


def tray_icon_theme(theme, lotus):
    """The icon set for a look whose tray text is white (lotus "Dark") on a light set: apps that draw their own tray
    icon (Flameshot) took it from the light set, dark grey on macOS light's white-text top bar (owner, 18/12). A
    light set of the account's with a dark sibling then gives way to a small set of the account's own, "<set>-tray-
    white": the light set, with the dark set's status icons. Any other case: the set itself."""
    # and the other way: black tray text on a dark set (a dark look with a light top bar) takes the light set's
    if lotus == "Dark" and theme.endswith("-light"):
        other, name = theme[:-len("light")] + "dark", f"{theme}-tray-white"
    elif lotus == "Light" and theme.endswith("-dark"):
        other, name = theme[:-len("dark")] + "light", f"{theme}-tray-black"
    else:
        return theme
    light, dark = USER_ICONS / theme, USER_ICONS / other  # the set itself, and the one whose status icons it takes
    if not (light / "index.theme").is_file() or not (dark / "status").is_dir():
        return theme
    own = USER_ICONS / name
    own.mkdir(exist_ok=True)
    lines = []
    for line in (light / "index.theme").read_text(encoding="utf-8").splitlines():
        if line.startswith("Name="):
            line = f"Name={line[5:]} ({name.rsplit('-', 1)[1]} tray)"
        elif line.startswith("Inherits="):
            line = f"Inherits={theme},hicolor"
        lines.append(line)
    text = "\n".join(lines) + "\n"
    index = own / "index.theme"
    if not index.is_file() or index.read_text(encoding="utf-8") != text:
        index.write_text(text, encoding="utf-8")
    status = own / "status"
    if not (status.is_symlink() and status.readlink() == dark / "status"):
        status.unlink(missing_ok=True)
        status.symlink_to(dark / "status")
    return name


HICOLOR = pathlib.Path("/usr/share/icons/hicolor")
FLUENT_SETS = ("caramos-fluent", "caramos-fluent-dark")  # the Windows look's icon sets (Fluent)
# The MacTahoe sets (light, dark).
MAC_SETS = ("caramos-mactahoe-light", "caramos-mactahoe-dark")
# What CaramOS Looks put in them from 18/12 to 20/12: CaramOS's own apps in a grey macOS tile (MAC_TILE_MARK).
MAC_TILE_MARK = b"CaramOS Looks: a macOS tile for an app the set lacks"


def caramos_app_icons():
    """{name: path} of CaramOS's own app icons (hicolor): the scalable one, else the biggest; not the logo."""
    found = {}
    for path in sorted(HICOLOR.glob("*/apps/caramos-*")):
        name = path.name.rsplit(".", 1)[0]
        if name.startswith("caramos-logo") or name.endswith("-symbolic") or path.suffix not in (".svg", ".png"):
            continue
        folder = path.parent.parent.name  # "scalable", "64x64"
        size = 10 ** 6 if folder == "scalable" else int(folder.split("x")[0]) if folder.split("x")[0].isdigit() else 0
        if name not in found or size > found[name][0]:
            found[name] = (size, path)
    return {name: path for name, (_size, path) in found.items()}


def icon_cache_again(folder):
    """The set's icon cache again, so GTK finds the icons just added; nothing when it has none."""
    if (folder / "icon-theme.cache").exists():
        subprocess.run(["gtk-update-icon-cache", "-q", "-t", "-f", str(folder)], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def drop_mac_app_tiles(theme):
    """Owner (20/12): CaramOS's own app icons are rounded squares already, so the macOS look shows them as they are
    ("bản chất icon của caramos gốc đã là hình vuông rồi nên ở macos vẫn cho tụi nó như bình thường"). From 18/12 to
    20/12 each MacTahoe set of the account got, for CaramOS's apps it lacks, a grey macOS tile with the app's icon
    smaller inside: those tiles go, so the sets fall back to CaramOS's own (hicolor, which they inherit first). The
    set's own icons stay. The names dropped."""
    tiles = USER_ICONS / theme / "apps/scalable"
    if theme not in MAC_SETS or not tiles.is_dir():
        return []
    dropped = []
    for tile in sorted(tiles.glob("caramos-*.svg")):
        try:
            if tile.is_symlink() or MAC_TILE_MARK not in tile.read_bytes()[:400]:
                continue
            tile.unlink()
        except OSError:
            continue
        dropped.append(tile.stem)
    if dropped:
        icon_cache_again(USER_ICONS / theme)
    return dropped


# Owner (19/12): "bộ icon của mình làm luôn bộ tròn": CaramOS's own sets (Tela-circle) draw every app as a circle, so
# CaramOS's apps there are their own picture cut to the circle inside the tile (474 of 512 px, make.py's TILE).
SYSTEM_ICONS = pathlib.Path("/usr/share/icons")
ROUND_SETS = ("Tela-circle", "Tela-circle-light", "Tela-circle-dark")
ROUND_ICON = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="512" height="512">
<!-- CaramOS Looks: a CaramOS app in a round set (apply.round_app_icons) -->
<defs><clipPath id="c"><circle cx="256" cy="256" r="237"/></clipPath></defs>
<image width="512" height="512" clip-path="url(#c)" xlink:href="data:{mime};base64,{data}"/>
</svg>
"""


def round_app_icons():
    """CaramOS's own app icons, round, in the account's copy of each Tela-circle set on the computer (owner, 19/12).
    Made again when the app's icon is newer than the round one. The names made."""
    import base64
    sets = [t for t in ROUND_SETS if (SYSTEM_ICONS / t).is_dir()]
    if not sets:
        return []
    made = set()
    for name, path in caramos_app_icons().items():
        try:
            when = path.stat().st_mtime
            data = None
            for theme in sets:
                target = USER_ICONS / theme / "scalable/apps" / f"{name}.svg"
                if target.exists() and target.stat().st_mtime >= when:
                    continue
                if data is None:
                    data = base64.b64encode(path.read_bytes()).decode()
                target.parent.mkdir(parents=True, exist_ok=True)
                mime = "image/svg+xml" if path.suffix == ".svg" else "image/png"
                target.write_text(ROUND_ICON.format(mime=mime, data=data), encoding="utf-8")
                made.add(name)
        except OSError:
            continue
    if made and LIVE:
        icons_reload("Tela-circle")
    return sorted(made)


# Owner (21/12): Flameshot's tray icon was faint on the CaramOS look. Tela-circle draws it in #505050 (#dfdfdf in the
# dark set) with one of its two flames at 30 %, and Flameshot (Qt) paints it as it is, where the Control Center's tray
# icons take the bar's near-black (near-white) text. The account's copy of each Tela-circle set gets both flames whole
# in that colour, in every panel size the set has.
FLAMESHOT_TRAY = "flameshot-tray.svg"
FLAMESHOT_COLOURS = {"#505050": "#212121", "#dfdfdf": "#f5f5f5"}


def solid_flameshot_tray():
    """Writes the solid Flameshot tray icons that are missing or out of date; how many. Starts Flameshot again when
    one changed (it reads its icon once)."""
    made = 0
    for theme in ROUND_SETS:
        base = SYSTEM_ICONS / theme
        if not base.is_dir():
            continue
        for drawn in sorted(base.glob(f"*/panel/{FLAMESHOT_TRAY}")):
            try:
                text = drawn.read_text(encoding="utf-8")
            except OSError:
                continue
            text = re.sub(r";?\s*opacity\s*:\s*0?\.\d+", "", text)
            for theirs, ours in FLAMESHOT_COLOURS.items():
                text = text.replace(f"color:{theirs}", f"color:{ours}")
            target = USER_ICONS / theme / drawn.parent.parent.name / "panel" / FLAMESHOT_TRAY
            if target.is_file() and target.read_text(encoding="utf-8") == text:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            made += 1
    if made and LIVE:
        icons_reload("Tela-circle")
        tray_apps_again("", "flameshot")
    return made


# The tray's icons (the Control Center's Wi-Fi, sound, battery, Bluetooth, the microphone, Feedback & Help's question
# mark, the printers): MacTahoe draws them as thin outlines (mac_solid_tray).
TRAY_SYMBOLS = ("network-", "nm-", "audio-volume", "audio-input", "microphone-", "battery", "bluetooth",
                "notification", "printer", "airplane-mode", "dialog-question")
# Owner (19/12): the question mark as solid as its neighbours and round: Tela's (a bold mark in a ring), by both names Cinnamon asks for
# (xsi- first, which hicolor answers with a black diamond when the set has none).
SOLID_QUESTION = pathlib.Path("/usr/share/icons/Tela-circle-light/symbolic/status/dialog-question-symbolic.svg")


def mac_solid_tray():
    """Owner (19/12): the macOS look's tray drew MacTahoe's thin outlines, paler than the Windows and Hyprland looks'
    and than macOS's own solid symbols. In the account's MacTahoe sets the tray's symbolic status icons move to
    status-thin (no Directories line names it), so CaramOS's solid ones draw them (Tela-circle: the sets inherit it).
    The sets' other icons stay. How many moved: none once done."""
    moved = 0
    for theme in ("caramos-mactahoe", *MAC_SETS):  # the light set's symbolic folder is a link to the base set's
        status = USER_ICONS / theme / "status"
        if not status.is_dir():
            continue
        changed = False
        # Back from status-thin: what is no longer the tray's (the question mark, 19/12: Tela's is a black diamond)
        for icon in sorted((status.parent / "status-thin").glob("*/*")):
            if not icon.name.rsplit(".", 1)[0].startswith(TRAY_SYMBOLS) and (status / icon.parent.name).is_dir():
                icon.replace(status / icon.parent.name / icon.name)
                moved += 1
                changed = True
        for folder in sorted(p for p in status.iterdir() if p.is_dir() and not p.is_symlink()):
            for icon in sorted(folder.iterdir()):
                name = icon.name.rsplit(".", 1)[0]
                # The sized folders' links too (status/22/audio-volume-high-symbolic.svg -> the thin panel drawing): Xfce's
                # Control Center asks for 16 px, which they answered before Tela's solid ones (owner 19/12, the VM).
                if not name.endswith("-symbolic") or not name.startswith(TRAY_SYMBOLS):
                    continue
                if icon.is_symlink() and icon.readlink() == SOLID_QUESTION:
                    continue  # the solid question mark put in below
                aside = status.parent / "status-thin" / folder.name
                aside.mkdir(parents=True, exist_ok=True)
                icon.replace(aside / icon.name)
                moved += 1
                changed = True
        symbolic = status / "symbolic"
        if SOLID_QUESTION.is_file() and symbolic.is_dir() and not symbolic.is_symlink():
            for name in ("dialog-question-symbolic.svg", "xsi-dialog-question-symbolic.svg"):
                link = symbolic / name
                if not link.is_symlink() or link.readlink() != SOLID_QUESTION:
                    link.unlink(missing_ok=True)
                    link.symlink_to(SOLID_QUESTION)
                    moved += 1
                    changed = True
        if changed:
            icon_cache_again(USER_ICONS / theme)
    # Owner (19/12, "windows xấu quá, cái dấu hỏi chấm nó cứ mỏng dính"): the Windows look's question mark the same
    # solid round one; Fluent's thin ring goes aside (symbolic/status-thin, no Directories line names it).
    fluent = 0
    for theme in FLUENT_SETS:
        status = USER_ICONS / theme / "symbolic" / "status"
        if not SOLID_QUESTION.is_file() or not status.is_dir() or status.is_symlink():
            continue
        for name in ("dialog-question-symbolic.svg", "xsi-dialog-question-symbolic.svg"):
            link = status / name
            if link.is_symlink() and link.readlink() == SOLID_QUESTION:
                continue
            if link.exists() and not link.is_symlink():
                aside = status.parent / "status-thin"
                aside.mkdir(exist_ok=True)
                link.replace(aside / name)
            link.unlink(missing_ok=True)
            link.symlink_to(SOLID_QUESTION)
            fluent += 1
        if fluent:
            icon_cache_again(USER_ICONS / theme)
    if moved and LIVE:
        icons_reload()
    if fluent and LIVE:
        icons_reload("fluent")
    return moved + fluent


def icons_reload(family="mactahoe"):
    """Cinnamon keeps the icons it drew while its icon set's name stays: the set named away and back, so the moved
    ones are looked up again (mac_solid_tray, round_app_icons: once per account). Only when the set in use is of the
    family. Nothing off Cinnamon."""
    key = ["org.cinnamon.desktop.interface", "icon-theme"]
    now = subprocess.run(["gsettings", "get", *key], capture_output=True, text=True, check=False)
    if now.returncode != 0 or family not in now.stdout:
        return
    subprocess.run(["gsettings", "set", *key, "hicolor"], check=False)
    subprocess.run(["gsettings", "set", *key, now.stdout.strip().strip("'")], check=False)


TRAY_APPS = ("flameshot",)  # apps that read their tray icon once, when they start


def tray_apps_again(before, after):
    """Starts again the TRAY_APPS that run, when the icon set changed (before, after: its names): Flameshot kept the
    other mode's icon after a switch between light and dark (owner, 18/12). Whether one started again."""
    if not LIVE or before == after:
        return False
    again = False
    for app in TRAY_APPS:
        found = subprocess.run(["pgrep", "-x", app], capture_output=True, text=True, check=False)
        if found.returncode != 0:
            continue
        # its own environment again (the session's, with its Qt theme): started without it, it drew its colour icon
        env = None
        try:
            raw = pathlib.Path(f"/proc/{found.stdout.split()[0]}/environ").read_bytes()
            env = dict(v.split("=", 1) for v in raw.decode(errors="replace").split("\0") if "=" in v) or None
        except (OSError, IndexError):
            pass
        subprocess.run(["pkill", "-x", app], check=False)
        # the new one leaves at once while the old one still holds its D-Bus name
        for _ in range(30):
            if subprocess.run(["pgrep", "-x", app], capture_output=True, check=False).returncode != 0:
                break
            time.sleep(0.1)
        subprocess.Popen([app], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, env=env)
        again = True
    return again


TRAY_REDISPLAY = "imports.ui.main.statusIconDispatcher.redisplay(); true"


def input_method_back_in_tray(applets, restart=False, moved=True):
    """Every tray icon in the tray of the new layout, Lotus's V included.

    Flameshot, System Reports, Lotus's V... are XEmbed windows that Cinnamon's tray manager holds. The systray applet
    asks it to show them all again (redisplay) only when the applet is reloaded; a layout that moves the tray to
    another bar (Thanh trên's "Khay ... ở thanh trên") adds the applet without that, and the new tray stayed empty but
    for icons that docked again. So the tray asks once here.

    The V is fcitx5's window, docked when fcitx5 starts. If it is still missing, fcitx5's own Restart (D-Bus) starts it
    again in place, input method and state kept, and it docks. Only when the layout has a tray, fcitx5 runs and its
    icon is missing, or when Lotus's settings changed (restart: Lotus reads them again and draws its V again)."""
    from gi.repository import Gio, GLib
    if not LIVE:
        return False
    if not restart and not any(":systray@cinnamon.org:" in a for a in applets):
        return False
    if not restart and not moved:  # the same applets on the same bars: the tray keeps its icons
        return False
    if not restart:
        try:
            cinnamon_eval(TRAY_REDISPLAY)
        except (GLib.Error, RuntimeError) as e:
            print(f"tray: {e}", file=sys.stderr)
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    running = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                            GLib.Variant("(s)", ("org.fcitx.Fcitx5",)), None, Gio.DBusCallFlags.NONE, 5000, None)
    if not running.unpack()[0]:
        return False
    for _ in range(0 if restart else 10):  # the other tray icons come back during the first seconds after the applets change
        if tray_shows("fcitx"):
            return False
        time.sleep(0.5)
    # Its V docks again while Cinnamon may still be restyling for the new theme: once (16/12, the light/dark loop)
    # Cinnamon ended right there. So only once Cinnamon is quiet again.
    wait_cinnamon_idle()
    try:
        bus.call_sync("org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1", "Restart", None, None,
                      Gio.DBusCallFlags.NONE, 5000, None)
    except GLib.Error as e:  # fcitx5 still busy (restarted by the look just before): the look itself is on
        print(f"fcitx5 restart: {e.message}", file=sys.stderr)
        return False
    return True


def get_shadows():
    """Muffin's window shadows now; None before the desktop starts (Muffin's own then, nothing to keep)."""
    if not LIVE:
        return None
    js = ("const f = imports.gi.Meta.ShadowFactory.get_default(); let o = {};"
          f"for (let c of {json.dumps(SHADOW_CLASSES)}) for (let foc of [true, false]) {{"
          " let p = f.get_params(c, foc); o[c + ':' + foc] = [p.radius, p.top_fade, p.x_offset, p.y_offset, p.opacity]; }"
          " JSON.stringify(o)")
    return json.loads(cinnamon_eval(js))


SHADOWS_SET = STATE / "shadows.json"  # the table set_shadows() last gave this Cinnamon: {"pid", "table"}


def cinnamon_pid():
    out = run("pgrep", "-u", str(os.getuid()), "-x", "cinnamon")
    return out.split()[0] if out else None


def set_shadows(table):
    """table: {"class:true|false": [radius, top_fade, x_offset, y_offset, opacity]} (Muffin's window shadows). The same
    table again in the same Cinnamon is left out (engine.py's runs): Muffin keeps them until it starts again."""
    pid = cinnamon_pid() if SKIP_SAME else None
    if pid:
        try:
            if json.loads(SHADOWS_SET.read_text(encoding="utf-8")) == {"pid": pid, "table": table}:
                return
        except (OSError, ValueError):
            pass
    js = ("const M = imports.gi.Meta; const f = M.ShadowFactory.get_default();"
          f"const t = {json.dumps(table)};"
          " for (let k in t) { let [c, foc] = k.split(':'); let v = t[k];"
          " let p = new M.ShadowParams(); p.radius = v[0]; p.top_fade = v[1]; p.x_offset = v[2]; p.y_offset = v[3];"
          " p.opacity = v[4]; f.set_params(c, foc === 'true', p); } 'ok'")
    cinnamon_eval(js)
    trace("shadows set")
    if pid:
        SHADOWS_SET.parent.mkdir(parents=True, exist_ok=True)
        SHADOWS_SET.write_text(json.dumps({"pid": pid, "table": table}), encoding="utf-8")


TRAY_COLOURS = STATE / "tray-colours.json"  # {tray_key(): the tray's text colour}: tray_colour_now()


def tray_key(look):
    """What the tray's text colour comes from: the Cinnamon theme (and its stylesheet's time), the look's stylesheet,
    the bar the tray is on."""
    import hashlib
    import engine
    theme = look.get("theme") or ""
    stamp = ""
    for root in (HOME / ".themes", HOME / ".local/share/themes", pathlib.Path("/usr/share/themes")):
        css = root / theme / "cinnamon/cinnamon.css"
        if css.exists():
            stamp = str(int(css.stat().st_mtime))
            break
    try:
        mine = hashlib.sha1(engine.CSS_OUT.read_bytes()).hexdigest()
    except OSError:
        mine = ""
    tray = [a.split(":")[1:3] for a in look.get("enabled-applets", []) if ":systray@cinnamon.org:" in a]
    return f"{theme}|{stamp}|{mine}|{json.dumps(tray)}"


def tray_colour_now(look):
    """The tray's text colour (tray_text_colour) once the new theme and stylesheet are on: known from an earlier time
    with the same theme, stylesheet and bar, else read after waiting for them (wait_for_look). A switch between light
    and dark then ends without waiting for Cinnamon to restyle."""
    key = tray_key(look) if SKIP_SAME else None
    try:
        known = json.loads(TRAY_COLOURS.read_text(encoding="utf-8")) if key else {}
    except (OSError, ValueError):
        known = {}
    if key and known.get(key):
        trace("tray colour known")
        return known[key]
    if SKIP_SAME:
        wait_for_look()
    else:
        settle(2)
    colour = tray_text_colour()
    if key and colour:
        known = {k: v for k, v in list(known.items())[-31:]}  # the last 32 kept
        known[key] = colour
        TRAY_COLOURS.parent.mkdir(parents=True, exist_ok=True)
        TRAY_COLOURS.write_text(json.dumps(known), encoding="utf-8")
    return colour


def wait_cinnamon_idle(longest=20.0):
    """Until Cinnamon answers at once again (four calls in a row under 150 ms; a call waits while Cinnamon restyles for
    a new theme, seconds on a machine without a GPU), at most `longest` seconds. Only on engine.py's runs."""
    if not (LIVE and SKIP_SAME):
        return
    trace("wait for Cinnamon")
    end = time.monotonic() + longest
    quick = 0
    while quick < 4 and time.monotonic() < end:
        start = time.monotonic()
        try:
            cinnamon_eval("1")
        except Exception:
            return  # no Cinnamon (Xfce, or it is starting again): nothing to wait for
        quick = quick + 1 if time.monotonic() - start < 0.15 else 0
        time.sleep(0.1)
    trace("Cinnamon quiet")


def wait_for_look(longest=3.0):
    """After the theme and the look's stylesheet changed: until the extension has loaded the stylesheet (its
    Main.caramosLook, 150 ms after the last change it saw) and Cinnamon has taken in the theme, which a call into
    Cinnamon waits for (the theme's change reaches Cinnamon on the bus ahead of the call). An extension from before
    this signal, still running until Cinnamon starts again: the fixed 2 s as before."""
    if not LIVE:
        return
    end = time.monotonic() + longest
    while True:
        try:
            state = cinnamon_eval("const l = imports.ui.main.caramosLook; l ? (l.pending ? 1 : 0) : -1")
        except Exception:
            state = -1
        if state == -1:
            settle(2)
            return
        if state == 0 or time.monotonic() > end:
            trace("look loaded")
            return
        time.sleep(0.05)


def shadow_table(focused, unfocused):
    return {f"{c}:{'true' if foc else 'false'}": (focused if foc else unfocused) for c in SHADOW_CLASSES for foc in (True, False)}


# "Menu CaramOS" (engine.cinnamenu_options): Cinnamenu's setting for each pick. Sizes by view: list icons are smaller.
MENU_OPTIONS = (
    ("view", "applications-view-mode", {"grid": 1, "list": 0}),
    ("icon_size", "apps-list-icon-size", {"small": 16, "normal": 24, "large": 32}),
    ("icon_size", "apps-grid-icon-size", {"small": 48, "normal": 64, "large": 80}),
    ("size", "custom-menu-width", {"small": 680, "normal": 800, "large": 960}),
    ("size", "custom-menu-height", {"small": 450, "normal": 530, "large": 640}),
    ("recent", "show-recents-category", {"show": True, "hide": False}),
    ("flat", "show-categories", {True: False}),
)


def read_setting(applet, key):
    """The value of an applet's setting in its settings file; None when it has none."""
    try:
        return json.loads(spice_file(*applet).read_text()).get(key, {}).get("value")
    except (OSError, ValueError, AttributeError):
        return None


def set_menu_options(options):
    """"Menu CaramOS" ({option: pick}) on Cinnamenu: each setting only while picked, the account's own again after,
    unless changed in the menu's settings since (follow_setting)."""
    options = options or {}
    for opt, key, values in MENU_OPTIONS:
        follow_setting(f"menu {key}", values.get(options.get(opt)), lambda key=key: read_setting(MENU, key),
                       lambda v, key=key: write_setting(MENU, key, v))


def write_setting(applet, key, value):
    """Write the value into the applet's JSON file and ask Cinnamon to re-read it.

    Never take an applet off the panel to reload it: Cinnamon then deletes its settings file.
    """
    uuid, instance = applet
    f = spice_file(uuid, instance)
    d = json.loads(f.read_text())
    if key in d and "value" in d[key] and d[key]["value"] == value:
        return False  # as it is: no file write, no call into a busy Cinnamon
    if key not in d:  # a switch the stock applet doesn't have (the look's patched copy adds it)
        d[key] = {"type": "switch", "default": False}
    d[key]["value"] = value
    f.write_text(json.dumps(d, indent=4, ensure_ascii=False))
    trace(f"setting {uuid} {key}")
    from gi.repository import GLib
    try:
        dbus("updateSetting", "(ssss)", (uuid, instance, key, json.dumps(value)))
    except GLib.Error as e:
        # VM (18/12): the date pill's copy gone, the calendar reloaded, and the setting reached the instance just taken
        # off (Cinnamon keeps its settings): it threw, the look stopped half way, the bar had no clock. The value is in
        # the file: reloaded, the applet reads it from there.
        trace(f"setting {uuid} {key}: {e.message}; reloading it")
        dbus("ReloadXlet", "(ss)", (uuid, "APPLET"))
    return True


ORDER_STEP = 10  # the gap keep_orders leaves between applets when it numbers a zone afresh


def keep_orders(cur, new):
    """new (enabled-applets) with the order numbers of cur for the applets that stay in the same panel and zone.
    Owner (18/12, real machine): Hôm nay on or off made the bar jump. It came in before the apps, the apps went from
    order 1 to 2, and Cinnamon took the changed order for a new applet: it took the window list off and put it back.
    A new applet goes in the gap between its neighbours' numbers; with no gap the zone is numbered afresh, ORDER_STEP
    apart, once (a change then, none after)."""
    def parts(a):
        p = a.split(":")
        return (p[0], p[1]), ":".join(p[3:]), int(p[2])

    had = {(zone, applet): order for zone, applet, order in map(parts, cur)}
    zones = {}
    for a in new:
        zone, applet, _ = parts(a)
        zones.setdefault(zone, []).append(applet)
    numbered = {}
    for zone, applets in zones.items():
        nums, last = [], -1
        for applet in applets:  # the staying ones in a rising row keep theirs
            n = had.get((zone, applet))
            nums.append(n if n is not None and n > last else None)
            last = nums[-1] if nums[-1] is not None else last
        ok, low = True, -1
        for i, n in enumerate(nums):
            if n is not None:
                low = n
                continue
            high = next((m for m in nums[i + 1:] if m is not None), None)
            pick = low + 1 if high is None else (low + high) // 2 if high - low > 1 else None
            if pick is None or pick <= low:
                ok = False
                break
            nums[i] = low = pick
        if not ok:
            nums = [i * ORDER_STEP for i in range(len(applets))]
        numbered[zone] = iter(nums)
    out = []
    for a in new:
        zone, applet, _ = parts(a)
        out.append(f"{zone[0]}:{zone[1]}:{next(numbered[zone])}:{applet}")
    return out


def first_step(cur, new):
    """enabled-applets before the panels change: the applets of cur that keep their panel in the new layout.
    Cinnamon pairs the old and new lists by instance id alone when it works out what leaves the panel: an applet
    dropped here while another applet with the same id stays would stay on the panel too, beside the copy the new
    layout adds, and an applet that moves while one with its id stays loses its settings file (CaramOS gives the
    Start menu and the Control Center both instance 0). Such a staying applet moves far along its box for this
    step, so that Cinnamon reloads it with its settings and the dropped one really goes."""
    def where(a):
        p = a.split(":")
        return p[0], p[3], p[4]

    keep = {where(a) for a in new}
    pre = [a for a in cur if where(a) in keep]
    gone = {where(a)[2] for a in cur if a not in pre}

    def far(a):
        p = a.split(":")
        p[2] = str(int(p[2]) + 100)
        return ":".join(p)

    return [far(a) if where(a)[2] in gone else a for a in pre]


def moved_away(cur, pre, new):
    """(uuid, instance) of the applets the first step takes off the panel that the new layout adds again: the
    ones a look moves to another panel."""
    def applet(a):
        p = a.split(":")
        return p[3], p[4]

    back = {applet(a) for a in new} - {applet(a) for a in pre}
    return [applet(a) for a in cur if applet(a) in back]


def multi_instance(uuid):
    """Whether Cinnamon allows more than one of this applet: it deletes the settings file of such an applet when
    it takes it off the panel (max-instances, 1 when unset; the user's copy of an applet shadows the system one)."""
    for d in APPLETS:
        f = d / uuid / "metadata.json"
        if f.exists():
            return int(json.loads(f.read_text()).get("max-instances") or 1) != 1
    return False


def give_back(kept):
    """Put back the settings files Cinnamon deletes as it takes the applets off, once it has (it does so on its
    own main loop, after the gsettings call returns)."""
    for _ in range(50):
        if not any(f.exists() for f in kept):
            break
        time.sleep(0.1)
    for f, data in kept.items():
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)


def refresh_copies():
    """After an update changed the applets the copies come from (Cinnamon's, CaramOS's Control Center, this app's
    code): make each copy again from what is installed now, with the same switches. An old copy shadows the new
    applet, and one made for an older Cinnamon can break the panel. A copy whose patch no longer fits is removed, so
    the stock applet runs instead. Returns the names of the copies removed."""
    lost = []

    def again(path, make):
        try:
            make()
        except Exception:  # a patch that no longer fits, a file that moved or went away
            if path.exists():
                remove_tree(path)
            lost.append(path.name)

    if GWL_USER.exists():
        again(GWL_USER, lambda: gwl_copy(True))
    if CMENU_USER.exists():
        def menu():
            keys = json.loads((CMENU_USER / "5.8" / "settings-schema.json").read_text())
            start_copy(START_KEY in keys, LP_KEY in keys, WS_KEY in keys, LN_KEY in keys)
        again(CMENU_USER, menu)
    if CC_USER.exists():
        kind, hidden, status = cc_kind(CC_USER), cc_tiles(CC_USER), cc_status(CC_USER)
        again(CC_USER, lambda: cc_copy(kind, hidden, status))
    if TODAY_USER.exists():
        again(TODAY_USER, lambda: today_copy(True))
    if NOTIF_USER.exists():
        choice = notif_choice(NOTIF_USER)

        def notif():
            notif_copy(choice)
            if not NOTIF_USER.exists():
                raise RuntimeError("the notifications patch no longer fits")
        again(NOTIF_USER, notif)
    if CAL_USER.exists():
        def calendar():
            cal_copy(True)
            if not CAL_USER.exists():
                raise RuntimeError("the calendar patch no longer fits")
        again(CAL_USER, calendar)
    xlet_names()  # an update may have renamed them
    try:
        if TRASH.exists() and TRASH.read_text(encoding="utf-8") != TRASH_TEXT:
            TRASH.write_text(TRASH_TEXT, encoding="utf-8")  # the Dock's Trash: an older one had only "Thùng rác"
    except OSError:
        pass
    return lost


def next_id_above(applets):
    """Cinnamon numbers an applet the user adds from next-applet-id: keep it past every id a look gives out."""
    top = max(int(a.split(":")[4]) for a in applets)
    if int(run("gsettings", "get", "org.cinnamon", "next-applet-id").split()[-1]) <= top:
        gset("org.cinnamon", "next-applet-id", str(top + 1))


def user_gtk(text):
    """~/.config/gtk-3.0/gtk.css: the look's (a file of ours, starting with MARK), or none for CaramOS's own look.
    A file of the user's own stays; the same text is not written again. -> True when the file changed. GTK 3 reads it
    once, when a program starts (gtksettings.c), not when it changes: engine.apply_xfce starts the panel again."""
    if text is not None:
        if USER_GTK.exists() and not USER_GTK.read_text().startswith(MARK):
            sys.exit("~/.config/gtk-3.0/gtk.css is the user's own: not touching it")
        if USER_GTK.exists() and USER_GTK.read_text() == text:
            return False
        USER_GTK.parent.mkdir(parents=True, exist_ok=True)
        USER_GTK.write_text(text)
        return True
    if USER_GTK.exists() and USER_GTK.read_text().startswith(MARK):
        USER_GTK.unlink()
        return True
    return False


USER_GTK4 = HOME / ".config/gtk-4.0/gtk.css"


def app_buttons_css(theme):
    """The window buttons (close, minimise, maximise) of the GTK theme's gtk-4.0, for ~/.config/gtk-4.0/gtk.css ->
    the text, or None (no gtk-4.0, no such rules). libadwaita apps (App Center, CaramOS Looks...) never read a GTK
    theme, only that file: owner (17/12), on the macOS look their buttons were still libadwaita's grey circles."""
    import frames
    src = frames.find(theme, "gtk-4.0")
    if src is None or not (src / "gtk-4.0" / "gtk.css").is_file():
        return None
    folder = src / "gtk-4.0"
    text = (folder / "gtk.css").read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    rules = [m.group(0).strip() for m in re.finditer(r"[^{}@;]+\{[^{}]*\}", text)
             if "windowcontrols" in m.group(0).split("{")[0]]
    if not rules:
        return None

    def absolute(m):
        url = m.group(2)
        if re.match(r"^[a-z]+:", url) or url.startswith("/"):
            return m.group(0)
        return f'url("{(folder / url).resolve().as_uri()}")'
    return "\n\n".join(re.sub(r"""url\((["']?)([^"')]+)\1\)""", absolute, r) for r in rules) + "\n"


def user_gtk4(theme):
    """~/.config/gtk-4.0/gtk.css: the window buttons of theme (app_buttons_css), or none. A file of the user's own
    stays; the same text is not written again (every GTK 4 app open reads the file when it changes)."""
    text = app_buttons_css(theme) if theme else None
    if text is not None:
        text = MARK + "\n/* CaramOS Looks: the window buttons of " + theme + " */\n" + text
        if USER_GTK4.exists() and not USER_GTK4.read_text(errors="replace").startswith(MARK):
            return  # the user's own: left as it is
        if USER_GTK4.exists() and USER_GTK4.read_text(errors="replace") == text:
            return
        USER_GTK4.parent.mkdir(parents=True, exist_ok=True)
        USER_GTK4.write_text(text, encoding="utf-8")
    elif USER_GTK4.exists() and USER_GTK4.read_text(errors="replace").startswith(MARK):
        USER_GTK4.unlink()


# A purge of CaramOS's Cinnamon settings (caramos-settings-cinnamon, debian/caramos-settings-cinnamon.d/
# 50-accounts.postrm of caramos-desktop) takes the values that name something of CaramOS's out of an account's dconf
# database, so that Cinnamon starts from Linux Mint's desktop. They are in this key file, and the look's copies of applets
# and its gtk.css next to their places, with the same ending.
SET_ASIDE = HOME / ".config/dconf/user.caramos-removed"
OF_BARS = re.compile(r"panels-|panel-zone-|enabled-applets$")
MIRRORED = ("gtk-theme", "icon-theme", "cursor-theme", "font-name", "theme", "titlebar-font")
CINNAMON_SCHEMA = pathlib.Path("/usr/share/glib-2.0/schemas/org.cinnamon.gschema.xml")


def dconf_values(text):
    """{(folder, key): value} of a key file, as dconf prints one."""
    out, folder = {}, None
    for line in text.splitlines():
        if line.startswith("["):
            folder = line[1:-1]
        elif "=" in line:
            key, value = line.split("=", 1)
            out[folder, key] = value
    return out


def set_since(own, folder, key):
    """Whether the person has set the key on Mint's desktop. Cinnamon writes some by itself at its first login: its own
    bars, as the schema has them but with a number at each applet, and for GNOME's programs a copy of the themes and
    fonts in use, which are the person's when Cinnamon's own keys have them."""
    if folder == "org/cinnamon" and OF_BARS.match(key):
        bars = re.findall(r"'([^']*)'", own.get((folder, "enabled-applets"), ""))
        try:
            schema = CINNAMON_SCHEMA.read_text(encoding="utf-8")
        except OSError:
            schema = ""
        default = re.search(r'<key name="enabled-applets".*?<default>(.*?)</default>', schema, re.S)
        mint = re.findall(r"'([^']*)'", default[1]) if default else []
        return bool(bars) and [re.sub(r":\d+$", "", bar) for bar in bars] != mint
    if folder.startswith("org/gnome/") and key in MIRRORED:
        folder = folder.replace("gnome", "cinnamon", 1)
    return (folder, key) in own


def put_back_set_aside():
    """Before the desktop starts (engine.refresh, as the packages come back): what the purge set aside is in use again,
    but for what the person has set since; the bars only as a whole. Not while CaramOS's Cinnamon settings are away."""
    if not (APPLETS[1] / MENU[0]).is_dir():
        return
    for folder in (APPLETS[0], APPLETS[0].with_name("extensions")):
        for copy in folder.with_name(folder.name + ".caramos-removed").glob("*@*"):
            if not copy.name.endswith("~") and not os.path.lexists(folder / copy.name):
                folder.mkdir(parents=True, exist_ok=True)
                copy.rename(folder / copy.name)
    for css in (USER_GTK, USER_GTK4):
        aside = css.with_name(css.name + ".caramos-removed")
        if aside.is_file() and not os.path.lexists(css):
            aside.rename(css)
    if not SET_ASIDE.is_file():
        return
    own, text = dconf_values(run("dconf", "dump", "/")), ""
    for (folder, key), value in dconf_values(SET_ASIDE.read_text(encoding="utf-8")).items():
        now = own.get((folder, key))
        if now is not None and key == "enabled-extensions":  # the person's own stayed on: CaramOS's join them
            names = re.findall(r"'([^']*)'", now)
            names += [name for name in re.findall(r"'([^']*)'", value)
                      if name not in names and (APPLETS[1].with_name("extensions") / name).is_dir()]
            value = "[" + ", ".join(f"'{name}'" for name in names) + "]"
        elif set_since(own, folder, key):
            continue
        text += f"[{folder}]\n{key}={value}\n"
    subprocess.run(["dconf", "load", "/"], input=text, text=True, check=True)
    SET_ASIDE.unlink()


def desktop_files():
    """What nemo-desktop reads only when it starts: the account's gtk.css, but for the rules only Control Center's
    widgets match (.caramos-cc-*, light and dark ones on the caramos look), and the desktop's icon sizes. So a light/
    dark switch that keeps the wallpaper, and so the colour of the desktop's labels, does not start it again."""
    try:
        text = USER_GTK.read_text(encoding="utf-8")
    except OSError:
        text = None
    return desktop_css(text), desktop_zooms()


def desktop_css(text):
    """gtk.css without the rules every selector of which names a .caramos-cc-* widget."""
    if text is None:
        return None
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)

    def rule(m):
        selectors = [x.strip() for x in m.group(1).split(",")]
        return "" if all("caramos-cc" in x for x in selectors if x) else m.group(0)
    return re.sub(r"([^{}]+)\{[^{}]*\}", rule, text)


def nemo_desktops():
    """The process numbers of the account's nemo-desktop: one, none, or two while one leaves."""
    out = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "nemo-desktop"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, text=True, check=False).stdout
    return {int(pid) for pid in out.split()}


def nemo_desktop_running():
    return bool(nemo_desktops())


def of_the_session(pid):
    """Whether cinnamon-session started that process (and so starts it again when it leaves)."""
    try:
        stat = pathlib.Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        parent = stat.rpartition(")")[2].split()[1]
        return pathlib.Path(f"/proc/{parent}/comm").read_text(encoding="utf-8").startswith("cinnamon-sess")
    except (OSError, IndexError):
        return False


def restart_nemo_desktop():
    """nemo-desktop again, to read the look's gtk.css and icon size. "--quit" is asked without waiting on it: a
    nemo-desktop still busy (one started by the switch just before) kept it waiting 10 s. The old one gets 3 s to go,
    then SIGTERM: a second nemo-desktop exits at once while the old one is still closing, and the old labels stay.
    cinnamon-session brings its own one back the moment it leaves, once a minute: that one is taken. Ended as if it
    were the old one, or met by another from here, it left again, and the session gave the desktop up ("respawning
    too quickly"). A second look within that minute makes it give up all the same: then the one from here is started
    once more should it end on its own, or the icons would stay away until the next login."""
    old = nemo_desktops()
    if old:
        by_session = any(of_the_session(pid) for pid in old)
        asked = subprocess.Popen(["nemo-desktop", "--quit"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)

        def left(seconds):
            end = time.monotonic() + seconds
            while old & nemo_desktops() and time.monotonic() < end:
                time.sleep(0.05)
            return not old & nemo_desktops()

        def back():
            asked.poll()  # "--quit" bears the same name until it is done
            return nemo_desktops() - old - {asked.pid}
        if not left(3):
            trace("nemo-desktop did not quit: SIGTERM")
            for pid in old & nemo_desktops():
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            left(2)
        end = time.monotonic() + 1
        while by_session and time.monotonic() < end:
            new = back()
            if new:
                time.sleep(0.3)  # one that met the old one still closing is gone again by now
                if new & nemo_desktops():
                    trace("nemo-desktop is back from the session")
                    return
            time.sleep(0.05)
    # "--quit" ends it with 0, a crash or a signal with something else.
    subprocess.Popen(["setsid", "sh", "-c", "nemo-desktop || nemo-desktop"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def set_bars(look):
    """The look's bars, each with its height and whether it hides; whether that changed anything. The bars themselves
    last: for a bar it did not have, Cinnamon looks both up and, finding none, writes its own (40 px) with the whole
    list as it had read it (panel.js, _getProperty), over what was set right behind "panels-enabled": the macOS look's
    Dock stood a third below the edge of the screen (VM, 24/12)."""
    panels = [(k, look[k]) for k in ("panels-height", "panels-autohide", "panels-enabled")]
    moved = not all(gs_same("org.cinnamon", k, v) for k, v in panels)
    for k, v in panels:
        gset("org.cinnamon", k, v)
    return moved


def apply(look):
    zones = look["zones"]
    trace("apply")
    fresh_imports()
    # Lotus draws its V once, from the icon theme and the mode it finds then: after a light/dark change it kept the
    # V of the other mode (black on the dark Windows bar) until fcitx5 started again.
    drawn_with = [run("gsettings", "get", *k.split(" ")) for k in LOTUS_DRAWN_WITH]
    # Applets the new layout drops (or moves to another panel) go first: a horizontal-only applet still sitting on a
    # panel that turns vertical makes Cinnamon ask what to do with it.
    cur = re.findall(r"'([^']+)'", run("gsettings", "get", "org.cinnamon", "enabled-applets"))
    look["enabled-applets"] = keep_orders(cur, look["enabled-applets"])
    pre = first_step(cur, look["enabled-applets"])
    # Cinnamon deletes their settings as it takes them off: the user's own Start menu and clock settings went back
    # to the defaults whenever a look put them on another panel.
    files = [SPICES / uuid / f"{inst}.json" for uuid, inst in moved_away(cur, pre, look["enabled-applets"])
             if multi_instance(uuid)]
    kept = {f: f.read_bytes() for f in files if f.exists()}
    if pre != cur:
        gset("org.cinnamon", "enabled-applets", pre)
        settle(1.5)
        give_back(kept)
    moved = set_bars(look)
    # Zone icon sizes are clamped to the panel height: let the new height land first (Windows -> macOS left the
    # Dock at the taskbar's 24 px otherwise).
    if moved:
        settle(1.5)
    sizes = [("panel-zone-icon-sizes",
              json.dumps([{"panelId": z[0], "left": z[1], "center": z[2], "right": z[3]} for z in zones])),
             ("panel-zone-symbolic-icon-sizes",
              json.dumps([{"panelId": z[0], "left": z[4], "center": z[5], "right": z[6]} for z in zones])),
             ("panel-zone-text-sizes",
              json.dumps([{"panelId": z[0], "left": 0.0, "center": 0.0, "right": 0.0} for z in zones]))]
    resized = not all(gs_same("org.cinnamon", k, v) for k, v in sizes)
    for k, v in sizes:
        gset("org.cinnamon", k, v)
    if moved or resized:
        settle(1.5)
    trace("user gtk, nemo-desktop")
    desktop_before = desktop_files()
    user_gtk(look.get("user-gtk-text"))
    set_desktop_icon_size(look)
    # The desktop (nemo-desktop) reads those files only when it starts. On engine.py's runs, once the themes are set
    # (it starts in them, not restyled once more), alongside the rest (it waits up to seconds for the old one to go);
    # apply() waits for it at the end. Not when they came out as they were and it runs: it takes the GTK theme itself,
    # and a start costs Cinnamon a second or more.
    nemo = None
    nemo_due = False
    if LIVE and SKIP_SAME and desktop_files() == desktop_before and nemo_desktop_running():
        trace("nemo-desktop as it was")
    elif LIVE and SKIP_SAME:
        nemo_due = True
    elif LIVE:
        restart_nemo_desktop()
    trace("start menu")
    if "launchers" in look:
        TRASH.write_text(TRASH_TEXT)
    elif TRASH.exists():
        TRASH.unlink()
    launcher_options(look.get("launcher-options"))  # read when the launcher is made: before the menu reloads
    launcher_options(look.get("launchpad-options"), LP_OPTIONS)
    launcher_options(look.get("winstart-options"), WS_OPTIONS)
    # Swap the Start menu code before the panel changes: reloading it while applets are being added races them
    # (the Dock came back with 24 px icons and no Trash).
    if copy_changed(CMENU_USER, lambda: start_copy(look["menu"].get(START_KEY, False), look["menu"].get(LP_KEY, False),
                                                   look["menu"].get(WS_KEY, False), look["menu"].get(LN_KEY, False))):
        dbus("ReloadXlet", "(ss)", (MENU[0], "APPLET"))
        settle(2.5)
    trace("today, calendar, control center")
    xlet_names()  # before the applets load: Cinnamon reads an applet's catalog once
    old = TODAY_OPTIONS.read_text(encoding="utf-8") if TODAY_OPTIONS.exists() else None
    today_options(look.get("today-options"))
    new = TODAY_OPTIONS.read_text(encoding="utf-8") if TODAY_OPTIONS.exists() else None
    today_on = any(":caramos-today@caramos:" in a for a in look["enabled-applets"])
    if copy_changed(TODAY_USER, lambda: today_copy(today_on)) or (today_on and old != new):
        dbus("ReloadXlet", "(ss)", ("caramos-today@caramos", "APPLET"))
    if copy_changed(CAL_USER, lambda: cal_copy(look.get("cal-lunar", False)) or look.get("cal-lunar")):
        dbus("ReloadXlet", "(ss)", (CAL[0], "APPLET"))
    if copy_changed(CC_USER, lambda: cc_copy(look.get("cc-copy"), look.get("cc-tiles", ()), look.get("cc-status"))):
        dbus("ReloadXlet", "(ss)", ("caramos-control-center@caramos", "APPLET"))
        settle(2)
    # After the Control Center has settled: reloaded right behind another applet, it did not come back (VM, 16/12).
    if copy_changed(NOTIF_USER, lambda: notif_copy(look.get("notify")) or look.get("notify")):
        dbus("ReloadXlet", "(ss)", ("notifications@cinnamon.org", "APPLET"))
        settle(1.5)
    trace("enabled-applets")
    if not (SKIP_SAME and LIVE and look["enabled-applets"] == cur):
        gset("org.cinnamon", "enabled-applets", look["enabled-applets"])
        settle(2.5)
    next_id_above(look["enabled-applets"])
    trace("applet settings")
    if "launchers" in look:
        write_setting(LAUNCHERS, "launcherList", look["launchers"])
    for k, v in look["menu"].items():
        write_setting(MENU, k, v)
    set_menu_options(look.get("menu-options"))
    if "calendar" in look:
        for k, v in look["calendar"].items():
            write_setting(CAL, k, v)
    else:
        write_setting(CAL, "use-custom-format", True)
        write_setting(CAL, "custom-format", look["clock"])
        if look.get("clock-tip"):
            write_setting(CAL, "custom-tooltip-format", look["clock-tip"])
    if any(f":{WS[0]}:{WS[1]}" in a for a in look["enabled-applets"]):
        write_setting(WS, "display-type", "buttons")  # buttons, the look's CSS draws them as dots or numbers
    # The taskbar ignores pinned-apps changes until it is reloaded (which keeps its settings file). None on any bar
    # ("Ứng dụng trên thanh" off): Cinnamon has no instance to write to, its settings wait for a look that has one.
    trace("window list")
    gwl_new = copy_changed(GWL_USER, lambda: gwl_copy("gs" not in look) or True)
    if any(f":{GWL[0]}:{GWL[1]}" in a for a in look["enabled-applets"]):
        changed = write_setting(GWL, "pinned-apps", look["pins"]) is not False
        for k, v in look.get("gwl", {}).items():
            if v is not None:  # a key the applet's settings file did not have
                changed = (write_setting(GWL, k, v) is not False) or changed
        if changed or gwl_new or not SKIP_SAME:
            dbus("ReloadXlet", "(ss)", (GWL[0], "APPLET"))
            settle(2)
    trace("themes")
    i = "org.cinnamon.desktop.interface"
    # "Viền cửa sổ", "Góc cửa sổ", "Thanh tiêu đề": Muffin draws the frames with the GTK theme, so a copy of it
    # with the frame's CSS is the GTK and the window theme (frames.gtk); the theme itself when it cannot be made.
    import frames
    if look.get("keep-theme"):  # picked in Cài đặt > Giao diện (engine.by_hand): it stays, without the frame
        theme = look["keep-theme"]
        frames.unused(theme)
    else:
        theme = (frames.gtk(look["theme"], look["frame"]) if look.get("frame") else None) or look["theme"]
        if theme == look["theme"]:
            frames.prune()
    gset(i, "gtk-theme", theme)
    user_gtk4(None if look.get("keep-theme") else look.get("app-buttons"))  # the one picked by hand: its own
    gset(i, "icon-theme", look["icons"])
    import download  # not at login, where only what is on the disk is read
    download.reach_cursor(look["cursor"])
    gset(i, "cursor-theme", look["cursor"])
    if look.get("cursor-size"):
        gset(i, "cursor-size", look["cursor-size"])
    # The font stays the user's own (Cài đặt > Phông chữ), someone who made the text bigger keeps it, unless the look
    # picks one (Cửa sổ, Nâng cao: "Phông chữ", "Cỡ chữ"; set_font(), after the window titles).
    gset("org.cinnamon.theme", "name", look["theme"])
    if nemo_due:
        import threading
        nemo = threading.Thread(target=restart_nemo_desktop, daemon=True)
        nemo.start()
    if BEFORE_THEMES:  # engine.run(css_late): the look's stylesheet, loaded once, after Cinnamon's new theme
        late, globals()["BEFORE_THEMES"] = BEFORE_THEMES, None
        late()
    gset("org.cinnamon.desktop.wm.preferences", "theme", theme)
    gset("org.cinnamon.desktop.wm.preferences", "button-layout", look["buttons"])
    if "gs" in look:
        walls_folder(False)
        for sk, v in look["gs"].items():
            s, k = sk.split(" ")
            if k in CLOCK_GS:
                continue  # only if a look changed them (set_clock_gs)
            cmd = ["gsettings", "reset", s, k] if v == "RESET" else ["gsettings", "set", s, k, v]
            if (s, k) == (BACKGROUND, "picture-uri"):
                before_wallpaper(v)
            subprocess.run(cmd, check=False)
        set_clock_gs({})
    else:
        for schema, key, value in NEMO_LOOK:
            gset(schema, key, value)
        gset("org.x.apps.portal", "color-scheme", look["scheme"])
        gset("org.gnome.desktop.interface", "color-scheme", look["scheme"])
        if look.get("keep-bg"):  # changed by hand (engine.by_hand)
            pass
        elif look.get("bg"):
            before_wallpaper((wallpapers() / look["bg"]).as_uri())
            gset("org.cinnamon.desktop.background", "picture-uri", (wallpapers() / look["bg"]).as_uri())
        elif look.get("own-bg"):  # CaramOS's own wallpaper in the look's half (engine.own_half_uri)
            before_wallpaper(look["own-bg"])
            gset("org.cinnamon.desktop.background", "picture-uri", look["own-bg"])
        else:  # the user's own wallpaper
            own = save_orig()["gs"]["org.cinnamon.desktop.background picture-uri"]
            before_wallpaper(own)
            subprocess.run(["gsettings", "set", "org.cinnamon.desktop.background", "picture-uri", own], check=False)
        walls_folder(True)
        for (sch, key), val in look.get("nemo", {}).items():
            gset(sch, key, val)
        wm_font = "org.cinnamon.desktop.wm.preferences titlebar-font"
        gset(*wm_font.split(" "), look.get("wm-font") or save_orig()["gs"][wm_font])
        set_clock_gs(look)
        if "nemo" not in look:
            for sch, key in MAC_NEMO:
                orig_v = save_orig()["gs"][f"{sch} {key}"]
                subprocess.run(["gsettings", "set", sch, key, orig_v], check=False)
    if not look.get("keep-bg"):
        wallpaper_taken()
    trace("fonts, desktop, follow settings")
    set_font(look.get("font"))
    set_mono_font(look.get("mono-font"))
    set_desktop(look)
    set_scrollbars(look)
    set_hot_corners(look)
    set_lock_screen(look)
    set_notify_place(look)
    set_files(look.get("files"))
    trace("shadows")
    if "shadows" in look and LIVE:
        set_shadows({k: list(v) for k, v in look["shadows"].items()})
    if "gs" in look:
        settle(2)
        lotus = save_orig().get("lotus-icons", "Auto")
    else:
        colour = tray_colour_now(look)
        # Before the desktop starts there is no bar to ask: the V of the mode (CaramOS's look, engine.first_login,
        # has the mode's text on its bar).
        lotus = lotus_icons_for(colour, look["scheme"]) if colour else lotus_icons() if LIVE else "Auto"
    tray_theme = tray_icon_theme(look["icons"], lotus)
    if tray_theme != look["icons"]:
        gset("org.cinnamon.desktop.interface", "icon-theme", tray_theme)
    tray_apps_again(drawn_with[0].strip("'"), tray_theme)
    redraw = drawn_with != [run("gsettings", "get", *k.split(" ")) for k in LOTUS_DRAWN_WITH]
    input_method_back_in_tray(look["enabled-applets"], restart=set_lotus_icons(lotus, own="gs" in look) or redraw,
                              moved=not (SKIP_SAME and look["enabled-applets"] == cur))
    if nemo:
        nemo.join(10)
    trace("done")


