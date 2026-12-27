"""The chosen tab of System Settings (Display, Backgrounds) can be read in the light theme of the CaramOS look.

GTK 3's rule for a pressed button writes white on green. The rule for the tabs takes the green away, and until 1.7.0.2 it
left the white: the name of the chosen tab was white on white."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

THEMES = Path(__file__).parents[1] / "usr/share/themes"
TAB = "stackswitcher > button:not(.suggested-action):not(.destructive-action).text-button:checked"
# css file of a session: the colour of its text on a plain window
TEXT = {"caramos-light/gtk-3.0/gtk.css": "rgba(0, 0, 0, 0.87)", "caramos-light/gtk-4.0/gtk.css": "rgba(0, 0, 0, 0.87)",
        "caramos-dark/gtk-3.0/gtk.css": "white", "caramos-dark/gtk-4.0/gtk.css": "white"}


def declarations(css: str, selector: str) -> dict[str, str]:
    """What the last rule with exactly this selector in its list says."""
    found: dict[str, str] = {}
    for selectors, body in re.findall(r"([^{}]*)\{([^{}]*)\}", css):
        if selector in [s.strip() for s in selectors.split(",\n")] + [s.strip() for s in selectors.split(", ")]:
            found = dict(line.strip().split(": ", 1) for line in body.split(";") if ": " in line)
    return found


class ChosenTabTests(unittest.TestCase):
    def test_the_chosen_tab_has_the_text_colour_of_the_window(self) -> None:
        for name, colour in TEXT.items():
            with self.subTest(name):
                css = (THEMES / name).read_text(encoding="utf-8")
                tab = declarations(css, TAB)
                self.assertEqual("transparent", tab.get("background-color"))
                self.assertEqual(colour, tab.get("color", declarations(css, "button:checked").get("color")))


if __name__ == "__main__":
    unittest.main()
