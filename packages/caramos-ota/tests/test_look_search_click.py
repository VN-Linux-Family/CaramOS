"""CaramOS Looks on Cinnamon: a click on a search result in the Start menu starts it, also while files are found.

The files of the home folder come into a search one folder at a time (homesearch.js), while the apps are on the screen
already. Drawing all of it again for each lost the tile under the pointer between the press and the release of the
button: the click started nothing, the choice made with the arrows went back to the first app (1.6.0 and 1.6.0.1, all
three menus, VM 24/12). Only the files are drawn again, as on Xfce (caramos-looks 79082c6, tests/test_search_files.py)."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_customize_packaging import APP

RUN = r"""
const fs = require('fs');
let idles = [], n = 0;
class Widget {
    constructor(p = {}) { this.kids = []; this.marks = new Set(); this.id = ++n; Object.assign(this, p); }
    add(k) { this.kids.push(k); k.up = this; }
    add_child(k) { this.add(k); }
    add_actor(k) { this.add(k); }
    set_child(k) { this.add(k); }
    get_children() { return this.kids.slice(); }
    destroy() { if (this.gone) throw new Error('destroyed twice'); this.gone = true; this.destroy_all_children();
                if (this.up) this.up.kids = this.up.kids.filter(k => k !== this); }
    destroy_all_children() { this.kids.slice().forEach(k => k.destroy()); }
    live() { if (this.gone) throw new Error('used after destroy'); }
    add_style_pseudo_class(c) { this.live(); this.marks.add(c); }
    remove_style_pseudo_class(c) { this.live(); this.marks.delete(c); }
    get_vscroll_bar() { return null; }
    get_preferred_width() { return [0, 0]; }
    connect() {} ease() {} set_position() {} set_width() {} set_policy() {} ensure_style() {} hide() {} show() {}
    get clutter_text() { return {set_line_alignment: () => {}}; }
}
const any = () => new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => 1 : any(),
                                              apply: () => any(), construct: () => ({})});
const GLib = {PRIORITY_DEFAULT: 0, SOURCE_REMOVE: false, SOURCE_CONTINUE: true, get_language_names: () => ['vi'],
              idle_add: (p, fn) => { idles.push([++n, fn]); return n; },
              source_remove: id => { idles = idles.filter(i => i[0] !== id); },
              build_filenamev: a => a.join('/'), get_user_config_dir: () => '/none', get_home_dir: () => '/none',
              file_get_contents: () => { throw new Error('no file'); }};
const St = new Proxy({}, {get: (t, k) => /^(Widget|Button|BoxLayout|Bin|Label|Icon|ScrollView)$/.test(k) ? Widget : any()});
const gi = new Proxy({GLib, St, Clutter: new Proxy({Actor: Widget}, {get: (t, k) => t[k] || any()})}, {get: (t, k) => t[k] || any()});
const item = (name, uri) => ({get_name: () => name, get_id: () => name, get_app_info: () => null, uri,
                              caramosFile: !!uri, create_icon_texture: () => new Widget(), activate: () => {}});
const apps = Array.from({length: 60}, (x, i) => item('app ' + i));
const homesearch = require(process.argv[2]);
const search = {fold: s => s, entryFor: app => ({app}), rank: (q, all) => (q === 'none' ? [] : all).map(entry => ({entry, score: 9})),
                appCenterApps: () => [], appCenterTitle: () => '', WEAK_APP: 0, STRONG_SUGGESTION: 1};
const need = name => name.endsWith('homesearch') ? {...homesearch, recentItems: () => []}
    : name.endsWith('caramosSearch') ? search : any();
const [file, , name] = process.argv.slice(1);
const Menu = new Function('imports', 'require', 'global', fs.readFileSync(file, 'utf8') + `\nreturn ${name};`)(
    {gi, ui: any(), misc: any(), byteArray: any()}, need, any());
const m = Object.create(Menu.prototype);
Object.defineProperty(m, 'isOpen', {value: true});
let text = 'app';
Object.assign(m, {view: 'home', _preedit: '', search: {get_text: () => text}, rows: [], _fit: [], selected: -1, cols: 5,
                  body: new Widget(), scroll: new Widget(), _files: {search: () => {}, found: []}, _recentFiles: [],
                  pool: apps.map(app => ({app, name: app.get_name(), settings: false, hay: ''})), allApps: apps, root: [],
                  pages: new Widget(), dots: new Widget(), mon: {width: 1280, height: 800}, gridX: 0, gridY: 0, page: 0,
                  _fitLabels: () => {}, _closeFlyout: () => {}});
const tiles = () => m.items || m.rows;
const names = () => (m.items ? m.shown : tiles()).map(t => t.uri || t._uri || (t._app && t._app.uri) || 'app');
const picked = () => tiles().map((t, i) => t.marks.has('selected') ? i : -1).filter(i => i >= 0);
const found = (...uris) => { m._files.found = uris.map(u => item(u, u)); m._drawFiles(); };
const settle = () => { while (idles.length) { const [id, fn] = idles[0]; if (!fn()) idles = idles.filter(i => i[0] !== id); } };
const out = {};
m._onSearch();
const count = file.endsWith('winstart.js') ? 10 : 60;      // the Windows 11 Start shows ten apps
const first = tiles()[0], second = tiles()[1];
m._select(1);
found('a');                                                // before the last rows of apps are there
settle();
out.apps = tiles().length === count + 1 && tiles()[0] === first && !first.gone && !second.gone;
out.last = names().slice(count - 1);
out.choice = picked();
found('b', 'a');
out.more = names().slice(count - 1);
m._select(count + 1);                                      // the file "a"
found('c', 'b', 'a');
out.file = picked().map(i => names()[i]);
found('c', 'b');
out.lost = picked();                                       // no longer among those shown: the first
text = 'none'; m._files.found = []; m._onSearch();
out.none = [tiles().length, picked()];
found('z');
out.only = [names(), picked()];
text = ''; m._home = () => { m.view = 'home'; }; m._onSearch();
console.log(JSON.stringify(out));
"""

MENUS = (("launcher.js", "Launcher"), ("winstart.js", "WinStart"), ("launchpad.js", "Launchpad"))


class SearchFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.node = shutil.which("node")
        if not self.node:
            self.skipTest("node is unavailable")

    def test_only_the_files_are_drawn_again(self) -> None:
        for file, name in MENUS:
            with self.subTest(file):
                r = subprocess.run([self.node, "-e", RUN, str(APP / file), str(APP / "homesearch.js"), name],
                                   capture_output=True, text=True, check=False)
                self.assertEqual(0, r.returncode, r.stderr)
                self.assertEqual({"apps": True, "last": ["app", "a"], "choice": [1], "more": ["app", "b", "a"],
                                  "file": ["a"], "lost": [0], "none": [0, []], "only": [["z"], [0]]},
                                 json.loads(r.stdout))

    def test_the_menu_is_told_only_when_the_files_shown_change(self) -> None:
        js = (APP / "homesearch.js").read_text(encoding="utf-8")
        self.assertIn("if (!sameFiles(before, this.found)) this._onFound(this.found);", js)
        check = """const h = require(process.argv[1]), f = (...u) => u.map(uri => ({uri}));
console.log(JSON.stringify([h.sameFiles(f(), f()), h.sameFiles(f('a', 'b'), f('a', 'b')), h.sameFiles(f('a'), f('a', 'b')),
                            h.sameFiles(f('a', 'b'), f('b', 'a'))]));"""
        r = subprocess.run([self.node, "-e", check, str(APP / "homesearch.js")], capture_output=True, text=True,
                           check=False)
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertEqual([True, True, False, False], json.loads(r.stdout))
        for name, _ in MENUS:
            menu = (APP / name).read_text(encoding="utf-8")
            call = menu[menu.index("new homesearch.HomeSearch("):]
            self.assertIn("this._drawFiles();", call[:call.index("});")], name)


if __name__ == "__main__":
    unittest.main()
