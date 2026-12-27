"""Ctrl+A in the search of a Start menu of Cinnamon, then another word with Lotus on: the new word takes the old one's place.

Lotus holds the word being typed; Clutter draws it in the box and leaves the selected text there until the word is
handed over, so the menus searched for the old and the new word together ("tepmay chieu", 27 December 2026). The Xfce
menus have ln_entry_replaces_selection for it."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_customize_packaging import APP

DESKTOP = Path(__file__).resolve().parents[2] / "caramos-desktop"
MENU = "Cinnamenu@json"

# A box that does what Clutter's does: a selection stays while a word is held.
BOX = """
const box = {text: 'tep', selected: true, held: '', has_preedit() { return this.held !== ''; },
             get_text() { return this.text; }, get_selection() { return this.selected ? this.text : ''; },
             delete_selection() { this.text = ''; this.selected = false; changed(); }};
let changed = () => {};
const seen = [];
"""


def node(script: str) -> str:
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout.strip()


@unittest.skipUnless(shutil.which("node"), "node is unavailable")
class ReplacedSelectionTests(unittest.TestCase):
    def test_the_menus_of_the_looks(self) -> None:
        for name in ("launcher.js", "launchpad.js", "winstart.js"):
            note = re.search(r"^    (_notePreedit\(text\) \{.*?^    \})$", (APP / name).read_text(encoding="utf-8"), re.M | re.S)
            script = BOX + """
const HINT = '', tr = text => text;
const menu = {_preedit: '', search: {clutter_text: box}, %s};
for (const word of ['m', 'ma', 'may']) { menu._notePreedit(word); seen.push(box.text + word); }
box.text = 'may'; menu._notePreedit(''); seen.push(box.text);          // handed over
box.selected = true; menu._notePreedit(''); seen.push(box.text);       // Ctrl+A alone takes nothing away
menu._notePreedit('x'); box.text = 'may'; box.selected = true;
menu._notePreedit('xi'); seen.push(box.text);                          // Ctrl+A while a word is held: neither
console.log(seen.join());""" % note[1]
            with self.subTest(name):
                self.assertEqual("m,ma,may,may,may,may", node(script))

    @unittest.skipUnless(DESKTOP.is_dir(), "the classic menu is in the source of caramos-desktop")
    def test_the_classic_menu(self) -> None:
        sys.path.append(str(DESKTOP / "tools"))
        self.addCleanup(sys.path.remove, str(DESKTOP / "tools"))
        import spices

        with tempfile.TemporaryDirectory(prefix="caramos-spices-") as temporary:
            folder = Path(temporary)
            spices.unpack(DESKTOP / "vendor/spices", MENU, folder)
            for patches in ("vendor/spices/patches", "series/resolute/vendor/spices/patches"):
                for patch in sorted((DESKTOP / patches / MENU).glob("*.patch")):
                    spices.apply_patch(patch, folder)
            display = (folder / "5.8/display.js").read_text(encoding="utf-8")
        handler = re.search(r"let composing = false;\n.*?'cursor-changed', (\(\) => \{.*?^        \})\);$", display, re.M | re.S)
        script = BOX + """
let composing = false;
const menu = {searchView: {searchEntryText: box}, applet: {_onSearchTextChanged: () => seen.push(box.text + box.held)}};
const moved = (function() { return %s; }).call(menu);
changed = moved;
for (const word of ['m', 'ma']) { box.held = word; moved(); }
console.log(seen[seen.length - 1], seen.includes('tepm'));
box.held = ''; box.text = 'ma'; moved(); box.selected = true; moved();
console.log(box.text);""" % handler[1]
        self.assertEqual("ma false\nma", node(script))


if __name__ == "__main__":
    unittest.main()
