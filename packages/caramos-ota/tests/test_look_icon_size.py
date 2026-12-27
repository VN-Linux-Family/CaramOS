"""CaramOS Looks on Cinnamon: Ctrl and the mouse wheel, or Ctrl and + or -, make the icons of its Start menus bigger or
smaller (iconsize.js in launcher.js, winstart.js and launchpad.js).

The classic Start Menu has had this since 1.3.8; the menus CaramOS Looks draws did not, and they are the ones of every
look since 1.6.0."""

from __future__ import annotations

import re
import shutil
import unittest

from test_customize_packaging import APP
from test_look_1701 import node
from test_look_search_click import MENUS, RUN

PURE = r"""
const {sizeAt, step, cells, parse, GRID, LIST} = require(process.argv[1]), out = {};
const walk = (usual, by, range) => { let level = 0; const seen = []; for (let i = 0; i < 30; i++) {
    const next = step(usual, level, by, range); if (next === level) break; level = next; seen.push(sizeAt(usual, level, range)); }
    return [seen, level]; };
out.up = walk(48, 1, GRID); out.down = walk(48, -1, GRID); out.list = [walk(24, 1, LIST)[0].pop(), walk(24, -1, LIST)[0].pop()];
// kept from a look with small icons: the first notch down is seen at once where the size is already the biggest
out.kept = [sizeAt(96, 14, GRID), sizeAt(96, step(96, 14, -1, GRID), GRID)];
out.usual = [sizeAt(48, 0, GRID), sizeAt(0, 5, LIST), sizeAt(20, 0, GRID), sizeAt(150, 3, GRID)];
out.launcher = [24, 48, 64, 88, 128].map(size => cells(585, 5, 48, size, 44, 88));
out.winstart = [24, 32, 48, 64, 128].map(size => cells(576, 6, 32, size, 44, 88));
out.double = cells(1170, 5, 96, 256, 88, 176);                        // 200 %: as at 100 %
out.parse = ['3\n', '-2', '', 'x', '999', '1.5'].map(parse);
console.log(JSON.stringify(out));
"""

ZOOM = r"""
let timers = [], n = 0, files = {}, wayland = false;
const Clutter = {ModifierType: {CONTROL_MASK: 4}, ScrollDirection: {UP: 0, DOWN: 1, SMOOTH: 4}, ScrollSource: {FINGER: 2},
                 KEY_plus: '+', KEY_equal: '=', KEY_KP_Add: 'k+', KEY_minus: '-', KEY_KP_Subtract: 'k-', KEY_0: '0', KEY_KP_0: 'k0'};
const GLib = {PRIORITY_DEFAULT: 0, SOURCE_REMOVE: false, build_filenamev: a => a.join('/'), get_user_config_dir: () => '/c',
    path_get_dirname: p => p, mkdir_with_parents: () => {}, unlink: p => { delete files[p]; },
    file_set_contents: (p, text) => { files[p] = text; },
    file_get_contents: p => { if (!(p in files)) throw new Error('no file'); return [true, files[p]]; },
    timeout_add: (p, ms, f) => { timers.push([++n, ms, f]); return n; },
    source_remove: id => { timers = timers.filter(t => t[0] !== id); }};
const module = {};
new Function('imports', 'module', 'global', require('fs').readFileSync(process.argv[1], 'utf8'))(
    {gi: {Clutter, GLib, Meta: {is_wayland_compositor: () => wayland}}, byteArray: {toString: b => b}}, module, {logError: e => { throw e; }});
const run = most => { const now = timers.filter(t => t[1] <= most); timers = timers.filter(t => t[1] > most); now.forEach(t => t[2]()); };
let drawn = 0, time = 0;
const make = () => new module.exports.Zoom(() => [48, [24, 128]], () => { drawn++; });
const turn = (direction, delta = 0, state = 4, source = 0) => ({get_state: () => state, get_scroll_direction: () => direction,
    get_scroll_delta: () => [0, delta], get_time: () => time, get_scroll_source: () => source});
const key = (sym, state = 4) => ({get_state: () => state, get_key_symbol: () => sym});
const notch = (z, up) => { time += 100; return [z.onScroll(turn(4, up ? -1 : 1)), z.onScroll(turn(up ? 0 : 1))]; };
const out = {};
let z = make(); z.read();
out.x11 = [notch(z, true), notch(z, true), z.level]; run(16); out.drawnOnce = drawn;
out.before = {...files}; run(400); out.file = {...files};
out.next = (() => { const other = make(); return [other.read(), other.level, other.read()]; })();
out.plain = [z.onScroll(turn(0, 0, 0)), z.onKey(key('+', 0)), z.onKey(key('a')), z.level];
z = make(); for (let i = 0; i < 9; i++) { time += 10; z.onScroll(turn(4, -0.25)); } out.touchpad = z.level;
z = make(); for (let i = 0; i < 3; i++) { time += 5; z.onScroll(turn(1)); } out.oldMouse = z.level;
wayland = true; timers = [];
z = make(); z.onScroll(turn(0)); z.onScroll(turn(4, -10)); out.waylandWheel = z.level;
z = make(); for (let i = 0; i < 9; i++) z.onScroll(turn(4, -0.25, 4, 2)); out.waylandTouchpad = z.level; timers = [];
z = make(); z.read(); z.onKey(key('=')); z.onKey(key('k+')); z.onKey(key('-')); out.keys = z.level;
drawn = 0; z.rest(); out.closed = [drawn, files['/c/caramos/menu-icon-size'], timers.length > 0];
z.onKey(key('0')); z.rest(); out.usual = {...files};
console.log(JSON.stringify(out));
"""

# The fakes of the search's tests, with what a change of the size asks of them.
MENU = RUN[:RUN.index("const tiles = ()")].replace("set_width() {}", "set_width() {} set_size(w, h) { this.size = [w, h]; } "
    "set_icon_size(n) { this.icon = n; } set_style(s) { this.style = s; } remove_transition() {} add_style_class_name() {} "
    "get_allocation_box() { return {y1: 0}; } set_child_at_index(k, i) { this.kids = this.kids.filter(o => o !== k); "
    "this.kids.splice(i, 0, k); }").replace(": any();\nconst [file", """
    : name.endsWith('iconsize') ? {...require(require('path').join(require('path').dirname(process.argv[1]), 'iconsize.js')),
                                   keepPlace: (s, f) => f(), resize: (i, n) => i.set_icon_size(n), loosen: () => {}}
    : any();\nconst [file""") + r"""
const iconsize = need('./iconsize');
let level = 0;
m._zoom = {size: (usual, range) => iconsize.sizeAt(usual, level, range), onKey: () => false};
const rowsOf = grid => grid.kids.map(row => row.kids.length);
const settle = () => { while (idles.length) { const [id, fn] = idles[0]; if (!fn()) idles = idles.filter(i => i[0] !== id); } };
const out = {};
"""

LAUNCHER = MENU.replace("any());\nconst m =", "{ui_scale: 1});\nconst m =") + r"""
Object.assign(m, {o: {columns: 5, 'icon-size': null, groups: 'flat'}, list: false, _content: 585, panel: {height: 400}, actor: {},
                  _closePinMenu: () => {}, _fitHeight: h => { out.least = h; }});
m._measure(); m._clear = () => {};
const title = new Widget({text: 'Tệp'});
m._gridSoon(apps.slice(0, 43)); const run = m._runs[0];
out.first = [m.cols, m.icon, run.grids.map(rowsOf)];
level = 6; m._resize();                                              // while rows wait to be built
settle(); m.body.add(title); m._grid(apps.slice(50));
out.big = [m.cols, m.icon, run.grids.map(rowsOf)];
const kept = m.rows.slice();
level = -8; m._resize();
out.small = [m.cols, m.icon, run.grids.map(rowsOf)];
out.same = m.rows.length === 53 && m.rows.every((t, i) => t === kept[i] && !t.gone && t.size[0] === m.cellW && t._icon.icon === m.icon);
out.order = run.grids.every((g, i) => m.body.kids[i] === g) && m.body.kids[run.grids.length] === title;
const seen = [].concat(...run.grids.map(g => [].concat(...g.kids.map(r => r.kids))));
out.inOrder = seen.every((t, i) => t === m.rows[i]);
console.log(JSON.stringify(out));
"""

WINSTART = MENU.replace("any());\nconst m =", "{ui_scale: 1});\nconst m =") + r"""
Object.assign(m, {pins: new Widget(), panel: {height: 720}, _fitHeight: () => {}});
m._measure(); apps.slice(0, 18).forEach(app => m._tile(app)); m._deal();
out.first = [m.pinIcon, rowsOf(m.pins)];
const kept = m.rows.slice();
level = 20; m._resize(); out.big = [m.pinIcon, rowsOf(m.pins)];
level = 0; m._resize(); out.back = [m.pinIcon, rowsOf(m.pins)];
out.same = m.rows.every((t, i) => t === kept[i] && !t.gone);
m.view = 'all'; m.rows = [m._row(new Widget(), 'x', () => {})]; level = 5; m._resize(); out.line = m.rows[0]._icon.icon;
console.log(JSON.stringify(out));
"""

LAUNCHPAD = MENU.replace("any());\nconst m =", "{ui_scale: 1});\nconst m =") + r"""
Object.assign(m, {mon: {x: 0, y: 0, width: 1920, height: 1080}, shown: apps, folder: null, none: null, _closeMenu: () => {}});
m._measure(); m._build();
const pages = () => m.pages.kids.map(p => p.kids.length);
out.first = [m.iconSize, m.cols, m.perPage, pages(), m.page];
const kept = m.items.slice();
m.page = 1;                                                           // the 36th app is the first one seen
level = 20; m._resize(); out.big = [m.iconSize, m.cols, m.perPage, pages(), m.page];
out.seen = Math.floor(35 / m.perPage) === m.page;
level = -20; m._resize(); out.small = [m.iconSize, m.perPage >= 35, pages(), m.page];
out.same = m.items.every((t, i) => t === kept[i] && !t.gone);
console.log(JSON.stringify(out));
"""


class TileTests(unittest.TestCase):
    def test_the_icons_of_a_row_stand_at_one_height(self) -> None:
        """A name takes one line or two: the tile begins at the top of its cell, so the icon does not move with it."""
        source = (APP / "winstart.js").read_text(encoding="utf-8")
        tile = source[source.index("    _tile(app) {"):]
        self.assertRegex(tile[:tile.index("const box")], r"y_align: St\.Align\.START")


@unittest.skipUnless(shutil.which("node"), "node is unavailable")
class IconSizeTests(unittest.TestCase):
    def test_sizes_and_columns(self) -> None:
        out = node(PURE, str(APP / "iconsize.js"))
        up, down = out["up"][0], out["down"][0]
        self.assertEqual((128, 24), (up[-1], down[-1]))
        self.assertEqual([sorted(set(up)), sorted(set(down), reverse=True)], [up, down])   # every notch is seen
        self.assertEqual(53, up[0])
        self.assertEqual([64, 16], out["list"])
        self.assertEqual(128, out["kept"][0])
        self.assertLess(out["kept"][1], 128)
        self.assertEqual([48, 0, 20, 150], out["usual"])
        self.assertEqual([6, 5, 5, 4, 3], out["launcher"])
        self.assertEqual([6, 6, 6, 5, 3], out["winstart"])
        self.assertEqual(3, out["double"])
        self.assertEqual([3, -2, 0, 0, 20, 0], out["parse"])

    def test_wheel_touchpad_and_keys(self) -> None:
        out = node(ZOOM, str(APP / "iconsize.js"))
        self.assertEqual([[True, True], [True, True], 2], out["x11"])       # two notches, though each is told twice
        self.assertEqual(1, out["drawnOnce"])
        self.assertEqual(({}, {"/c/caramos/menu-icon-size": "2\n"}), (out["before"], out["file"]))
        self.assertEqual([True, 2, False], out["next"])                     # another menu, another session
        self.assertEqual([False, False, False, 2], out["plain"])
        self.assertEqual((2, -3), (out["touchpad"], out["oldMouse"]))
        self.assertEqual((1, 2), (out["waylandWheel"], out["waylandTouchpad"]))
        self.assertEqual(3, out["keys"])
        self.assertEqual([1, "3\n", False], out["closed"])                  # closed at once: drawn and written
        self.assertEqual({}, out["usual"])

    def test_the_launcher_keeps_its_tiles(self) -> None:
        out = node(LAUNCHER, str(APP / "launcher.js"), str(APP / "homesearch.js"), "Launcher")
        self.assertEqual([5, 48, [[5, 5, 5, 5]]], out["first"])
        self.assertEqual([4, 85], out["big"][:2])
        self.assertEqual([[4] * 4, [4] * 4, [4, 4, 3]], out["big"][2])
        self.assertEqual([6, 24, [[6] * 4, [6, 6, 6, 1]]], out["small"])
        self.assertTrue(out["same"] and out["order"] and out["inOrder"], out)
        self.assertEqual(400, out["least"])                                 # an open menu does not shrink

    def test_the_windows_start_keeps_its_tiles(self) -> None:
        out = node(WINSTART, str(APP / "winstart.js"), str(APP / "homesearch.js"), "WinStart")
        self.assertEqual([32, [6, 6, 6]], out["first"])
        self.assertEqual([128, [3] * 6], out["big"])
        self.assertEqual(out["first"], out["back"])
        self.assertTrue(out["same"])
        self.assertEqual(39, out["line"])

    def test_launchpad_keeps_its_tiles_and_its_place(self) -> None:
        out = node(LAUNCHPAD, str(APP / "launchpad.js"), str(APP / "homesearch.js"), "Launchpad")
        self.assertEqual([94, 7, 35, [35, 25], 0], out["first"])
        self.assertEqual(128, out["big"][0])
        self.assertEqual(60, sum(out["big"][3]))
        self.assertTrue(out["seen"] and out["same"], out)
        self.assertEqual([24, True], out["small"][:2])
        self.assertEqual(60, sum(out["small"][2]))

    def test_the_menus_copy_has_every_file_they_ask_for(self) -> None:
        source = (APP / "apply.py").read_text(encoding="utf-8")
        for name, _ in MENUS:
            text = (APP / name).read_text(encoding="utf-8")
            self.assertIn("require('./iconsize')", text)
            for module in re.findall(r"require\('\./(\w+)'\)", text):
                self.assertIn(f'copy_in(HERE / "{module}.js", d / "{module}.js")', source, (name, module))


if __name__ == "__main__":
    unittest.main()
