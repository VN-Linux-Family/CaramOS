"""Migration 20261215100000_taskbar_apps_keep_their_room: with many apps open, the apps' island in the middle of the
Cinnamon taskbar keeps its width and moves left instead of being squeezed in the middle (ticket H-1269)."""

from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import cinnamon_patches
from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).parents[1]
migration = importlib.import_module("caramos_ota_update.migrations.20261215100000_taskbar_apps_keep_their_room.migration")

# Panel._calcBoxSizes of Cinnamon 6.6.9's js/ui/panel.js (the same in 6.6.4), inside a stand-in Panel object.
PANEL_JS = """const EDIT_MODE_MIN_BOX_SIZE = 25;
var Panel = {
    _calcBoxSizes: function(allocWidth, allocHeight, vertical) {
        let leftBoundary, rightBoundary = 0;
        let leftMinWidth       = 0;
        let leftNaturalWidth   = 0;
        let rightMinWidth      = 0;
        let rightNaturalWidth  = 0;
        let centerMinWidth     = 0;
        let centerNaturalWidth = 0;

        if (vertical)
        {
            [leftMinWidth, leftNaturalWidth]     = this._leftBox.get_preferred_height(-1);
            [centerMinWidth, centerNaturalWidth] = this._centerBox.get_preferred_height(-1);
            [rightMinWidth, rightNaturalWidth]   = this._rightBox.get_preferred_height(-1);
        } else {
            [leftMinWidth, leftNaturalWidth]     = this._leftBox.get_preferred_width(-1);
            [centerMinWidth, centerNaturalWidth] = this._centerBox.get_preferred_width(-1);
            [rightMinWidth, rightNaturalWidth]   = this._rightBox.get_preferred_width(-1);
        }

        let centerBoxOccupied = this._centerBox.get_n_children() > 0;

        /* If panel edit mode, pretend central box is occupied and give it at
         * least a minimum width so that things can be dropped into it.
           Note that this has to be combined with the box being given Clutter.ActorAlign.FILL */
        if (this._panelEditMode) {
            centerBoxOccupied  = true;
            centerMinWidth     = Math.max(centerMinWidth, EDIT_MODE_MIN_BOX_SIZE * global.ui_scale);
            centerNaturalWidth = Math.max(centerNaturalWidth, EDIT_MODE_MIN_BOX_SIZE * global.ui_scale);
        }

        let totalMinWidth             = leftMinWidth + centerMinWidth + rightMinWidth;
        let totalNaturalWidth         = leftNaturalWidth + centerNaturalWidth + rightNaturalWidth;

        let sideMinWidth              = Math.max(leftMinWidth, rightMinWidth);
        let sideNaturalWidth          = Math.max(leftNaturalWidth, rightNaturalWidth);
        let totalCenteredMinWidth     = centerMinWidth + 2 * sideMinWidth;
        let totalCenteredNaturalWidth = centerNaturalWidth + 2 * sideNaturalWidth;

        let leftWidth, rightWidth;

        if (centerBoxOccupied) {
            if (totalCenteredNaturalWidth < allocWidth) {
                /* center the central box and butt the left and right up to it. */
                leftWidth  = (allocWidth - centerNaturalWidth) / 2;
                rightWidth = leftWidth;
            } else if (totalCenteredMinWidth < allocWidth) {
                /* Center can be centered as without shrinking things too much.
                 * First give everything the minWidth they want, and then
                 * distribute the remaining space proportional to how much the
                 * regions want. */
                let totalRemaining = allocWidth - totalCenteredMinWidth;
                let totalWant      = totalCenteredNaturalWidth - totalCenteredMinWidth;

                leftWidth = sideMinWidth + (sideNaturalWidth - sideMinWidth) / totalWant * totalRemaining;
                rightWidth = leftWidth;
            } else if (totalMinWidth < allocWidth) {
                /* There is enough space for minWidth if we don't care about
                 * centering. Make center things as center as possible */
                if (leftMinWidth > rightMinWidth) {
                    leftWidth = leftMinWidth;

                    if (leftMinWidth + centerNaturalWidth + rightNaturalWidth < allocWidth) {
                        rightWidth = allocWidth - leftMinWidth - centerNaturalWidth;
                    } else {
                        let totalRemaining = allocWidth - totalMinWidth;
                        let totalWant      = centerNaturalWidth + rightNaturalWidth - (centerMinWidth + rightMinWidth);

                        rightWidth = rightMinWidth;
                        if (totalWant > 0)
                            rightWidth += (rightNaturalWidth - rightMinWidth) / totalWant * totalRemaining;
                    }
                } else {
                    rightWidth = rightMinWidth;

                    if (rightMinWidth + centerNaturalWidth + leftNaturalWidth < allocWidth) {
                        leftWidth = allocWidth - rightMinWidth - centerNaturalWidth;
                    } else {
                        let totalRemaining = allocWidth - totalMinWidth;
                        let totalWant      = centerNaturalWidth + leftNaturalWidth - (centerMinWidth + leftMinWidth);

                        leftWidth = leftMinWidth;
                        if (totalWant > 0)
                            leftWidth += (leftNaturalWidth - leftMinWidth) / totalWant * totalRemaining;
                    }
                }
            } else {
                /* Scale everything down according to their minWidth. */
                leftWidth  = leftMinWidth / totalMinWidth * allocWidth;
                rightWidth = rightMinWidth / totalMinWidth * allocWidth;
            }
        } else {  // center box not occupied
            if (totalNaturalWidth < allocWidth) {
                /* Everything's fine. Allocate as usual. */
                if (vertical) {
                    leftWidth  = Math.max(leftNaturalWidth, leftMinWidth);
                    rightWidth = Math.max(rightNaturalWidth, rightMinWidth);
                } else {
                    leftWidth  = leftNaturalWidth;
                    rightWidth = rightNaturalWidth;
                }
            } else if (totalMinWidth < allocWidth) {
                /* There is enough space for minWidth but not for naturalWidth.
                 * Allocate the minWidth and then divide the remaining space
                 * according to how much more they want. */
                let totalRemaining = allocWidth - totalMinWidth;
                let totalWant      = totalNaturalWidth - totalMinWidth;

                leftWidth  = leftMinWidth + ((leftNaturalWidth - leftMinWidth) / totalWant) * totalRemaining;
                rightWidth = rightMinWidth + ((rightNaturalWidth - rightMinWidth) / totalWant) * totalRemaining;
            } else {
                /* Scale everything down according to their minWidth. */
                leftWidth  = leftMinWidth / totalMinWidth * allocWidth;
                rightWidth = rightMinWidth / totalMinWidth * allocWidth;
            }
        }

        leftBoundary  = Math.round(leftWidth);
        rightBoundary = Math.round(allocWidth - rightWidth);

        if (!vertical && (this.actor.get_direction() === St.TextDirection.RTL)) {
            leftBoundary  = Math.round(allocWidth - leftWidth);
            rightBoundary = Math.round(rightWidth);
        }

        return [leftBoundary, rightBoundary];
    },
};
"""

# Runs _calcBoxSizes in node for each case [allocWidth, vertical, [leftMin, leftNat], [centerMin, centerNat],
# [rightMin, rightNat], centre occupied] and prints the [leftBoundary, rightBoundary] it gives.
NODE_HARNESS = """
const St = { TextDirection: { LTR: 1, RTL: 2 } };
const global = { ui_scale: 1 };
%s
const box = (min, nat, children) => ({ get_preferred_width: () => [min, nat], get_preferred_height: () => [min, nat],
                                       get_n_children: () => children });
const cases = JSON.parse(process.argv[process.argv.length - 1]);
console.log(JSON.stringify(cases.map(([alloc, vertical, left, center, right, occupied]) => {
    const panel = Object.assign(Object.create(Panel), { _panelEditMode: false,
        actor: { get_direction: () => St.TextDirection.LTR },
        _leftBox: box(...left, 1), _centerBox: box(...center, occupied ? 1 : 0), _rightBox: box(...right, 1) });
    return panel._calcBoxSizes(alloc, 40, vertical);
})));
"""

# The CaramOS panel on a 1280 px screen: the menu (44 px) on the left, the tray and clock on the right, the window
# list in the middle (48 px a button, each one can shrink to 1 px).
FEW_APPS = [1280, False, [44, 44], [5, 240], [321, 321], True]
H1269 = [1280, False, [44, 44], [11, 528], [478, 478], True]          # 11 apps, a long date and 7 tray icons
TOO_MANY = [1280, False, [44, 44], [18, 864], [482, 482], True]       # 18 apps: not even room beside the islands
BIG_LEFT = [1280, False, [478, 478], [11, 528], [44, 44], True]
VERTICAL = [800, True, [44, 44], [11, 528], [300, 300], True]
EMPTY_MIDDLE = [1280, False, [44, 528], [0, 0], [478, 478], False]  # Control Center, Taskbar: Left


def boundaries(source: str, cases: list[list]) -> list[list[int]]:
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node is unavailable")
    result = subprocess.run([node, "-", json.dumps(cases)], input=NODE_HARNESS % source, text=True, check=True,
                            capture_output=True)
    return json.loads(result.stdout)


class PatchTests(unittest.TestCase):
    def test_the_block_goes_before_the_centred_case(self) -> None:
        new = migration.patched(PANEL_JS)
        self.assertEqual(1, new.count(migration.START))
        self.assertLess(new.index(migration.END), new.index(migration.ANCHOR))
        self.assertEqual(PANEL_JS, new.replace(migration.BLOCK, ""))
        self.assertEqual(new, migration.patched(new))

    def test_lines_stay_readable(self) -> None:
        for line in migration.BLOCK.splitlines():
            self.assertLessEqual(len(line), 120, line)

    def test_other_cinnamon_code_stays(self) -> None:
        self.assertEqual("", migration.patched(PANEL_JS.replace(migration.ANCHOR, "            if (true) {\n")))
        self.assertEqual("", migration.patched(PANEL_JS + migration.ANCHOR))
        half = migration.patched(PANEL_JS).replace(migration.END, "", 1)
        self.assertEqual("", migration.patched(half))

    def test_valid_javascript(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        subprocess.run([node, "--check", "-"], input=migration.patched(PANEL_JS), text=True, check=True,
                       capture_output=True)


class LayoutTests(unittest.TestCase):
    def test_cinnamon_squeezed_the_middle(self) -> None:
        # The ticket's taskbar: the middle stays exactly centred, 324 px for 528 px of buttons, against the tray.
        self.assertEqual([[478, 802]], boundaries(PANEL_JS, [H1269]))

    def test_the_middle_keeps_its_width_a_gap_from_the_tray(self) -> None:
        self.assertEqual([[1280 - 478 - 8 - 528, 1280 - 478 - 8]], boundaries(migration.patched(PANEL_JS), [H1269]))

    def test_with_no_room_beside_the_islands_the_middle_takes_what_is_left(self) -> None:
        self.assertEqual([[44 + 8, 1280 - 482 - 8]], boundaries(migration.patched(PANEL_JS), [TOO_MANY]))

    def test_a_larger_left_side_works_the_same_way(self) -> None:
        self.assertEqual([[478 + 8, 478 + 8 + 528]], boundaries(migration.patched(PANEL_JS), [BIG_LEFT]))

    def test_the_rest_stays_as_cinnamon_does_it(self) -> None:
        # Few apps: still exactly in the middle. A vertical panel and an empty middle: Cinnamon's own sizes.
        cases = [FEW_APPS, VERTICAL, EMPTY_MIDDLE]
        self.assertEqual(boundaries(PANEL_JS, cases), boundaries(migration.patched(PANEL_JS), cases))
        self.assertEqual([520, 760], boundaries(migration.patched(PANEL_JS), [FEW_APPS])[0])

    def test_no_jump_where_the_middle_stops_being_centred(self) -> None:
        # Just wide enough to stay centred 8 px from the tray, then 1 px more: the middle moves by at most 1 px.
        fits = 1280 - 2 * (478 + 8)
        before, after = boundaries(migration.patched(PANEL_JS), [[1280, False, [44, 44], [11, fits], [478, 478], True],
                                                                  [1280, False, [44, 44], [11, fits + 1], [478, 478],
                                                                   True]])
        self.assertEqual([486, 794], before)
        self.assertEqual([485, 794], after)


class RestoreTests(unittest.TestCase):
    def panel(self, text: str = PANEL_JS) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "panel.js"
        path.write_text(text, encoding="utf-8")
        path.chmod(0o644)
        return path

    def test_restore(self) -> None:
        path = self.panel()
        with mock.patch.object(MigrationContext, "log"):
            migration.restore(MigrationContext(), path)
            migration.restore(MigrationContext(), path)
        self.assertEqual(migration.patched(PANEL_JS), path.read_text(encoding="utf-8"))
        self.assertEqual(0o644, path.stat().st_mode & 0o777)

    def test_dry_run(self) -> None:
        path = self.panel()
        with mock.patch.object(MigrationContext, "log"):
            migration.restore(MigrationContext(dry_run=True), path)
        self.assertEqual(PANEL_JS, path.read_text(encoding="utf-8"))

    def test_a_file_it_does_not_know_stays(self) -> None:
        path = self.panel("// another Cinnamon\n")
        logged: list[str] = []
        with mock.patch.object(MigrationContext, "log", side_effect=logged.append):
            migration.restore(MigrationContext(), path)
        self.assertEqual("// another Cinnamon\n", path.read_text(encoding="utf-8"))
        self.assertTrue(logged[0].startswith("warning:"), logged)

    def test_without_cinnamon(self) -> None:
        logged: list[str] = []
        with mock.patch.object(MigrationContext, "log", side_effect=logged.append):
            migration.restore(MigrationContext(), Path("/nonexistent/js/ui/panel.js"))
        self.assertIn("nothing to change", logged[0])

    def test_after_a_cinnamon_update(self) -> None:
        with mock.patch.object(cinnamon_patches, "restore_taskbar"), \
                mock.patch.object(cinnamon_patches, "restore_wallpaper_collection_name"), \
                mock.patch.object(migration, "restore") as restore:
            cinnamon_patches.restore(MigrationContext(), {migration_id()})
            restore.assert_called_once()
            restore.reset_mock()
            cinnamon_patches.restore(MigrationContext(), set())
            restore.assert_not_called()
        self.assertEqual(migration_id(), cinnamon_patches.TASKBAR_ROOM_MIGRATION)
        triggers = (ROOT / "debian/triggers").read_text(encoding="utf-8")
        self.assertIn(f"interest-noawait {migration.PANEL_JS.parent}\n", triggers)

    def test_manifest(self) -> None:
        manifest = json.loads((Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["cinnamon"], manifest["desktops"])
        self.assertEqual("anytime", manifest["unattended"])  # nothing on the screen changes before the next login
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))
        self.assertIn("đăng nhập sau", manifest["release_notes_vi"][-1])


def migration_id() -> str:
    return Path(migration.__file__).parent.name


if __name__ == "__main__":
    unittest.main()
