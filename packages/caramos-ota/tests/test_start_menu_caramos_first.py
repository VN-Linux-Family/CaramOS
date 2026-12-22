"""The CaramOS folder comes first in the Start Menu (migration 20261216100100_start_menu_caramos_first): Cinnamenu's
sort of its groups and the order it saved for each account."""

from __future__ import annotations

import importlib
import re
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

MIGRATION_ID = "20261216100100_start_menu_caramos_first"
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")

# The lines of Cinnamenu 5.8 (cinnamon-spices-applets 6162ff7) the change goes into, with what is around them.
APPLET = """        this._dirs.sort((a, b) => {
            const prefCats = ['ADMINISTRATION', 'PREFERENCES'];
            const prefIdA = prefCats.indexOf(a.dirId.toUpperCase());
            const prefIdB = prefCats.indexOf(b.dirId.toUpperCase());
            if (prefIdA < 0 && prefIdB >= 0) return -1;
            if (prefIdA >= 0 && prefIdB < 0) return 1;
            return a.get_name().localeCompare(b.get_name(), undefined,
                                              {sensitivity: "base", ignorePunctuation: true});
        });
"""
CATEGORIES = """        if (this._inSameOrder(this.applet.settings.categories, newButtons.map(button => button.id))) {
            this.buttons = newButtons;
"""
# Cinnamenu 4.0 (older Cinnamons) keeps any saved order: no _inSameOrder.
OLD_CATEGORIES = """        this.appThis.settings.categories.forEach(buttonId => {
"""


def sort_like_cinnamenu(applet: str, dirs: list[tuple[str, str]]) -> list[str]:
    """The ids of dirs [(menu id, name)] in the order the sort of `applet` gives (a small reading of its rules)."""

    first = "if (caramosA !== caramosB) return caramosA ? -1 : 1;" in applet
    prefs = ("ADMINISTRATION", "PREFERENCES")

    def key(item):
        menu_id, name = item
        base = "".join(c for c in unicodedata.normalize("NFD", name.replace("đ", "d").replace("Đ", "D"))
                       if not unicodedata.combining(c))  # localeCompare with sensitivity "base"
        return (0 if first and menu_id == "CaramOS" else 1, menu_id.upper() in prefs, base.casefold())

    return [menu_id for menu_id, _name in sorted(dirs, key=key)]


class PatchTests(unittest.TestCase):
    def test_caramos_comes_first_and_the_rest_by_name(self) -> None:
        applet, categories = migration.patched(APPLET, CATEGORIES)
        dirs = [("Multimedia", "Âm thanh và video"), ("Accessories", "Bổ trợ"), ("CaramOS", "CaramOS"),
                ("Graphics", "Đồ họa"), ("Preferences", "Tùy thích"), ("Administration", "Quản lý")]
        self.assertEqual(["Multimedia", "Accessories", "CaramOS", "Graphics", "Administration", "Preferences"],
                         sort_like_cinnamenu(APPLET, dirs))
        self.assertEqual("CaramOS", sort_like_cinnamenu(applet, dirs)[0])
        self.assertIn("const caramosA = a.dirId === 'CaramOS', caramosB = b.dirId === 'CaramOS';", applet)
        self.assertLess(applet.index(migration.MARKER), applet.index("const prefIdA"))
        self.assertIn("const caramosMoved = ['CaramOS', 'Accessories', 'Preferences', 'Administration'];", categories)
        self.assertIn("const caramosOrder = ids => ids.filter(id => !caramosMoved.includes(id));", categories)
        self.assertIn("if (this._inSameOrder(caramosOrder(this.applet.settings.categories),", categories)
        self.assertIn("            this.buttons = newButtons;", categories)

    def test_an_order_saved_before_groups_were_renamed_counts_as_the_default(self) -> None:
        # Read on a computer updated from 1.5.4 (22/12/2026): Bổ trợ came second, Phụ kiện comes after Mạng; Tùy thích
        # came after Quản trị, Cài đặt comes before it.
        applet, categories = migration.patched(APPLET, CATEGORIES)
        ignored = set(re.findall(r"'([^']+)'", re.search(r"caramosMoved = \[(.*)\];", categories)[1]))
        saved = ["Multimedia", "Accessories", "CaramOS", "Graphics", "Education", "Internet", "Office", "Administration",
                 "Preferences"]
        now = sort_like_cinnamenu(applet, [
            ("Multimedia", "Âm thanh và video"), ("Accessories", "Phụ kiện"), ("CaramOS", "CaramOS"),
            ("Graphics", "Đồ họa"), ("Education", "Giáo dục"), ("Internet", "Mạng"), ("Office", "Văn phòng"),
            ("Administration", "Quản trị"), ("Preferences", "Cài đặt")])
        self.assertEqual("CaramOS", now[0])
        self.assertEqual([i for i in now if i not in ignored], [i for i in saved if i not in ignored])
        # Someone who put Office first keeps it.
        own = ["Office", *(i for i in saved if i != "Office")]
        self.assertNotEqual([i for i in now if i not in ignored], [i for i in own if i not in ignored])

    def test_another_cinnamenu_is_left_alone(self) -> None:
        self.assertIsNone(migration.patched(APPLET, OLD_CATEGORIES))
        self.assertIsNone(migration.patched(APPLET.replace("a.dirId", "a.get_menu_id()"), CATEGORIES))
        self.assertIsNone(migration.patched(APPLET + APPLET, CATEGORIES))


class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Cinnamenu@json"
        for name, applet, categories in (("5.8", APPLET, CATEGORIES), ("4.0", APPLET, OLD_CATEGORIES)):
            (self.root / name).mkdir(parents=True)
            (self.root / name / "applet.js").write_text(applet, encoding="utf-8")
            (self.root / name / "categoriesview.js").write_text(categories, encoding="utf-8")
        self.runtime = Path(tmp.name) / "no-systemd"

    def run_migration(self, context: MigrationContext) -> list[str]:
        log: list[str] = []
        with mock.patch.object(migration, "CINNAMENU", self.root), \
                mock.patch.object(migration, "SYSTEMD_RUNTIME", self.runtime), \
                mock.patch.object(context, "log", side_effect=log.append):
            migration.run(context)
        return log

    def test_once_and_only_where_it_fits(self) -> None:
        self.run_migration(MigrationContext(dry_run=True))
        self.assertNotIn(migration.MARKER, (self.root / "5.8/applet.js").read_text(encoding="utf-8"))
        log = self.run_migration(MigrationContext(unattended=True))
        new = (self.root / "5.8/applet.js").read_text(encoding="utf-8")
        self.assertEqual(1, new.count(migration.MARKER))
        self.assertEqual(1, (self.root / "5.8/categoriesview.js").read_text(encoding="utf-8").count(migration.MARKER))
        self.assertEqual(APPLET, (self.root / "4.0/applet.js").read_text(encoding="utf-8"))
        self.assertTrue(any("4.0 sorts its groups another way" in line for line in log), log)
        # Again: nothing more.
        log = self.run_migration(MigrationContext(unattended=True))
        self.assertEqual(new, (self.root / "5.8/applet.js").read_text(encoding="utf-8"))
        self.assertTrue(any("already comes first" in line for line in log), log)

    def test_no_cinnamenu(self) -> None:
        with mock.patch.object(migration, "CINNAMENU", self.root / "nowhere"):
            migration.run(MigrationContext(unattended=True))

    def test_the_iso_build_checks_the_downloaded_cinnamenu_takes_it(self) -> None:
        bootstrap = Path(__file__).resolve().parents[3] / "scripts/ota_bootstrap.sh"
        if not bootstrap.is_file():  # the package-only build (Launchpad) has no repository around it
            self.skipTest("the repository's scripts/ is not here (package-only build)")
        script = bootstrap.read_text(encoding="utf-8")
        self.assertIn(f'"{MIGRATION_ID}": ("categoriesview.js",', script)


if __name__ == "__main__":
    unittest.main()
