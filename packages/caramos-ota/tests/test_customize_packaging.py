"""Tùy biến (the Customize app) ships with the OTA package: the build of caramos-looks in
/usr/share/caramos-ota/customize (tools/sync-customize.sh), its command, its menu entry and the applet its top bar
uses. Its icon sets, themes and wallpapers are not in the package: it downloads them from the caramos-looks release."""

from __future__ import annotations

import configparser
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
APP = ROOT / "usr/share/caramos-ota/customize"
MIGRATIONS = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations"


def desktop_entry(path: Path) -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    return parser["Desktop Entry"]


def vendored(name: str):
    """A module of the shipped app, imported from usr/share (it reads no Cinnamon state on import), leaving no
    bytecode in the tree: dh_install would ship it."""
    sys.path.insert(0, str(APP))
    write, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        return __import__(name)
    finally:
        sys.dont_write_bytecode = write
        sys.path.remove(str(APP))


class CustomizePackagingTests(unittest.TestCase):
    def test_package_installs_every_part(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        for line in (
            "usr/bin/caramos-customize usr/bin/",
            "usr/share/caramos-ota/customize usr/share/caramos-ota/",
            "usr/share/applications/caramos-customize.desktop usr/share/applications/",
            # The top bar of the macOS and Unity looks shows the active app's name with it.
            "usr/share/caramos-ota/applets/caramos-appname@caramos usr/share/cinnamon/applets/",
        ):
            self.assertIn(line + "\n", install)
            self.assertTrue((ROOT / line.split()[0]).exists(), line)
        self.assertTrue((ROOT / "usr/bin/caramos-customize").stat().st_mode & 0o111)
        for name in ("customize.py", "engine.py", "apply.py", "download.py", "caramos-looks-release.gpg",
                     "presets/caramos.json", "extension/caramos-look@caramos/extension.js"):
            self.assertTrue((APP / name).is_file(), name)
        self.assertTrue((ROOT / "usr/share/caramos-ota/applets/caramos-appname@caramos/applet.js").is_file())

    def test_built_from_a_known_caramos_looks_commit(self) -> None:
        source = dict(line.split(" ", 1) for line in (APP / "SOURCE").read_text(encoding="utf-8").splitlines())
        self.assertEqual("https://github.com/VN-Linux-Family/caramos-looks", source["repository"])
        self.assertRegex(source["commit"], r"^[0-9a-f]{40}$")
        self.assertTrue(source["version"])

    def test_the_wallpapers_and_sets_stay_out_of_the_package(self) -> None:
        """Every OTA update carries the whole package: the look keeps only small pictures (the wallpapers, 4 MB,
        and the icon sets come from the release when a look needs them)."""
        files = [f for f in APP.rglob("*") if f.is_file()]
        self.assertLess(sum(f.stat().st_size for f in files), 2_000_000)
        self.assertTrue(all(f.stat().st_size < 300_000 for f in files), "a big file in the look")
        self.assertFalse(list(APP.rglob("__pycache__")))
        self.assertFalse((APP / "blur").exists())

    def test_command_loads_the_app_from_usr_share(self) -> None:
        text = (ROOT / "usr/bin/caramos-customize").read_text(encoding="utf-8")
        self.assertIn('sys.path.insert(0, "/usr/share/caramos-ota/customize")', text)
        self.assertIn("App().run(sys.argv)", text)  # GLib names the program (and the window class) after argv[0]

    def test_menu_entry(self) -> None:
        entry = desktop_entry(ROOT / "usr/share/applications/caramos-customize.desktop")
        self.assertEqual("caramos-customize", entry["Exec"])
        self.assertEqual("Tùy biến", entry["Name[vi]"])
        self.assertEqual("caramos-customize", entry["StartupWMClass"])
        self.assertEqual("X-Cinnamon;", entry["OnlyShowIn"])
        self.assertIn("DesktopSettings", entry["Categories"])
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", str(ROOT / "usr/share/applications/caramos-customize.desktop")],
                           check=True)

    def test_the_macos_control_center_still_fits_this_control_center(self) -> None:
        """The macOS look runs a patched copy of this package's Control Center (apply.cc_copy): every piece it
        replaces must be in the applet exactly once, or that look stops half applied. Change the Control Center,
        then update caramos-looks and sync it."""
        apply = vendored("apply")
        applet = (ROOT / "usr/share/caramos-ota/applets/caramos-control-center@caramos/applet.js").read_text(
            encoding="utf-8")
        for old, _new in apply.CC_APPLET:
            self.assertEqual(1, applet.count(old), old[:80])

    def test_the_today_tile_finds_the_lunar_calendar(self) -> None:
        """The Windows look's "Hôm nay" tile copies the lunar calendar that migration 20261120100200 puts into
        Cinnamon's clock, between these marks."""
        migration = (MIGRATIONS / "20261120100200_lunar_calendar/migration.py").read_text(encoding="utf-8")
        today = (APP / "apply.py").read_text(encoding="utf-8")
        for mark in ("// CARAMOS_LUNAR_START", "// CARAMOS_LUNAR_END"):
            self.assertIn(mark, migration)
            self.assertIn(mark, today)

    def test_the_engine_lists_its_looks(self) -> None:
        out = subprocess.run([sys.executable, "-I", "-B", str(APP / "engine.py"), "list"], capture_output=True, text=True,
                             check=True).stdout
        looks = {p["id"] for p in json.loads(out)["presets"]}
        self.assertTrue({"caramos", "win-light", "mac-light", "unity-light"} <= looks, looks)

    def test_the_release_key_is_the_caramos_looks_one(self) -> None:
        if not shutil.which("gpg"):
            self.skipTest("no gpg")
        shown = subprocess.run(["gpg", "--show-keys", "--with-colons", str(APP / "caramos-looks-release.gpg")],
                               capture_output=True, text=True).stdout
        fpr = [line.split(":")[9] for line in shown.splitlines() if line.startswith("fpr")]
        self.assertEqual(["1DDC6F35C3303CA826E5CD7D4AC2F8D289108178"], fpr)

    def test_dependencies(self) -> None:
        control = (ROOT / "debian/control").read_text(encoding="utf-8")
        depends = control.split("\nDepends:", 1)[1].split("\nRecommends:", 1)[0]
        # The window (GTK 4 + libadwaita), the pictures of the sets (GdkPixbuf), and gpgv for the signed release.
        for package in ("gir1.2-gtk-4.0", "gir1.2-adw-1", "gpgv"):
            self.assertRegex(depends, rf"(^|[\s,]){re.escape(package)}([\s,(]|$)")


if __name__ == "__main__":
    unittest.main()
