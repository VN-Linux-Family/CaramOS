"""Where CaramOS Looks and the Control Center name a program of Linux Mint 22 that Mint 27 has another one for."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

SHARE = Path(__file__).resolve().parents[1] / "usr/share/caramos-ota"
CALENDARS = ["org.gnome.Calendar.desktop", "org.x.clockenstein.Calendar.desktop"]


def constant(name: str) -> tuple[str, ...]:
    tree = ast.parse((SHARE / "customize/engine.py").read_text(encoding="utf-8"))
    return next(ast.literal_eval(node.value) for node in tree.body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == name)


class ProgramsOfMint27Tests(unittest.TestCase):
    def test_the_pins_of_the_launcher(self) -> None:
        """The first one that the computer has is pinned: on Mint 22 the pins are what they were."""
        pins = [pin.split("|") for pin in constant("LAUNCHER_PINS")]
        self.assertIn(CALENDARS, pins)
        [screenshot] = [pin for pin in pins if "org.gnome.Screenshot.desktop" in pin]
        self.assertEqual((screenshot[0], screenshot[-1]), ("org.gnome.Screenshot.desktop", "cinnamon-screenshot.desktop"))

    def test_the_pins_of_windows_11(self) -> None:
        text = (SHARE / "customize/winstart.js").read_text(encoding="utf-8")
        pins = re.findall(r"'([^']+\.desktop)'", text.partition("const PINS = [")[2].partition("];")[0])
        self.assertEqual([pin.split("|")[0] for pin in constant("WIN11_PINS")], pins)
        self.assertEqual(pins[pins.index(CALENDARS[0]):][:2], CALENDARS)

    def test_the_screenshot_of_the_control_center(self) -> None:
        text = (SHARE / "applets/caramos-control-center@caramos/applet.js").read_text(encoding="utf-8")
        line = re.sub(r"\s+", " ", text.partition("        screenshot: ")[2].partition(",\n")[0])
        self.assertEqual(line, "commandExists('flameshot') ? 'flameshot gui' : commandExists('gnome-screenshot') ? "
                               "'gnome-screenshot -i' : 'cinnamon-screenshot --interactive'")


if __name__ == "__main__":
    unittest.main()
