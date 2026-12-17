"""Tests for the migration that gives old Desktop launchers of the App Center its current icon."""

from __future__ import annotations

import importlib.util
import os
import pwd
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from caramos_ota_update.context import MigrationContext

MIGRATION_PATH = (
    Path(__file__).parents[1]
    / "usr/lib/python3/dist-packages/caramos_ota_update/migrations"
    / "20261218100000_app_center_desktop_icon/migration.py"
)
CURRENT = "[Desktop Entry]\nType=Application\nName=CaramOS App Center\nExec=/usr/bin/caramos-app-center\n" \
          "Icon=caramos-app-center\n"
OLD = CURRENT.replace("Icon=caramos-app-center", "Icon=caramos-logo")


def load_migration():
    spec = importlib.util.spec_from_file_location("app_center_desktop_icon_test", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration = load_migration()


class AppCenterDesktopIconTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.system = self.root / "usr/share/applications/caramos-app-center.desktop"
        self.system.parent.mkdir(parents=True)
        self.system.write_text(CURRENT, encoding="utf-8")
        self.skel = self.root / "etc/skel/Desktop"
        self.skel.mkdir(parents=True)
        self.home_root = self.root / "home"
        uid, gid = os.getuid(), os.getgid()
        self.users = []
        for name in ("an", "binh"):
            home = self.home_root / name
            (home / "Desktop").mkdir(parents=True)
            self.users.append(pwd.struct_passwd((name, "x", uid, gid, name, str(home), "/bin/bash")))
        for name, value in {"SYSTEM_LAUNCHER": self.system, "SKEL_DESKTOP": self.skel,
                            "_desktop_users": lambda: self.users}.items():
            patcher = patch.object(migration, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def context(self, dry_run: bool = False) -> MigrationContext:
        return MigrationContext(dry_run=dry_run)

    def launcher(self, where: Path) -> Path:
        return where / "caramos-app-center.desktop"

    def test_old_launchers_get_the_current_one(self) -> None:
        # The Cinnamon VM of 1.5.4 and /etc/skel of a real 1.5.4.11 machine still had Icon=caramos-logo (18/12):
        # the App Center showed the old star on the Desktop, the new icon everywhere else.
        for where in (self.skel, self.home_root / "an/Desktop"):
            self.launcher(where).write_text(OLD, encoding="utf-8")
        migration.run(self.context())
        self.assertEqual(CURRENT, self.launcher(self.skel).read_text(encoding="utf-8"))
        self.assertEqual(CURRENT, self.launcher(self.home_root / "an/Desktop").read_text(encoding="utf-8"))
        self.assertEqual(0o755, self.launcher(self.skel).stat().st_mode & 0o777)
        self.assertFalse(self.launcher(self.home_root / "binh/Desktop").exists(), "no launcher is added")

    def test_a_launcher_the_person_changed_stays(self) -> None:
        own = OLD.replace("Name=CaramOS App Center", "Name=Kho ứng dụng")
        current = self.launcher(self.home_root / "an/Desktop")
        current.write_text(CURRENT.replace("Icon=caramos-app-center", "Icon=/home/an/my.png"), encoding="utf-8")
        renamed = self.launcher(self.home_root / "binh/Desktop")
        renamed.write_text(own, encoding="utf-8")
        migration.run(self.context())
        self.assertIn("Icon=/home/an/my.png", current.read_text(encoding="utf-8"))
        self.assertIn("Icon=caramos-app-center", renamed.read_text(encoding="utf-8"))
        self.assertIn("Name=Kho ứng dụng", renamed.read_text(encoding="utf-8"), "only the icon line changes")

    def test_a_link_is_not_followed(self) -> None:
        target = self.root / "elsewhere.desktop"
        target.write_text(OLD, encoding="utf-8")
        self.launcher(self.home_root / "an/Desktop").symlink_to(target)
        migration.run(self.context())
        self.assertEqual(OLD, target.read_text(encoding="utf-8"))

    def test_dry_run_changes_nothing(self) -> None:
        self.launcher(self.skel).write_text(OLD, encoding="utf-8")
        migration.run(self.context(dry_run=True))
        self.assertEqual(OLD, self.launcher(self.skel).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
