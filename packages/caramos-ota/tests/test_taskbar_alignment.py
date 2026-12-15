"""The taskbar's middle island in the middle of the screen or next to the menu (ticket H-1181): migration
20261120100100, which paints Cinnamon's island on the window list. The Taskbar tile of both Control Centers that moved
it went away when CaramOS Looks came (its taskbar has the choice)."""

from __future__ import annotations

import importlib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).parents[1]
APPLET_JS = ROOT / "usr/share/caramos-ota/applets/caramos-control-center@caramos/applet.js"
XFCE_CC = ROOT / "usr/share/caramos-ota/xfce/control-center"
DARK_THEME_CSS = ROOT / "usr/share/themes/Cinnamon-Delight-Dark/cinnamon/cinnamon.css"

migration = importlib.import_module("caramos_ota_update.migrations.20261120100100_taskbar_alignment.migration")
three_docks = importlib.import_module("caramos_ota_update.migrations.20260803120000_apply_three_dock_taskbar.migration")

class TileGoneTests(unittest.TestCase):
    """Owner 10/12: CaramOS Looks has the taskbar now, so the Taskbar tile left both Control Centers and CaramOS Looks' tile
    took its place next to Do not disturb (Centre or next to Start is a choice of CaramOS Looks' taskbar)."""

    def test_cinnamon(self) -> None:
        source = APPLET_JS.read_text(encoding="utf-8")
        self.assertIn("this._notificationsRow.add_child(this._dndTile.actor);", source)
        self.assertIn("this._notificationsRow.add_child(this._lookTile.actor);", source)
        for gone in ("_taskbarTile", "_openTaskbarPanel", "withTaskbarAlignment", "lookTaskbarAlignment", "_lookRow"):
            self.assertNotIn(gone, source)

    def test_xfce(self) -> None:
        popup = (XFCE_CC / "caramos_xfce_cc/popup.py").read_text(encoding="utf-8")
        self.assertIn("self.notifications_row = self._row(self.dnd, self.look)", popup)
        for gone in ("self.taskbar", "backends.taskbar", "look_row"):
            self.assertNotIn(gone, popup)
        self.assertFalse((XFCE_CC / "caramos_xfce_cc/backends/taskbar.py").exists())


class IslandCssTests(unittest.TestCase):
    def test_the_light_block(self) -> None:
        block = migration.island_on_window_list(three_docks.DOCK_CSS)
        rules = dict(re.findall(r"\n([.#][^{}\n]+) \{\n([^{}]*)\}", block))
        self.assertIn("background-color: transparent;", rules[".panelCenter"])
        self.assertIn("box-shadow: none;", rules[".panelCenter"])
        island = rules[".grouped-window-list-box"]
        self.assertIn("background-color: rgba(247, 243, 233, 0.82);", island)
        self.assertIn("border-radius: 999px;", island)
        self.assertIn("box-shadow: inset 0 0 0 1px rgba(31, 79, 50, 0.14);", island)
        self.assertNotIn(".panelCenter .grouped-window-list", block)
        for token in three_docks.FORBIDDEN_DOCK_CSS:
            self.assertNotIn(token, block)

    def test_once(self) -> None:
        self.assertEqual("", migration.island_on_window_list(migration.island_on_window_list(three_docks.DOCK_CSS)))

    def test_the_dark_theme_has_it(self) -> None:
        css = DARK_THEME_CSS.read_text(encoding="utf-8")
        self.assertEqual("", migration.theme_with_island_on_window_list(css), "already moved onto the window list")
        block = css[css.index(migration.START):css.index(migration.END)]
        rules = dict(re.findall(r"\n([.#][^{}\n]+) \{\n([^{}]*)\}", block))
        # The same colour as the left island (build-delight-dark-theme.py tints the tool's colours for the theme).
        fill = re.search(r"background-color: ([^;]+);", rules[".panelLeft .applet-box"]).group(1)
        self.assertIn(f"background-color: {fill};", rules[".grouped-window-list-box"])
        self.assertIn("background-color: transparent;", rules[".panelCenter"])
        tool = (ROOT / "tools/delight-dark-dock.css").read_text(encoding="utf-8")
        self.assertEqual("", migration.theme_with_island_on_window_list(tool), "the generator's input too")
        self.assertIn(".grouped-window-list-box {", tool)

    def test_a_theme_without_the_block(self) -> None:
        for css in ("", "#panel {}\n", migration.START + "\n" + migration.START + "\n" + migration.END):
            with self.subTest(css=css[:30]):
                self.assertEqual("", migration.theme_with_island_on_window_list(css))


class MigrationTests(unittest.TestCase):
    def run_on(self, css: str, dry_run: bool = False) -> tuple[str, list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cinnamon.css"
            path.write_text(css, encoding="utf-8")
            path.chmod(0o644)
            context = MigrationContext(dry_run=dry_run)
            logged: list[str] = []
            with mock.patch.object(context, "log", side_effect=logged.append):
                migration.run(context, path)
            self.assertEqual(0o644, path.stat().st_mode & 0o777)
            return path.read_text(encoding="utf-8"), logged

    def test_the_theme_of_1_4_0(self) -> None:
        theme = "/* Cinnamon-Delight */\n#panel { color: red; }\n\n" + three_docks.DOCK_CSS + "\n"
        new, _logged = self.run_on(theme)
        self.assertEqual(theme.replace(three_docks.DOCK_CSS, ""), new.replace(
            new[new.index(migration.START):new.index(migration.END) + len(migration.END)], ""))
        self.assertIn(".grouped-window-list-box {", new)
        again, logged = self.run_on(new)
        self.assertEqual(new, again)
        self.assertTrue(any("left alone" in line for line in logged), logged)

    def test_dry_run(self) -> None:
        theme = three_docks.DOCK_CSS + "\n"
        new, logged = self.run_on(theme, dry_run=True)
        self.assertEqual(theme, new)
        self.assertTrue(any("paint the middle island" in line for line in logged), logged)

    def test_no_theme(self) -> None:
        context = MigrationContext()
        with mock.patch.object(context, "log") as log:
            migration.run(context, Path("/nonexistent/cinnamon.css"))
        self.assertIn("nothing to change", log.call_args.args[0])

    def test_manifest(self) -> None:
        manifest = json.loads((Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("desktops", manifest)
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))
        self.assertIn("Thanh tác vụ", manifest["release_notes_vi"][0])


if __name__ == "__main__":
    unittest.main()
