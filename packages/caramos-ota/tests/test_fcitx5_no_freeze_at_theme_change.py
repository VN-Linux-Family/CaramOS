"""Migration 20261209200000_fcitx5_no_freeze_at_theme_change: fcitx5 from the CaramOS PPA that lets the X server go
right after reading XSETTINGS, so that a theme change does not freeze the desktop for 25 seconds."""

from __future__ import annotations

import importlib
import json
import unittest
from pathlib import Path

from test_fcitx5_tray_shows_input_method import UBUNTU, FakeContext, needs_dpkg

migration = importlib.import_module(
    "caramos_ota_update.migrations.20261209200000_fcitx5_no_freeze_at_theme_change.migration")
FIRST_FIX = "5.1.7-1build3+caramos1"
FCITX5 = Path(__file__).parents[2] / "fcitx5"


class RunTests(unittest.TestCase):
    def test_without_fcitx5(self) -> None:
        context = FakeContext({})
        migration.run(context)
        self.assertIsNone(context.installed)
        self.assertIn("not installed", context.logs[-1])

    def test_the_fixed_version_or_a_newer_one_stays(self) -> None:
        needs_dpkg(self)
        for version in (migration.FIXED_VERSION, "5.1.7-1ubuntu0.1", "5.1.8-1"):
            context = FakeContext({"fcitx5": version, "fcitx5-modules": version})
            migration.run(context)
            self.assertIsNone(context.installed, version)

    def test_ubuntu_and_the_first_caramos_build_are_upgraded(self) -> None:
        needs_dpkg(self)
        for version in (UBUNTU, FIRST_FIX):
            versions = {"fcitx5": version, "fcitx5-modules": version, "libfcitx5core7": version}
            context = FakeContext(versions, auto=("libfcitx5core7",), after=migration.FIXED_VERSION)
            migration.run(context)
            packages, recommends, only_upgrade = context.installed
            self.assertEqual(["fcitx5", "fcitx5-modules", "libfcitx5core7"], packages, version)
            self.assertFalse(recommends)
            self.assertTrue(only_upgrade)
            self.assertIn(["apt-mark", "auto", "libfcitx5core7"], context.commands)
            self.assertIn("next login", context.logs[-1])

    def test_an_apt_failure_is_logged_and_the_marks_come_back(self) -> None:
        needs_dpkg(self)
        context = FakeContext({"fcitx5-modules": FIRST_FIX}, auto=("fcitx5-modules",), apt_error="exit code 100")
        migration.run(context)  # does not raise: the rest of the update goes on
        self.assertIn("could not upgrade fcitx5", context.logs[-1])
        self.assertIn(["apt-mark", "auto", "fcitx5-modules"], context.commands)

    def test_a_ppa_without_the_package_yet_is_a_warning(self) -> None:
        needs_dpkg(self)
        context = FakeContext({"fcitx5-modules": FIRST_FIX})
        migration.run(context)
        self.assertTrue(context.logs[-1].startswith("warning:"), context.logs[-1])

    def test_packages_fcitx5_builds_this_version_with_the_patch(self) -> None:
        makefile = FCITX5 / "Makefile"
        if not makefile.exists():
            self.skipTest("packages/fcitx5 is not next to this package")
        text = makefile.read_text(encoding="utf-8")
        self.assertIn(f"VERSION := {migration.FIXED_VERSION}\n", text)
        self.assertIn("caramos-xsettings-ungrab-at-once.patch", text)
        patch = (FCITX5 / "caramos-xsettings-ungrab-at-once.patch").read_text(encoding="utf-8")
        # Both grabs of XCBUI (refreshManager, readXSettings) are followed by a flush.
        self.assertEqual(2, patch.count("+    xcb_flush(conn_);"))

    def test_manifest(self) -> None:
        manifest = json.loads((Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["cinnamon"], manifest["desktops"])
        self.assertEqual("anytime", manifest["unattended"])  # fcitx5 keeps running on the old code until the login
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))
        self.assertIn("đăng nhập sau", manifest["release_notes_vi"][-1])


if __name__ == "__main__":
    unittest.main()
