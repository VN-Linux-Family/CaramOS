"""Migration 20261210120000_nemo_menu_spaces: the desktop's right-click "Thay đổi hình nền màn hình chính" with its
space (Mint's Vietnamese put the mnemonic's underscore in its place)."""

from __future__ import annotations

import importlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import cinnamon_patches
from caramos_ota_update.context import MigrationContext

migration = importlib.import_module("caramos_ota_update.migrations.20261210120000_nemo_menu_spaces.migration")

# The shape of nemo-data 6.6.3's change-background.nemo_action, with a few of its 60-odd names.
ACTION = """[Nemo Action]

Name=Change Desktop _Background
Name[de]=_Hintergrund des Schreibtisches ändern
Name[fr]=Modifier l'arrière-plan du _bureau
Name[vi]=Thay đổi hình nền_màn hình chính

Comment=Change the Cinnamon desktop background
Comment[vi]=Thay đổi hình nền màn hình chính Cinnamon

Exec=cinnamon-settings backgrounds

Selection=None

Icon-Name=cs-backgrounds-symbolic

Extensions=any;

Dependencies=cinnamon-settings;

Conditions=desktop;dbus org.Cinnamon;
"""
FIXED = ACTION.replace("Name[vi]=Thay đổi hình nền_màn hình chính", "Name[vi]=Thay đổi hình nền _màn hình chính")


class PatchTests(unittest.TestCase):
    def test_only_the_vietnamese_name_changes(self) -> None:
        self.assertEqual(FIXED, migration.patched(ACTION))
        self.assertEqual(1, sum(a != b for a, b in zip(ACTION.splitlines(), FIXED.splitlines())))

    def test_a_fixed_file_stays(self) -> None:
        self.assertEqual(FIXED, migration.patched(FIXED))

    def test_a_name_it_does_not_know_stays(self) -> None:
        # A later Mint translation: CaramOS keeps out of it.
        other = ACTION.replace("Name[vi]=Thay đổi hình nền_màn hình chính", "Name[vi]=Đổi _hình nền")
        self.assertEqual("", migration.patched(other))
        self.assertEqual("", migration.patched(ACTION.replace("[Nemo Action]", "[Nemo Action]\n" + migration.GLUED)))


class RestoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.path = self.tmp / "change-background.nemo_action"

    def test_restore_writes_the_space_and_keeps_the_mode(self) -> None:
        self.path.write_text(ACTION, encoding="utf-8")
        self.path.chmod(0o644)
        migration.restore(MigrationContext(), self.path)
        self.assertEqual(FIXED, self.path.read_text(encoding="utf-8"))
        self.assertEqual(0o644, self.path.stat().st_mode & 0o777)
        before = self.path.stat().st_mtime_ns
        migration.restore(MigrationContext(), self.path)  # again: nothing to write
        self.assertEqual(before, self.path.stat().st_mtime_ns)
        self.assertEqual(["change-background.nemo_action"], sorted(p.name for p in self.tmp.iterdir()))

    def test_dry_run_and_strange_files_write_nothing(self) -> None:
        self.path.write_text(ACTION, encoding="utf-8")
        migration.restore(MigrationContext(dry_run=True), self.path)
        self.assertEqual(ACTION, self.path.read_text(encoding="utf-8"))
        link = self.tmp / "link.nemo_action"
        os.symlink(self.path, link)
        migration.restore(MigrationContext(), link)
        self.assertEqual(ACTION, self.path.read_text(encoding="utf-8"))
        migration.restore(MigrationContext(), self.tmp / "missing.nemo_action")
        link.unlink()

    def test_cinnamon_patches_puts_it_back_after_a_nemo_update(self) -> None:
        with mock.patch.object(migration, "restore") as restore:
            with mock.patch.object(cinnamon_patches, "_migration",
                                   side_effect=lambda name: migration if name == cinnamon_patches.NEMO_SPACES_MIGRATION
                                   else mock.Mock()):
                cinnamon_patches.restore(MigrationContext(), {cinnamon_patches.NEMO_SPACES_MIGRATION})
                restore.assert_called_once()
                restore.reset_mock()
                cinnamon_patches.restore(MigrationContext(), set())
                restore.assert_not_called()

    def test_the_trigger_names_the_action(self) -> None:
        triggers = (Path(__file__).parents[1] / "debian/triggers").read_text(encoding="utf-8")
        self.assertIn(f"interest-noawait {migration.ACTION}\n", triggers)


if __name__ == "__main__":
    unittest.main()
