"""CaramOS Looks on Cinnamon: a click on a file in the Start menu opens it, also while the search still runs.

The menu drew the files' part again each time the walk of the home folder found new ones, also between the press and
the release of the mouse button on a file: that click was lost (1.7.0~test14, after caramos-looks 79082c6). The walk now
waits until the button is up before it tells the menu (homesearch.js), and a group of the left column opened during a
search shows its apps alone (launcher.js). caramos-looks 12cd28c (PR 393), tests/test_search_files.py."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_customize_packaging import APP
from test_look_search_click import RUN

WALK = r"""
// The home folder's walk with a fake Gio: one folder of files a turn, told to the menu as homesearch.js does.
const fs = require('fs');
let timers = [], n = 0, pressed = false;
const turns = [];
const GLib = {PRIORITY_DEFAULT: 0, PRIORITY_LOW: 300, SOURCE_REMOVE: false, SOURCE_CONTINUE: true, get_home_dir: () => '/h',
              timeout_add: (p, ms, fn) => { timers.push([++n, fn]); return n; },
              source_remove: id => { timers = timers.filter(t => t[0] !== id); }};
const DIR = 2, tree = {'/h': [['d1', DIR, 0], ['d2', DIR, 0], ['ap one', 1, 10]], '/h/d1': [['ap two', 1, 20]], '/h/d2': [['x', 1, 30]]};
const file = path => ({
    get_uri: () => path, get_child: name => file(path + '/' + name),
    query_info_async: (a, f, p, c, cb) => turns.push(() => cb(file(path), null)),
    query_info_finish: () => ({get_attribute_uint32: () => 1}),
    enumerate_children_async(a, f, p, c, cb) { turns.push(() => cb(this, null)); },
    enumerate_children_finish: () => {
        let left = tree[path].map(([name, type, when]) => ({
            get_display_name: () => name, get_name: () => name, get_is_hidden: () => false, get_is_backup: () => false,
            get_file_type: () => type, get_attribute_uint32: () => 1, get_attribute_string: () => 'text/plain',
            get_modification_date_time: () => ({to_unix: () => when})}));
        return {next_files_async(b, p, c, cb) { turns.push(() => cb(this, null)); },
                next_files_finish: () => { const now = left; left = []; return now; }, close_async: () => {}};
    }});
class Cancellable { cancel() { this.off = true; } is_cancelled() { return !!this.off; } }
const Gio = {Cancellable, File: {new_for_path: file}, FileQueryInfoFlags: {}, FileType: {DIRECTORY: DIR}};
const imports = {gi: {Gio, GLib, St: {}, Clutter: {ModifierType: {BUTTON1_MASK: 256}}}, misc: {util: {}}};
const module = {};
new Function('imports', 'require', 'module', 'global', fs.readFileSync(process.argv[1], 'utf8'))(
    imports, () => ({fold: s => s}), module, {get_pointer: () => [0, 0, pressed ? 256 : 0]});
const tick = () => timers.slice().forEach(([id, fn]) => { if (!fn()) timers = timers.filter(t => t[0] !== id); });
const run = () => { while (turns.length) turns.shift()(); };
const told = [], search = new module.exports.HomeSearch(items => told.push(items.map(i => i.get_name())));
const out = {};
search.search('ap'); tick(); run();
out.quiet = told.splice(0);         // the folder d2 has nothing that matches: not told again
search.stop(); pressed = true;
search.search('ap'); tick(); run(); tick(); tick();
out.held = told.splice(0);          // the button is down on a file
pressed = false; tick();
out.released = told.splice(0);      // the release may still be on its way to the button
tick();
out.after = told.splice(0);
tick();
out.once = [told.splice(0), timers.length];
search.stop(); pressed = true;
search.search('ap'); tick(); run(); search.stop(); pressed = false; tick(); tick();
out.closed = [told.splice(0), timers.length];
console.log(JSON.stringify(out));
"""


class SearchWaitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.node = shutil.which("node")
        if not self.node:
            self.skipTest("node is unavailable")

    def test_the_files_wait_for_the_mouse_button(self) -> None:
        """What comes while the button is down is shown after the release, once, and not at all when the click closed
        the menu."""
        r = subprocess.run([self.node, "-e", WALK, str(APP / "homesearch.js")], capture_output=True, text=True,
                           check=False)
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertEqual({"quiet": [["ap one"], ["ap two", "ap one"]], "held": [], "released": [],
                          "after": [["ap two", "ap one"]], "once": [[], 0], "closed": [[], 0]}, json.loads(r.stdout))

    def test_a_group_opened_while_searching_shows_its_apps_alone(self) -> None:
        r = subprocess.run([self.node, "-e", RUN, str(APP / "launcher.js"), str(APP / "homesearch.js"), "Launcher",
                            "group"], capture_output=True, text=True, check=False)
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertEqual([3, [0, 0, 0], 1], json.loads(r.stdout)["group"])


if __name__ == "__main__":
    unittest.main()
