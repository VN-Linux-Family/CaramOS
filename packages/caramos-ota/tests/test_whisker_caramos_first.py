"""The CaramOS folder comes first in the Xfce Start menu (Whisker): caramos-order.menu for CaramOS's Xfce session,
sort-categories=false in the ISO's whiskermenu-1.rc, and migration 20261216100200_whisker_caramos_first for computers
installed before."""

from __future__ import annotations

import importlib
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
ORDER = ROOT / "etc/xdg/caramos-xfce/menus/applications-merged/caramos-order.menu"
LOOKS_XFCE = ROOT / "usr/share/caramos-ota/customize/xfce.py"
ISO_RC = REPO / "config/includes.chroot.xfce/etc/xdg/caramos-xfce/xfce4/panel/whiskermenu-1.rc"
MIGRATION_ID = "20261216100200_whisker_caramos_first"
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")

# The ISO's file of computers installed before 1.6.0 (the end of it).
OLD_RC = "view-as-icons=false\nmenu-opacity=99\n"


def layout(xml: str) -> list[tuple[str, str]]:
    node = ElementTree.fromstring(re.sub(r"<!DOCTYPE[^>]*>", "", xml)).find("Layout")
    return [(child.tag, (child.text or child.get("type") or "").strip()) for child in node]


class OrderTests(unittest.TestCase):
    def test_caramos_first_and_settings_last_as_in_caramos_looks(self) -> None:
        order = layout(ORDER.read_text(encoding="utf-8"))
        menus = [name for tag, name in order if tag in ("Menuname", "Merge")]
        self.assertEqual(["CaramOS", "menus", "Settings", "files"], menus)
        looks = re.search(r'MENU_ORDER_XML = """(.*?)"""', LOOKS_XFCE.read_text(encoding="utf-8"), re.S).group(1)
        self.assertEqual(layout(looks), order, "the same order as CaramOS Looks' launcher")

    def test_only_the_xfce_session_reads_it_and_the_package_installs_it(self) -> None:
        self.assertIn("/caramos-xfce/menus/applications-merged/", str(ORDER))
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertIn("etc/xdg/caramos-xfce/menus/applications-merged/caramos-order.menu "
                      "etc/xdg/caramos-xfce/menus/applications-merged/", install)

    @unittest.skipUnless(ISO_RC.is_file(), "caramos-ota's source package alone has no ISO files")
    def test_the_iso_turns_sorting_by_name_off(self) -> None:
        lines = [line.strip() for line in ISO_RC.read_text(encoding="utf-8").splitlines()]
        self.assertIn("sort-categories=false", lines)


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rc = Path(tmp.name) / "caramos-xfce/xfce4/panel/whiskermenu-1.rc"
        self.rc.parent.mkdir(parents=True)

    def run_migration(self, context: MigrationContext) -> list[str]:
        log: list[str] = []
        with mock.patch.object(context, "log", side_effect=log.append):
            migration.run(context, self.rc)
        return log

    def test_an_old_file_gets_the_line_once(self) -> None:
        self.rc.write_text(OLD_RC, encoding="utf-8")
        self.run_migration(MigrationContext(dry_run=True))
        self.assertEqual(OLD_RC, self.rc.read_text(encoding="utf-8"))
        self.run_migration(MigrationContext(unattended=True))
        new = self.rc.read_text(encoding="utf-8")
        self.assertTrue(new.startswith(OLD_RC))
        self.assertTrue(new.endswith("\nsort-categories=false\n"))
        self.assertEqual(0o644, self.rc.stat().st_mode & 0o777)
        log = self.run_migration(MigrationContext(unattended=True))
        self.assertEqual(new, self.rc.read_text(encoding="utf-8"))
        self.assertTrue(any("already says" in line for line in log), log)

    def test_a_file_that_says_how_to_sort_is_left(self) -> None:
        for text in ("sort-categories=true\n", "menu-opacity=99\nsort-categories=false\n"):
            self.rc.write_text(text, encoding="utf-8")
            self.run_migration(MigrationContext(unattended=True))
            self.assertEqual(text, self.rc.read_text(encoding="utf-8"))

    @unittest.skipUnless(ISO_RC.is_file(), "caramos-ota's source package alone has no ISO files")
    def test_the_iso_file_is_what_the_migration_makes_and_is_left(self) -> None:
        text = ISO_RC.read_text(encoding="utf-8")
        self.assertTrue(text.endswith(migration.TEXT))
        self.rc.write_text(text[:-len(migration.TEXT)], encoding="utf-8")
        self.run_migration(MigrationContext(unattended=True))
        self.assertEqual(text, self.rc.read_text(encoding="utf-8"))
        self.run_migration(MigrationContext(unattended=True))
        self.assertEqual(text, self.rc.read_text(encoding="utf-8"))

    def test_no_file_or_a_link(self) -> None:
        self.run_migration(MigrationContext(unattended=True))
        self.assertFalse(self.rc.exists())
        other = self.rc.parent / "other.rc"
        other.write_text(OLD_RC, encoding="utf-8")
        self.rc.symlink_to(other)
        self.run_migration(MigrationContext(unattended=True))
        self.assertEqual(OLD_RC, other.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
