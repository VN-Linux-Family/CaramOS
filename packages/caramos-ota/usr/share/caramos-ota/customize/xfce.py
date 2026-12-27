#!/usr/bin/python3
"""CaramOS Looks on Xfce (design 7.12): the look written where Xfce keeps it.

The engine composes a look the same way on both desktops; this file writes it for Xfce 4.18 (CaramOS Xfce):

- GTK theme: the look's colours, spacing and corners are CSS in a theme of the account's own, a "layer"
  (~/.local/share/themes/caramos-look-a or -b) that imports the look's GTK theme and adds the CSS the modules make
  for Xfce. Every GTK 3 program reloads its theme when xsettings' /Net/ThemeName changes, the panel, Whisker and
  docklike too, but not when the files of the theme in use change: each look goes to the other name.
- xsettings: icons, cursor (not the font: the user's own); xfwm4: the window frames of the theme (when it has some), the buttons, the
  title font, the shadow; xfce4-desktop: the wallpaper of every monitor and workspace; Whisker (plugin 1 of the
  panel): the Start button's logo and the menu's view; Nemo, as on Cinnamon.
- CaramOS's own look uses no layer: the theme of CaramOS's style (light or dark, as Control Center's dark mode
  sets it) and the account's settings back to CaramOS's defaults (CARAMOS_XDG), except the wallpaper,
  which goes back to the one from before the first look.

Every value goes through xfconf-query, so the running desktop takes it at once, as Xfce's own settings do.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

import motion

HOME = pathlib.Path.home()
STATE = HOME / ".local/share/caramos/look"
ORIG = STATE / "orig-xfce.json"
NO_TASKS = HOME / ".config/caramos/look/no-tasks"  # engine.NO_TASKS: the look has no dock nor window list
THEMES = HOME / ".local/share/themes"
THEME_DIRS = (THEMES, HOME / ".themes", pathlib.Path("/usr/share/themes"))
LAYERS = ("caramos-look-a", "caramos-look-b")
OTA_XFCE = pathlib.Path("/usr/share/caramos-ota/xfce")
# CaramOS's own theme imports the islands on Xfce (hook 0170 of the ISO); a layer over it must leave them out
# unless the look's taskbar is the islands.
ISLANDS_IMPORT = re.compile(r'[ \t]*@import url\("file:///usr/share/caramos-ota/xfce/panel-islands(?:-dark)?\.css"\);'
                            r'[ \t]*\n?')
CSS_URL = re.compile(r'url\((["\']?)(?![a-zA-Z][a-zA-Z0-9+.-]*:)([^"\')]+)\1\)')
CSS_IMPORT = re.compile(r'@import\s+(["\'])(?![a-zA-Z][a-zA-Z0-9+.-]*:)([^"\']+)\1')

# The three buttons at the right, as Cinnamon's (engine.wm_buttons: ":minimize,maximize,close"). CaramOS Xfce's own
# layout (xfwm4.xml, "O|HMC") also has the window menu button at the left, which no Cinnamon look draws (round 3,
# 20/12): the menu is still on a right click on the title bar and on Alt+Space, on both desktops.
WM_RIGHT = "|HMC"
WM_LEFT = "CHM|"     # close, minimise, maximise at the left, as macOS has them
TERMINAL_MARK = "xfce-terminal-font.json"  # in apply.STATE: Terminal's "Dùng phông chữ hệ thống" before the look's
# "Nút trên thanh tiêu đề" other than all three: the same layouts without the buttons left out (H minimise, M maximise)
WM_KEEP = {"min_close": "M", "close": "HM"}
SHADOW_OPACITY = {"soft": 35, "medium": 60}  # xfwm4's frame shadow; CaramOS's own is 50 (xfwm4.xml)
WHISKER = "/plugins/plugin-1"
# The CaramOS look's Start button on Xfce: xfce4-caramos-plugin's launcher (owner, 15/12), the same as Cinnamon's. Its
# command turns the panel's Start plugin into it or back into Whisker (keeping the plugin's number and settings,
# button-icon too), and points Alt+F1 at the right one. Without it (an older xfce4-caramos-plugin) Whisker stands in,
# set out as a grid (whisker_launcher, LAUNCHER_VIEW).
LAUNCHER = "caramos-launcher"
LAUNCHER_VIEW = 0
MENU_OPACITY = 99  # the CaramOS look's launcher: round corners need < 100, and Whisker fades its text below it


def query(*args):
    """xfconf-query with args. On engine.py's runs (apply.SKIP_SAME) the forms this file uses go over Xfconf's D-Bus
    API in-process instead: a light/dark switch made 74 of them, 62 ms each on a slow machine."""
    import apply as cinnamon
    if cinnamon.SKIP_SAME:
        done = query_dbus(args)
        if done is not None:
            return done
    return subprocess.run(["xfconf-query", *args], capture_output=True, text=True)


# xfconf-query's -t types, as GVariant types.
XFCONF_TYPES = {"int": "i", "uint": "u", "bool": "b", "string": "s", "double": "d", "int64": "x", "uint64": "t"}


def xfconf_call(method, signature, args, raw=False):
    """A call to xfconfd (org.xfce.Xfconf), which D-Bus starts if needed, as for xfconf-query. raw: its answer as a
    GLib.Variant, types kept."""
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    answer = bus.call_sync("org.xfce.Xfconf", "/org/xfce/Xfconf", "org.xfce.Xfconf", method,
                           GLib.Variant(signature, args), None, Gio.DBusCallFlags.NONE, 5000, None)
    return answer if raw else answer.unpack()


def xfconf_text(value):
    """A value from Xfconf as xfconf-query prints it; None for one it may print otherwise (a double)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, str)):
        return str(value)
    return None


# engine.py's runs: each channel's values, read once (GetAllProperties), so a value already so is not written again and
# a read costs no round trip. Not xfce4-panel's: the panel writes its own when it starts again.
XFCONF_KNOWN = {}
XFCONF_UNCACHED = {"xfce4-panel"}


def xfconf_known(channel):
    if channel in XFCONF_UNCACHED:
        return None
    if channel not in XFCONF_KNOWN:  # {property: its GLib.Variant, types kept (an int is not a uint)}
        values = xfconf_call("GetAllProperties", "(ss)", (channel, "/"), raw=True).get_child_value(0)
        XFCONF_KNOWN[channel] = {values.get_child_value(i).get_child_value(0).get_string():
                                 values.get_child_value(i).get_child_value(1).get_variant()
                                 for i in range(values.n_children())}
    return XFCONF_KNOWN[channel]


def query_dbus(args):
    """query(*args) in-process, as subprocess.run would give it back (returncode, stdout, stderr); None for any other
    form, or when it cannot (no bus): xfconf-query then."""
    from types import SimpleNamespace
    from gi.repository import GLib
    a = list(args)
    done = lambda code=0, out="": SimpleNamespace(returncode=code, stdout=out, stderr="")  # noqa: E731
    try:
        if len(a) == 5 and a[0] == "-c" and a[2:4] == ["-l", "-p"]:
            names = sorted(xfconf_call("GetAllProperties", "(ss)", (a[1], a[4]))[0])
            return done(out="".join(f"{n}\n" for n in names))
        if len(a) < 4 or a[0] != "-c" or a[2] != "-p":
            return None
        channel, prop, rest = a[1], a[3], a[4:]
        known = xfconf_known(channel)
        if not rest:
            if known is not None:
                if prop not in known:
                    return done(1)
                value = known[prop].unpack()
            else:
                try:
                    value = xfconf_call("GetProperty", "(ss)", (channel, prop))[0]
                except GLib.Error:
                    return done(1)  # no such property
            items = value if isinstance(value, list) else None
            texts = [xfconf_text(v) for v in (items if items is not None else [value])]
            if None in texts:
                return None
            if items is not None:
                return done(out=f"Value is an array with {len(texts)} items:\n\n" + "".join(f"{t}\n" for t in texts))
            return done(out=texts[0] + "\n")
        if rest in (["-r"], ["-r", "-R"]):
            if known is not None:
                under = prop.rstrip("/") + "/"
                gone = [k for k in known if k == prop or (rest == ["-r", "-R"] and k.startswith(under))]
                if not gone:
                    return done()  # nothing to drop
                for k in gone:
                    del known[k]
            try:
                xfconf_call("ResetProperty", "(ssb)", (channel, prop, rest == ["-r", "-R"]))
            except GLib.Error:
                pass  # nothing to drop, as xfconf-query
            return done()
        if rest[:1] != ["-n"]:
            return None
        rest = rest[1:]
        array = rest[:1] == ["-a"]
        rest = rest[1:] if array else rest
        if not rest or len(rest) % 4 or (len(rest) > 4 and not array):
            return None
        values = []
        for i in range(0, len(rest), 4):
            t, typ, s_, text = rest[i:i + 4]
            if t != "-t" or s_ != "-s" or typ not in XFCONF_TYPES:
                return None
            code = XFCONF_TYPES[typ]
            v = text == "true" if code == "b" else float(text) if code == "d" else text if code == "s" else int(text)
            values.append(GLib.Variant(code, v))
        value = GLib.Variant("av", values) if array else values[0]
        if known is not None and prop in known and known[prop].equal(value):
            return done()  # already so, type included
        xfconf_call("SetProperty", "(ssv)", (channel, prop, value))
        if known is not None:
            known[prop] = value
        return done()
    except Exception:
        return None


def get(channel, prop):
    """The value of a property: a string, a list of strings for an array, None when it has none."""
    r = query("-c", channel, "-p", prop)
    if r.returncode != 0:
        return None
    lines = r.stdout.splitlines()
    if lines and lines[0].startswith("Value is an array with"):
        return [line for line in lines[1:] if line != ""]
    return r.stdout.rstrip("\n")


# The Whisker settings the CaramOS look's launcher changes (engine.XFCE_WHISKER), with their xfconf types.
WHISKER_KEYS = {"position-search-alternate": "bool", "show-command-settings": "bool", "show-command-lockscreen": "bool",
                "show-command-logout": "bool", "profile-shape": "int", "default-category": "int",
                "launcher-icon-size": "int", "menu-width": "int", "menu-height": "int", "sort-categories": "bool"}
# Every other look has Whisker exactly as it was (owner, 15/12: CaramOS cổ điển, Windows, macOS, Unity keep today's
# Whisker): before the launcher changes them, these keys' values are kept in WHISKER_BEFORE, and the next look that is
# not the launcher puts them back as they were (None: the account had none) and drops the file.
WHISKER_SAVED = {**WHISKER_KEYS, "menu-opacity": "int", "view-mode": "int"}
WHISKER_BEFORE = STATE / "whisker-before.json"
# Whisker 2.8 sorts its groups by name unless /sort-categories is off; then they follow the menu's <Layout>. This
# account's own merged menu puts "CaramOS" first and Settings last, as the classic Start menu, and keeps Xfce's own
# top entries where xfce-applications.menu puts them (the desktop's right-click menu reads the same layout).
MENU_ORDER = HOME / ".config/menus/applications-merged/caramos-looks-order.menu"
MENU_ORDER_XML = """<!DOCTYPE Menu PUBLIC "-//freedesktop//DTD Menu 1.0//EN"
 "http://www.freedesktop.org/standards/menu-spec/1.0/menu.dtd">
<!-- Written by CaramOS Looks for the CaramOS look's launcher on Xfce; removed with any other look. -->
<Menu>
  <Name>Applications</Name>
  <Layout>
    <Filename>xfce4-run.desktop</Filename>
    <Separator/>
    <Filename>xfce4-terminal-emulator.desktop</Filename>
    <Filename>xfce4-file-manager.desktop</Filename>
    <Filename>xfce4-mail-reader.desktop</Filename>
    <Filename>xfce4-web-browser.desktop</Filename>
    <Separator/>
    <Menuname>CaramOS</Menuname>
    <Merge type="menus"/>
    <Menuname>Settings</Menuname>
    <Separator/>
    <Merge type="files"/>
    <Separator/>
    <Filename>xfce4-about.desktop</Filename>
    <Filename>xfce4-session-logout.desktop</Filename>
  </Layout>
</Menu>
"""


def menu_order(on):
    """Write or remove MENU_ORDER (Whisker and garcon reload by themselves when it changes)."""
    if on:
        MENU_ORDER.parent.mkdir(parents=True, exist_ok=True)
        if not MENU_ORDER.exists() or MENU_ORDER.read_text(encoding="utf-8") != MENU_ORDER_XML:
            MENU_ORDER.write_text(MENU_ORDER_XML, encoding="utf-8")
    elif MENU_ORDER.exists():
        MENU_ORDER.unlink()


def start_button(look):
    """The panel plugin the look's Start button is: "caramos-launcher" for the CaramOS look's launcher, "whiskermenu"
    for every other look; None when xfce4-caramos-plugin has no launcher (nothing to switch: Whisker it is)."""
    if not shutil.which(LAUNCHER) or not (PLUGINS / f"{LAUNCHER}.desktop").is_file():
        return None
    return LAUNCHER if look.get("launcher") else "whiskermenu"


def use_start_button(start):
    """caramos-launcher --use: the Start plugin made `start` (it restarts the panel only if that changes it) and Alt+F1
    pointed at it, if Alt+F1 runs one of the two."""
    if start:
        before = panel_pid()
        try:
            subprocess.run([LAUNCHER, "--use", "launcher" if start == LAUNCHER else "whisker"], capture_output=True,
                           timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if before and panel_pid() != before:  # it started the panel itself, not start_panel()
            panel_above_soon()


def whisker_launcher(whisker, view, opacity):
    """Whisker set out as the CaramOS look's launcher, its settings from before kept once (WHISKER_BEFORE)."""
    if not WHISKER_BEFORE.exists():
        before = {key: get(PANEL, f"{WHISKER}/{key}") for key in WHISKER_SAVED}
        WHISKER_BEFORE.parent.mkdir(parents=True, exist_ok=True)
        WHISKER_BEFORE.write_text(json.dumps(before, indent=1), encoding="utf-8")
    for key, value in {**whisker, "view-mode": view, "menu-opacity": opacity}.items():
        if value is not None:
            put(PANEL, f"{WHISKER}/{key}", WHISKER_SAVED[key], value)


def whisker_back():
    """Whisker's settings as they were before the CaramOS look's launcher (WHISKER_BEFORE), if it changed them.
    -> whether it did."""
    try:
        before = json.loads(WHISKER_BEFORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    for key, typ in WHISKER_SAVED.items():
        value = before.get(key) if isinstance(before, dict) else None
        if value is None:
            reset(PANEL, f"{WHISKER}/{key}")
        else:
            put(PANEL, f"{WHISKER}/{key}", typ, value == "true" if typ == "bool" else int(value) if typ == "int"
                else value)
    WHISKER_BEFORE.unlink(missing_ok=True)
    return True


def put(channel, prop, typ, value):
    """Set a property, creating it if needed; a list makes an array of `typ`."""
    args = ["-c", channel, "-p", prop, "-n"]
    if isinstance(value, list):
        args.append("-a")
        for v in value:
            args += ["-t", typ, "-s", fmt(v)]
    else:
        args += ["-t", typ, "-s", fmt(value)]
    r = query(*args)
    if r.returncode != 0:
        raise OSError(f"xfconf-query {channel} {prop}: {r.stderr.strip()}")


def put_empty(channel, prop):
    """An empty array: xfconf-query makes none (an array needs a value), Xfconf's own call does."""
    r = subprocess.run(["gdbus", "call", "--session", "--dest", "org.xfce.Xfconf", "--object-path", "/org/xfce/Xfconf",
                        "--method", "org.xfce.Xfconf.SetProperty", channel, prop, "<@av []>"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise OSError(f"Xfconf {channel} {prop}: {r.stderr.strip()}")


def fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def reset(channel, prop, recursive=False):
    """Drop the account's own value: the system's default (CaramOS's /etc/xdg) shows again."""
    query("-c", channel, "-p", prop, "-r", *(["-R"] if recursive else []))


def props(channel, base="/"):
    """The names of the properties under `base` that have a value."""
    r = query("-c", channel, "-l", "-p", base)
    return [line.strip() for line in r.stdout.splitlines() if line.startswith("/")] if r.returncode == 0 else []


# ---------------------------------------------------------------- the theme layer

def theme_path(name):
    return next((d / name for d in THEME_DIRS if (d / name).is_dir()), None)


def has_frames(name):
    t = theme_path(name)
    return bool(t) and (t / "xfwm4" / "themerc").is_file()


def absolute(css, folder):
    """A theme's CSS with its relative addresses made absolute, so a copy elsewhere finds the same files."""
    def url(m):
        return f'url("{(folder / m.group(2)).resolve().as_uri()}")'

    def imp(m):
        return f'@import url("{(folder / m.group(2)).resolve().as_uri()}")'
    return CSS_URL.sub(url, CSS_IMPORT.sub(imp, css))


def base_import(path):
    """The CSS that brings in a theme file: an @import, or, for a file that imports CaramOS's islands, a copy
    without them (its addresses made absolute)."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if not ISLANDS_IMPORT.search(text):
        return f'@import url("{path.resolve().as_uri()}");\n'
    return absolute(ISLANDS_IMPORT.sub("", text), path.parent)


def layer_in_use(current):
    return current if current in LAYERS else None


TOOLTIP_RULE = re.compile(r"(?:^|[}\s])#Tooltip\s*\{([^}]*)\}")


def tooltip_colours(theme):
    """The CSS that gives the Xfce panel's tooltips the colours and corners of `theme`'s Cinnamon #Tooltip ('' when it
    has none). The CaramOS plugin draws them with @caramos_tooltip_bg, @caramos_tooltip_fg and the border-radius of
    #caramos-panel-tooltip (owner 21/12, X18)."""
    sheet = theme / "cinnamon" / "cinnamon.css" if theme else None
    if not sheet or not sheet.is_file():
        return ""
    m = TOOLTIP_RULE.search(sheet.read_text(encoding="utf-8", errors="replace"))
    if not m:
        return ""
    out = ""
    def value(prop):
        found = re.search(rf"(?:^|[;{{\s]){prop}\s*:\s*([^;]+);", m.group(1))
        return found.group(1).strip() if found else None
    for prop, name in (("background-color", "caramos_tooltip_bg"), ("color", "caramos_tooltip_fg")):
        if value(prop):
            out += f"@define-color {name} {value(prop)};\n"
    radius = value("border-radius")
    if radius and re.fullmatch(r"\d+px", radius):
        out += f"#caramos-panel-tooltip {{ border-radius: {radius}; }}\n"
    return out


def write_layer(base, css, current, islands=None, same=False):
    """Write the layer over theme `base` with the modules' CSS, under the name not in use now (`current` is
    /Net/ThemeName; same: under `current` itself, for a session not started yet). islands: 'light' or 'dark' to
    import CaramOS's islands too. -> the layer's name."""
    if same and current in LAYERS:
        name = current
    else:
        name = LAYERS[1] if current == LAYERS[0] else LAYERS[0]
    src = theme_path(base)
    dst = THEMES / name
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    (dst / "index.theme").write_text(
        # Name and Comment in the session's language for the tools that show them (Xfce's Appearance lists the folder).
        "[Desktop Entry]\nType=X-GNOME-Metatheme\nName=CaramOS Looks\nName[vi]=CaramOS Looks\n"
        f"Comment=The look picked in CaramOS Looks, over {base}\n"
        f"Comment[vi]=Giao diện chọn trong CaramOS Looks, trên nền {base}\n\n[X-GNOME-Metatheme]\nGtkTheme={name}\n",
        encoding="utf-8")
    island = ""
    if islands:
        island = f'@import url("{(OTA_XFCE / ("panel-islands-dark.css" if islands == "dark" else "panel-islands.css")).as_uri()}");\n'
    tooltips = tooltip_colours(src)
    for gtk in ("gtk-3.0", "gtk-4.0"):
        for f in ("gtk.css", "gtk-dark.css"):
            theirs = src / gtk / f if src else None
            if not theirs or not theirs.is_file():
                continue
            (dst / gtk).mkdir(exist_ok=True)
            extra = (island + tooltips + css) if gtk == "gtk-3.0" else ""
            (dst / gtk / f).write_text(f"/* CaramOS Looks: {base} and the look's own CSS. */\n"
                                       + base_import(theirs) + extra, encoding="utf-8")
    rc = src / "gtk-2.0" / "gtkrc" if src else None
    if rc and rc.is_file():
        (dst / "gtk-2.0").mkdir()
        (dst / "gtk-2.0" / "gtkrc").write_text(f'include "{rc.resolve()}"\n', encoding="utf-8")
    return name


def drop_layers(keep=None):
    for name in LAYERS:
        if name != keep and (THEMES / name).exists():
            shutil.rmtree(THEMES / name, ignore_errors=True)


# ---------------------------------------------------------------- what was there before the first look

def wallpapers():
    """{property: picture} of every monitor and workspace of xfdesktop."""
    return {p: get("xfce4-desktop", p) for p in props("xfce4-desktop", "/backdrop") if p.endswith("/last-image")}


def shown_first(pictures):
    """The picture of the first monitor in {property: picture}: one named by its output (monitorHDMI-1), as xfdesktop
    shows; monitor0 and the like, the system's defaults, only when there is no other."""
    named = [v for p, v in pictures.items() if v and not re.search(r"/monitor\d+/", p)]
    return next(iter(named or [v for v in pictures.values() if v]), None)


def save_orig():
    """The account's own settings that looks change, kept once (before the first look): the wallpapers, the dock's
    pinned apps, Nemo's bars (NEMO_KEYS) and Lotus's icon colour."""
    orig = {}
    if ORIG.exists():
        try:
            orig = json.loads(ORIG.read_text(encoding="utf-8"))
        except ValueError:
            pass
    if "wallpapers" in orig and "pins" in orig and "nemo" in orig and "lotus-icons" in orig and "nemo-look" in orig:
        return orig
    orig.setdefault("lotus-icons", lotus_now())  # no look set it before this key came: still the account's own
    orig.setdefault("wallpapers", wallpapers())
    orig.setdefault("nemo", {f"{s} {k}": gget(s, k) for s, k in NEMO_KEYS})
    # Nemo's menu bar and side pane (apply.NEMO_LOOK): no look on Xfce changed them before this key came.
    import apply as cinnamon
    orig.setdefault("nemo-look", {f"{s} {k}": gget(s, k) for s, k, _v in cinnamon.NEMO_LOOK})
    orig.setdefault("pins", (read_rc(DOCKLIKE) or docklike_defaults()).get("pinned"))
    ORIG.parent.mkdir(parents=True, exist_ok=True)
    cinnamon.write_whole(ORIG, json.dumps(orig, ensure_ascii=False, indent=1))
    return orig


def lotus_now():
    import apply as cinnamon  # Lotus's settings file is the same on both desktops (xfce.apply is a function here)
    return cinnamon.lotus_icons()


def set_lotus(value, own=False, redraw=False):
    """Lotus's V in the colour the tray's bar needs (engine.xfce_lotus); fcitx5 starts again to draw it, as on
    Cinnamon. own: the account's own colour again, without Looks's links (apply.set_lotus_icons). redraw: the mode or
    the icon set changed: fcitx5 draws its V only when it starts, so "Auto" before and after kept the old V (VM 18/12:
    the black V on mac-dark's dark top bar, after mac-light)."""
    import glob
    import apply as cinnamon
    if cinnamon.set_lotus_icons(value, own=own) or (redraw and glob.glob(cinnamon.LOTUS_LIB)):
        cinnamon.input_method_back_in_tray([], restart=True)


def set_wallpaper(picture):
    found = [p for p in props("xfce4-desktop", "/backdrop") if p.endswith("/last-image")]
    # Live too: a screen plugged in since has nothing of its own in xfconf, and shows another picture.
    found += first_backdrops(found)
    for p in found or ["/backdrop/screen0/monitor0/workspace0/last-image"]:
        put("xfce4-desktop", p, "string", str(picture))


def first_backdrops(there=()):
    """Before xfdesktop first starts (engine.first_login): the wallpaper properties it will make for each screen
    (output name without spaces) and workspace. It makes them from monitor0's image-path, the system's picture, and
    the look's own would not show (VM, 16/12). Written with the zoom xfdesktop gives them itself. Those of `there` are
    left out and keep their zoom."""
    try:
        out = subprocess.run(["xrandr", "--query"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    names = [line.split()[0] for line in out.splitlines() if " connected" in line]
    try:
        spaces = max(1, int(get("xfwm4", "/general/workspace_count") or 4))
    except ValueError:
        spaces = 4
    paths = []
    for name in names:
        for n in range(spaces):
            at = f"/backdrop/screen0/monitor{name.replace(' ', '')}/workspace{n}"
            if f"{at}/last-image" in there:
                continue
            put("xfce4-desktop", f"{at}/color-style", "int", 0)
            put("xfce4-desktop", f"{at}/image-style", "int", 5)
            paths.append(f"{at}/last-image")
    return paths


# ---------------------------------------------------------------- apply

def gset(schema, key, value):
    import apply as cinnamon
    if cinnamon.SKIP_SAME and (cinnamon.gs_same(schema, key, value) or cinnamon.gs_write(schema, key, value)):
        return  # engine.py's runs: in-process, and not at all when already so (apply.gset)
    subprocess.run(["gsettings", "set", schema, key, value], capture_output=True)


def set_font(pick):
    """"Phông chữ", "Cỡ chữ" (apply.follow_font): xsettings' font (and GNOME's, for GTK 4 apps), then the window
    titles, from the font "Chữ tiêu đề" just set (xfwm4's own, bold, when it set none)."""
    import apply as cinnamon

    def write(name):
        if name:
            put("xsettings", "/Gtk/FontName", "string", name)
            gset("org.gnome.desktop.interface", "font-name", name)
        else:
            reset("xsettings", "/Gtk/FontName")
            subprocess.run(["gsettings", "reset", "org.gnome.desktop.interface", "font-name"], capture_output=True)
    cinnamon.follow_font(pick, get("xsettings", "/Gtk/FontName"), write)
    if pick:
        title = get("xfwm4", "/general/title_font") or "Sans Bold 9"
        put("xfwm4", "/general/title_font", "string", cinnamon.title_font(pick, title))


def set_titleless(on):
    """"Ẩn thanh tiêu đề khi phóng to": xfwm4's /general/titleless_maximize, only while picked (follow_setting)."""
    import apply as cinnamon

    def write(value):
        if value is None:
            reset("xfwm4", "/general/titleless_maximize")
        else:
            put("xfwm4", "/general/titleless_maximize", "bool", value == "true")
    cinnamon.follow_setting("xfce-titleless", "true" if on else None,
                            lambda: get("xfwm4", "/general/titleless_maximize"), write)


def set_scrollbars(overlay):
    """"Thanh cuộn" (Cửa sổ): xsettings' /Gtk/OverlayScrolling (GTK's gtk-overlay-scrolling), only while picked
    (follow_setting; unset again when the account had none)."""
    import apply as cinnamon

    def write(value):
        if value is None:
            reset("xsettings", "/Gtk/OverlayScrolling")
        else:
            put("xsettings", "/Gtk/OverlayScrolling", "bool", value == "true")
    cinnamon.follow_setting("xfce-overlay-scrolling", None if overlay is None else ("true" if overlay else "false"),
                            lambda: get("xsettings", "/Gtk/OverlayScrolling"), write)


def set_mono_font(family):
    """"Phông chữ đều" (apply.set_mono_font): xsettings' monospace font, and GNOME's for GTK 4 apps and Terminal."""
    import apply as cinnamon

    def write(name):
        if name:
            put("xsettings", "/Gtk/MonospaceFontName", "string", name)
        else:
            reset("xsettings", "/Gtk/MonospaceFontName")
    cinnamon.follow_font({"family": family} if family else None, get("xsettings", "/Gtk/MonospaceFontName"), write,
                         cinnamon.MONO_MARK)
    # GNOME's key has its own value on Xfce (DejaVu Sans Mono 10, not xsettings' Monospace 10): the same font while one
    # is picked, then exactly the one it had before.
    gnome = "org.gnome.desktop.interface"
    cinnamon.follow_setting("xfce-gnome-mono", get("xsettings", "/Gtk/MonospaceFontName") if family else None,
                            lambda: (gget(gnome, "monospace-font-name") or "").strip("'"),
                            lambda name: gset(gnome, "monospace-font-name", name))
    terminal_follows(bool(family))


def set_notify_place(place):
    """"Thông báo hiện ở" (Khay và trạng thái): xfce4-notifyd's /notify-location, only while picked (follow_setting;
    unset when there was none before)."""
    import engine
    import apply as cinnamon

    def write(value):
        if value is None:
            reset("xfce4-notifyd", "/notify-location")
        else:
            put("xfce4-notifyd", "/notify-location", "string", value)
    want = engine.NOTIFY_PLACE[place][1] if place in engine.NOTIFY_PLACE else None
    cinnamon.follow_setting("xfce-notify-place", want, lambda: get("xfce4-notifyd", "/notify-location"), write)


def set_desktop(look):
    """"Cách đặt ảnh": xfdesktop's image-style of every screen and workspace; "Biểu tượng trên màn hình nền":
    /desktop-icons/style (0: none); "Cỡ biểu tượng trên màn hình nền": /desktop-icons/icon-size. Each the account's own
    unless picked (apply.follow_setting)."""
    import apply as cinnamon
    import engine
    found = []

    def styles():
        """The image-style next to each picture xfdesktop shows, read once and only when needed."""
        if not found:
            have = props("xfce4-desktop", "/backdrop")
            found.extend(p.rsplit("/", 1)[0] + "/image-style" for p in have if p.endswith("/last-image"))
            found.extend(p for p in have if p.endswith("/image-style") and p not in found)
        return found

    def fit(values):  # {property: value, None to unset}: each screen and workspace gets back its own
        for p, v in values.items():
            if v is None:
                reset("xfce4-desktop", p)
            else:
                put("xfce4-desktop", p, "int", int(v))
    style = str(engine.FIT[look["fit"]][1]) if look.get("fit") else None
    cinnamon.follow_setting("xfce-fit", {p: style for p in styles()} if style else None,
                            lambda: {p: get("xfce4-desktop", p) for p in styles()}, fit)

    def icons(value):
        if value is None:
            reset("xfce4-desktop", "/desktop-icons/style")
        else:
            put("xfce4-desktop", "/desktop-icons/style", "int", int(value))
    cinnamon.follow_setting("xfce-desktop-icons", "0" if look.get("desktop-icons") is False else None,
                            lambda: get("xfce4-desktop", "/desktop-icons/style"), icons)

    items = look.get("desktop-items") or {}
    for item, (_nemo, name) in engine.DESKTOP_ITEMS.items():  # "Mục trên màn hình nền"
        at = f"/desktop-icons/file-icons/{name}"

        def shown(value, at=at):
            if value is None:
                reset("xfce4-desktop", at)
            else:
                put("xfce4-desktop", at, "bool", value == "true")
        cinnamon.follow_setting(f"xfce-desktop-{item}", None if item not in items else
                                "true" if items[item] else "false", lambda at=at: get("xfce4-desktop", at), shown)

    def icon_size(value):  # "Cỡ biểu tượng trên màn hình nền": px
        if value is None:
            reset("xfce4-desktop", "/desktop-icons/icon-size")
        else:
            put("xfce4-desktop", "/desktop-icons/icon-size", "uint", int(value))
    size = engine.DESKTOP_ICON_SIZE.get(look.get("desktop-icon-size"))
    cinnamon.follow_setting("xfce-desktop-icon-size", str(size[1]) if size else None,
                            lambda: get("xfce4-desktop", "/desktop-icons/icon-size"), icon_size)

    # "Tự đổi sang ảnh khác trong cùng thư mục": xfdesktop goes through the folder of each screen's picture (last-image), every
    # backdrop-cycle-timer minutes (backdrop-cycle-period 1). One mark for each of the three: a timer changed by hand
    # stays, and the slideshow still goes off.
    every = look.get("slideshow")
    for kind, typ, want in (("enable", "bool", "true"), ("period", "int", "1"), ("timer", "uint", str(every))):
        def cycles(kind=kind):
            return [p.rsplit("/", 1)[0] + "/backdrop-cycle-" + kind for p in styles()]

        def cycle(values, typ=typ):
            for p, v in values.items():
                if v is None:
                    reset("xfce4-desktop", p)
                else:
                    put("xfce4-desktop", p, typ, v == "true" if typ == "bool" else int(v))
        cinnamon.follow_setting(f"xfce-slideshow-{kind}", {p: want for p in cycles()} if every else None,
                                lambda cycles=cycles: {p: get("xfce4-desktop", p) for p in cycles()}, cycle)


def terminal_follows(on):
    """Xfce's Terminal keeps its own font (Monospace 10) unless "Dùng phông chữ hệ thống" is on: on while the look
    picks "Phông chữ đều", then back as it was (TERMINAL_MARK holds that; changed by hand meanwhile, it stays)."""
    import apply as cinnamon
    mark = cinnamon.STATE / TERMINAL_MARK
    if on:
        if not mark.exists():
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.write_text(json.dumps({"was": get("xfce4-terminal", "/font-use-system")}), encoding="utf-8")
        put("xfce4-terminal", "/font-use-system", "bool", True)
        return
    if not mark.exists():
        return
    try:
        was = json.loads(mark.read_text(encoding="utf-8")).get("was")
    except ValueError:
        was = None
    if get("xfce4-terminal", "/font-use-system") == "true":  # not turned off by hand since
        if was is None:
            reset("xfce4-terminal", "/font-use-system")
        else:
            put("xfce4-terminal", "/font-use-system", "bool", was == "true")
    mark.unlink()


# "Tệp" on Thunar (installed beside Nemo on Xfce, the panel's file manager): its last-* settings for each pick,
# as apply.FILES_NEMO for Nemo. Thunar's zoom levels by view.
FILES_THUNAR = (
    ("view", "/last-view", {"icon": "ThunarIconView", "list": "ThunarDetailsView", "compact": "ThunarCompactView"}),
    ("icon_size", "/last-icon-view-zoom-level", {"small": "THUNAR_ZOOM_LEVEL_75_PERCENT",
                                                 "normal": "THUNAR_ZOOM_LEVEL_100_PERCENT",
                                                 "large": "THUNAR_ZOOM_LEVEL_150_PERCENT"}),
    ("icon_size", "/last-details-view-zoom-level", {"small": "THUNAR_ZOOM_LEVEL_25_PERCENT",
                                                    "normal": "THUNAR_ZOOM_LEVEL_38_PERCENT",
                                                    "large": "THUNAR_ZOOM_LEVEL_50_PERCENT"}),
    ("icon_size", "/last-compact-view-zoom-level", {"small": "THUNAR_ZOOM_LEVEL_25_PERCENT",
                                                    "normal": "THUNAR_ZOOM_LEVEL_25_PERCENT",
                                                    "large": "THUNAR_ZOOM_LEVEL_38_PERCENT"}),
    ("sidebar", "/last-side-pane", {"show": "ThunarShortcutsPane", "hide": "void"}),  # void: none (VM 1.5.4)
    ("path", "/last-location-bar", {"buttons": "ThunarLocationButtons", "entry": "ThunarLocationEntry"}),
)


def set_files(files):
    """"Tệp" on Xfce: Nemo's settings (apply.set_files; it opens folders) and Thunar's, each only while picked."""
    import apply as cinnamon
    cinnamon.set_files(files)
    files = files or {}

    def write(prop):
        return lambda v: reset("thunar", prop) if v is None else put("thunar", prop, "string", v)
    for opt, prop, values in FILES_THUNAR:
        cinnamon.follow_setting(f"files thunar {prop}", values.get(files.get(opt)),
                                lambda prop=prop: get("thunar", prop), write(prop))


# "Menu CaramOS" on Xfce (engine.cinnamenu_options): Whisker's setting for each pick ("Kiểu menu" is /view-mode, set
# with the look's view). Icon sizes are Whisker's steps (1: 24 px, 2: 32 px, its own default, 3: 48 px); its own menu
# is 450 x 500. "Nhóm Gần đây" and "Bỏ nhóm" are not here: Whisker hides "Recently Used" only with
# /recent-items-max 0, which empties the list kept, and it has no setting that drops its groups. Values as
# xfconf-query prints them, so that follow_setting sees its own write again.
MENU_WHISKER = (
    ("icon_size", "launcher-icon-size", {"small": "1", "normal": "2", "large": "3"}),
    ("size", "menu-width", {"small": "400", "normal": "450", "large": "560"}),
    ("size", "menu-height", {"small": "440", "normal": "500", "large": "620"}),
)


def set_menu_options(options):
    """"Menu CaramOS" on Whisker: each setting only while picked, the account's own again after (follow_setting)."""
    import apply as cinnamon
    options = options or {}

    def write(prop):
        return lambda v: reset(PANEL, prop) if v is None else put(PANEL, prop, "int", int(v))
    for opt, key, values in MENU_WHISKER:
        prop = f"{WHISKER}/{key}"
        cinnamon.follow_setting(f"menu whisker {key}", values.get(options.get(opt)),
                                lambda prop=prop: get(PANEL, prop), write(prop))


def gget(schema, key):
    import apply as cinnamon
    cinnamon.gs_settle()
    r = subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


# Nemo's settings a Files look may change (apply.MAC_NEMO): the account's own come back without one.
NEMO_KEYS = (("org.nemo.window-state", "start-with-status-bar"), ("org.nemo.preferences", "show-up-icon-toolbar"),
             ("org.nemo.preferences", "show-compact-view-icon-toolbar"),
             ("org.nemo.preferences", "show-edit-icon-toolbar"))


# An icon pack inherits hicolor before Tela-circle (tools/packs.py INHERITS). Xfce's own packages (xfce4-pulseaudio-plugin,
# xfce4-power-manager, xfce4-notifyd) put microphone, volume, battery and notification symbols in hicolor, Cinnamon's
# packages do not: under a pack without its own, Cinnamon showed Tela's and Xfce theirs (the macOS look's Control
# Center, 21/12). The account's hicolor (looked through before the system's) gets Tela's for those names.
SYSTEM_HICOLOR = pathlib.Path("/usr/share/icons/hicolor")
TELA = pathlib.Path("/usr/share/icons/Tela-circle-light")
USER_HICOLOR = HOME / ".local/share/icons/hicolor"


def status_icons_like_cinnamon(icons):
    """Under a CaramOS pack (caramos-*): a link in the account's hicolor to Tela's symbol for each status symbol both
    the system's hicolor and Tela draw, in the same folder; under any other set, those links go."""
    want = {}
    if (icons or "").startswith("caramos-"):
        for f in SYSTEM_HICOLOR.glob("*/status/*-symbolic.*"):
            name = f.name.rsplit(".", 1)[0]
            tela = TELA / "symbolic" / "status" / f"{name}.svg"
            if tela.is_file():
                want[USER_HICOLOR / f.parent.relative_to(SYSTEM_HICOLOR) / f"{name}.svg"] = tela
    for link in USER_HICOLOR.glob("*/status/*-symbolic.svg"):
        if link.is_symlink() and link not in want and str(os.readlink(link)).startswith(str(TELA) + "/"):
            link.unlink()
    for link, tela in want.items():
        if link.is_symlink() and os.readlink(link) == str(tela):
            continue
        if link.exists() and not link.is_symlink():
            continue  # a file of the account's own
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(tela)


def apply(look, orig):
    """Write a look made by engine.xfce_look() (or caramos_look()) into the running Xfce session."""
    current = get("xsettings", "/Net/ThemeName")
    drawn_with = (get("xsettings", "/Net/IconThemeName"), gget("org.gnome.desktop.interface", "color-scheme"))
    if look.get("css") is None:
        name = look["theme"]
    else:
        name = write_layer(look["theme"], look["css"], current, look.get("islands"))
    put("xsettings", "/Net/ThemeName", "string", name)
    # /Gtk/FontName stays the user's own (Cài đặt > Giao diện > Phông chữ), as on Cinnamon, unless the look picks one
    # (after the window titles, below).
    import download  # not at login, where only what is on the disk is read
    download.reach_cursor(look.get("cursor"))
    for prop, key in (("/Net/IconThemeName", "icons"), ("/Gtk/CursorThemeName", "cursor")):
        if look.get(key):
            put("xsettings", prop, "string", look[key])
        else:
            reset("xsettings", prop)
    status_icons_like_cinnamon(look.get("icons"))
    if look.get("cursor-size"):
        put("xsettings", "/Gtk/CursorThemeSize", "int", look["cursor-size"])
    # A theme without frames of its own gets CaramOS's of the same half: not those of the look before (macOS buttons
    # on the Windows look), nor light ones on a dark look.
    frames = next((t for t in (look["theme"], look.get("own-theme")) if t and has_frames(t)), None)
    import frames as frame_themes
    # "Viền cửa sổ", "Góc cửa sổ", "Thanh tiêu đề": a copy of the frames redrawn (frames.xfwm4); as they are otherwise.
    drawn = frame_themes.xfwm4(frames, look["frame"]) if frames and look.get("frame") else None
    if not drawn:
        frame_themes.prune()
    if frames:
        put("xfwm4", "/general/theme", "string", drawn or frames)
    else:
        reset("xfwm4", "/general/theme")
    if look.get("buttons"):
        layout = WM_LEFT if look["buttons"] == "left" else WM_RIGHT
        for gone in WM_KEEP.get(look.get("title-buttons"), ""):
            layout = layout.replace(gone, "")
        put("xfwm4", "/general/button_layout", "string", layout)
    else:
        reset("xfwm4", "/general/button_layout")
    if look.get("title"):
        put("xfwm4", "/general/title_font", "string", look["title"])
    else:
        reset("xfwm4", "/general/title_font")
    set_font(look.get("font"))
    set_mono_font(look.get("mono-font"))
    set_desktop(look)
    set_scrollbars(look.get("overlay-scrolling"))
    set_titleless(look.get("titleless"))
    set_notify_place(look.get("notify-place"))
    set_files(look.get("files"))
    if look.get("shadow") in SHADOW_OPACITY:
        put("xfwm4", "/general/shadow_opacity", "int", SHADOW_OPACITY[look["shadow"]])
    else:
        reset("xfwm4", "/general/shadow_opacity")
    if look.get("keep-bg"):  # changed by hand (engine.by_hand)
        pass
    elif look.get("bg"):
        set_wallpaper(look["bg"])
    else:
        own = dict(orig.get("wallpapers", {}))
        first = shown_first(own)
        if first:
            # Screens that came after orig was kept get the account's picture too: those xfdesktop makes at its first
            # start, and in a new account all of them (its orig is from before the desktop: the system's monitor0 to 2;
            # Windows and back to CaramOS left the Windows picture, 23/12), a monitor plugged in later.
            own.update({p: first for p in (wallpapers() if live() else first_backdrops()) if p not in own})
        for prop, picture in own.items():
            # CaramOS's own wallpaper in the look's half, as on Cinnamon (engine.own_half_uri): CaramOS cổ điển and
            # every look that keeps the account's wallpaper ("caramos"), the CaramOS look's dark half too.
            if picture:
                picture = own_wallpaper(picture, look.get("dark"))
            if picture:
                put("xfce4-desktop", prop, "string", picture)
    if look.get("logo"):
        put("xfce4-panel", f"{WHISKER}/button-icon", "string", look["logo"])
    else:
        reset("xfce4-panel", f"{WHISKER}/button-icon")
    start = start_button(look)
    # Whisker is restyled only to stand in for the launcher; under caramos-launcher it keeps its own settings.
    whisker = (look.get("whisker") or {}) if start != LAUNCHER else {}
    if whisker:
        view = LAUNCHER_VIEW if look.get("launcher") and look.get("view") is None else look.get("view")
        whisker_launcher(whisker, view, look.get("opacity") or MENU_OPACITY)
    else:
        back = whisker_back()
        if look.get("view") is not None:
            put("xfce4-panel", f"{WHISKER}/view-mode", "int", look["view"])
        elif not back:  # put back as it was just now otherwise
            reset("xfce4-panel", f"{WHISKER}/view-mode")
    set_menu_options(look.get("menu-options"))
    # CaramOS first and Settings last: Whisker standing in reads it (sort-categories off), caramos-launcher too.
    menu_order(start == LAUNCHER or whisker.get("sort-categories") is False)
    if look.get("panels"):
        write_panels(look["panels"], look.get("dock"), start)
    else:
        caramos_panels(orig.get("pins"), start, look.get("help"))
    write_clock(look.get("clock"))
    write_status_time(look.get("status-time"))
    write_clock_bold(look.get("clock-bold"))
    write_clock_last(look.get("clock-last"))
    write_launcher(look.get("launcher-options"), start)
    write_start_hidden(look.get("start-hidden"), start)
    write_start_spin(look.get("start-spin"), start)
    write_hot_corner(look.get("hot-corner"))
    if write_start_label(look.get("start-label"), start) and live() and panel_running():
        stop_panel()
        start_panel()
    write_cc_tiles(look.get("cc-tiles"))
    write_today(look.get("today-options"))
    write_status(look.get("cc-status"))
    write_notify(look.get("cc-status"))
    write_workspace_names(look.get("workspace-numbers"))
    use_start_button(start)
    # The mode, where the portal and where Lotus's "Auto" V, GTK 4 and libadwaita read it (as Cinnamon's looks do):
    # said to the portal only, Lotus drew its black V on the dark bars of win-dark and mac-dark (VM, 18/12).
    scheme = "prefer-dark" if look.get("dark") else "default"
    gset("org.x.apps.portal", "color-scheme", scheme)
    gset("org.gnome.desktop.interface", "color-scheme", scheme)
    lotus = look.get("lotus") or orig.get("lotus-icons")  # CaramOS's own look: the account's own colour again
    if lotus:
        redraw = drawn_with != (get("xsettings", "/Net/IconThemeName"), gget("org.gnome.desktop.interface", "color-scheme"))
        set_lotus(lotus, own=not look.get("lotus"), redraw=redraw)
    nemo = look.get("nemo") or {}
    for s, k in NEMO_KEYS:
        value = nemo.get(f"{s} {k}", (orig.get("nemo") or {}).get(f"{s} {k}"))
        if value is not None:
            gset(s, k, value)
    # Nemo as Cinnamon has it under every look: no menu bar, the places in the side pane; the account's own again
    # under CaramOS's own look (no css).
    import apply as cinnamon
    for s, k, v in cinnamon.NEMO_LOOK:
        value = (orig.get("nemo-look") or {}).get(f"{s} {k}") if look.get("css") is None else v
        if value is not None:
            gset(s, k, value)
    if look.get("css") is None:
        drop_layers()
    return name


# CaramOS's default wallpapers by day and in dark mode, which the Xfce Control Center swaps when it changes the mode
# (caramos_xfce_cc/backends/appearance.py): CaramOS's own look in dark has Indigo Night where the account had Sage Mist.
OWN_WALLPAPERS = "/usr/share/backgrounds/CaramOS"
LIGHT_WALLPAPERS = (f"{OWN_WALLPAPERS}/03-sage-mist-2k.jpg", "/usr/share/backgrounds/caramos/default.png",
                    "/usr/share/backgrounds/caramos/03-sage-mist-2k.jpg")
DARK_WALLPAPER = f"{OWN_WALLPAPERS}/02-indigo-night-2k.jpg"


def own_wallpaper(picture, dark):
    """The account's wallpaper in CaramOS's own look, light or dark: CaramOS's default one of that mode in place of
    the other mode's, a picture of the user's own as it is."""
    other = DARK_WALLPAPER if dark and picture in LIGHT_WALLPAPERS else \
        LIGHT_WALLPAPERS[0] if not dark and picture == DARK_WALLPAPER else None
    return other if other and os.path.exists(other) else picture


def caramos_look(own, dark):
    """CaramOS's own look: its theme, icons and cursor in light or dark (engine.own_set()), everything else back
    to CaramOS's defaults, the wallpaper from before the first look."""
    return {"theme": own["theme"], "icons": own["icons"], "cursor": own["cursor"], "buttons": None,
            "title": None, "shadow": None, "dark": dark, "css": None, "bg": None, "logo": None, "view": None, "opacity": None, "whisker": None,
            "nemo": {}, "panels": None, "dock": None, "help": None, "hot-corner": None}


# ---------------------------------------------------------------- panels

PANEL = "xfce4-panel"
DOCKLIKE = HOME / ".config/xfce4/panel/docklike-2.rc"
DOCKLIKE_KEYS = ("iconSize", "forceIconSize", "indicatorStyle", "inactiveIndicatorStyle", "indicatorOrientation",
                 "indicatorColorFromTheme", "indicatorColor", "inactiveColor")
# docklike's indicatorStyle: 0 Bars (the button's width), 1 Dots, 2 Rectangles (a short bar), 3 Ciliora, 4 Circles, 5 None.
INDICATORS = {"pill": 2, "dot": 1, "arrow": 1, "none": 5}
QUIT_WAIT = 5.0


def panels_now(read=None):
    """{panel number: [plugin ids]} of the panels in use. read: where values come from (property -> value, as get()
    for xfce4-panel; xml_channel()'s .get for the login step)."""
    read = read or (lambda prop: get(PANEL, prop))
    out = {}
    for n in read("/panels") or []:
        if str(n).isdigit():
            out[int(n)] = [int(i) for i in read(f"/panels/panel-{n}/plugin-ids") or [] if str(i).isdigit()]
    return out


# What the lock of "Mọi tài khoản" compares at each login on Xfce (engine.live_keys), as SYSTEM_KEYS on Cinnamon.
LIVE_KEYS = (("xsettings", "/Net/ThemeName"), ("xsettings", "/Net/IconThemeName"),
             ("xsettings", "/Gtk/CursorThemeName"), ("xfwm4", "/general/theme"))


def live_keys():
    """The bars and what they hold, the theme, icons, pointer, window frames and wallpapers as they are now."""
    out = {"xfce4-panel bars": json.dumps(panels_now(), sort_keys=True), **{
        f"{channel} {prop}": get(channel, prop) for channel, prop in LIVE_KEYS}}
    out["xfce4-desktop wallpapers"] = json.dumps(wallpapers(), sort_keys=True)
    return out


# Feedback & Help: CaramOS's panels have xfce4-panel's launcher at this id; a look may make it xfce4-caramos-plugin's
# caramos-feedback (engine.XFCE_ITEMS, feedback-1).
HELP, HELP_KIND = 6, "launcher"
OWN = range(100, 300)  # plugins a look writes itself: separators from 100, engine.XFCE_TASKLIST and its pins from 200


def own_plugins():
    """The plugins of OWN the panel has: one xfconf-query for all (once per id made 200, 5 s before the first login's
    desktop on the VM)."""
    have = set(props(PANEL, "/plugins"))
    return [i for i in OWN if f"/plugins/plugin-{i}" in have]


def separators_of(panels):
    return sorted({i for p in panels for i in p["plugins"] if 100 <= i < 200})


TRASH_TEXT = """[Desktop Entry]
Type=Application
Name=Trash
Name[vi]=Thùng rác
Exec=thunar trash:///
Icon=user-trash
NoDisplay=true
"""


CLOCK_KEYS = ("clock-format", "clock-seconds", "clock-lunar")


# "Không gian làm việc: Số" on Xfce: the pager shows the workspaces' names, so the look names them "1", "2"...; the
# account's own names (None: xfwm4's "Workspace 1"...) are kept here meanwhile and come back with any other choice.
WS_NAMES = STATE / "workspace-names.json"


def write_workspace_names(numbers):
    if numbers:
        if not WS_NAMES.exists():
            WS_NAMES.parent.mkdir(parents=True, exist_ok=True)
            WS_NAMES.write_text(json.dumps({"names": get("xfwm4", "/general/workspace_names")}, ensure_ascii=False),
                                encoding="utf-8")
        count = get("xfwm4", "/general/workspace_count")
        put("xfwm4", "/general/workspace_names", "string",
            [str(n) for n in range(1, (int(count) if count and count.isdigit() else 4) + 1)])
    elif WS_NAMES.exists():
        try:
            names = json.loads(WS_NAMES.read_text(encoding="utf-8")).get("names")
        except ValueError:
            names = None
        if isinstance(names, list) and names:
            put("xfwm4", "/general/workspace_names", "string", names)
        else:
            reset("xfwm4", "/general/workspace_names")
        WS_NAMES.unlink()


def write_clock(clock):
    """The look's clock in xfce4-caramos-plugin (engine.xfce_clock): the plugin follows its settings while it runs. None:
    the plugin's own clock again."""
    import engine
    at = f"/plugins/plugin-{engine.XFCE_ITEMS['clock']}"
    for key in CLOCK_KEYS:
        if clock and key in clock:
            put(PANEL, f"{at}/{key}", *clock[key])
        else:
            reset(PANEL, f"{at}/{key}")


def write_status_time(value):
    """The Control Center's "status-time" (engine.xfce_status_time): "keep", or None for the plugin's own (unset)."""
    import engine
    at = f"/plugins/plugin-{engine.XFCE_ITEMS['control-center']}/status-time"
    if value:
        put(PANEL, at, "string", value)
    elif at in props(PANEL, at.rsplit("/", 1)[0]):
        reset(PANEL, at)


def write_clock_last(value):
    """The Control Center's "clock-last" (engine.xfce_clock_last): True, its time after its status icons; None, the
    plugin's own order (unset)."""
    import engine
    at = f"/plugins/plugin-{engine.XFCE_ITEMS['control-center']}/clock-last"
    if value:
        put(PANEL, at, "bool", True)
    elif at in props(PANEL, at.rsplit("/", 1)[0]):
        reset(PANEL, at)


def write_clock_bold(value):
    """The Control Center's "clock-bold" (engine.xfce_clock_bold): False, or None for the plugin's own (unset: bold)."""
    import engine
    at = f"/plugins/plugin-{engine.XFCE_ITEMS['control-center']}/clock-bold"
    if value is False:
        put(PANEL, at, "bool", False)
    elif at in props(PANEL, at.rsplit("/", 1)[0]):
        reset(PANEL, at)


LAUNCHER_PROPS = {"view": "string", "columns": "uint", "icon-size": "uint", "place": "string", "size": "string",
                  "show-recent": "bool", "groups": "string", "opacity": "uint"}
# launcher-2's (engine.launcher2_options): written only when the plugin has launcher-2.
LAUNCHER2_PROPS = {"select": "string", "border": "string", "select-color": "string", "font": "string"}
# launchpad-1's (engine.launchpad_xfce): Launchpad, written only when the plugin has launchpad-1.
LAUNCHPAD_PROPS = {"layout": "string", "pad-columns": "uint", "pad-rows": "uint", "pad-background": "string"}
# launcher-3's (engine.cinnamenu_xfce): "Menu CaramOS", written only when the plugin has launcher-3.
LAUNCHER3_PROPS = {"group-icons": "bool", "start-group": "string", "power-buttons": "bool"}
# launcher-4's (engine.launcher2_options): the Hyprland look's square frame, written only when the plugin has launcher-4.
LAUNCHER4_PROPS = {"frame": "string", "frame-colors": "string"}
# launcher-5's (engine.win11_xfce): the Windows 11 Start (layout=win11), written only when the plugin has launcher-5.
LAUNCHER5_PROPS = {"pin-rows": "uint", "recommended": "uint", "pins": "string"}


def write_start_label(label, start):
    """"Chữ trên nút" (engine.start_label, with launcher-2): the words beside the Start button's icon, on
    caramos-launcher (button-title, button-style) or Whisker (button-title, show-button-title). None: the plugin's
    own again (unset). -> whether Whisker's words changed: Whisker reads its button-title only when it loads (VM,
    16/12: show-button-title it follows at once, a new title never), so the panel has to start again."""
    before = (get(PANEL, f"{WHISKER}/button-title"), get(PANEL, f"{WHISKER}/show-button-title"))
    keys = {"button-title": "string", "button-style": "string"} if start == LAUNCHER else \
        {"button-title": "string", "show-button-title": "bool"}
    have = set(props(PANEL, WHISKER))
    for key, typ in {"button-title": "string", "button-style": "string", "show-button-title": "bool"}.items():
        value = None if label is None or key not in keys else \
            label if key == "button-title" else "icon-text" if key == "button-style" else True
        if value is None:
            if f"{WHISKER}/{key}" in have:
                reset(PANEL, f"{WHISKER}/{key}")
        else:
            put(PANEL, f"{WHISKER}/{key}", typ, value)
    after = (get(PANEL, f"{WHISKER}/button-title"), get(PANEL, f"{WHISKER}/show-button-title"))
    return start != LAUNCHER and label is not None and after[0] != before[0]


def write_start_hidden(hidden, start):
    """"Nút Start: Ẩn" (engine's start-hidden, with start-hidden-1): caramos-launcher's button-hidden, the plugin kept
    so `caramos-launcher` (the Super key) still opens the launcher. Whisker has no such setting: its button stays.
    Otherwise unset (the button shown)."""
    key = f"{WHISKER}/button-hidden"
    if hidden and start == LAUNCHER:
        put(PANEL, key, "bool", True)
    elif key in set(props(PANEL, WHISKER)):
        reset(PANEL, key)


HOT_CORNER = "caramos-hot-corner"  # xfce4-caramos-plugin's (hot-corner-1)
HOT_CORNER_SET = STATE / "hot-corner"  # the corner the look picked, kept for the next login (session_start)
HOT_CORNER_RUNS = False  # this process has started it already


def start_detached(argv):
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def write_hot_corner(corner):
    """"Góc nóng" (Cửa sổ): corner [place, action] (engine.hot_corner_xfce) runs caramos-hot-corner for it now (a new
    one stops the one before) and at each login after (session_start); None stops the one running and keeps none.
    Nothing without the program (a plugin older than hot-corner-1)."""
    global HOT_CORNER_RUNS
    program = shutil.which(HOT_CORNER)
    kept = HOT_CORNER_SET
    if program is None:
        return
    if corner:
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(" ".join(corner) + "\n", encoding="utf-8")
        if live():
            start_detached([program, "--place", corner[0], "--action", corner[1]])
            HOT_CORNER_RUNS = True
    elif kept.exists():
        kept.unlink()
        subprocess.run([program, "--stop"], capture_output=True, timeout=10, check=False)


def session_start():
    """At login (session.py, and engine.session where that has something to do): the corner kept by write_hot_corner,
    if any. Not after a look that engine.session has just put on: write_hot_corner() started it then, and of two that
    start at the same moment both stay."""
    program = shutil.which(HOT_CORNER)
    try:
        place, action = HOT_CORNER_SET.read_text(encoding="utf-8").split()
    except (OSError, ValueError):
        return
    if program and not HOT_CORNER_RUNS:
        start_detached([program, "--place", place, "--action", action])


def write_start_spin(spin, start):
    """"Khế động" (engine's start-spin, with start-spin-1): caramos-launcher's button-spin, the plugin turns the star
    fruit on the pointer, a press and the launcher opening, as the Cinnamon extension. Whisker cannot: unset."""
    key = f"{WHISKER}/button-spin"
    if spin and start == LAUNCHER:
        put(PANEL, key, "bool", True)
    elif key in set(props(PANEL, WHISKER)):
        reset(PANEL, key)


def write_launcher(options, start):
    """The launcher's options (engine.launcher_options) on the Start plugin, while it is caramos-launcher with
    launcher-1: the plugin follows them while it runs. The others back to its defaults (unset)."""
    import apply as cinnamon
    import engine
    if start == LAUNCHER:
        cinnamon.sleep_icon()
    on = start == LAUNCHER and "launcher-1" in engine.plugin_features()
    on2 = start == LAUNCHER and "launcher-2" in engine.plugin_features()
    pad = start == LAUNCHER and "launchpad-1" in engine.plugin_features()
    on3 = start == LAUNCHER and "launcher-3" in engine.plugin_features()
    on4 = start == LAUNCHER and "launcher-4" in engine.plugin_features()
    on5 = start == LAUNCHER and "launcher-5" in engine.plugin_features()
    have = set(props(PANEL, WHISKER))
    for key, typ in {**LAUNCHER_PROPS, **LAUNCHER2_PROPS, **LAUNCHPAD_PROPS, **LAUNCHER3_PROPS,
                     **LAUNCHER4_PROPS, **LAUNCHER5_PROPS}.items():
        value = (options or {}).get(key) if (pad if key in LAUNCHPAD_PROPS else on2 if key in LAUNCHER2_PROPS
                                             else on3 if key in LAUNCHER3_PROPS else on4 if key in LAUNCHER4_PROPS
                                             else on5 if key in LAUNCHER5_PROPS else on) else None
        if value is None:
            if f"{WHISKER}/{key}" in have:
                reset(PANEL, f"{WHISKER}/{key}")
        else:
            put(PANEL, f"{WHISKER}/{key}", typ, value)


def write_status(status):
    """"Khay và trạng thái" on the Control Center of xfce4-caramos-plugin with status-1 (engine.status_xfce): its
    properties, the others unset (the plugin's defaults, the button as CaramOS has it)."""
    import engine
    at = f"/plugins/plugin-{engine.XFCE_ITEMS['control-center']}"
    have = set(props(PANEL, at))
    for prop in engine.XFCE_STATUS_PROPS:
        if status and prop in status:
            put(PANEL, f"{at}/{prop}", *status[prop])
        elif f"{at}/{prop}" in have:
            reset(PANEL, f"{at}/{prop}")


NOTIFYD = "xfce4-notifyd"


def write_notify(status):
    """"Thông báo mới trên thanh" and "Thẻ nhỏ báo thông báo mới": a count on the bar (status's "notify-count") or the
    card ("notify-summary") reads xfce4-notifyd's log, so the log is turned on; it stays (the person's history of
    notifications, xfce4-notifyd's own setting)."""
    if status and ("notify-count" in status or "notify-summary" in status):
        put(NOTIFYD, "/notification-log", "bool", True)
        put(NOTIFYD, "/log-level", "string", "always")


def write_cc_tiles(tiles):
    """"Ô trong bảng" on the Control Center of xfce4-caramos-plugin with cc-tiles: the tiles it shows (engine.xfce_look's
    "cc-tiles", in the plugin's order; [] hides them all, the sliders stay). None, or a plugin without cc-tiles: every
    tile, as the plugin has them by default (unset)."""
    import engine
    at = f"/plugins/plugin-{engine.XFCE_ITEMS['control-center']}/tiles"
    if tiles is None or "cc-tiles" not in engine.plugin_features():
        reset(PANEL, at)
    elif tiles:
        put(PANEL, at, "string", list(tiles))
    else:
        put_empty(PANEL, at)


# caramos-today's properties: (type, the plugin feature that brought it).
TODAY_PROPS = {"lunar": ("bool", "today-1"), "weekday": ("string", "today-1"), "moon": ("bool", "today-2")}


def write_today(options):
    """"Hôm nay" on xfce4-caramos-plugin's caramos-today (today-1; "Hình trăng" today-2): its options not at their
    default (engine.xfce_look's "today-options"); the others, every one the plugin does not have or without the part,
    unset (its own)."""
    import engine
    have = engine.plugin_features()
    options = options or {}
    for key, (typ, feature) in TODAY_PROPS.items():
        at = f"/plugins/plugin-{engine.XFCE_TODAY}/{key}"
        if feature in have and key in options:
            put(PANEL, at, typ, options[key])
        else:
            reset(PANEL, at)


def write_own(panels):
    """The plugins of the panels' "own" (engine.xfce_layout()): the window list of "Hiện tên cửa sổ" and its pins, the
    dock's Trash (and the file it opens: Thunar's trash, as apply.TRASH opens Nemo's on Cinnamon). xfce4-panel takes a
    change of their settings while it runs."""
    import engine
    for p in panels:
        for i, kind, settings in p.get("own", []):
            if i == engine.XFCE_TRASH:
                engine.XFCE_TRASH_FILE.parent.mkdir(parents=True, exist_ok=True)
                engine.XFCE_TRASH_FILE.write_text(TRASH_TEXT, encoding="utf-8")
            put(PANEL, f"/plugins/plugin-{i}", "string", kind)
            for key, (typ, value) in settings.items():
                put(PANEL, f"/plugins/plugin-{i}/{key}", typ, value)


def panel_running():
    return subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", PANEL], stdout=subprocess.DEVNULL).returncode == 0


def panel_pid():
    """The running xfce4-panel's process id, None when none runs: a new one after the panel started again."""
    out = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", PANEL], capture_output=True, text=True).stdout.split()
    return out[0] if out else None


def stop_panel():
    """xfce4-panel --quit with no panel running does not end (seen on 1.7.0 after a change killed halfway): the engine
    held its lock and every later change waited. So only a running panel is asked, and not for longer than QUIT_WAIT."""
    if not panel_running():
        return
    try:
        subprocess.run([PANEL, "--quit"], capture_output=True, timeout=QUIT_WAIT)
    except subprocess.TimeoutExpired:
        pass
    waited = 0.0
    while panel_running() and waited < QUIT_WAIT:
        time.sleep(0.2)
        waited += 0.2
    if panel_running():
        subprocess.run(["pkill", "-u", str(os.getuid()), "-x", PANEL], capture_output=True)
        time.sleep(0.5)
    if panel_running():
        # One that hangs: its handler of SIGTERM only tells the session not to start it again and asks the main loop to
        # end. Left alone, the new panel took itself for a second one and ended, and so did this one once it went on.
        subprocess.run(["pkill", "-KILL", "-u", str(os.getuid()), "-x", PANEL], capture_output=True)
        time.sleep(0.2)


def start_panel():
    subprocess.Popen([PANEL], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, env=panel_env())
    panel_above_soon()


def panel_above_soon():
    """keep_middle_above() in a process of its own: xfce4-panel's windows come a while after it starts (or after the
    session does, at login)."""
    engine_py = str(pathlib.Path(__file__).with_name("engine.py"))
    subprocess.Popen([sys.executable or "python3", engine_py, "panel-above"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


# engine.xfce_layout's bar along a whole edge and the see-through panel in its middle: their snap positions.
MIDDLE_OF = {"p=12": "p=10", "p=11": "p=9"}
# Seconds keep_middle_above() waits at most. It ends as soon as the panels are there, so a long limit costs a login
# nothing: 20 s were too few for a slow disk that starts the whole desktop at once, and two minutes only end the wait
# for a panel that never comes (its monitor is not there).
ABOVE_WAIT = 120.0


def over_bars(read=None):
    """How many panels lie over a bar, in the middle of its edge: the ones xfce_layout gives "struts": False (the apps
    of the CaramOS and Windows looks, a clock in the middle). read: as panels_now()'s; the login step asks with
    xml_channel()'s .get."""
    read = read or (lambda prop: get(PANEL, prop))
    at = [str(read(f"/panels/panel-{n}/position")).split(";")[0] for n in read("/panels") or []]
    return sum(at.count(middle) for bar, middle in MIDDLE_OF.items() if bar in at)


def middle_docks(windows):
    """Of xfce4-panel's windows, [(window id, x, y, width, height)], {the one that lies over a wider one (over_bars):
    the bars that it is over, mostly one}. Told by the bar, not by the screen: with two monitors a bar is as wide as one of them (container, 23/12).
    A panel along the side of the screen only touches the bar's end: half its height is not in the bar."""
    over = {i: [bar for bar, bx, by, bw, bh in windows
                if w < bw and bx <= x and x + w <= bx + bw and by <= y + h / 2 < by + bh] for i, x, y, w, h in windows}
    return {i: bars for i, bars in over.items() if bars}


def belong_to(display, window, bar):
    """xfwm4 raises a window that belongs to another one (WM_TRANSIENT_FOR) together with it. In front once, for a bar
    that was clicked before. A window that goes away in that instant, as at a restart of the panel, is an error of X,
    which without the trap ends this program."""
    from gi.repository import GdkX11
    display.error_trap_push()
    window, bar = (GdkX11.X11Window.foreign_new_for_display(display, xid) for xid in (window, bar))
    if window and bar:  # not gone in the meantime
        window.set_transient_for(bar)
        window.raise_()
    display.error_trap_pop_ignored()


def keep_middle_above(count=None, wait=ABOVE_WAIT):
    """Owner 19/12 (the Windows look): xfwm4 raises a panel that is clicked, so the bar's panel came over the apps'
    see-through one in its middle: they showed pale through it and took no click. The panels over a bar belong to that
    bar (belong_to), so they stay in front of it. Up to 1.7.0.2 they were above every window (_NET_WM_STATE_ABOVE), and
    so also over a film in full screen (26/12): that state is taken off.
    Waits up to `wait` s until xfce4-panel has its `count` of them (over_bars()) and each belongs to its bar, and ends
    then, at once when there are none; how many there are.
    A window keeps it through another resolution, another monitor and another xfwm4. The new windows of a panel that
    something else than start_panel() starts again (xfce4-session after a crash, `xfce4-panel -r`) get it from the
    Control Center inside the panel (xfce4-caramos-plugin, cc-order.h)."""
    count = over_bars() if count is None else count
    if not count:
        return 0
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkX11", "3.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("Wnck", "3.0")
        from gi.repository import Gdk, Gtk, Wnck
    except (ImportError, ValueError):
        return 0
    display = Gdk.Display.get_default()
    screen = Wnck.Screen.get_default() if display else None
    if screen is None:
        return 0
    end = time.monotonic() + wait
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration()
        screen.force_update()
        docks = {w.get_xid(): w for w in screen.get_windows()
                 if w.get_window_type() == Wnck.WindowType.DOCK
                 and (w.get_class_instance_name() or w.get_class_group_name() or "").lower() == PANEL}
        middle = middle_docks([(i, *w.get_geometry()) for i, w in docks.items()])
        done = True
        for i, bars in middle.items():
            owner = docks[i].get_transient()
            if owner is None or owner.get_xid() not in bars:
                belong_to(display, i, bars[0])
                done = False
            if docks[i].is_above():
                docks[i].unmake_above()
                done = False
        if len(middle) >= count and done:
            return len(middle)
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.5)
    return 0


# CaramOS's Xfce defaults: the panels, the menu's favourites, the dock's pins. CaramOS 1.x has them in the first folder,
# the package caramos-settings-xfce (1.7.0) in the second. The first one goes first where it exists, file by file, as in
# the session (/etc/X11/Xsession.d/62caramos-xfce-defaults): beside the package it holds what the administrator changed.
CARAMOS_XDG = ("/etc/xdg/caramos-xfce", "/usr/share/caramos/xfce")


def parts_here():
    """Whether CaramOS's own Xfce is on this computer: its default bars, which every CaramOS Xfce has (1.x in /etc/xdg,
    the package caramos-settings-xfce since 1.7.0). They give the plugins the numbers a look names them by
    (CARAMOS_PANELS). In an Xfce installed beside CaramOS Cinnamon those numbers are other plugins of Linux Mint's bar,
    or none: a look there took the Start button, the tray and the clock away (24/12). engine.xfce_beside()."""
    return any(channel_file(folder, PANEL).is_file() for folder in CARAMOS_XDG)


def panel_env(environ=None):
    """The environment xfce4-panel starts in: ours, with CaramOS's Xfce defaults first in XDG_CONFIG_DIRS when they
    are missing from it (engine.py run from a terminal, over ssh, by a service). Without them the Start menu reads
    Xfce's own favourites, which CaramOS hides, drops every one it cannot show and saves the empty list for good:
    Favourites stays empty after every later login. A session from before the package came has the first folder only:
    the second goes right after it."""
    env = dict(os.environ if environ is None else environ)
    dirs = [d for d in (env.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if d]
    at, missing = 0, False
    for folder in CARAMOS_XDG:
        if folder in dirs:
            at = dirs.index(folder) + 1
        elif os.path.isdir(folder):
            dirs.insert(at, folder)
            at, missing = at + 1, True
    if missing:
        env["XDG_CONFIG_DIRS"] = ":".join(dirs)
    return env


def docklike_defaults():
    """CaramOS's docklike.rc, as a new account's dock finds it: the first folder that has the file."""
    files = (pathlib.Path(folder, "xfce4/panel/docklike.rc") for folder in CARAMOS_XDG)
    return next((read_rc(f) for f in files if f.is_file()), {})


def read_rc(path):
    """[user] of a docklike rc -> {key: value} in order."""
    out = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            k, eq, v = line.partition("=")
            if eq and not line.startswith(("[", "#")):
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def write_rc(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[user]\n" + "".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")


def pins_now():
    """The apps pinned to the dock as they are now, as desktop ids; None when docklike's file does not say."""
    pinned = (read_rc(DOCKLIKE) or docklike_defaults()).get("pinned")
    return None if pinned is None else pin_ids(pinned)


def pins_default():
    return pin_ids(docklike_defaults().get("pinned"))


def pins_shown():
    return True  # docklike's file stays when its bar goes


def pin_ids(pinned):
    """docklike's "pinned" ("firefox;nemo;") as desktop ids."""
    return [p if p.endswith(".desktop") else f"{p}.desktop" for p in str(pinned or "").split(";") if p.strip()]


def docklike_values(dock):
    """The account's docklike settings with the look's on top (dock: {"icon", "indicator", "pins", "vertical", "top"}), or
    CaramOS's own (dock None) with the account's pins kept."""
    mine = read_rc(DOCKLIKE) or docklike_defaults()
    if dock is None:
        ours = docklike_defaults()
        new = {k: v for k, v in mine.items() if k not in DOCKLIKE_KEYS}
        new.update({k: v for k, v in ours.items() if k in DOCKLIKE_KEYS})
        return new
    new = dict(mine)
    new.update(iconSize=str(dock["icon"]), forceIconSize="true")
    style = INDICATORS.get(dock.get("indicator"), 1)
    inactive = INDICATORS.get(dock.get("inactive_indicator"), style)  # the apps not in front, when they differ
    new.update(indicatorStyle=str(style), inactiveIndicatorStyle=str(inactive),
               indicatorColorFromTheme="false",
               # docklike's 1 bottom, 3 top, 4 left: the screen's side of the button
               indicatorOrientation="4" if dock.get("vertical") else "3" if dock.get("top") else "1")
    # docklike takes rgb(r,g,b); "from theme" gives nothing with the look's theme layer (seen on 0.4.2).
    for key, colour in (("indicatorColor", dock.get("color")), ("inactiveColor", dock.get("inactive"))):
        c = str(colour or "").lstrip("#")
        if re.fullmatch(r"[0-9a-fA-F]{6}", c):
            new[key] = "rgb({},{},{})".format(*(int(c[i:i + 2], 16) for i in (0, 2, 4)))
    if dock.get("pins"):
        new["pinned"] = ";".join(p[:-len(".desktop")] if p.endswith(".desktop") else p for p in dock["pins"]) + ";"
    return new


DOCK_OPEN = 6  # apps open beside the pinned ones that the dock keeps room for (no re-fit as apps open: a
# new icon size needs a panel restart, too much for every window)
DOCK_MIN_ICON = 24


def dock_fit(icon, width, apps, side, gap):
    """The dock's icon size on a screen width px wide (None: unknown, icon as it is), when the corners take side px each
    (engine.XFCE_DOCK_SIDE) and the dock holds apps buttons: the biggest that keeps the dock clear of the corners, never
    over icon nor under DOCK_MIN_ICON (what 1366 px with the long clock needs). An app every icon + gap px, as on
    Cinnamon (dock/xfce.css); the shelf adds 8 px at each end and the line before the trash 21 px; 8 px stay free each
    side."""
    if not width or apps <= 0:
        return icon
    room = width - 2 * side - 2 * 8 - 2 * 8 - 21
    return max(DOCK_MIN_ICON, min(icon, room // apps - gap))


def fitted(panels, dock):
    """(panels, dock) with the dock's icons sized to the screen (dock_fit) when the dock has a panel in each corner
    (engine.xfce_layout, "fit"): the three panels as much lower as the icons are smaller, so that they still line up."""
    panel = next((p for p in panels if p.get("fit")), None)
    if dock is None or panel is None:
        return panels, dock
    apps = len([p for p in (dock.get("pins") or read_rc(DOCKLIKE).get("pinned", "").split(";")) if p])
    import engine
    apps += engine.XFCE_TRASH in panel["plugins"]  # "Thùng rác" after the apps
    icon = dock_fit(dock["icon"], screen_width(), apps + DOCK_OPEN, panel["fit"], dock.get("gap", 16))
    less = dock["icon"] - icon
    if not less:
        return panels, dock
    # The Trash launcher takes the panel's icon size: the middle panel's as small as the dock's icons.
    return ([{**p, "size": p["size"] - less, **({"icon": icon} if p is panel else {})} if p["slot"] == panel["slot"]
             else p for p in panels],
            {**dock, "icon": icon})


def screen_width():
    """The primary monitor's width in px (xrandr: the first monitor when none is primary), None without a display
    (before the desktop starts, in tests). Asked of xrandr, never of GDK in this process: GDK 3 there would keep GTK 4
    (CaramOS Looks' window, the tests) from loading after it."""
    if not os.environ.get("DISPLAY"):
        return None
    try:
        out = subprocess.run(["xrandr", "--query"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.findall(r"^\S+ connected( primary)? (\d+)x\d+\+\d+\+\d+", out, re.M)
    pick = next((w for primary, w in found if primary), found[0][1] if found else None)
    return int(pick) if pick else None


# The picture of a bar's strip (engine.xfce_strips, wallimg.strip): full<the screen's width when it was made>-<name>.
STRIP_PICTURE = re.compile(r"full(?P<width>[0-9]+)-strip-[^/]+\.png")


def strips_to_screen(values=None):
    """A bar's strip is a picture as wide as the screen was when the look was put on (engine.xfce_strip_panels). When
    the screen has another width now (screen_width(), as the engine asks it), the picture is made again at that
    width and the bar gets it; the panel shows it at once. values: xml_channel("xfce4-panel") instead of asking
    xfconfd. xrandr is asked only when a bar has such a picture. -> the numbers of the bars that got a new one."""
    read = values.get if values is not None else (lambda prop: get(PANEL, prop))
    found = {}
    for n in read("/panels") or []:
        at = f"/panels/panel-{n}"
        image = read(f"{at}/background-image") if str(n).isdigit() else None
        if str(read(f"{at}/background-style")) == "2" and image:
            m = STRIP_PICTURE.fullmatch(pathlib.Path(image).name)
            if m:
                found[int(n)] = (image, int(m["width"]))
    width = screen_width() if found else None
    changed = []
    for n, (image, made) in found.items() if width else ():
        if made == width:
            continue
        import wallimg
        new = wallimg.restretch(image, width)
        if new:
            try:
                put(PANEL, f"/panels/panel-{n}/background-image", "string", str(new))
            except OSError:
                continue
            changed.append(n)
    return changed


def live():
    """False while a look is set before the desktop starts (apply.LIVE, engine.first_login): xfce4-panel is not up
    yet and reads its settings when the session starts it."""
    import apply as cinnamon
    return cinnamon.LIVE


def panel_settings(p):
    """[(setting, xfconf type, value)] of a look's panel (engine.xfce_layout()), but for the plugins it holds."""
    out = [("position", "string", f"p={p['position']};x=0;y=0"),
           ("length", "uint", p["length"]),
           ("length-adjust", "bool", p["length"] != 100),
           ("position-locked", "bool", True),
           ("mode", "uint", 1 if p["vertical"] else 0),
           ("size", "uint", p["size"]),
           ("icon-size", "uint", p["icon"]),
           ("autohide-behavior", "uint", p["autohide"])]
    if p.get("struts") is False:  # over another bar (the clock in the middle): it takes no room of its own
        out.append(("disable-struts", "bool", True))
    if p["background"] == "theme":  # the look's CSS paints the panel window
        out.append(("background-style", "uint", 0))
    elif isinstance(p["background"], dict):  # a picture: a bar's strip (engine.xfce_strips)
        out += [("background-image", "string", p["background"]["image"]), ("background-style", "uint", 2)]
    else:
        out += [("background-style", "uint", 1),
                ("background-rgba", "double", [round(float(v), 4) for v in p["background"]])]
    return out


def write_panels(panels, dock, start=None):
    """The look's panels (engine.xfce_layout()), numbered from 1 in that order, and docklike's settings. Panels are
    written with xfce4-panel stopped and started again (it reads which plugins a panel holds only when it starts),
    once per look; a look that keeps every panel's plugins is written into the running panel. start: the Start
    plugin's type (start_button), written while the panel is stopped so the switch costs no second restart."""
    panels, dock = fitted(panels, dock)
    want = {n: p["plugins"] for n, p in enumerate(panels, start=1)}
    rc = docklike_values(dock)
    # A plugin of the look's own that changes kind under its id (the pager and caramos-workspaces at 250): xfce4-panel
    # makes its plugins only when it starts.
    kinds = {i: kind for p in panels for i, kind, _s in p.get("own", [])}
    restart = want != panels_now() or rc != read_rc(DOCKLIKE) or any(
        get(PANEL, f"/plugins/plugin-{i}") not in (None, kind) for i, kind in kinds.items())
    running = live()  # before the desktop starts: written as for a restart, no panel to stop or start
    speeds = motion.bars_written(list(want))  # Hiệu ứng chuyển động Nhẹ or Tắt: autohidden bars show at once
    if restart and running:
        stop_panel()
    try:
        for n, p in enumerate(panels, start=1):
            if restart:
                reset(PANEL, f"/panels/panel-{n}", recursive=True)
            at = f"/panels/panel-{n}"
            for key, typ, value in panel_settings(p):
                put(PANEL, f"{at}/{key}", typ, value)
            if n in speeds:
                put(PANEL, f"{at}/popdown-speed", "uint", int(speeds[n]))
            put(PANEL, f"{at}/plugin-ids", "int", p["plugins"])
            if TRAY in p["plugins"]:
                # Owner (17/12): the tray's icons were 20 px (CaramOS Xfce's own), Cinnamon's 16 on the same bar
                put(PANEL, f"/plugins/plugin-{TRAY}/icon-size", "uint", p.get("tray", 16))
        if restart and start:
            put_start(start)
        if restart:
            for i in own_plugins():
                reset(PANEL, f"/plugins/plugin-{i}", recursive=True)
            for i in separators_of(panels):
                put(PANEL, f"/plugins/plugin-{i}", "string", "separator")
                put(PANEL, f"/plugins/plugin-{i}/expand", "bool", True)
                put(PANEL, f"/plugins/plugin-{i}/style", "uint", 0)
            put(PANEL, "/panels", "int", list(want))
            write_rc(DOCKLIKE, rc)
        write_own(panels)
        PANELS_MARK.parent.mkdir(parents=True, exist_ok=True)
        PANELS_MARK.touch()
    finally:
        if restart and running:
            start_panel()
    edges = {side for side, pos in EDGES.items() for p in panels if p["position"] in pos and not p["autohide"]}
    if edges and running:
        clear_of_bars(edges)
    return restart


# Snap positions along the top or the left edge: the whole edge (engine.XFCE_EDGES), and along the top its left
# corner, middle and right corner (engine.XFCE_ISLANDS_TOP: the Thanh trên's two islands, a taskbar on top).
EDGES = {"top": (11, 6, 9, 2), "left": (5,)}
BARS_WAIT = 4.0  # seconds for the bars to hold their room once the panel is back


def clear_of_bars(edges, wait=BARS_WAIT):
    """Move the windows out from under a new top or left bar (edges: "top", "left"). xfwm4 leaves windows where they
    are when a bar comes, Cinnamon moves them: on the macOS look the title bar of a window, CaramOS Looks's own too, sat
    under the top bar, and on Unity the left side of one under the bar. Once the bars hold their room (the work area
    has moved), a window whose top or left edge is in that room moves to its edge; its size stays. GDK 3 does it here,
    in this process; without a display, nothing."""
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkX11", "3.0")
        from gi.repository import Gdk, GdkX11  # noqa: F401 (GdkX11: the windows' get_xid())
        if not Gdk.init_check([])[0]:
            return
    except (ImportError, ValueError, TypeError):
        return
    display, screen = Gdk.Display.get_default(), Gdk.Screen.get_default()
    if display is None or screen is None:
        return
    end = time.monotonic() + wait
    while True:
        area = display.get_primary_monitor() or display.get_monitor(0)
        area = area.get_workarea() if area else None
        if area and ("top" not in edges or area.y > 0) and ("left" not in edges or area.x > 0):
            break
        if time.monotonic() > end:
            return
        time.sleep(0.1)
    for w in screen.get_window_stack() or []:
        if w.get_type_hint() not in (Gdk.WindowTypeHint.NORMAL, Gdk.WindowTypeHint.DIALOG):
            continue
        monitor = display.get_monitor_at_window(w)
        if monitor is None:
            continue
        area, frame = monitor.get_workarea(), w.get_frame_extents()
        x, y = out_of_bars((frame.x, frame.y), (area.x, area.y), csd_shadow(w), edges)
        if (x, y) != (frame.x, frame.y):
            w.move(x, y)
    display.flush()


def out_of_bars(frame, area, shadow, edges):
    """Where a window goes, (x, y) of its frame, so that its visible top or left edge is not in the room of the new
    bars: at the work area's edge when it was in that room, where it is otherwise. shadow: the window's invisible
    margin (left, right, top, bottom; csd_shadow()), so that a window drawing its own frame lands with what shows at
    that edge, not 55 px below it (CaramOS Looks's own window, round 3)."""
    left, top = shadow[0], shadow[2]
    x = max(frame[0] + left, area[0]) - left if "left" in edges else frame[0]
    y = max(frame[1] + top, area[1]) - top if "top" in edges else frame[1]
    return x, y


GTK_FRAME_EXTENTS = re.compile(r"=\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)")


def csd_shadow(w):
    """(left, right, top, bottom): the invisible shadow round a window that draws its own frame (_GTK_FRAME_EXTENTS:
    CaramOS Looks, GNOME's apps); 0s for a window xfwm4 frames, or without xprop. GDK 3 cannot read another client's
    property from Python (Gdk.property_get), xprop can."""
    try:
        out = subprocess.run(["xprop", "-id", str(w.get_xid()), "_GTK_FRAME_EXTENTS"], capture_output=True,
                             text=True, timeout=2).stdout
    except (AttributeError, OSError, subprocess.TimeoutExpired):
        return (0, 0, 0, 0)
    m = GTK_FRAME_EXTENTS.search(out)
    return tuple(int(v) for v in m.groups()) if m else (0, 0, 0, 0)


CARAMOS_PANELS = {1: [1], 2: [2], 3: [3, 5, 6, 15]}  # CaramOS Xfce's xfce4-panel.xml
TRAY = 3  # the systray plugin, as engine.XFCE_ITEMS["tray"]
PANELS_MARK = STATE / "xfce-panels"  # a look wrote the panels: CaramOS's own look puts CaramOS's back


def put_start(start):
    """The Start plugins (Whisker's or the launcher) made `start`, while xfce4-panel is stopped."""
    for i, kind in plugin_types().items():
        if kind in (LAUNCHER, "whiskermenu") and kind != start:
            put(PANEL, f"/plugins/plugin-{i}", "string", start)


def caramos_panels(pins=None, start=None, help=None):
    """CaramOS's own panels: every panel setting back to CaramOS's defaults (as caramos-restore-look does), but the
    menu's favourites stay and the dock gets back its pins from before the first look (pins: docklike's "pinned").
    Feedback & Help: help, [kind, settings] (engine.caramos_own_help: xfce4-caramos-plugin's caramos-feedback), or the
    system's own (None): a look before may have left the plugin there, at its own size. Only when a look changed them,
    or the panels are not CaramOS's. -> whether the panel restarted."""
    favourites = get(PANEL, f"{WHISKER}/favorites")
    rc = docklike_values(None)
    if pins:
        rc["pinned"] = pins
    seps = own_plugins()
    at = f"/plugins/plugin-{HELP}"
    help_now = get(PANEL, at) == help[0] and all(get(PANEL, f"{at}/{k}") == str(v[1]) for k, v in help[1].items()) \
        if help else get(PANEL, at) == HELP_KIND and get(PANEL, f"{at}/icon-size") is None
    if not PANELS_MARK.exists() and not seps and help_now and panels_now() == CARAMOS_PANELS and \
            rc == read_rc(DOCKLIKE):
        return False
    stop_panel()
    try:
        dark = get(PANEL, "/panels/dark-mode")
        reset(PANEL, "/panels", recursive=True)
        reset(PANEL, f"/plugins/plugin-{TRAY}/icon-size")  # the tray's icons as CaramOS has them (put by write_panels)
        if dark is not None:
            put(PANEL, "/panels/dark-mode", "bool", dark == "true")
        for i in seps:
            reset(PANEL, f"/plugins/plugin-{i}", recursive=True)
        reset(PANEL, at, recursive=True)
        if help:
            put(PANEL, at, "string", help[0])
            for key, (typ, value) in help[1].items():
                put(PANEL, f"{at}/{key}", typ, value)
        if isinstance(favourites, list):
            put(PANEL, f"{WHISKER}/favorites", "string", favourites)
        write_rc(DOCKLIKE, rc)
        PANELS_MARK.unlink(missing_ok=True)
        if start:
            put_start(start)
    finally:
        start_panel()
    return True


# ---------------------------------------------------------------- broken bars (design 7.16)

PLUGINS = pathlib.Path("/usr/share/xfce4/panel/plugins")  # a .desktop file for every plugin installed
STARTS = {"whiskermenu", "applicationsmenu", LAUNCHER}
TASKS = {"docklike", "tasklist"}


def plugin_types(values=None):
    """{plugin id: type} of every plugin the channel names, in one call (or from xml_channel()'s values)."""
    out = {}
    if values is not None:
        lines = [f"{p} {v}" for p, v in values.items() if isinstance(v, str)]
    else:
        lines = query("-c", PANEL, "-l", "-v").stdout.splitlines()
    for line in lines:
        m = re.fullmatch(r"/plugins/plugin-(\d+)\s+(\S+)", line.strip())
        if m:
            out[int(m.group(1))] = m.group(2)
    return out


def compositing():
    """Whether xfwm4 composites, as its setting says in xfconf's files (CaramOS: on): a see-through panel needs it."""
    return xml_channel("xfwm4").get("/general/use_compositing", "true") != "false"


def config_home():
    return pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")


def channel_file(folder, channel):
    return pathlib.Path(folder) / "xfce4/xfconf/xfce-perchannel-xml" / f"{channel}.xml"


def xml_values(folder, channel):
    """{property: value} of one file of a channel, in a folder of XDG_CONFIG_DIRS; arrays as lists of strings. What
    xfconfd writes as type="empty" has no value of its own. OSError or ParseError when it cannot be read."""
    import xml.etree.ElementTree as ET
    out = {}

    def walk(node, path):
        for prop in node.findall("property"):
            p = f"{path}/{prop.get('name')}"
            if prop.get("type") == "array":
                out[p] = [v.get("value") for v in prop.findall("value")]
            elif prop.get("type") != "empty" and prop.get("value") is not None:
                out[p] = prop.get("value")
            walk(prop, p)
    walk(ET.parse(pathlib.Path(folder) / "xfce4/xfconf/xfce-perchannel-xml" / f"{channel}.xml").getroot(), "")
    return out


def xml_defaults(channel):
    """{property: value} of the system's files of a channel (XDG_CONFIG_DIRS), the first folder's before the next's."""
    out = {}
    for d in reversed([d for d in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if d]):
        try:
            out.update(xml_values(d, channel))
        except (OSError, SyntaxError):  # ElementTree.ParseError is a SyntaxError
            continue
    return out


def xml_channel(channel):
    """{property: value} of a channel as xfconfd reads it when a session starts: the account's file over the
    system's (XDG_CONFIG_DIRS), each property on its own; arrays as lists of strings. Asks nothing of xfconfd: quick,
    for the login step (design 7.16: 50 ms when there is nothing to do)."""
    out = xml_defaults(channel)
    try:
        out.update(xml_values(config_home(), channel))
    except (OSError, SyntaxError):
        pass
    return out


# A purge of CaramOS's Xfce settings (caramos-settings-xfce, debian/caramos-settings-xfce.d/50-accounts.postrm of
# caramos-desktop) moves an account's panel file that needs CaramOS's files to <file>.caramos-removed: Xfce then starts
# from Linux Mint's bars, and xfce4-panel writes a file of its own at the first login. When the packages come back, the
# files get their names back before the next desktop starts (put_back_set_aside), unless somebody changed Mint's bars.
# Where that did not happen, the bars are CaramOS's defaults, and the session's start builds the look's (bars_broken).
SET_ASIDE = "set aside when CaramOS was removed"
MINT_XDG = "/usr/share/mint-artwork/xfce"  # what /etc/xdg/xdg-xfce leads to
APPS = pathlib.Path("/usr/share/applications")
# What Mint's plugins write by themselves: the icons the tray saw, the players, the programs opened last (Whisker).
PLUGIN_NOTES = re.compile(r"/plugins/plugin-\d+/(?:known-items|known-legacy-items|known-players|recent)")
LAUNCHER_ITEMS = re.compile(r"/plugins/plugin-(\d+)/items")
FAVOURITES = re.compile(r"/plugins/plugin-(\d+)/favorites")


def set_aside_at_removal():
    """Whether the account's panel file was set aside after the look in use was put on (its active.json): the rename
    changes the file's ctime, a look writes active.json again. Not while CaramOS's Xfce settings are away: who took
    only them off the computer keeps Mint's bars."""
    if not channel_file(CARAMOS_XDG[1], PANEL).is_file():
        return False
    try:
        aside = [p.lstat().st_ctime for p in (config_home() / "xfce4/xfconf/xfce-perchannel-xml").glob(
            f"{PANEL}.xml.caramos-removed*")]
        active = (config_home() / "caramos/look/active.json").stat().st_mtime
    except OSError:
        return False
    return bool(aside) and max(aside) >= active


def put_back_set_aside():
    """Before the desktop starts (engine.refresh, as the packages come back with a caramos-ota): the files that the purge
    set aside are in use again, so the session opens in the look as it was. -> whether it was so."""
    if not set_aside_at_removal():
        return False
    # An xfconfd of the session before may still be there: any program that outlives a logout keeps the account's
    # systemd --user. It would hand Mint's settings of then to this session; what it still has to write it writes now.
    uid, tries = str(os.getuid()), 50
    subprocess.run(["pkill", "-u", uid, "-x", "xfconfd"], capture_output=True)
    while tries and subprocess.run(["pgrep", "-u", uid, "-x", "xfconfd"], capture_output=True).returncode == 0:
        time.sleep(0.1)
        tries -= 1
    if not bars_untouched():
        return False

    def aside(file):
        return max(file.parent.glob(f"{file.name}.caramos-removed*"), key=lambda p: p.lstat().st_ctime, default=None)

    panel, settings = channel_file(config_home(), PANEL), channel_file(config_home(), "xsettings")
    then = aside(settings)
    if then and not settings.exists():
        then.replace(settings)
    elif then:
        text = theme_names_back(settings.read_text(encoding="utf-8"), then.read_text(encoding="utf-8"))
        new = settings.with_name(f"{settings.name}.caramos-new")
        new.write_text(text, encoding="utf-8")
        new.replace(settings)
    for css in (config_home() / "gtk-3.0/gtk.css", config_home() / "gtk-4.0/gtk.css"):
        if aside(css) and not os.path.lexists(css):
            aside(css).replace(css)
    aside(panel).replace(panel)  # the last one: it is what says that there is something to put back
    os.utime(config_home() / "caramos/look/active.json")  # a second copy, from the logout before, is not asked for later
    return True


def theme_names_back(now, then):
    """The account's xsettings.xml as it is now, with the names of the look's theme, icons and pointer, which the purge
    took out of it, from the file set aside; not those that somebody has picked since. Line by line, as xfconfd writes
    it and the next purge reads it."""
    for parent, name in (("Net", "IconThemeName"), ("Net", "ThemeName"), ("Gtk", "CursorThemeName")):
        line = re.search(rf'^ *<property name="{name}" type="string" value="[^"]*"/>\n', then, re.MULTILINE)
        if line is None or f'<property name="{name}" type="string"' in now:
            continue
        now = re.sub(rf'^ *<property name="{name}" type="empty"/>\n', "", now, flags=re.MULTILINE)
        now = re.sub(rf'^  <property name="{parent}" type="empty">\n', lambda m: m[0] + line[0], now, count=1,
                     flags=re.MULTILINE)
        now = re.sub(rf'^  <property name="{parent}" type="empty"/>\n',
                     lambda m: m[0].replace("/>", ">") + line[0] + "  </property>\n", now, count=1, flags=re.MULTILINE)
    return now


def only_missing(now, default, there):
    """Whether a list is the default one but for things that are not installed (there(thing)): xfce4-panel leaves
    those out by itself."""
    return now is not None and now == [d for d in default if d in now] and not any(there(d) for d in default if d not in now)


def launcher_sources(plugin, items):
    """The programs behind a launcher's items: xfce4-panel makes a numbered copy of each entry and notes its source."""
    out = []
    for item in items:
        try:
            text = (config_home() / "xfce4/panel" / f"launcher-{plugin}" /
                    pathlib.PurePath(item).name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None
        m = re.search(r"^X-XFCE-Source=file://(.+)$", text, re.MULTILINE)
        out.append(pathlib.PurePath(m.group(1)).name if m else None)
    return out


def written_by_the_panel(prop, value, defaults):
    """Whether a value of the account's panel file is what xfce4-panel writes by itself over these defaults: the same
    value, or a list without what is not installed; a launcher's items are then copies of the default's programs."""
    default = defaults.get(prop)
    if value == default:
        return True
    if not isinstance(value, list) or not isinstance(default, list):
        return False
    launcher = LAUNCHER_ITEMS.fullmatch(prop)
    if launcher:
        # A path of its own (CaramOS's Feedback & Help) or the name of an entry in APPS.
        programs = {pathlib.PurePath(d).name: APPS / d for d in default}
        return only_missing(launcher_sources(launcher.group(1), value), list(programs), lambda d: programs[d].is_file())
    return prop.endswith("/plugin-ids") and only_missing(
        value, default, lambda i: (PLUGINS / f"{defaults.get(f'/plugins/plugin-{i}')}.desktop").is_file())


def program_shown(entry):
    """Whether the menus show a program: its first entry in XDG's folders counts, and CaramOS hides some of Mint's
    programs with an entry of its own in an earlier folder."""
    data = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    for folder in (HOME / ".local/share", *(pathlib.Path(d) for d in data.split(":") if d)):
        try:
            text = (folder / "applications" / entry).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        return not re.search(r"^(?:NoDisplay|Hidden)\s*=\s*true\s*$", text, re.MULTILINE | re.IGNORECASE)
    return False


def favourites_of_mint(prop, value):
    """Whether these are the favourites of Mint's menu but for programs it cannot show: when Whisker opens, it writes
    the list without those by itself. CaramOS's image has no Thunderbird and no Rhythmbox, so the first click on Mint's
    Start button does it."""
    m = FAVOURITES.fullmatch(prop)
    if not m or not isinstance(value, list):
        return False
    try:
        rc = (pathlib.Path(MINT_XDG) / f"xfce4/panel/whiskermenu-{m.group(1)}.rc").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    line = re.search(r"^favorites=(.*)$", rc, re.MULTILINE)
    return bool(line) and only_missing(value, line.group(1).split(","), program_shown)


def bars_untouched():
    """Whether nobody changed the account's bars: no panel file, or one with nothing but what xfce4-panel wrote by
    itself, on Linux Mint's bars or since then on CaramOS's. False when it cannot tell: a person's bars are never
    written over."""
    file = config_home() / "xfce4/xfconf/xfce-perchannel-xml" / f"{PANEL}.xml"
    if not os.path.lexists(file):
        return True
    if file.is_symlink():
        return False
    try:
        own, mint = xml_values(config_home(), PANEL), xml_values(MINT_XDG, PANEL)
    except (OSError, SyntaxError):
        return False
    ours = xml_defaults(PANEL)
    return all(PLUGIN_NOTES.fullmatch(prop) or favourites_of_mint(prop, value) or
               written_by_the_panel(prop, value, mint) or written_by_the_panel(prop, value, ours)
               for prop, value in own.items())


def drop_favourites():
    """The favourites that Whisker wrote on Mint's bars go before the look comes back (bars_untouched()): the look's
    Start menu has CaramOS's again."""
    try:
        own = xml_values(config_home(), PANEL)
    except (OSError, SyntaxError):
        return
    for prop in own:
        if FAVOURITES.fullmatch(prop):
            reset(PANEL, prop)


def picked_since_removal():
    """The parts (engine.HAND) that may be the person's own choice since the bars were set aside. The removal took the
    names of the look's icons and pointer out of the account's settings, so one that is there again was picked; it left
    the wallpaper, so another one than the look's was picked too."""
    try:
        own = xml_values(config_home(), "xsettings")
    except (OSError, SyntaxError):
        own = {}
    return ("wallpaper", *(part for part, prop in (("icons", "/Net/IconThemeName"), ("cursor", "/Gtk/CursorThemeName"))
                           if own.get(prop)))


def bars_broken(values=None):
    """Why the bars are broken, or None: no bar, no Start, no dock or window list, or a plugin that is not installed,
    or the bars set aside when CaramOS was removed (SET_ASIDE) and nobody changed Mint's since. Anything else is the
    person's own change. values: xml_channel("xfce4-panel") instead of asking xfconfd. -> (reason, the bars as they
    are, for put_bars_back())."""
    now = panels_now(values.get if values is not None else None)
    before = {"panels": {str(n): ids for n, ids in now.items()}}
    if set_aside_at_removal() and bars_untouched():
        return SET_ASIDE, before
    if not any(now.values()):
        return "no bar", before
    types = plugin_types(values)
    held = [types.get(i) for ids in now.values() for i in ids]
    if None in held or any(not (PLUGINS / f"{t}.desktop").is_file() for t in held):
        return "a plugin that is not installed", before
    if not STARTS & set(held):
        return "no Start", before
    if not TASKS & set(held) and not NO_TASKS.exists():
        return "no dock", before
    return None, before


# CaramOS 1.6.0 and 1.6.0.1 laid a look's bars out in an Xfce beside CaramOS Cinnamon too (parts_here()). The next login
# gives such an account Xfce's own bars back, once (engine.mend_beside), when they are just what a look of the account's
# wrote (left_by_look): a person's own change to them is never written over.
STRUTS = ("enable-struts", "disable-struts")  # the panel turns the look's one into the other


def left_by_look(panels, values):
    """Whether the account's bars are exactly the look's panels (before a strip's picture, engine.xfce_strip_panels) as
    xfce4-panel left them: without the plugins it does not find, and nothing more. values: xml_channel(PANEL)."""
    if values.get("/panels") != [str(n) for n in range(1, len(panels) + 1)]:
        return False
    types, defaults, seen = plugin_types(values), xml_defaults(PANEL), {"/panels", "/panels/dark-mode"}
    for n, p in enumerate(panels, start=1):
        at = f"/panels/panel-{n}"
        there = [str(i) for i in p["plugins"] if (PLUGINS / f"{types.get(i)}.desktop").is_file()]
        if values.get(f"{at}/plugin-ids", []) != there:
            return False
        want = {key: value for key, _, value in panel_settings(p) if key not in STRUTS}
        if p["length"] == 100 and STRIP_PICTURE.fullmatch(pathlib.PurePath(
                str(values.get(f"{at}/background-image"))).name):  # only a look makes a picture of that name
            want = {key: value for key, value in want.items() if not key.startswith("background-")}
            want.update({"background-image": values[f"{at}/background-image"], "background-style": 2})
        if any(not same_value(values.get(f"{at}/{key}"), value) for key, value in want.items()):
            return False
        seen.update(f"{at}/{key}" for key in (*want, *STRUTS, "plugin-ids", "popdown-speed"))
    return all(prop in seen or value == defaults.get(prop) for prop, value in values.items()
               if prop.startswith("/panels"))


def same_value(now, value):
    """Whether a value read from xfconf's files is this one."""
    if isinstance(value, list):
        return isinstance(now, list) and [float(v) for v in now] == value
    return now == fmt(value)


def bars_of_xfce():
    """Xfce's own bars again, before xfce4-panel starts: the system's defaults, or its default.xml where there are none
    (it asks for the version of the settings, configver). What else a look wrote into the plugins goes too."""
    reset(PANEL, "/panels", recursive=True)
    reset(PANEL, "/configver")
    for i in own_plugins():
        reset(PANEL, f"/plugins/plugin-{i}", recursive=True)
    reset(PANEL, f"/plugins/plugin-{TRAY}/icon-size")
    reset(PANEL, f"{WHISKER}/button-icon")
    if not whisker_back():
        reset(PANEL, f"{WHISKER}/view-mode")
    menu_order(False)


def put_bars_back(before):
    """Hoàn tác of a repair: the panels and what they held, from bars_broken()."""
    panels = before.get("panels") if isinstance(before, dict) else None
    if not isinstance(panels, dict):
        return False
    stop_panel()
    try:
        for n, ids in panels.items():
            put(PANEL, f"/panels/panel-{int(n)}/plugin-ids", "int", [int(i) for i in ids])
        put(PANEL, "/panels", "int", [int(n) for n in panels])
    finally:
        start_panel()
    return True
