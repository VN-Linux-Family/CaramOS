"""Migration 20261210200000_whisker_favourites_fallback: CaramOS's favourites in /etc/xdg/xfce4/panel/whiskermenu-1.rc,
so a panel started without /etc/xdg/caramos-xfce no longer empties the Start menu's Favourites (Whisker drops the
favourites it cannot show, and Xfce's own are hidden on CaramOS)."""

from __future__ import annotations

import importlib
import json
import tempfile
import unittest
from pathlib import Path

from caramos_ota_update.context import MigrationContext

MIGRATION_ID = "20261210200000_whisker_favourites_fallback"
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")
REPO = Path(__file__).resolve().parents[3]
CARAMOS_RC = REPO / "config/includes.chroot.xfce/etc/xdg/caramos-xfce/xfce4/panel/whiskermenu-1.rc"
ISO_FALLBACK = REPO / "config/includes.chroot.xfce/etc/xdg/xfce4/panel/whiskermenu-1.rc"


def rc_value(text: str, key: str) -> str | None:
    for line in text.splitlines():
        name, equals, value = line.partition("=")
        if equals and name.strip() == key:
            return value.strip()
    return None


class WhiskerFavouritesTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.xfce4 = Path(tmp.name) / "etc/xdg/xfce4"
        (self.xfce4 / "panel").mkdir(parents=True)
        self.target = self.xfce4 / "panel/whiskermenu-1.rc"

    def run_it(self, dry_run: bool = False) -> None:
        migration.run(MigrationContext(dry_run=dry_run), self.target)

    @unittest.skipUnless(CARAMOS_RC.is_file(), "the source package has no config/")
    def test_the_list_is_caramos_own(self) -> None:
        caramos = CARAMOS_RC.read_text(encoding="utf-8")
        self.assertEqual(rc_value(caramos, "favorites"), ",".join(migration.FAVORITES))
        self.assertEqual(rc_value(caramos, "favorites"), rc_value(migration.TEXT, "favorites"))
        self.assertEqual(migration.TEXT, ISO_FALLBACK.read_text(encoding="utf-8"), "the ISO ships the same file")
        self.assertEqual(Path("/etc/xdg/xfce4/panel/whiskermenu-1.rc"), migration.TARGET, "no package owns it")
        self.assertEqual(["favorites"], [line.partition("=")[0] for line in migration.TEXT.splitlines()
                                         if not line.startswith("#")], "only the favourites: the rest stays Whisker's")

    def test_writes_the_defaults(self) -> None:
        self.run_it()
        self.assertEqual(migration.TEXT, self.target.read_text(encoding="utf-8"))
        self.assertEqual(0o644, self.target.stat().st_mode & 0o777)
        self.assertEqual([], list(self.target.parent.glob(".whiskermenu-1.rc.*")))
        self.run_it()  # again: nothing changes
        self.assertEqual(migration.TEXT, self.target.read_text(encoding="utf-8"))

    def test_an_older_caramos_file_is_replaced(self) -> None:
        self.target.write_text(f"{migration.MARK}\nfavorites=firefox.desktop\n", encoding="utf-8")
        self.run_it()
        self.assertEqual(migration.TEXT, self.target.read_text(encoding="utf-8"))

    def test_keeps_a_file_someone_else_wrote_and_links(self) -> None:
        self.target.write_text("favorites=org.example.App.desktop\n", encoding="utf-8")
        self.run_it()
        self.assertEqual("favorites=org.example.App.desktop\n", self.target.read_text(encoding="utf-8"))
        self.target.unlink()
        elsewhere = self.xfce4 / "elsewhere.rc"
        elsewhere.write_text("x\n", encoding="utf-8")
        self.target.symlink_to(elsewhere)
        self.run_it()
        self.assertEqual("x\n", elsewhere.read_text(encoding="utf-8"))

    def test_nothing_without_the_xfce_panel_and_nothing_in_a_dry_run(self) -> None:
        self.run_it(dry_run=True)
        self.assertFalse(self.target.exists())
        migration.run(MigrationContext(), self.xfce4.parent / "nowhere/panel/whiskermenu-1.rc")
        self.assertFalse((self.xfce4.parent / "nowhere").exists())

    def test_on_xfce_only(self) -> None:
        manifest = json.loads((Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["xfce"], manifest["desktops"])


if __name__ == "__main__":
    unittest.main()
