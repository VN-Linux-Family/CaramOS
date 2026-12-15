"""Migration 20261215140000_hide_software_manager: Linux Mint's Software Manager leaves the menu of both editions;
the App Center is the one place to get apps."""

from __future__ import annotations

import importlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
MIGRATION_ID = "20261215140000_hide_software_manager"
FOLDER = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")

# /usr/share/applications/mintinstall.desktop of mintinstall 8.4.0 (Mint 22.3), shortened.
MINTINSTALL = """[Desktop Entry]
Name=Software Manager
Name[vi]=Trình Quản lý Phần mềm
Comment=Install new applications
Keywords=program;software;store;repository;package;add;install;uninstall;remove;apps;applications;games;flatpak;
Exec=mintinstall
Icon=mintinstall
Terminal=false
Type=Application
Categories=Application;System;Settings;XFCE;X-XFCE-SettingsDialog;X-XFCE-SystemSettings;
NotShowIn=KDE;
StartupNotify=false
"""


class HideSoftwareManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.applications = self.root / "usr/share/applications"
        self.local = self.root / "usr/local/share/applications"
        self.applications.mkdir(parents=True)
        self.context = mock.Mock(dry_run=False)

    def run_migration(self) -> None:
        migration.run(self.context, self.applications, self.local)

    def logged(self) -> str:
        return "\n".join(str(call.args[0]) for call in self.context.log.call_args_list)

    def test_software_manager_leaves_the_menu(self) -> None:
        (self.applications / "mintinstall.desktop").write_text(MINTINSTALL, encoding="utf-8")
        (self.applications / "mintinstall-kde.desktop").write_text(MINTINSTALL, encoding="utf-8")
        self.run_migration()
        hidden = (self.local / "mintinstall.desktop").read_text(encoding="utf-8")
        self.assertTrue(hidden.startswith(MINTINSTALL.rstrip("\n")))
        self.assertTrue(hidden.endswith("\nNoDisplay=true\n"))
        self.assertIn("Exec=mintinstall\n", hidden)  # the command still opens it
        self.assertEqual(MINTINSTALL, (self.applications / "mintinstall.desktop").read_text(encoding="utf-8"))
        self.assertFalse((self.local / "mintinstall-kde.desktop").exists())
        self.assertEqual(0o644, (self.local / "mintinstall.desktop").stat().st_mode & 0o777)
        self.run_migration()  # again: the same file
        self.assertEqual(hidden, (self.local / "mintinstall.desktop").read_text(encoding="utf-8"))
        self.assertIn("file unchanged", self.logged())

    def test_follows_the_package_and_replaces_nodisplay(self) -> None:
        (self.applications / "mintinstall.desktop").write_text(MINTINSTALL + "NoDisplay=false\n", encoding="utf-8")
        self.run_migration()
        hidden = (self.local / "mintinstall.desktop").read_text(encoding="utf-8")
        self.assertNotIn("NoDisplay=false", hidden)
        self.assertEqual(1, hidden.count("NoDisplay="))

    def test_without_mintinstall_nothing_happens(self) -> None:
        self.run_migration()
        self.assertFalse(self.local.exists())
        self.assertIn("nothing to hide", self.logged())
        (self.applications / "mintinstall.desktop").write_text("not a desktop entry\n", encoding="utf-8")
        self.run_migration()
        self.assertFalse(self.local.exists())
        self.assertIn("not as expected", self.logged())

    @unittest.skipUnless((REPO / "scripts/customize.sh").exists(), "the source package has no scripts/")
    def test_iso_build_checks_it(self) -> None:
        customize = (REPO / "scripts/customize.sh").read_text(encoding="utf-8")
        self.assertIn("/usr/local/share/applications/mintinstall.desktop", customize)

    def test_manifest(self) -> None:
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual("anytime", manifest["unattended"])
        self.assertNotIn("desktops", manifest)  # both editions
        self.assertIn("App Center", manifest["title"])


if __name__ == "__main__":
    unittest.main()
