"""Tests for cinnamon_patch_check: the newest package across Packages files, and every patch against a root."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import cinnamon_patch_check
from caramos_ota_update import cinnamon_patches

BACKPORT = (
    "Package: cinnamon\n"
    "Version: 6.6.9+zena\n"
    "Filename: pool/backport/c/cinnamon/cinnamon_6.6.9+zena_amd64.deb\n"
    "\n"
    "Package: cinnamon-common\n"
    "Version: 6.6.9+zena\n"
    "Filename: pool/backport/c/cinnamon/cinnamon-common_6.6.9+zena_all.deb\n"
    "SHA256: 00\n"
    "Description: Innovative and comfortable desktop\n"
    " Cinnamon is a modern Linux desktop.\n"
)
MAIN = (
    "Package: cinnamon-common\n"
    "Version: 6.6.4+zena\n"
    "Filename: pool/main/c/cinnamon/cinnamon-common_6.6.4+zena_all.deb\n"
)

PANEL = "usr/share/cinnamon/js/ui/panel.js"
INPUT_METHOD = "usr/share/cinnamon/js/misc/inputMethod.js"
SYSTRAY = "usr/share/cinnamon/applets/systray@cinnamon.org/applet.js"


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


class LatestTest(unittest.TestCase):
    def test_latest_across_components(self) -> None:
        packages = {"main": MAIN, "upstream": "", "backport": BACKPORT}
        self.assertEqual(
            cinnamon_patch_check.latest(packages, "cinnamon-common"),
            ("6.6.9+zena", "pool/backport/c/cinnamon/cinnamon-common_6.6.9+zena_all.deb"),
        )


class CheckTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.roots = {"cinnamon-common": Path(temp.name, "cinnamon"), "nemo-data": Path(temp.name, "nemo")}
        for root in self.roots.values():
            root.mkdir()

    def test_unknown_file_fails_with_name(self) -> None:
        _write(self.roots["cinnamon-common"], PANEL, "// a panel.js without the line the patch goes before\n")
        self.assertIn(f"taskbar-room: {PANEL}", cinnamon_patch_check.check(self.roots))

    def test_missing_file_fails(self) -> None:
        self.assertIn(f"hidden-password: {INPUT_METHOD}", cinnamon_patch_check.check(self.roots))

    def test_native_full_height_tray_is_fine(self) -> None:
        _write(self.roots["cinnamon-common"], SYSTRAY, "// tray\n" + cinnamon_patches.NATIVE_FULL_HEIGHT_TRAY)
        failures = cinnamon_patch_check.check(self.roots)
        self.assertNotIn(f"tray-hover: {SYSTRAY}", failures)
        self.assertFalse([line for line in failures if line.startswith("tray-hover:")], failures)


if __name__ == "__main__":
    unittest.main()
