"""Cinnamon 6.8 (Linux Mint 27, CaramOS 2.x) shows picture-uri-list. A picture-uri that a program writes is carried into
it and emptied (tester of m20-use-c, nos 3 and 4: the blurred ground of Start and the Launchpad was gone, the daily photo
stood still). Its own Backgrounds page writes the list alone: picture-uri then keeps an older picture, or the default, so
every reader of the shown wallpaper reads the list first. Cinnamon 6.6 has no such key."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[1]
SHARE = ROOT / "usr/share/caramos-ota"
# The JavaScript readers: file -> how many places read the shown wallpaper.
READERS = {SHARE / "applets/caramos-control-center@caramos/applet.js": 1,
           SHARE / "customize/launcher.js": 1,
           SHARE / "customize/launchpad.js": 1}
GLIB = "class Variant { constructor(v) { this.v = v; } unpack() { return this.v; } }\nconst GLib = { Variant };\n"


def settings(uri: str, listed: list[dict] | None) -> str:
    """A stand-in Gio.Settings of org.cinnamon.desktop.background; listed None: Cinnamon 6.6, without the key."""
    entries = json.dumps(listed or [])
    return (f"({{get_string: k => k === 'picture-uri' ? {json.dumps(uri)} : '',"
            f" settings_schema: {{has_key: k => {'true' if listed is not None else 'false'}}},"
            f" get_value: k => ({{deepUnpack: () => {entries}.map(e => Object.fromEntries("
            f"Object.entries(e).map(([key, value]) => [key, new Variant(value)])))}})}})")


class ShownWallpaperTests(unittest.TestCase):
    def shown(self, path: Path, uri: str, listed: list[dict] | None) -> str:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        source = path.read_text(encoding="utf-8")
        match = re.search(r"^function shownWallpaperUri\(.*?^\}\n", source, re.S | re.M)
        self.assertIsNotNone(match, f"{path.name} has no shownWallpaperUri")
        script = GLIB + match.group(0) + f"process.stdout.write(shownWallpaperUri({settings(uri, listed)}));"
        return subprocess.run([node, "-e", script], check=True, capture_output=True, text=True).stdout

    def test_each_reader(self) -> None:
        for path in READERS:
            with self.subTest(path.name):
                self.assertEqual(self.shown(path, "", [{"connector": "Virtual-1", "picture-uri": "file:///a.jpg"}]),
                                 "file:///a.jpg")
                self.assertEqual(self.shown(path, "file:///b.jpg", [{"picture-uri": "file:///a.jpg"}]), "file:///a.jpg",
                                 "chosen in Backgrounds, picture-uri is the one before")
                self.assertEqual(self.shown(path, "file:///b.jpg", None), "file:///b.jpg", "Cinnamon 6.6 as before")
                self.assertEqual(self.shown(path, "", None), "")
                self.assertEqual(self.shown(path, "", []), "")
                self.assertEqual(self.shown(path, "file:///b.jpg", []), "file:///b.jpg", "before the first start")

    def test_light_and_dark_leave_monitors_of_their_own_and_a_slideshow(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        source = next(iter(READERS)).read_text(encoding="utf-8")
        helper = re.search(r"^function listedWallpaperState\(.*?^\}\n", source, re.S | re.M).group(0)
        a, b = {"picture-uri": "file:///a.jpg", "slideshow": False}, {"picture-uri": "file:///b.jpg"}
        for listed, wanted in ((None, None), ([], None), ([a], [False, False]), ([a, a], [False, False]),
                               ([a, b], [False, True]), ([{**a, "slideshow": True}], [True, False])):
            script = (GLIB + helper + f"const s = listedWallpaperState({settings('', listed)});"
                      "process.stdout.write(JSON.stringify(s && [s.slideshow, s.several]));")
            with self.subTest(listed=listed):
                self.assertEqual(json.loads(subprocess.run([node, "-e", script], check=True, capture_output=True,
                                                           text=True).stdout), wanted)

    def test_no_reader_reads_picture_uri_alone(self) -> None:
        for path, count in READERS.items():
            source = path.read_text(encoding="utf-8")
            helper = re.search(r"^function shownWallpaperUri\(.*?^\}\n", source, re.S | re.M)
            rest = source.replace(helper.group(0), "") if helper else source
            with self.subTest(path.name):
                self.assertEqual(len(re.findall(r"shownWallpaperUri\(", rest)), count)
                reads = [line for line in rest.splitlines() if "get_string('picture-uri')" in line
                         and "_gnomeBackgroundSettings" not in line
                         and "=== plan.uri" not in line]  # what the key holds, not what is shown
                self.assertEqual(reads, [])


class LooksTests(unittest.TestCase):
    """CaramOS Looks keeps the account's own wallpaper before the first look (orig.json) and gives it back with the
    look "CaramOS cổ điển"; on Cinnamon 6.8 it kept '' and gave nothing back."""

    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(SHARE / "customize"))
        try:
            import apply
        except ImportError as error:  # PyGObject or another piece of the desktop missing here
            raise unittest.SkipTest(f"apply.py does not load here: {error}")
        cls.apply = apply

    @classmethod
    def tearDownClass(cls) -> None:
        sys.path.remove(str(SHARE / "customize"))

    def shown(self, values: dict[str, str]) -> str:
        def run(*args, **kw):
            return values.get(args[-1], "")
        with mock.patch.object(self.apply, "run", run):
            return self.apply.gs_shown("org.cinnamon.desktop.background", "picture-uri")

    def test_the_picture_of_the_list(self) -> None:
        self.assertEqual(self.shown({"picture-uri": "''", "picture-uri-list":
                                     "[{'picture-uri': <'file:///home/an/x.jpg'>, 'picture-options': <'zoom'>}]"}),
                         "'file:///home/an/x.jpg'")
        self.assertEqual(self.shown({"picture-uri": "'file:///usr/share/backgrounds/caramos/default.png'",
                                     "picture-uri-list": "[{'picture-uri': <\"file:///home/an/it's mine.jpg\">}]"}),
                         "'file:///home/an/it%27s mine.jpg'", "chosen in Backgrounds: picture-uri is still the default")
        self.assertEqual(self.shown({"picture-uri": "'file:///b.jpg'", "picture-uri-list": "@aa{sv} []"}), "'file:///b.jpg'")
        self.assertEqual(self.shown({"picture-uri": "'file:///b.jpg'"}), "'file:///b.jpg'")
        self.assertEqual(self.shown({"picture-uri": "''"}), "''", "Cinnamon 6.6 has no list: as before")

    def writes(self, values: dict[str, str], value: str) -> list[str]:
        """What before_wallpaper() writes into picture-uri."""
        done = []
        with mock.patch.object(self.apply, "run", lambda *args, **kw: values.get(args[-1], "")), \
                mock.patch.object(self.apply.subprocess, "run", lambda cmd, **kw: done.append(cmd[-1])):
            self.apply.before_wallpaper(value)
        return done

    def test_the_picture_that_the_key_still_holds_is_shown_again(self) -> None:
        """The same value again is no change for Cinnamon 6.8: the desktop kept the other picture."""
        stale = {"picture-uri": "'file:///a.jpg'", "picture-uri-list": "[{'picture-uri': <'file:///b.jpg'>}]"}
        self.assertEqual(self.writes(stale, "file:///a.jpg"), ["''"])
        self.assertEqual(self.writes(stale, "'file:///a.jpg'"), ["''"])
        self.assertEqual(self.writes(stale, "file:///c.jpg"), [])
        self.assertEqual(self.writes({"picture-uri": "'file:///a.jpg'"}, "file:///a.jpg"), [], "Cinnamon 6.6")


if __name__ == "__main__":
    unittest.main()
