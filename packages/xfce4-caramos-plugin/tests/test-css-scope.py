#!/usr/bin/env python3
"""Every CSS selector of the Control Center starts with a .caramos-cc class (after an optional `.dark`).

GTK applies a screen-wide style sheet to every widget of the process, and the Whisker menu lives in the panel's
process too. A selector without our class would restyle it. Also, the old `window.caramos-cc-plug` rule (the XEmbed
window of the Python program) must not come back.
"""

import re
import sys
import unittest
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
FILES = ("style.css", "reset.css", "panel.css")


def selectors(text):
    """Every selector of a style sheet, comments and at-rule preludes removed."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    found = []
    depth = 0
    start = 0
    for index, char in enumerate(text):
        if char == "{":
            if depth == 0:
                prelude = text[start:index].strip()
                if not prelude.startswith("@"):
                    found.extend(part.strip() for part in prelude.split(",") if part.strip())
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                start = index + 1
        elif char == ";" and depth == 0:
            start = index + 1
    return found


class CssScopeTests(unittest.TestCase):
    def test_every_selector_starts_with_a_caramos_cc_class(self):
        for name in FILES:
            text = (DATA / name).read_text(encoding="utf-8")
            found = selectors(text)
            self.assertTrue(found, name)
            for selector in found:
                compounds = re.split(r"\s*[\s>+~]\s*", selector)
                # The dark variant is `.dark .caramos-cc-...`: the dark class is only ever put on our own windows.
                if compounds[0] == ".dark" and len(compounds) > 1:
                    compounds = compounds[1:]
                # Or the Control Center's own box on the panel (its clock: the classic CaramOS one).
                if compounds[0] == "#caramos-control-center" and len(compounds) > 1:
                    compounds = compounds[1:]
                self.assertRegex(compounds[0], r"\.caramos-cc(?![\w-])|\.caramos-cc-[\w-]+", f"{name}: {selector}")

    def test_the_xembed_plug_rule_is_gone(self):
        for name in FILES:
            self.assertNotIn("caramos-cc-plug", (DATA / name).read_text(encoding="utf-8"), name)

    def test_the_tahoe_layout_is_a_feature(self):
        """CaramOS Looks shows "Kính kiểu macOS" on Xfce as glass blocks once the plugin has the Tahoe layout: its
        gtk.css styles .caramos-cc-tahoe, and the features file says the plugin draws it."""
        self.assertIn("cc-tahoe", (DATA / "features").read_text(encoding="utf-8").split())
        popup = (DATA.parent / "src" / "control-center" / "cc-popup.c").read_text(encoding="utf-8")
        self.assertIn('cc_set_class (GTK_WIDGET (popup), "caramos-cc-tahoe", layout == LAYOUT_TAHOE);', popup)


if __name__ == "__main__":
    sys.exit(unittest.main())
