"""The Start menu (Cinnamenu): Enter opens the first result of what is typed, also when Lotus still holds the last word.

The menu's own functions run in node, with a text box that does what Clutter's does (clutter-text.c, the same in Muffin
6.6 and 6.8): it takes the word in and says "text-changed" while the word still counts as held, and "cursor-changed"
comes only when the cursor has moved, which it has not when a held word goes into the box.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(PACKAGE_DIR / "tools"))  # last, so that no name of that folder hides one of these tests

import spices  # noqa: E402

SOURCE, MENU = PACKAGE_DIR / "vendor/spices", "Cinnamenu@json"
METHODS = ("_withPreedit", "_onSearchBoxChanged", "_searchBeforeEnter", "_onSearchTextChanged", "_endSearchMode")

HARNESS = """
const later = [];
const run = () => { while (later.length) later.shift()(); };
const Meta = {LaterType: {IDLE: 0}, later_add: (type, work) => { later.push(work); }};
const Mainloop = {
    idle_add: work => { later.push(work); return work; },
    source_remove: work => { later.splice(later.indexOf(work), 1); },
};
const Main = {inputMethod: {_preeditStr: ''}};
const box = {text: '', held: false, get_text() { return this.text; }, has_preedit() { return this.held; },
    get_cursor_position: () => -1};
const button = {has_focus: false};
const searched = [], opened = [];
class Menu {
    constructor() {
        this.searchActive = false;
        this.previousSearchPattern = '';
        this.display = {
            clearFocusedActors: () => { button.has_focus = false; },
            contextMenu: {isOpen: false},
            sidebar: {getButtons: () => []},
            categoriesView: {buttons: []},
            searchView: {searchEntryText: box, showAndConnectSecondaryIcon() {}, hideAndDisconnectSecondaryIcon() {},
                searchEntry: {set_text: () => { box.text = ''; }}},
            appsView: {getActiveButtons: () => [button], focusFirstItem: () => { button.has_focus = true; }},
        };
    }
    // The guards of the real one, and what it does last: the first result gets the focus a turn later.
    _doSearch(text, id) {
        if (!this.searchActive || id !== this.currentSearchId || text === this.previousSearchPattern) return;
        this.previousSearchPattern = text;
        searched.push(text);
        Meta.later_add(0, () => this.display.appsView.focusFirstItem());
    }
    setActiveCategory() {}
%(methods)s
}
const menu = new Menu();
menu.settings = {showCategories: true};
const handlers = {
    'text-changed': function() { return (%(text)s); }.call({applet: menu}),
    'cursor-changed': () => menu._onSearchTextChanged(),
};
const hold = word => {
    box.held = word.length > 0; Main.inputMethod._preeditStr = word; handlers['cursor-changed']();
};
const commit = word => {
    box.text += word; handlers['text-changed'](box); box.held = false; Main.inputMethod._preeditStr = '';
};
const steps = {
    hold, commit, run, type: text => { box.text += text; handlers['text-changed'](box); },
    erase: () => { box.text = box.text.slice(0, -1); handlers['text-changed'](box); },
    enter: () => {
        if (menu._searchBeforeEnter) menu._searchBeforeEnter();
        opened.push(button.has_focus ? searched[searched.length - 1] : null);
    },
};
for (const [step, ...words] of JSON.parse(require('fs').readFileSync(0, 'utf8'))) steps[step](...words);
console.log(JSON.stringify({searched, opened}));
"""


def method(text: str, name: str) -> str:
    found = re.findall(rf"^    {name}\(.*?^    }}$", text, re.M | re.S)
    return found[0] if found else ""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class EnterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-spices-") as temporary:
            folder = Path(temporary)
            spices.unpack(SOURCE, MENU, folder)
            for patch in spices.patch_files(SOURCE, MENU):
                spices.apply_patch(patch, folder)
            cls.applet = (folder / "5.8/applet.js").read_text("utf-8")
            display = (folder / "5.8/display.js").read_text("utf-8")
        handler = re.search(r"'text-changed',\n\s*(.*)\n", display)
        assert handler is not None
        cls.script = HARNESS % {"methods": "\n".join(method(cls.applet, name) for name in METHODS),
                                "text": handler.group(1)}

    def after(self, *steps: list[str]) -> dict[str, list]:
        done = subprocess.run(["node", "-e", self.script], input=json.dumps(steps), capture_output=True, text=True,
                              check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_enter_with_a_held_word(self) -> None:
        found = self.after(["type", "nguoi "], ["run"], ["hold", "dung"], ["run"], ["commit", "dung"], ["enter"], ["run"])
        self.assertEqual(found["opened"], ["nguoi dung"])
        self.assertNotIn("nguoi dungdung", found["searched"])

    def test_the_results_stay_when_the_held_word_goes_in(self) -> None:
        found = self.after(["hold", "may"], ["run"], ["commit", "may"], ["run"], ["enter"])
        self.assertEqual(found, {"searched": ["may"], "opened": ["may"]})

    def test_enter_faster_than_the_search(self) -> None:
        for steps in ((["type", "f"], ["run"], ["type", "irefox"], ["enter"]),
                      (["hold", "firefox"], ["commit", "firefox"], ["enter"]),
                      (["hold", "fire"], ["run"], ["commit", "firefox"], ["enter"])):
            with self.subTest(steps):
                self.assertEqual(self.after(*steps)["opened"], ["firefox"])

    def test_a_letter_typed_and_taken_back_at_once(self) -> None:
        found = self.after(["type", "abc"], ["run"], ["type", "d"], ["erase"], ["run"], ["enter"])
        self.assertEqual(found, {"searched": ["abc"], "opened": ["abc"]})

    def test_enter_calls_it(self) -> None:
        key = method(self.applet, "_onMenuKeyPress")
        self.assertLess(key.index("this._searchBeforeEnter();"), key.index("const appButtons ="))
        self.assertIn("KEY_Return || symbol === Clutter.KEY_KP_Enter) {\n            this._searchBeforeEnter();", key)


if __name__ == "__main__":
    unittest.main()
