"""CaramOS Looks puts changed copies of Cinnamon's window list and clock into an account (caramos-ota,
customize/apply.py). They are made from the files as caramos-desktop's patches leave them, on both Linux Mints: on
Cinnamon 6.8 the window list once stopped the first login's look, and a new account got the classic desktop."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "packages/caramos-desktop/tests/data"
PATCHES = REPO / "packages/caramos-desktop/patches"
CUSTOMIZE = REPO / "packages/caramos-ota/usr/share/caramos-ota/customize"
APPLETS = "usr/share/cinnamon/applets"
MINTS = {"mint-22.3": "6.6", "mint-27": "6.8"}
MAKE = """
import pathlib, sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import apply
applets = pathlib.Path(sys.argv[2])
apply.GWL_SYS = applets / "grouped-window-list@cinnamon.org"
apply.CAL_JS = applets / "calendar@cinnamon.org/calendar.js"
apply.gwl_copy(True)
apply.cal_copy(True)
"""


@unittest.skipUnless(shutil.which("patch"), "needs patch")
class CopiesOnEachCinnamon(unittest.TestCase):
    def copies(self, mint: str) -> Path:
        """The user's applet folder after apply.py has made both copies from Mint's files with CaramOS's patches."""
        temporary = tempfile.TemporaryDirectory(prefix="caramos-look-copies-")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        shutil.copytree(DATA / mint / "cinnamon-common", root / "system")
        for name in ("running-dot", "lunar"):
            folder = max((f for f in (PATCHES / name).iterdir() if f.name <= MINTS[mint]), key=lambda f: f.name)
            for patch in folder.glob("*.js.patch"):
                subprocess.run(["patch", "-s", "-p1", "--fuzz=0", "-d", str(root / "system"), "-i", str(patch)], check=True)
        done = subprocess.run([sys.executable, "-I", "-c", MAKE, str(CUSTOMIZE), str(root / "system" / APPLETS)],
                              env=dict(os.environ, HOME=str(root / "home")), capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return root / "home/.local/share/cinnamon/applets"

    def test_the_window_list_takes_its_sizes_from_the_look(self) -> None:
        for mint in MINTS:
            with self.subTest(mint):
                text = (self.copies(mint) / "grouped-window-list@cinnamon.org/appGroup.js").read_text("utf-8")
                self.assertIn("this.iconSize = iconSize;", text)
                self.assertIn("-caramos-gap", text)
                self.assertIn("-caramos-tile", text)
                self.assertNotRegex(text, r"isHorizontal \? 32")

    def test_the_clock_shows_the_lunar_day(self) -> None:
        for mint, label in (("mint-22.3", "_applet_label"), ("mint-27", "_clockLabel")):
            with self.subTest(mint):
                text = (self.copies(mint) / "calendar@cinnamon.org/applet.js").read_text("utf-8")
                self.assertIn("'caramos-pill'", text)
                self.assertEqual(len(re.findall(rf"this\.{label}\.clutter_text\.set_markup\(markup\)", text)), 2)
                self.assertIn('alpha="62%"', text)
                self.assertNotIn("%s", text)


if __name__ == "__main__":
    unittest.main()
