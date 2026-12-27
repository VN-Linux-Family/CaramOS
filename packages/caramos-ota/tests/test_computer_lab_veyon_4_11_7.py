"""Migration 20261212120000_computer_lab_veyon_4_11_7: every lab computer's Veyon goes up to 4.11.7 from the CaramOS
PPA (packages/veyon/4.11, GitHub issue #139), with the upgrade of 20261126120000."""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_computer_lab_veyon_4_11 import RECIPE, FakeContext, needs_dpkg  # noqa: E402

migration = importlib.import_module("caramos_ota_update.migrations.20261212120000_computer_lab_veyon_4_11_7.migration")
veyon_4_11 = importlib.import_module("caramos_ota_update.migrations.20261126120000_computer_lab_veyon_4_11.migration")
demo = importlib.import_module("caramos_ota_update.migrations.20261130120000_computer_lab_demo_main_screen.migration")
veyon_4_11_6 = importlib.import_module(
    "caramos_ota_update.migrations.20261205100000_computer_lab_veyon_4_11_6.migration")
EARLIER = (veyon_4_11.VERSION, demo.VERSION, veyon_4_11_6.VERSION)


class RunTests(unittest.TestCase):
    def test_without_veyon(self) -> None:
        context = FakeContext({})
        migration.run(context)
        self.assertIsNone(context.installed)
        self.assertIn("no Veyon here", context.logs[-1])

    def test_teachers_and_students_on_earlier_4_11_upgrade(self) -> None:
        needs_dpkg(self)
        for old in EARLIER:
            student = {"libveyon-core": old, "veyon-plugins": old, "veyon-service": old}
            context = FakeContext(student, auto=("libveyon-core", "veyon-plugins"), after=migration.VERSION)
            migration.run(context)
            packages, recommends, only_upgrade = context.installed
            self.assertEqual(["libveyon-core", "veyon-plugins", "veyon-service"], packages, old)
            self.assertFalse(recommends)
            self.assertTrue(only_upgrade)
            self.assertIn(["apt-mark", "auto", "libveyon-core", "veyon-plugins"], context.commands)
            self.assertIn("Veyon 4.11.7", context.logs[-1])
            teacher = FakeContext({package: old for package in migration.PACKAGES}, after=migration.VERSION)
            migration.run(teacher)
            self.assertEqual(list(migration.PACKAGES), teacher.installed[0])

    def test_4_11_7_or_newer_stays(self) -> None:
        needs_dpkg(self)
        for version in (migration.VERSION, "4.11.7+repack1-0caramos2", "4.12.0-1"):
            context = FakeContext({"libveyon-core": version, "veyon-service": version})
            migration.run(context)
            self.assertIsNone(context.installed, version)
            self.assertIn("Veyon 4.11.7 or newer already", context.logs[-1])

    def test_a_ppa_without_4_11_7_yet_is_a_warning(self) -> None:
        needs_dpkg(self)
        context = FakeContext({"libveyon-core": EARLIER[-1]}, after=EARLIER[-1])
        migration.run(context)
        self.assertTrue(context.logs[-1].startswith("warning:"), context.logs[-1])
        self.assertIn(migration.VERSION, context.logs[-1])

    def test_the_4_11_6_migration_still_targets_4_11_6(self) -> None:
        # The same upgrade_to; a computer that runs both in one update ends on the PPA's newest Veyon.
        needs_dpkg(self)
        context = FakeContext({"libveyon-core": veyon_4_11.VERSION}, after=veyon_4_11_6.VERSION)
        veyon_4_11_6.run(context)
        self.assertIn("Veyon 4.11.6", context.logs[-1])


class PackagingTests(unittest.TestCase):
    def test_runs_after_the_earlier_veyon_migrations(self) -> None:
        name = migration.__name__.split(".")[-2]
        for earlier in (veyon_4_11, demo, veyon_4_11_6):
            self.assertGreater(name, earlier.__name__.split(".")[-2])

    def test_newer_than_what_the_earlier_migrations_install(self) -> None:
        needs_dpkg(self)
        for old in EARLIER:
            result = subprocess.run(["dpkg", "--compare-versions", migration.VERSION, "gt", old], check=False)
            self.assertEqual(0, result.returncode, old)

    def test_packages_veyon_4_11_builds_this_version_or_a_newer_one(self) -> None:
        needs_dpkg(self)
        changelog = RECIPE / "debian" / "changelog"
        if not changelog.exists():
            self.skipTest("packages/veyon/4.11 is not next to this package")
        first = changelog.read_text(encoding="utf-8").splitlines()[0]
        recipe = re.match(r"veyon \(([^)]+)\) (?:noble|UNRELEASED);", first).group(1)
        result = subprocess.run(["dpkg", "--compare-versions", recipe, "ge", migration.VERSION], check=False)
        self.assertEqual(0, result.returncode, f"packages/veyon/4.11 builds {recipe}, older than {migration.VERSION}")

    def test_manifest(self) -> None:
        manifest = json.loads((Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("desktops", manifest)
        self.assertEqual("anytime", manifest["unattended"], "a no-op outside labs: must not hold back updates")
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))
        self.assertIn("4.11.7", manifest["title"])
        self.assertIn("4.11.7", manifest["size"])


if __name__ == "__main__":
    unittest.main()
