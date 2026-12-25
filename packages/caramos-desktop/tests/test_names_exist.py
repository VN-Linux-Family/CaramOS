"""Every name in a setting leads to something that exists (review of plan-phase-2c Task 8, M3): the themes, icons,
pointers, wallpapers, logos and fonts that the fragments of gschema/ name, and the programs in the default apps and the
hidden menu entries of caramos-settings-common. A misspelt name breaks nothing that dpkg or glib-compile-schemas sees:
the desktop only looks as if CaramOS had set nothing.

A name counts when CaramOS's packages bring it (the built .deb files of this source and of caramos-ota, and the trees
that caramos-artwork's debian/rules unpacks), when Linux Mint 22.3 has it on both editions
(data/applications-22.3.tsv; one edition is enough for an entry hidden on that edition's desktop only), or when a
short list here says who brings it.
"""

from __future__ import annotations

import configparser
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness import debs, ota_deb, require_tools

PACKAGE_DIR = Path(__file__).resolve().parents[1]
FRAGMENTS = (PACKAGE_DIR / "gschema", PACKAGE_DIR / "gschema-cinnamon")
ARTWORK = PACKAGE_DIR.parent / "caramos-artwork"
MINTS_ENTRIES = PACKAGE_DIR / "tests/data/applications-22.3.tsv"
EDITIONS = {"cinnamon", "xfce"}
# Menu entries of other packages that CaramOS installs: entry -> package.
OTHER_ENTRIES = {
    "org.fcitx.Fcitx5.desktop": "fcitx5",
    "org.fcitx.fcitx5-migrator.desktop": "fcitx5-config-qt",
    "kbd-layout-viewer5.desktop": "fcitx5-config-qt",
}

# What a setting names: the first line that fits "<schema> <key>". {} is the name; one file is enough. "font", "pointer"
# and "path" are looked up in ways of their own. The theme of the window borders is a GTK theme too: Cinnamon 6 draws
# them with its css and reads no metacity-1 folder.
KINDS = (
    (r".* cursor-theme(-name)?", "pointer"),
    (r".* icon-theme(-name)?", "usr/share/icons/{}/index.theme"),
    (r".* gtk-theme|.*\.wm\.preferences theme|x\.dm\.slick-greeter theme-name", "usr/share/themes/{}/gtk-3.0/gtk.css"),
    (r"org\.cinnamon\.theme name", "usr/share/themes/{}/cinnamon/cinnamon.css"),
    (r".*[ -]font(-name)?", "font"),
    (r".* (background|picture-(uri(-dark)?|filename))", "path"),
    (r".*[ -]icon(-name)?", "usr/share/icons/hicolor/*/apps/{}.*"),
)
# Keys of the fragments whose text is no name of a file: a new key needs a line here or in KINDS (review of 2c's Task
# 14b, M3: a made-up key of a desktop's fragment passed unasked).
NO_NAME = {
    ("org.blueman.general", "plugin-list"): "parts of Blueman",
    ("org.nemo.window-state", "side-pane-view"): "one of Nemo's own two views",
    ("org.cinnamon", "enabled-applets"): "applets, which tests/test_cinnamon_session.py looks for",
    ("org.cinnamon", "panels-height"): "a panel's number and height",
    ("org.cinnamon", "panel-zone-icon-sizes"): "sizes",
    ("org.cinnamon", "panel-zone-symbolic-icon-sizes"): "sizes",
    ("org.cinnamon.desktop.keybindings", "custom-list"): "names of the custom shortcuts in 01-caramos-shortcuts",
    ("org.cinnamon.desktop.keybindings.media-keys", "screensaver"): "keys",
    ("org.cinnamon.settings-daemon.plugins.power", "lid-close-ac-action"): "one of the actions of the schema",
}
# The edition of a desktop's own fragment; the others are for both.
EDITION_OF_FRAGMENT = {"50-bar.override": "cinnamon", "50-cinnamon.override": "cinnamon", "60-xfce.override": "xfce"}


def settings(fragment: Path) -> list[tuple[str, str, str]]:
    """(schema, key, text) for each text in the values of a fragment."""
    found, schema = [], ""
    for line in fragment.read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            schema = line.strip("[]").partition(":")[0]
        elif line and not line.startswith("#"):
            key, _, value = line.partition("=")
            found += [(schema, key.strip(), text) for text in re.findall(r"'([^']*)'|\"([^\"]*)\"", value)]
    return [(schema, key, one or other) for schema, key, (one, other) in found]


def kind(schema: str, key: str) -> str | None:
    return next((how for setting, how in KINDS if re.fullmatch(setting, f"{schema} {key}")), None)


def programs(path: Path) -> set[str]:
    """The programs that a list of default apps names."""
    parser = configparser.RawConfigParser(strict=True, delimiters=("=",))
    parser.read_string(path.read_text(encoding="utf-8"))
    values = [value for group in parser.sections() for value in parser[group].values()]
    return {name for value in values for name in value.split(";") if name}


def families(font: Path) -> set[str]:
    """The names a font file has for its family: records 1 (family) and 16 (typographic family) of its name table."""
    data = font.read_bytes()
    tables = (struct.unpack_from(">4s4xII", data, 12 + 16 * at) for at in range(struct.unpack_from(">H", data, 4)[0]))
    start = next(offset for tag, offset, _ in tables if tag == b"name")
    count, texts = struct.unpack_from(">HH", data, start + 2)
    found = set()
    for at in range(count):
        platform, _, _, name, length, offset = struct.unpack_from(">6H", data, start + 6 + 12 * at)
        if platform == 3 and name in (1, 16):  # 3: Windows, whose texts are UTF-16
            found.add(data[start + texts + offset:][:length].decode("utf-16-be"))
    return found


class NamesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-deb", "tar", "xz")
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="caramos-names-")))
        for deb in (*debs(), ota_deb()):
            subprocess.run(["dpkg-deb", "-x", str(deb), str(cls.root)], check=True)
        for tarball in sorted((ARTWORK / "vendor").glob("*.tar.xz")):
            # Of the icon themes, 46,000 small files, only the one that names the theme.
            only = ["--wildcards", "*/index.theme"] if tarball.name.startswith("tela-") else []
            subprocess.run(["tar", "-xJf", str(tarball), "-C", str(cls.root), *only], check=True)
        shutil.copytree(ARTWORK / "files", cls.root, dirs_exist_ok=True, symlinks=True)
        lines = MINTS_ENTRIES.read_text(encoding="utf-8").splitlines()
        rows = [line.split("\t") for line in lines if not line.startswith("#")]
        # And the entries that our own packages bring (review of 2c's Task 14b, M2), caramos-ota's among them.
        ours = {path.name for path in (cls.root / "usr/share/applications").glob("*.desktop")}
        cls.entries_of = {edition: {name for name, _, editions in rows if edition in editions.split(",")}
                          | set(OTHER_ENTRIES) | ours for edition in EDITIONS}
        cls.entries = set.intersection(*cls.entries_of.values())

    def pointers(self, theme: str) -> bool:
        """Whether a theme of pointers has the arrow, in its own folder or through Inherits=."""
        seen: set[str] = set()
        themes = [theme]
        while themes:
            one = themes.pop(0)
            folder = self.root / "usr/share/icons" / one
            if one in seen or not (folder / "index.theme").is_file():
                if one == theme:
                    return False
                continue
            seen.add(one)
            if (folder / "cursors/left_ptr").is_file():
                return True
            inherits = re.search(r"^Inherits=(.*)$", (folder / "index.theme").read_text(encoding="utf-8"), re.MULTILINE)
            themes += inherits[1].split(",") if inherits else []
        return False

    def there(self, how: str, name: str) -> bool:
        if not name:
            return False
        if how == "pointer":
            return self.pointers(name)
        if how == "path":
            return os.path.isfile(self.root / name.removeprefix("file://").lstrip("/"))
        if how == "font":  # "Be Vietnam Pro Bold 10": the family, maybe a style, the size
            words = re.sub(r" \d+$", "", name).split()
            known = {family for font in self.root.glob("usr/share/fonts/**/*.ttf") for family in families(font)}
            return any(" ".join(words[:end]) in known for end in range(1, len(words) + 1))
        return any(path.is_file() for path in self.root.glob(how.format(name)))

    def test_settings_name_what_exists(self) -> None:
        for fragment in sorted(path for folder in FRAGMENTS for path in folder.glob("*.override")):
            for schema, key, text in settings(fragment):
                how = kind(schema, key)
                edition = EDITION_OF_FRAGMENT.get(fragment.name)
                entries = self.entries_of[edition] if edition else self.entries
                with self.subTest(fragment=fragment.name, schema=schema, key=key):
                    if text.endswith(".desktop"):
                        self.assertTrue(text in entries, f"no package brings {text}")
                    elif how:
                        self.assertTrue(self.there(how, text), f"nothing is called {text!r} ({how})")
                    elif text.startswith(("/", "file://")):
                        self.assertTrue(self.there("path", text), f"no file {text}")
                    else:
                        self.assertIn((schema, key), NO_NAME, f"{text!r}: say in KINDS what it names")

    def test_default_apps_exist(self) -> None:
        found = programs(self.root / "etc/skel/.config/mimeapps.list")
        self.assertTrue(found)
        self.assertEqual(sorted(found - self.entries), [])

    def test_hidden_entries_hide_something(self) -> None:
        # A desktop's own folder may hide what only its edition has.
        for folder, edition in (("cinnamon", "cinnamon"), ("cinnamon2d", "cinnamon"), ("xfce4", "xfce")):
            hidden = {path.name for path in (self.root / f"usr/share/{folder}/applications").iterdir()}
            with self.subTest(folder=folder):
                self.assertTrue(hidden)
                self.assertEqual(sorted(hidden - self.entries_of[edition]), [])

    def test_the_test_sees_a_wrong_name(self) -> None:
        for how, right, wrong in (
            ("pointer", "Bibata-Modern-Classic-CaramOS", "Bibata-Modern-Clasic-CaramOS"),
            ("font", "Be Vietnam Pro Bold 10", "Be Vietnam 10"),
            ("path", "file:///usr/share/backgrounds/caramos/default.png", "/usr/share/backgrounds/default.png"),
            ("usr/share/icons/{}/index.theme", "Tela-circle-light", "Tela-circle-ligth"),
        ):
            with self.subTest(how=how):
                self.assertTrue(self.there(how, right))
                self.assertFalse(self.there(how, wrong))


if __name__ == "__main__":
    unittest.main()
