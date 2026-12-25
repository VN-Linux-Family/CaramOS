"""Patches 01 to 04 and 07 of the Start menu in caramos-desktop give the bytes that caramos-ota's migrations give, on
the vendored Cinnamenu (plan-phase-2d.md, Tasks 5 and 11).

A machine of 1.x gets CaramOS's changes to Cinnamenu from these migrations, a machine on packages from the patches of
packages/caramos-desktop/vendor/spices/. While both kinds of machines are in use the two must be the same. This file
goes when no machine on 1.x runs these migrations any more.
"""

from __future__ import annotations

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

from caramos_ota_update import migrations

DESKTOP = Path(__file__).resolve().parents[3] / "packages/caramos-desktop"
sys.path.append(str(DESKTOP / "tools"))  # last, so that no name of that folder hides one of tools/qa

import spices  # noqa: E402

SOURCE = DESKTOP / "vendor/spices"
UUID = "Cinnamenu@json"
FILES = ("applet.js", "appsview.js", "categoriesview.js", "display.js", "utils.js", "caramosSearch.js")


def migration(name: str) -> ModuleType:
    return importlib.import_module(f"{migrations.__name__}.{name}.migration")


def by_migrations(folder: Path) -> list[dict[str, bytes]]:
    """The files after each of the four migrations, run one after the other on the ones in folder."""
    search = migration("20261203100000_start_menu_search")
    text = {name: (folder / name).read_text(encoding="utf-8") for name in FILES if name != "caramosSearch.js"}
    text["caramosSearch.js"] = search.MODULE.read_text(encoding="utf-8")
    steps = []

    def step() -> None:
        steps.append({name: content.encode() for name, content in text.items()})

    composing = migration("20261105120100_search_menu_while_composing")
    text["applet.js"], text["display.js"] = composing.patched(text["applet.js"], text["display.js"])
    step()
    file_search = migration("20261105120200_start_menu_file_search_without_freeze")
    text["applet.js"] = file_search.patched(text["applet.js"])
    step()
    icon_size = migration("20261111090000_start_menu_ctrl_scroll_icon_size")
    text["appsview.js"] = icon_size.patched(text["appsview.js"], text["applet.js"])
    step()
    text["applet.js"], text["utils.js"] = search.patched(text["applet.js"], text["utils.js"])
    step()
    return steps


class SpicePatchesMatchMigrationsTest(unittest.TestCase):
    def test_the_same_bytes_after_each_step(self) -> None:
        patches = spices.patch_files(SOURCE, UUID)[:4]
        with tempfile.TemporaryDirectory(prefix="caramos-spices-") as temporary:
            folder = Path(temporary)
            spices.unpack(SOURCE, UUID, folder)
            before = {name: (folder / "5.8" / name).read_bytes() for name in FILES}
            for patch, expected in zip(patches, by_migrations(folder / "5.8"), strict=True):
                spices.apply_patch(patch, folder)
                after = {name: (folder / "5.8" / name).read_bytes() for name in FILES}
                with self.subTest(patch=patch.name):
                    self.assertNotEqual(after, before)
                    for name in FILES:
                        self.assertEqual(after[name], expected[name], name)
                before = after

    def test_the_caramos_group_comes_first(self) -> None:
        """Patch 07 changes what 20261216100100 changes, also after the package's own patches 05 and 06."""
        patches = spices.patch_files(SOURCE, UUID)
        with tempfile.TemporaryDirectory(prefix="caramos-spices-") as temporary:
            folder = Path(temporary)
            spices.unpack(SOURCE, UUID, folder)
            files = [folder / "5.8" / name for name in ("applet.js", "categoriesview.js")]
            for patch in patches[:6]:
                spices.apply_patch(patch, folder)
            expected = migration("20261216100100_start_menu_caramos_first").patched(
                *(path.read_text(encoding="utf-8") for path in files)
            )
            self.assertIsNotNone(expected)
            patch = patches[6]  # what comes after it is of one series only (series/<name>/vendor/spices)
            before = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
            spices.apply_patch(patch, folder)
            after = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
        self.assertEqual([after[path].decode() for path in files], list(expected))
        self.assertEqual(sorted(path for path in after if after[path] != before.get(path)), sorted(files))


if __name__ == "__main__":
    unittest.main()
