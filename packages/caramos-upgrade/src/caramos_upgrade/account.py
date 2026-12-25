"""One account of this computer, before and after the upgrade: can its settings be read, are they the same, and is
everything still there that they name? It runs in the copy of the rehearsal and as that account, so it sees what the account
sees, and nothing here can touch the real home.

Two looks are compared (compare()). Only what was there before and is gone afterwards counts: an app that had left the menu
long ago says nothing about the upgrade. What is counted, by its first word:

    app        an app in the panel, the favourites, the login start or the default apps
    program    the program of a menu entry that the person made
    look       a theme, a set of icons or a mouse pointer
    applet     a part of Cinnamon that is switched on: applet, desklet, extension
    plugin     a part of Xfce's panel
    setting    a setting of the person's that no program knows any more

The settings are those of dconf and those of Xfce (xfconf), whose keys begin with xfconf/ here.

The steps that CaramOS 2 itself will do for each account at its first login do not exist yet. Their trial belongs between
the two looks of the rehearsal (rehearse.py).
"""

from __future__ import annotations

import configparser
import hashlib
import json
import os
import re
import shlex
import subprocess
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from xml.etree import ElementTree

DESKTOP = re.compile(r"[\w.+@-]+\.desktop")
UUID = re.compile(r"[\w.+-]+@[\w.+-]+")
APPLETS = re.compile(r"/org/cinnamon/enabled-(applets|desklets|extensions)")
CHANNELS = Path(".config/xfce4/xfconf/xfce-perchannel-xml")
PLUGIN = re.compile(r"xfconf/xfce4-panel/plugins/plugin-\d+")
# The end of a key -> the folder that has it. Beside the programs there is Cinnamon's own look, and in both desktops the
# frames of the windows.
LOOKS = {"interface/gtk-theme": "themes", "interface/icon-theme": "icons", "interface/cursor-theme": "icons",
         "/org/cinnamon/theme/name": "themes", "/org/cinnamon/desktop/wm/preferences/theme": "themes",
         "xfconf/xsettings/Net/ThemeName": "themes", "xfconf/xsettings/Net/IconThemeName": "icons",
         "xfconf/xsettings/Gtk/CursorThemeName": "icons", "xfconf/xfwm4/general/theme": "themes"}
DATA = "/usr/local/share:/usr/share"
FLATPAK = "/var/lib/flatpak/exports/share"
SNAP = "/var/lib/snapd/desktop"
SECONDS = 60
# A database without a single value is smaller.
EMPTY = 100


class Unreadable(Exception):
    """The settings of the account cannot be read; the text says why."""


def look(home: Path, environ: Mapping[str, str], root: Path = Path("/")) -> dict:
    """`settings`: each value that the account has set, by its key, as a sum. `there`: everything named, and whether it is
    there."""
    of_dconf = dump(home, environ)
    values = of_dconf | channels(home)
    data = [home / ".local/share", home / ".local/share/flatpak/exports/share",
            *(root / place.lstrip("/") for place in (*DATA.split(":"), FLATPAK, SNAP))]
    there: dict[str, bool] = {}
    for name in _apps(home, values):
        there[f"app {name}"] = any((folder / "applications" / name).exists() for folder in data)
    for path in sorted([*(home / ".config/autostart").glob("*.desktop"), *(home / ".local/share/applications").glob("*.desktop"),
                        *(home / ".config/xfce4/panel").glob("launcher-*/*.desktop")]):
        if program := _program(path):
            there[f"program {program}"] = _runs(program, environ, root)
    for key, value in values.items():
        kind = next((kind for end, kind in LOOKS.items() if key.endswith(end)), "")
        if kind and (name := value.strip("'")):
            there[f"look {name}"] = any((place / name).is_dir() for place in (home / f".{kind}", *(one / kind for one in data)))
        if match := APPLETS.fullmatch(key):
            for uuid in UUID.findall(value):
                there[f"applet {uuid}"] = any((one / "cinnamon" / match[1] / uuid).is_dir() for one in data)
        if PLUGIN.fullmatch(key) and value:
            there[f"plugin {value}"] = any((one / "xfce4/panel/plugins" / f"{value}.desktop").exists() for one in data)
    for key, known in _known(of_dconf).items():
        there[f"setting {key}"] = known
    return {"settings": {key: hashlib.sha256(value.encode()).hexdigest()[:16] for key, value in values.items()}, "there": there}


def dump(home: Path, environ: Mapping[str, str]) -> dict[str, str]:
    """The account's own values, without the defaults of the system."""
    database = home / ".config/dconf/user"
    try:
        with open(database, "rb") as file:
            head = file.read(8)
    except FileNotFoundError:
        return {}
    except OSError as error:
        raise Unreadable(f"dconf: {error.strerror}") from None
    # dconf prints nothing for a file that it cannot read, and that must not pass for an empty one.
    if head and head != b"GVariant":
        raise Unreadable("dconf: the database is damaged")
    profile = Path(environ["XDG_RUNTIME_DIR"]) / "caramos-upgrade-profile"
    profile.write_text("user-db:user\n", encoding="utf-8")
    done = subprocess.run(["dconf", "dump", "/"], env={**environ, "DCONF_PROFILE": str(profile)}, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, errors="replace", timeout=SECONDS, check=False)
    if done.returncode:
        raise Unreadable(f"dconf: {done.stderr.strip() or done.returncode}")
    values = parse(done.stdout)
    # Of a file that was cut or has zeros in it dconf says nothing either, and ends with 0.
    if not values and database.stat().st_size > EMPTY:
        raise Unreadable("dconf: the database is damaged")
    return values


def parse(text: str) -> dict[str, str]:
    """`dconf dump /`, as /org/cinnamon/favorite-apps -> its value."""
    values, folder = {}, ""
    for line in text.splitlines():
        if line.startswith("[") and line.endswith("]"):
            folder = line[1:-1].strip("/")
        elif "=" in line:
            key, _, value = line.partition("=")
            values[f"/{folder}/{key}" if folder else f"/{key}"] = value
    return values


def channels(home: Path) -> dict[str, str]:
    """What the account has set in Xfce, as xfconf/xsettings/Net/ThemeName -> its value."""
    values = {}
    for path in sorted((home / CHANNELS).glob("*.xml")):
        try:
            text = path.read_bytes() if path.is_file() else b""
            values |= dict(_properties(ElementTree.fromstring(text), f"xfconf/{path.stem}")) if text else {}
        except OSError as error:
            raise Unreadable(f"xfconf, {path.name}: {error.strerror}") from None
        except (ElementTree.ParseError, ValueError, LookupError):
            raise Unreadable(f"xfconf: {path.name} is damaged") from None
    return values


def _properties(node: ElementTree.Element, key: str) -> Iterator[tuple[str, str]]:
    """A property can have a value, a list of values, and others below it."""
    for one in node.findall("property"):
        name = f"{key}/{one.get('name', '')}"
        if "value" in one.attrib or one.get("type") == "array":
            yield name, one.get("value", " ".join(value.get("value", "") for value in one.findall("value")))
        yield from _properties(one, name)


def compare(before: dict, after: dict) -> tuple[list[str], list[str]]:
    """The settings that are not what they were, and what the account loses."""
    old, new = before["settings"], after["settings"]
    changed = sorted(key for key in {*old, *new} if old.get(key) != new.get(key))
    lost = sorted(word for word, there in before["there"].items() if there and not after["there"].get(word, False))
    return changed, lost


def _apps(home: Path, values: Mapping[str, str]) -> list[str]:
    words = [value for key, value in values.items() if ".desktop" in value]
    files = [home / ".config/mimeapps.list", *(home / ".config/cinnamon/spices").glob("*/*.json"),
             *(home / ".cinnamon/configs").glob("*/*.json")]
    words += [_read(path) for path in files]
    return sorted(set(DESKTOP.findall("\n".join(words))))


def _program(path: Path) -> str:
    """What a menu entry starts, or empty when it starts nothing."""
    entry = configparser.RawConfigParser(strict=False, interpolation=None)
    entry.optionxform = str
    try:
        entry.read_string(_read(path))
        section = entry["Desktop Entry"]
        if section.get("Hidden", "").lower() == "true":
            return ""
        words = shlex.split(section.get("Exec", ""))
    except (configparser.Error, KeyError, ValueError):
        return ""
    # `env NAME=value program`
    while words and (words[0] in ("env", "/usr/bin/env") or "=" in words[0]):
        words.pop(0)
    return words[0] if words else ""


def _runs(program: str, environ: Mapping[str, str], root: Path) -> bool:
    if program.startswith("/"):
        return (root / program.lstrip("/")).exists()
    return any((root / folder.lstrip("/") / program).exists() for folder in environ.get("PATH", "").split(":") if folder)


def _known(values: Iterable[str]) -> dict[str, bool]:
    """Whether a program has a schema with this key. Only schemas with a fixed place can tell: of the others nobody knows
    which one belongs to a key, and so the key is left out."""
    try:
        from gi.repository import Gio
    except ImportError:
        return {}
    source = Gio.SettingsSchemaSource.get_default()
    if source is None:
        return {}
    keys: dict[str, set[str]] = {}
    for name in source.list_schemas(True)[0]:
        schema = source.lookup(name, True)
        if schema is not None and schema.get_path():
            keys.setdefault(schema.get_path(), set()).update(schema.list_keys())
    found = {}
    for key in values:
        folder, _, last = key.rpartition("/")
        found[key] = last in keys.get(f"{folder}/", ())
    return found


def _read(path: Path) -> str:
    """Nothing of a pipe or a device, which would keep the rehearsal waiting or never end."""
    try:
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    except OSError:
        return ""


def main(uid: int, edition: str) -> None:
    """The program: from root to the account, and one line of JSON."""
    from caramos_convert import login

    try:
        entry = login.become(uid)
        environ = login.environment(entry, edition, f"/run/user/{uid}")
        os.environ.clear()
        os.environ.update(environ)
        said = look(Path(entry.pw_dir), environ)
    except Unreadable as error:
        said = {"why": str(error)}
    except Exception as error:  # noqa: BLE001 - whatever it is, this account could not be read
        said = {"why": f"{type(error).__name__}: {error}"}
    print(json.dumps(said), flush=True)
