from __future__ import annotations

import importlib
import tempfile
import unittest
from pathlib import Path

from caramos_ota_update.context import MigrationContext

migration = importlib.import_module("caramos_ota_update.migrations.20261220120000_lunar_mark_orange.migration")
lunar = importlib.import_module("caramos_ota_update.migrations.20261120100200_lunar_calendar.migration")

RED = "let caramosRed = () => caramosLunarLabel.style = CARAMOS_LUNAR_DAY_STYLE + (button.hover ? '' : ' color: #d1493f;');\n"


def context(dry_run: bool = False) -> MigrationContext:
    return MigrationContext(dry_run=dry_run)


class LunarMarkOrange(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "calendar.js"

    def test_the_red_mark_turns_orange(self) -> None:
        self.file.write_text("a\n" + RED + "b\n", encoding="utf-8")
        migration.restore(context(), self.dir)
        text = self.file.read_text(encoding="utf-8")
        self.assertNotIn("#d1493f", text)
        self.assertIn("' color: #e8930c;'", text)
        self.assertTrue(text.startswith("a\n") and text.endswith("b\n"))

    def test_nothing_else_changes(self) -> None:
        self.file.write_text("a #d1493f b\n", encoding="utf-8")
        migration.restore(context(), self.dir)
        self.assertEqual(self.file.read_text(encoding="utf-8"), "a #d1493f b\n")

    def test_dry_run_writes_nothing(self) -> None:
        self.file.write_text(RED, encoding="utf-8")
        migration.restore(context(dry_run=True), self.dir)
        self.assertEqual(self.file.read_text(encoding="utf-8"), RED)

    def test_no_applet_is_fine(self) -> None:
        migration.restore(context(), self.dir / "missing")

    def test_new_patches_are_orange(self) -> None:
        blocks = "".join(block for _file, _anchor, block in lunar.PATCHES)
        self.assertNotIn("#d1493f", blocks)
        self.assertIn("' color: #e8930c;'", blocks)


if __name__ == "__main__":
    unittest.main()
