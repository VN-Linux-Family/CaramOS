"""The names that a person sees in the menu, in the panel and at the login, for what apt, dpkg and the desktops call
otherwise: `gnome-calendar` and `org.gnome.Calendar.desktop` are "Lịch".

They are read before the upgrade: what goes has no name afterwards."""

from __future__ import annotations

import configparser
import gettext
import json
import re
from collections.abc import Iterable
from pathlib import Path

from caramos_convert.texts import printable

from . import mint

# In this order, as the menu reads them.
DATA = ("usr/local/share", "usr/share")
LISTS = "var/lib/dpkg/info"
LOCALES = ("usr/share/locale-langpack", "usr/share/locale")
DOMAINS = ("X-Ubuntu-Gettext-Domain", "X-GNOME-Gettext-Domain")
# Cinnamon's menu has the entries for GNOME too: Ubuntu's terminal is one.
DESKTOPS = {"cinnamon": {"X-Cinnamon", "GNOME"}, "xfce": {"XFCE"}}
# What goes -> the package that does the same in the new release, where the edition gets it. The new apps have the same
# names in the menu, so nobody is told a new one. Cinnamon itself brings its app for pictures of the screen.
SUCCESSORS = {"gnome-calendar": "clockenstein-calendar", "file-roller": "unfold", "gnome-terminal": "velocitty",
              "gnome-system-monitor": "superlight", "gnome-screenshot": "cinnamon"}
# Ours, for computers where the catalogues have no name of these, or this one, which nobody would take for the terminal.
BAD = "Thiết bị cuối"
VIETNAMESE = {"Terminal": "Cửa sổ dòng lệnh", "System Monitor": "Theo dõi hệ thống", "Power Statistics": "Thống kê năng lượng"}
WORD = re.compile(r"[\w.+@:-]+")
ENTRY = re.compile(r"/usr/share/applications/([^/]+\.desktop)")


def known(root: Path, edition: str, words: Iterable[str]) -> dict[str, dict]:
    """word -> {"vi": .., "en": .., "new": whether the new release has another app for it}, for the words that have a name."""
    follows = {entry for name, other in SUCCESSORS.items() if other in (*mint.additions(edition), edition)
               for entry in _entries(root, name)}
    found = {}
    for word in dict.fromkeys(words):
        if not WORD.fullmatch(word):
            continue
        asked = word.endswith(".desktop")
        for entry in [word] if asked else _entries(root, word):
            if name := _of_entry(root, entry, edition, hidden_too=asked):
                found[word] = {**name, "new": entry in follows}
                break
        else:
            if name := _of_a_part(root, word):
                found[word] = {**name, "new": False}
    return found


def _entries(root: Path, package: str) -> list[str]:
    """The menu entries of a package, the main one first: the others have longer names (`…Terminal.Preferences`)."""
    for path in (root / LISTS / f"{package}.list", root / LISTS / f"{package}:amd64.list"):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        return sorted((match[1] for match in map(ENTRY.fullmatch, text.splitlines()) if match), key=len)
    return []


def _of_entry(root: Path, entry: str, edition: str, *, hidden_too: bool) -> dict | None:
    for folder in DATA:
        section = _section(root / folder / "applications" / entry, "Desktop Entry")
        if section is None:
            continue
        only, never = ({name for name in section.get(key, "").split(";") if name} for key in ("OnlyShowIn", "NotShowIn"))
        ours = DESKTOPS[edition]
        hidden = any(section.get(key, "").lower() == "true" for key in ("NoDisplay", "Hidden"))
        hidden = hidden or bool(only and not only & ours) or bool(never & ours)
        return None if hidden and not hidden_too else _named(root, section)
    return None


def _of_a_part(root: Path, word: str) -> dict | None:
    """An applet, desklet or extension of Cinnamon, a part of Xfce's panel, a kind of session."""
    for path in sorted((root / "usr/share/cinnamon").glob(f"*/{word}/metadata.json")):
        try:
            name = json.loads(path.read_text(encoding="utf-8"))["name"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        return {"vi": printable(str(name)), "en": printable(str(name))}
    for path, title in ((root / f"usr/share/xfce4/panel/plugins/{word}.desktop", "Xfce Panel"),
                        (root / f"usr/share/xsessions/{word}.desktop", "Desktop Entry")):
        if (section := _section(path, title)) is not None:
            return _named(root, section)
    return None


def _section(path: Path, title: str) -> dict[str, str] | None:
    entry = configparser.RawConfigParser(strict=False, interpolation=None, delimiters=("=",))
    entry.optionxform = str
    try:
        entry.read_string(path.read_text(encoding="utf-8", errors="replace"))
        return dict(entry[title])
    except (OSError, KeyError, configparser.Error):
        return None


def _named(root: Path, section: dict[str, str]) -> dict | None:
    name = section.get("Name", "")
    if not name:
        return None
    known = section.get("Name[vi]") or _translated(root, section, name)
    return {"vi": printable(VIETNAMESE.get(name, known) if known in (name, BAD) else known), "en": printable(name)}


def _translated(root: Path, section: dict[str, str], name: str) -> str:
    """Ubuntu takes the translations out of the entries and keeps them in its language packs."""
    domain = next((section[key] for key in DOMAINS if section.get(key)), "")
    if WORD.fullmatch(domain):
        for folder in LOCALES:
            try:
                with (root / folder / "vi/LC_MESSAGES" / f"{domain}.mo").open("rb") as file:
                    return gettext.GNUTranslations(file).gettext(name)
            except (OSError, ValueError, UnicodeDecodeError):
                continue
    return name
