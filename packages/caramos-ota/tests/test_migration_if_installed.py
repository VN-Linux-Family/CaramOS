"""Migrations for some computers only: Phòng máy's Veyon upgrades are an update only where Veyon is installed.

A manifest may say "if_installed": ["libveyon-core"]. Where none of those packages is installed, the daily check and
the Update Center do not count the migration as an update, and its notes and size are not listed; the runner still
runs it with the next update (its code finds nothing to do) and records it as done. Up to 1.5.4.7 every computer
listed "Phòng máy: Veyon 4.11.6" and "Veyon 4.11.6 (khoảng 2 MB)", though only lab computers change.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import apt, manifest
from caramos_ota.models import ReleaseInfo
from caramos_ota_notifier import state as notifier_state
from caramos_ota_update import desktop
from caramos_ota_update.registry import MigrationPlan, MigrationRegistryError, _descriptor, discover_migrations

# Every Veyon upgrade of Phòng máy: they change nothing where Veyon is not installed (their run() returns at once).
LAB_ONLY = {
    "20261125120100_veyon_lock_and_demo_show": ("libveyon-core",),
    "20261126120000_computer_lab_veyon_4_11": ("libveyon-core",),
    "20261130120000_computer_lab_demo_main_screen": ("veyon-master",),
    "20261205100000_computer_lab_veyon_4_11_6": ("libveyon-core",),
    "20261212120000_computer_lab_veyon_4_11_7": ("libveyon-core",),
}
VEYON_4_11_7 = "20261212120000_computer_lab_veyon_4_11_7"
THEME_SETUP = "20261212160000_theme_setup_first_login_only"   # Cinnamon only
EVERYWHERE = "20261210190000_login_names_readable"


def catalog():
    return {item.migration_id: item for item in discover_migrations()}


def with_packages(*names: str):
    """desktop.installed answering for this computer: these packages, nothing else."""

    return mock.patch.object(desktop, "installed", side_effect=lambda package: package in names)


class RegistryTests(unittest.TestCase):
    def test_the_lab_only_migrations(self) -> None:
        flagged = {item.migration_id: item.if_installed for item in discover_migrations() if item.if_installed}
        self.assertEqual(LAB_ONLY, flagged, "a migration for lab computers only must say so in its manifest")

    def test_every_veyon_upgrade_does_nothing_without_veyon(self) -> None:
        # The runner still runs them everywhere: each must return before it changes anything.
        migrations = Path(__file__).resolve().parents[1] / "usr/lib/python3/dist-packages/caramos_ota_update/migrations"
        for migration_id in LAB_ONLY:
            code = (migrations / migration_id / "migration.py").read_text(encoding="utf-8")
            self.assertTrue("is not installed" in code or "upgrade_to(context" in code, migration_id)

    def test_bad_values_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "20990101000000_example"
            directory.mkdir()
            (directory / "migration.py").write_text('DESCRIPTION = "x"\n\ndef run(context):\n    pass\n', encoding="utf-8")
            for value in ("libveyon-core", ["Libveyon Core"], [1], ["x; rm -rf /"]):
                with self.subTest(value=value):
                    (directory / "manifest.json").write_text(json.dumps(
                        {"schema": 2, "codename": "noble", "channel": "stable", "if_installed": value}), encoding="utf-8")
                    with self.assertRaises(MigrationRegistryError):
                        _descriptor(directory)
            (directory / "manifest.json").write_text(json.dumps(
                {"schema": 2, "codename": "noble", "channel": "stable", "if_installed": ["veyon-master"]}),
                encoding="utf-8")
            self.assertEqual(("veyon-master",), _descriptor(directory).if_installed)
            (directory / "manifest.json").write_text(json.dumps({"schema": 2, "codename": "noble"}), encoding="utf-8")
            self.assertEqual((), _descriptor(directory).if_installed, "without the field: every computer")


class AppliesHereTests(unittest.TestCase):
    def test_desktop_and_packages(self) -> None:
        item = SimpleNamespace(desktops=(), if_installed=("libveyon-core",))
        with with_packages():
            self.assertFalse(desktop.applies_here(item, "xfce"))
        with with_packages("libveyon-core"):
            self.assertTrue(desktop.applies_here(item, "xfce"))
            self.assertFalse(desktop.applies_here(SimpleNamespace(desktops=("cinnamon",), if_installed=("libveyon-core",)),
                                                  "xfce"))
        with with_packages() as asked:
            self.assertTrue(desktop.applies_here(SimpleNamespace(desktops=(), if_installed=()), "xfce"))
            self.assertTrue(desktop.applies_here(SimpleNamespace(desktops=()), "xfce"), "an old descriptor")
            asked.assert_not_called()

    def test_installed_asks_dpkg(self) -> None:
        def answer(status: str, code: int = 0):
            return mock.patch.object(desktop.subprocess, "run", return_value=subprocess.CompletedProcess(
                [], code, stdout=status, stderr=""))

        with answer("ii ") as run:
            self.assertTrue(desktop.installed("libveyon-core"))
            self.assertEqual(["dpkg-query", "-W", "-f=${db:Status-Abbrev}", "libveyon-core"], run.call_args.args[0])
        for status, code in (("rc ", 0), ("iU ", 0), ("", 1)):
            with self.subTest(status=status), answer(status, code):
                self.assertFalse(desktop.installed("libveyon-core"))
        with mock.patch.object(desktop.subprocess, "run", side_effect=FileNotFoundError("dpkg-query")):
            self.assertFalse(desktop.installed("libveyon-core"))


class UpdateTests(unittest.TestCase):
    """caramos-ota 1.5.4.8 on the Xfce edition: Veyon 4.11.7 is the only change for Xfce."""

    def setUp(self) -> None:
        self.current = ReleaseInfo(name="CaramOS", version="1.5.4.7", codename="noble", channel="stable")
        items = catalog()
        self.pending = [items[VEYON_4_11_7], items[THEME_SETUP]]
        self.everywhere = items[EVERYWHERE]

    def manifest(self, pending, *packages):
        with mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "xfce"}), with_packages(*packages):
            return manifest._manifest_from_descriptors(pending, self.current, "1.5.4.8")

    def test_the_size_and_notes_list_veyon_only_where_it_is(self) -> None:
        without = self.manifest(self.pending)
        self.assertNotIn("Veyon", without.size + without.size_en + without.title + without.title_en)
        self.assertFalse(any("Veyon" in note for note in without.release_notes_vi + without.release_notes_en))
        lab = self.manifest(self.pending, "libveyon-core", "veyon-service")
        self.assertEqual("Veyon 4.11.7 (khoảng 2 MB)", lab.size)
        self.assertEqual("Veyon 4.11.7 (about 2 MB)", lab.size_en)
        self.assertEqual("Phòng máy: Veyon 4.11.7", lab.title)
        mixed = self.manifest([*self.pending, self.everywhere])
        self.assertNotIn("Veyon", mixed.size)
        self.assertEqual(self.everywhere.size, mixed.size)

    def detect(self, pending, target, *packages):
        plan = MigrationPlan(current_version="1.5.4.7", target_version=target, migrations=pending)
        state = {"available_update": None}
        with (
            mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "xfce"}),
            with_packages(*packages),
            mock.patch.object(apt, "resolve_update_plan", return_value=plan),
            mock.patch.object(apt, "save_state"),
        ):
            _manifest, updates = apt.detect_updates(self.current, state)
        return [update.name for update in updates], state["available_update"]

    def test_the_daily_check(self) -> None:
        # Without Veyon the newer version alone is the update; the runner still gets both migrations to record.
        names, available = self.detect(self.pending, "1.5.4.8")
        self.assertEqual(["CaramOS release metadata"], names)
        self.assertEqual([VEYON_4_11_7, THEME_SETUP], available["migration_ids"])
        self.assertNotIn("Veyon", available["size"] + available["size_en"])
        # Nothing newer and only Veyon waiting: no update.
        names, available = self.detect(self.pending, "1.5.4.7")
        self.assertEqual([], names)
        self.assertIsNone(available)
        # A lab computer: the Veyon upgrade, as before.
        names, available = self.detect(self.pending, "1.5.4.8", "libveyon-core")
        self.assertEqual(["Phòng máy: Veyon 4.11.7"], names)
        self.assertEqual("Veyon 4.11.7 (khoảng 2 MB)", available["size"])

    def test_the_update_center_check(self) -> None:
        for packages, listed in (((), ["CaramOS release metadata"]), (("libveyon-core",), ["Phòng máy: Veyon 4.11.7"])):
            plan = MigrationPlan(current_version="1.5.4.7", target_version="1.5.4.8", migrations=self.pending)
            with self.subTest(packages=packages), \
                    mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "xfce"}), with_packages(*packages), \
                    mock.patch.object(notifier_state, "_read_release_info", return_value=self.current), \
                    mock.patch.object(notifier_state, "read_no_update_status", return_value={}), \
                    mock.patch.object(notifier_state, "resolve_update_plan", return_value=plan):
                update_info, _status = notifier_state.resolve_available_update_now()
                self.assertEqual(listed, [package["name"] for package in update_info["packages"]])
                rows = notifier_state.change_rows(update_info)
                self.assertEqual(bool(packages), any("Veyon" in title for title, _text in rows))


if __name__ == "__main__":
    unittest.main()
