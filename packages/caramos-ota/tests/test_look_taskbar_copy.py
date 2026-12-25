"""CaramOS Looks on Cinnamon: an account's copy of the taskbar, made from the taskbar on the computer (apply.gwl_copy).

caramos-settings-cinnamon changes the icons' line of that taskbar, and a computer can have the line of either version:
its packages come one after another, and a computer of 1.x has the line that a migration wrote."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import vendored

LINES = {
    "today's, in logical pixels": "this.iconSize = this.state.isHorizontal ? 32 : iconSize;",
    "of 1.x, 1.7.0 and 1.7.0.1": "this.iconSize = this.state.isHorizontal ? 32 * global.ui_scale : iconSize;",
}
HEIGHT = "this.actor.height = 40 * global.ui_scale;"


class TaskbarCopyTests(unittest.TestCase):
    def test_the_icons_follow_the_bar_whichever_line_the_computer_has(self) -> None:
        apply = vendored("apply")
        for name, line in LINES.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                system, user = Path(folder, "system"), Path(folder, "user")
                system.mkdir()
                (system / "appGroup.js").write_text(f"{line}\n{HEIGHT}\n", encoding="utf-8")
                with mock.patch.multiple(apply, GWL_SYS=system, GWL_USER=user):
                    apply.gwl_copy(True)
                first, height = (user / "appGroup.js").read_text(encoding="utf-8").splitlines()
                self.assertEqual("this.iconSize = iconSize;", first)
                self.assertNotEqual(HEIGHT, height)


if __name__ == "__main__":
    unittest.main()
