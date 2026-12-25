"""CaramOS Looks on Cinnamon: an account that types with IBus sees on its bar which engine is on. The bars of the looks
have no keyboard applet, because Lotus shows its V in the tray itself."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import vendored

BAR = ["panel1:left:0:Cinnamenu@json:0", "panel1:right:0:systray@cinnamon.org:2", "panel1:right:1:calendar@cinnamon.org:7"]


class IbusSignTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine, self.apply = vendored("engine"), vendored("apply")
        folder = tempfile.TemporaryDirectory(prefix="caramos-look-ibus-")
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / ".config/caramos").mkdir(parents=True)
        self.enterContext(mock.patch.object(self.engine, "HOME", self.home))

    def ibus(self, sources: str) -> bool:
        with mock.patch.object(self.apply, "run", return_value=sources):
            return self.engine.types_with_ibus()

    def test_who_types_with_ibus(self) -> None:
        engines, layout = "[('xkb', 'us'), ('ibus', 'Unikey')]", "[('xkb', 'us')]"
        self.assertFalse(self.ibus(engines), "Lotus took over; the old list stays in the settings")
        word = self.home / ".config/caramos/input-method"
        word.write_text("caramos\n")
        self.assertFalse(self.ibus(engines))
        word.write_text("own\n")
        self.assertTrue(self.ibus(engines))
        self.assertFalse(self.ibus(layout), "own, but Fcitx with an engine of its own")
        word.unlink()
        (self.home / ".xinputrc").write_text("# im-config(8) generated on ...\nrun_im ibus\n")
        self.assertTrue(self.ibus(engines))

    def test_the_sign_stands_beside_the_tray(self) -> None:
        self.assertEqual(
            ["panel1:left:0:Cinnamenu@json:0", "panel1:right:0:systray@cinnamon.org:2",
             "panel1:right:1:keyboard@cinnamon.org:26", "panel1:right:2:calendar@cinnamon.org:7"],
            self.engine.with_keyboard(BAR))
        self.assertNotIn(self.engine.KEYBOARD[1], [number for _, number in self.engine.ITEMS.values()])


if __name__ == "__main__":
    unittest.main()
