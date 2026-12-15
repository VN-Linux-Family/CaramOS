"""Dark mode and the accent colour, for Xfce.

Cinnamon switches its theme set from Cinnamon's styles.d; the Xfce edition reads the same CaramOS style (light and dark
GTK theme, icons, cursor) and writes it where Xfce keeps it: xsettings for GTK, icons and cursor, xfwm4 for the window
borders. Like Cinnamon it also tells applications through org.x.apps.portal (GTK4, Chrome, Electron), and the default
wallpaper follows the mode: Sage Mist by day, Indigo Night in dark mode.

The accent colour is the same setting on both editions (net.vietnamlinuxfamily.caramos.control-center).

A look of CaramOS Looks (caramos-looks, in /usr/share/caramos-ota/customize) has its own light and dark half (theme, icons,
cursor, wallpaper, its bars' colours) and its own taskbar, which CaramOS's style knows nothing of. While one is in use,
dark mode asks its engine for the other half and the accent "Follow the theme" is the look's, as the Cinnamon applet
does it.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

from gi.repository import Gio, GLib, GObject

LOG = logging.getLogger("caramos-control-center")

STYLES_FILE = "/usr/share/cinnamon/styles.d/30_caramos.styles"
THEMES_DIRS = ("/usr/share/themes", os.path.expanduser("~/.themes"), os.path.expanduser("~/.local/share/themes"))
PORTAL_SCHEMA = "org.x.apps.portal"
WALLPAPERS = "/usr/share/backgrounds/CaramOS"
LIGHT_WALLPAPERS = (f"{WALLPAPERS}/03-sage-mist-2k.jpg", "/usr/share/backgrounds/caramos/default.png",
                    "/usr/share/backgrounds/caramos/03-sage-mist-2k.jpg")
DARK_WALLPAPER = f"{WALLPAPERS}/02-indigo-night-2k.jpg"

ACCENT_SCHEMA = "net.vietnamlinuxfamily.caramos.control-center"
ACCENTS = (("orange", "#f59f22"), ("blue", "#3584e4"), ("teal", "#1a9aa0"), ("green", "#2e9e57"),
           ("purple", "#8c5dd8"), ("pink", "#d9488b"), ("red", "#e0353b"), ("graphite", "#66707c"))
ACCENT_WORDS = (("aqua", "blue"), ("blue", "blue"), ("teal", "teal"), ("green", "green"), ("purple", "purple"),
                ("magenta", "purple"), ("pink", "pink"), ("red", "red"), ("grey", "graphite"), ("gray", "graphite"),
                ("orange", "orange"), ("yellow", "orange"), ("sand", "orange"), ("brown", "orange"))


LOOK_DIR = "/usr/share/caramos-ota/customize"
LOOK_ENGINE = f"{LOOK_DIR}/engine.py"
LOOK_ID = re.compile(r"^[a-z0-9-]+$")

# The Variant field each xsettings property comes from.
KEYS = {"/Net/IconThemeName": "icons", "/Gtk/CursorThemeName": "cursor"}


@dataclass
class Variant:
    name: str
    gtk: str
    icons: str
    cursor: str


def load_styles(path: str = STYLES_FILE) -> tuple[Variant | None, Variant | None]:
    """The CaramOS light and dark variants (the default of each mode)."""

    try:
        with open(path, encoding="utf-8") as handle:
            styles = json.load(handle).get("styles", [])
    except (OSError, ValueError):
        return None, None

    def pick(entries: list) -> Variant | None:
        entries = [entry for entry in entries if isinstance(entry, dict) and entry.get("gtk")]
        entry = next((e for e in entries if str(e.get("default")) == "true"), entries[0] if entries else None)
        if entry is None:
            return None
        return Variant(name=entry.get("name", ""), gtk=entry["gtk"], icons=entry.get("icons", ""),
                       cursor=entry.get("cursor", ""))

    style = next((s for s in styles if isinstance(s, dict) and s.get("name") == "CaramOS"), styles[0] if styles else {})
    return pick(style.get("light", [])), pick(style.get("dark", []))


def _read_json(path: str) -> object:
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _look_module(slot: str, chosen: object) -> dict:
    if not isinstance(chosen, dict) or not LOOK_ID.match(str(chosen.get("use", ""))):
        return {}
    module = _read_json(os.path.join(LOOK_DIR, "modules", slot, chosen["use"], "module.json"))
    return module if isinstance(module, dict) else {}


def _preset_name(preset: str, lang: str) -> str:
    """A look's name from CaramOS Looks' presets/<preset>.json in lang ("vi" or "en"), the Vietnamese one when it
    has none in lang, "" when there is no such look."""

    data = _read_json(os.path.join(LOOK_DIR, "presets", f"{preset}.json"))
    names = data.get("name") if isinstance(data, dict) else None
    names = names if isinstance(names, dict) else {}
    return next((n for n in (names.get(lang), names.get("vi")) if isinstance(n, str) and n), "")


def active_look(config_dir: str | None = None, language: str | None = None) -> dict | None:
    """The look CaramOS Looks applied: {"preset", "dark", "name", "accent"}, or None while CaramOS's own look is in
    use (none applied yet, or CaramOS chosen again) or the app is not there. accent: one of ACCENTS when the look brings
    its own (the Windows and macOS looks: blue). name: in Vietnamese for a Vietnamese session, else in English, as the
    CaramOS Looks says it (language: the first of GLib.get_language_names())."""

    if not os.path.exists(LOOK_ENGINE):
        return None
    config_dir = config_dir or GLib.get_user_config_dir()
    look = _read_json(os.path.join(config_dir, "caramos", "look", "active.json"))
    if not isinstance(look, dict) or look.get("restore") or not LOOK_ID.match(str(look.get("preset", ""))):
        return None
    lang = "vi" if (language or GLib.get_language_names()[0]).startswith("vi") else "en"
    name = _preset_name(look["preset"], lang) or look["preset"]
    modules = look.get("modules") if isinstance(look.get("modules"), dict) else {}
    accent = _look_module("control-center", modules.get("control-center")).get("accent")
    # The name without its half (light or dark): "Kiểu Windows", "Windows style", as CaramOS Looks' sidebar says it.
    # The words both halves share, so no Vietnamese sits in this code (its words come from vi.po).
    half = re.match(r"^(.+)-(light|dark)$", look["preset"])
    if half:
        other = _preset_name(f"{half[1]}-{'dark' if half[2] == 'light' else 'light'}", lang)
        if not other and half[2] == "dark":  # caramos-dark: its light half is caramos, the look's whole name
            other = _preset_name(half[1], lang)
        if other and name[len(other):len(other) + 1] in (" ", ",") and name.startswith(other):
            name = other
        else:
            common = os.path.commonprefix([name, other]) if other and other != name else ""
            cut = max(common.rfind(" "), common.rfind(","))
            name = common[:cut].rstrip(" ,") if cut > 0 else name
    return {"preset": look["preset"], "dark": look.get("variant") == "dark", "name": name,
            "accent": accent if accent in dict(ACCENTS) else None}


def run_look_engine(args: list[str], done: Callable[[bool], None]) -> bool:
    """Run CaramOS Looks' engine in its own session (a look that moves the bars restarts xfce4-panel, and this popup with
    it); done(succeeded) in the main loop once it ends. False when it could not start."""

    try:
        process = subprocess.Popen(["python3", "-I", LOOK_ENGINE, *args], start_new_session=True,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        LOG.warning("customize: %s", exc)
        return False

    def ended(_pid: int, status: int) -> None:
        process.returncode = status  # reaped by GLib
        done(status == 0)

    GLib.child_watch_add(GLib.PRIORITY_DEFAULT, process.pid, ended)
    return True


def theme_is_dark(gtk_theme: str, dark: Variant | None) -> bool:
    return bool(gtk_theme) and (dark is not None and gtk_theme == dark.gtk or "-dark" in gtk_theme.lower())


def has_xfwm4_theme(name: str) -> bool:
    return any(os.path.isdir(os.path.join(directory, name, "xfwm4")) for directory in THEMES_DIRS)


def wallpaper_for(current: str, dark: bool) -> str | None:
    """The default wallpaper of the other mode, or None to leave a wallpaper the user chose."""

    if dark and current in LIGHT_WALLPAPERS:
        return DARK_WALLPAPER
    if not dark and current == DARK_WALLPAPER:
        return LIGHT_WALLPAPERS[0]
    return None


def mix(color: str, other: str, amount: float) -> str:
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


# The part of a slider not filled yet, in light mode: Cinnamon-Delight's own colour, the one the Cinnamon applet shows
# with it. A look's theme (MacTahoe, Fluent, Ambiance...) gets a neutral grey, as the volume OSD's, not that mauve.
DELIGHT_TROUGH = "#a39394"
NEUTRAL_TROUGH = "rgba(0, 0, 0, 0.16)"


def trough_for_theme(gtk_theme: str) -> str:
    return DELIGHT_TROUGH if gtk_theme.lower().startswith("cinnamon-delight") else NEUTRAL_TROUGH


def accent_for_theme(gtk_theme: str) -> str:
    """The accent "Follow the theme" gives, as the Cinnamon applet decides it: CaramOS's own theme is orange, a
    colour word in the theme name gives that colour, Mint without one is green and Adwaita blue."""

    name = gtk_theme.lower()
    if name.startswith("cinnamon-delight"):
        key = "orange"
    else:
        key = next((key for word, key in ACCENT_WORDS if word in name), "")
        if not key:
            key = "green" if re.match(r"^mint-[xyl](-dark(er)?)?$", name) else "blue" if name.startswith("adwaita") \
                else "orange"
    return dict(ACCENTS)[key]


class Appearance(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}
    pending: bool | None = None  # the half a look of CaramOS Looks is switching to

    def __init__(self) -> None:
        super().__init__()
        self.light, self.dark = load_styles()
        try:
            import gi

            gi.require_version("Xfconf", "0")
            from gi.repository import Xfconf

            Xfconf.init()
            self.xsettings = Xfconf.Channel.get("xsettings")
            self.xfwm4 = Xfconf.Channel.get("xfwm4")
            self.desktop = Xfconf.Channel.get("xfce4-desktop")
            self.xsettings.connect("property-changed", self._on_xsettings)
        except (GLib.Error, ImportError, ValueError) as exc:
            LOG.warning("xfconf: %s", exc)
            self.xsettings = self.xfwm4 = self.desktop = None
        source = Gio.SettingsSchemaSource.get_default()
        self.portal = Gio.Settings.new(PORTAL_SCHEMA) if source and source.lookup(PORTAL_SCHEMA, True) else None
        self.accent_settings = Gio.Settings.new(ACCENT_SCHEMA) if source and source.lookup(ACCENT_SCHEMA, True) else None
        if self.accent_settings is not None:
            self.accent_settings.connect("changed", lambda *_: self.emit("changed"))

    def _on_xsettings(self, _channel: object, prop: str, _value: object) -> None:
        if prop in ("/Net/ThemeName", "/Net/IconThemeName"):
            self.emit("changed")

    @property
    def available(self) -> bool:
        return active_look() is not None or (self.xsettings is not None and self.light is not None and
                                             self.dark is not None)

    def gtk_theme(self) -> str:
        return self.xsettings.get_string("/Net/ThemeName", "") if self.xsettings else ""

    def is_dark(self) -> bool:
        if self.pending is not None:
            return self.pending
        look = active_look()
        return look["dark"] if look else theme_is_dark(self.gtk_theme(), self.dark)

    def set_dark(self, dark: bool) -> None:
        if active_look() is not None:  # the look's other half, by its engine (Hoàn tác can take it back)
            if self.pending is None and run_look_engine(["variant", "dark" if dark else "light"], self._look_done):
                self.pending = dark
                self.emit("changed")
            return
        variant = self.dark if dark else self.light
        if not self.available or variant is None:
            return
        if self.portal is not None:
            self.portal.set_string("color-scheme", "prefer-dark" if dark else "default")
        self.xsettings.set_string("/Net/ThemeName", variant.gtk)
        # Icons or a cursor the user picked in Appearance (square Mint-Y icons, say) stay: only CaramOS's own
        # light and dark sets are swapped for each other.
        for prop, wanted in (("/Net/IconThemeName", variant.icons), ("/Gtk/CursorThemeName", variant.cursor)):
            current = self.xsettings.get_string(prop, "")
            ours = {other for other in (getattr(self.light, KEYS[prop]), getattr(self.dark, KEYS[prop])) if other}
            if wanted and (not current or current in ours):
                self.xsettings.set_string(prop, wanted)
        if has_xfwm4_theme(variant.gtk):
            self.xfwm4.set_string("/general/theme", variant.gtk)
        self._switch_wallpaper(dark)

    def _look_done(self, _succeeded: bool) -> None:
        self.pending = None
        self.emit("changed")

    def _switch_wallpaper(self, dark: bool) -> None:
        if self.desktop is None:
            return
        for prop in (self.desktop.get_properties("/backdrop") or {}):
            if prop.endswith("/last-image"):
                target = wallpaper_for(self.desktop.get_string(prop, ""), dark)
                if target and os.path.exists(target):
                    self.desktop.set_string(prop, target)

    # -- accent ----------------------------------------------------------------------------------------------------

    # The volume step of the volume keys and of scrolling over the indicator (ticket H-1180), in percent.
    VOLUME_STEPS = (2, 5, 10)

    @property
    def has_volume_step(self) -> bool:
        return self.accent_settings is not None and self.accent_settings.props.settings_schema.has_key("volume-step")

    def volume_step(self) -> int:
        step = self.accent_settings.get_int("volume-step") if self.has_volume_step else 5
        return max(1, min(20, step or 5))

    def set_volume_step(self, step: int) -> None:
        if self.has_volume_step:
            self.accent_settings.set_int("volume-step", step)

    def accent_choice(self) -> str:
        return self.accent_settings.get_string("accent-color") if self.accent_settings else "orange"

    def accent_color(self) -> str:
        choice = self.accent_choice()
        if choice == "custom" and self.accent_settings is not None:
            custom = self.accent_settings.get_string("custom-accent")
            if len(custom) == 7 and custom.startswith("#"):
                return custom
        if choice in dict(ACCENTS):
            return dict(ACCENTS)[choice]
        return self.accent_for_mode()

    def accent_for_mode(self) -> str:
        """The accent of the CaramOS theme set in use ("Follow the theme"), or the one of a look of CaramOS
        Looks."""

        look = active_look()
        if look and look["accent"]:
            return dict(ACCENTS)[look["accent"]]
        return accent_for_theme(self.gtk_theme())

    def set_accent(self, choice: str) -> None:
        if self.accent_settings is not None:
            self.accent_settings.set_string("accent-color", choice)
