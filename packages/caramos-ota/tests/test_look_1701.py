"""CaramOS Looks 1.7.0.1, against the copy this package ships (caramos-looks looks-1.7.0.1: the five cures of 1.7.0's
test, their review, and the right click of the Windows Start and Launchpad, PR 395). caramos-looks has the same tests in
pytest: tests/test_looks.py, test_own_wallpaper.py and test_app_menu.py.

- The Windows key stays with the Start menu while its applet loads again, also in a change to or from the macOS look,
  whose menu is on no bar for some seconds, and in two changes within five seconds: a press in between crashed Cinnamon.
- The person's own wallpaper: a change of look that failed or was killed halfway no longer makes the look's picture the
  person's own, and orig.json is written whole or not at all.
- An account that is dark in Control Center and never had a look: Hoàn tác goes back to dark, the window shows "Tối".
- A click right below the Start menu opens no app scrolled out of sight; the names under the desktop's icons have a dark
  edge on a pale picture.
- A right click on an app in the Windows Start and Launchpad: "Đưa ra màn hình nền", "Gỡ cài đặt"."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import APP, vendored

KEY_STEPS = """
const timers = []; let list = ['panel1:left:0:Cinnamenu@json:7'], shown = [];
const tick = ms => timers.splice(0).filter(t => t.ms !== ms || t.f()).forEach(t => timers.push(t));
const files = new Set(), bound = {}, log = [];  // as Cinnamon's: the same name again keeps the handler it had
const Main = {overview: {}, expo: {}, keybindingManager: {
    addHotKey: (n, k, f) => { if (!(n in bound)) { bound[n] = f; log.push('+' + n); } },
    removeHotKey: n => { if (n in bound) { delete bound[n]; log.push('-' + n); } }}};
global.settings = {get_strv: () => list};
global.imports = {ui: {main: Main, appletManager: {getRunningInstancesForUuid: () => shown}},
                  gi: {GLib: {PRIORITY_DEFAULT: 0, SOURCE_CONTINUE: true, SOURCE_REMOVE: false, FileTest: {EXISTS: 16},
                              build_filenamev: p => p.join('/'), get_home_dir: () => '/h', file_test: p => files.has(p),
                              timeout_add: (p, ms, f) => { timers.push({ms, f}); return 1; }}}};
const {takeKey, leaveKey} = require(process.argv[1]);
const make = (id, ours = true) => {
    const a = {instance_id: id, metadata: {uuid: 'Cinnamenu@json'}, settings: {overlayKey: 'Super_L'}, opened: 0, panel: {peekPanel() {}},
               menu: {toggle_with_options() { a.opened++; }}};
    if (ours) takeKey(a, () => a.opened++);
    shown = [a];
    return a;
};
const off = a => { leaveKey(a); shown = []; };
const KEY = 'overlay-key-7', out = {};
const a = make(7); bound[KEY](); out.plain = a.opened;
off(a); bound[KEY](); bound[KEY](); tick(100); const b = make(7); tick(100); tick(100); out.pressed = [a.opened, b.opened];
bound[KEY](); out.after = b.opened;
off(b); const c = make(7); tick(100); out.quiet = c.opened; tick(5000); out.log = [...log];  // taken once, never given up
off(c); const system = make(7, false); bound[KEY](); out.system = system.opened;
const d = make(7); off(d); bound[KEY](); for (let i = 0; i < 60; i++) tick(100); tick(5000); out.late = [KEY in bound, timers.length];
const e = make(7); list = ['panel1:left:0:Cinnamenu@json:71']; off(e); out.gone = [KEY in bound, timers.length];
// To or from the macOS look the menu is on no bar for some ten seconds (apply.first_step), "applying" says why.
const APPLYING = '/h/.config/caramos/look/applying', home = ['panel1:left:0:Cinnamenu@json:7'];
list = home; const f = make(7); log.length = 0; files.add(APPLYING); list = []; off(f); tick(5000); tick(5000);
list = home; const g = make(7); files.delete(APPLYING); tick(5000); bound[KEY](); out.moved = [g.opened, [...log], timers.length];
files.add(APPLYING); list = []; off(g); for (let i = 0; i < 20; i++) tick(5000); out.died = [KEY in bound, timers.length];  // left by a dead engine
files.delete(APPLYING); list = home;
// Two changes within five seconds: the timer of the first does not let go the key the second holds.
const h = make(7); off(h); const first = timers.splice(0); const i2 = make(7); off(i2); log.length = 0;
first.forEach(t => t.f()); out.twice = [KEY in bound, [...log]];
console.log(JSON.stringify(out));
"""

FAKES = r"""
const fs = require('fs'), path = require('path');
let ran = [], lang = 'vi', programs = ['cinnamon-remove-application'], files = {}, desktop = '/h/a/Desktop', errors = [], told = [];
const GLib = {build_filenamev: a => a.join('/'), get_home_dir: () => '/h/a', get_language_names: () => [lang],
    path_get_basename: p => p.split('/').pop(), UserDirectory: {DIRECTORY_DESKTOP: 0}, get_user_special_dir: () => desktop,
    find_program_in_path: p => (programs.includes(p) ? '/usr/bin/' + p : null)};
const file = p => ({query_exists: () => p in files, get_path: () => p,
    copy: (to) => { if (!(p in files)) throw new Error('no such file'); if (to.get_path() in files) throw new Error('exists');
                    files[to.get_path()] = {of: p, mode: 0o644}; },
    set_attribute_uint32: (name, value) => { if (name === 'unix::mode') files[p].mode = value; }});
const Gio = {File: {new_for_path: file}, FileCopyFlags: {NONE: 0}, FileQueryInfoFlags: {NONE: 0}};
const ZOOM = '/usr/share/applications/org.x.Zoom.desktop';
const app = {get_id: () => 'org.x.Zoom.desktop', get_name: () => 'Zoom', get_app_info: () => ({get_filename: () => ZOOM}),
             activate: () => ran.push('activate')};
const known = {'org.x.Zoom.desktop': app};
files[ZOOM] = {};

// Actors: enough of St to click on them. Widths 170, heights 30 an entry.
class Actor {
    constructor(p = {}) { this.p = p; this.kids = []; this.on = {}; this.text = p.text; Object.assign(this, {width: 40, height: 20}); if (p.child) this.add(p.child); }
    add(c) { this.kids.push(c); } add_child(c) { this.kids.push(c); } set_child(c) { this.kids.push(c); }
    connect(name, f) { this.on[name] = f; }
    contains(a) { return a === this || this.kids.some(k => k.contains(a)); }
    set_position(x, y) { this.at = [x, y]; } get_transformed_position() { return [300, 200]; }
    get_preferred_width() { return [170, 170]; } get_preferred_height() { return [0, 30 * this.kids.length]; }
    get_children() { return this.kids; } emit(name, ...a) { this.on[name](this, ...a); }
    destroy() { this.gone = true; } destroy_all_children() { this.kids = []; } set_width() {}
    set_line_alignment() {} get clutter_text() { return new Actor(); }
    add_style_class_name() {} add_style_pseudo_class() {} remove_style_pseudo_class() {}
    texts() { return this.text ? [this.text] : [].concat(...this.kids.map(k => k.texts())); }
}
const St = {BoxLayout: Actor, Button: Actor, Label: Actor, Icon: Actor, Widget: Actor, Align: {}};
const Clutter = {EVENT_STOP: 'stop', EVENT_PROPAGATE: 'on', EventType: {BUTTON_PRESS: 1, SCROLL: 2, MOTION: 3},
                 KEY_Escape: 'Esc', KEY_Menu: 'Menu', KEY_Super_L: 'S', KEY_Super_R: 'R', KEY_Right: '>', KEY_Left: '<',
                 KEY_Down: 'v', KEY_Up: '^', KEY_Return: 'Enter', ActorAlign: {}};
const shell = {ui_scale: 1, logError: e => errors.push(String(e))};
const imports = {gi: {GLib, Gio, Clutter, St, GdkPixbuf: {}, Pango: {EllipsizeMode: {}, Alignment: {}}, Gtk: {},
                       Cinnamon: {AppSystem: {get_default: () => ({lookup_app: id => known[id] || null})}}},
                  ui: {main: {notify: t => told.push(t)}}, misc: {util: {spawn: argv => ran.push(argv), spawnCommandLine: c => ran.push(c)}}};
const load = (name, what) => new Function('imports', 'require', 'global', 'module',
    fs.readFileSync(path.join(process.argv[1], name), 'utf8') + `\nreturn ${what};`)(
    imports, n => (n === './appmenu' ? appmenu : {}), shell, {});
const appmenu = load('appmenu.js', '{appItems, menuKey, place}');
const labels = items => items.map(i => i.label);
const press = (button, x = 100, y = 100, source = null) => ({get_button: () => button, get_coords: () => [x, y],
    type: () => Clutter.EventType.BUTTON_PRESS, get_source: () => source});
const key = sym => ({get_key_symbol: () => sym});
const menuOf = (name, cls) => {
    const m = Object.create(load(name, cls).prototype);
    Object.assign(m, {actor: new Actor(), mon: {x: 0, y: 0, width: 1920, height: 1080}, rows: [], shown: [app], items: [],
                      selected: -1, _fit: [], view: 'home', _zoom: {onKey: () => false}, cols: 7, perPage: 35, panel: {x: 50, y: 50, width: 640, height: 720}, cellW: 100, cellH: 100, iconSize: 64, search: {get_text: () => ''},
                      close: () => ran.push('close')});
    app.create_icon_texture = () => new Actor();
    return m;
};
const out = {};
"""

CLICKS = """
const small = () => m._fly || m._menu || null;
out.left = [button.on['button-press-event'](button, press(1)), !!small()];
out.right = [button.on['button-press-event'](button, press(3)), small().texts(), small().at];
small().kids[0].on.clicked(); out.added = ['/h/a/Desktop/org.x.Zoom.desktop' in files, small(), ran.slice()];
button.on['button-press-event'](button, press(3)); out.then = small().texts();
out.esc = [m._onKey(key('Esc')), small(), ran.slice()];
m.selected = 0; m._onKey(key('Menu')); out.key = small() && [small().texts(), small().at];
"""


def node(code: str, *args: str) -> dict:
    r = subprocess.run(["node", "-e", code, *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


@unittest.skipUnless(shutil.which("node"), "node is unavailable")
class WindowsKeyTests(unittest.TestCase):
    def test_the_key_is_kept_while_the_menu_loads_again(self) -> None:
        self.assertEqual({"plain": 1, "pressed": [1, 1], "after": 2, "quiet": 0, "log": ["+overlay-key-7"],
                          "system": 1, "late": [False, 0], "gone": [False, 0],
                          "moved": [1, [], 0], "died": [False, 0], "twice": [True, []]},
                         node(KEY_STEPS, str(APP / "menukey.js")))

    def test_the_menu_takes_and_leaves_the_key_through_menukey(self) -> None:
        apply = vendored("apply")
        self.assertIn(("        Main.keybindingManager.removeHotKey('overlay-key-' + this.instance_id);",
                       "        leaveKey(this);"), apply.KEY_KEPT)
        self.assertIn('copy_in(HERE / "menukey.js", d / "menukey.js")', (APP / "apply.py").read_text(encoding="utf-8"))


class OwnWallpaperTests(unittest.TestCase):
    def setUp(self) -> None:
        self.apply, self.engine = vendored("apply"), vendored("engine")
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, value in (("ACTIVE", self.dir / "active.json"), ("APPLYING", self.dir / "applying")):
            patcher = mock.patch.object(self.engine, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.key = self.engine.OWN_WALLPAPER_KEY
        self.orig = {"gs": {self.key: "'file:///usr/share/backgrounds/caramos/default.png'"}}
        self.look = {"restore": False, "variant": "light", "modules": {},
                     "set": {"wallpaper": "file:///w/H%C3%ACnh%20n%E1%BB%81n%20giao%20di%E1%BB%87n/b.jpg"}}

    def mine(self, a: dict | None, picture: str) -> dict:
        return self.engine.own_wallpapers(a, self.orig, {self.key: f"'{picture}'"})

    def test_mine_on_cinnamon_68(self) -> None:
        """Cinnamon 6.8 (CaramOS 2.x) has the picture in picture-uri-list and an empty picture-uri: the dark switch put
        CaramOS's picture over the person's own, chosen after the first look."""
        listed = "[{'picture-uri': <'file:///h/c%E1%BB%A7a%20t%C3%B4i.png'>, 'picture-options': <'zoom'>}]"
        look = {"restore": False, "variant": "light", "modules": {}, "set": {}}  # "Mặc định": CaramOS's own wallpaper
        for uri in ("''", self.orig["gs"][self.key]):  # emptied, or still the default
            said = {"picture-uri": uri, "picture-uri-list": listed}
            with self.subTest(uri), mock.patch.object(self.apply, "run", lambda *args, **kw: said.get(args[-1], "")):
                self.assertEqual({self.key: "'file:///h/c%E1%BB%A7a%20t%C3%B4i.png'"},
                                 self.engine.own_wallpapers(look, self.orig))

    def test_the_picture_of_a_change_that_stopped_halfway_is_not_mine(self) -> None:
        blurred = "file:///h/.config/caramos/look/build/blurred.jpg"
        self.assertEqual({self.key: f"'{blurred}'"}, self.mine(self.look, blurred))  # what 1.7.0 took for the person's
        self.engine.unfinished().write_text(json.dumps([blurred]))
        self.assertEqual({}, self.mine(self.look, blurred))
        self.assertEqual({self.key: "'file:///h/mine.png'"}, self.mine(self.look, "file:///h/mine.png"))

    def test_a_record_that_says_nothing_of_the_picture(self) -> None:
        looks = "file:///w/H%C3%ACnh%20n%E1%BB%81n%20giao%20di%E1%BB%87n/a.jpg"
        for record in (None, {"restore": False, "variant": "light", "modules": {}}):
            with self.subTest(record):
                self.assertEqual({}, self.mine(record, looks))
                self.assertEqual({self.key: "'file:///h/mine.png'"}, self.mine(record, "file:///h/mine.png"))

    def test_a_record_cut_off_before_does_not_stop_the_next_look(self) -> None:
        """Up to 1.7.0 a full disk or a crash left half of orig.json. Its settings are lost: CaramOS's defaults take their
        place, not those of the look in use."""
        apply, orig = self.apply, self.dir / "orig.json"

        def run(*args, env=None, **_):
            return "default" if (env or {}).get("GSETTINGS_BACKEND") == "memory" else "now"
        with mock.patch.multiple(apply, ORIG=orig, run=run, applet_value=lambda *_: "menu", LIVE=False,
                                 lotus_icons=lambda: "Auto", gwl_labels=dict):
            whole = apply.save_orig()
            self.assertEqual({"now"}, set(whole["gs"].values()))
            text = orig.read_text(encoding="utf-8")
            self.assertEqual(whole, apply.save_orig())
            for cut in ("", text[:len(text) // 2], "[]", '{"gs": {}}'):
                with self.subTest(cut=cut[:9]), mock.patch("sys.stderr"):
                    orig.write_text(cut, encoding="utf-8")
                    made = apply.save_orig()
                    self.assertEqual({"default"}, set(made["gs"].values()))
                    self.assertEqual(made, json.loads(orig.read_text(encoding="utf-8")))
                    self.assertEqual(cut, (self.dir / "orig.json.broken").read_text(encoding="utf-8"))

    def test_undo_passes_over_a_record_that_was_cut_off(self) -> None:
        engine, went = self.engine, []
        history = self.dir / "history"
        history.mkdir()
        for n, text in enumerate(('{"modules": {}, "preset": "a"}', '{"modules": {}, "preset": "b"}', '{"modu', ""), 1):
            (history / f"{n:06d}.json").write_text(text, encoding="utf-8")
        with mock.patch.multiple(engine, HISTORY=history, PENDING=self.dir / "pending",
                                 run=lambda *_, **more: went.append(more["preset_id"])):
            engine.back(False)
            self.assertEqual((["b"], ["000001.json"]), (went, [file.name for file in history.iterdir()]))
            (history / "000001.json").write_text("", encoding="utf-8")
            with self.assertRaises(SystemExit) as nothing:
                engine.back(False)
        self.assertEqual(engine.NOTHING_TO_UNDO, nothing.exception.code)

    def test_orig_is_written_whole_or_not_at_all(self) -> None:
        orig = self.dir / "orig.json"
        orig.write_text("before")

        def full(_fd: int) -> None:
            raise OSError(28, "No space left on device")
        with mock.patch.object(self.apply.os, "fsync", full), self.assertRaises(OSError):
            self.apply.write_whole(orig, "after")
        self.assertEqual(("before", ["orig.json"]), (orig.read_text(), [f.name for f in self.dir.iterdir()]))
        self.apply.write_whole(orig, "after")
        self.assertEqual("after", orig.read_text())


class DarkAccountTests(unittest.TestCase):
    def test_hoan_tac_of_the_first_look_goes_back_to_dark(self) -> None:
        apply, engine = vendored("apply"), vendored("engine")
        history = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, history)
        with mock.patch.object(engine, "desktop", lambda: "cinnamon"), \
                mock.patch.object(apply, "gs_now", lambda s, k: engine.own_set(True)["theme"]), \
                mock.patch.object(engine, "ACTIVE", history / "none.json"), \
                mock.patch.object(engine, "HISTORY", history / "history"):
            self.assertEqual("dark", engine.as_shown(engine.OWN)["variant"])
            engine.remember({"preset": "mac-light", "restore": False, "variant": "light", "modules": {}})
            self.assertEqual("dark", json.loads(engine.history()[-1].read_text(encoding="utf-8"))["variant"])
        self.assertEqual("light", engine.OWN["variant"])

    def test_the_dark_half_of_caramos_classic(self) -> None:
        apply = vendored("apply")
        dark = {"theme": "Cinnamon-Delight-Dark", "icons": "Tela-circle-dark", "cursor": "c"}
        orig = {"menu": {}, "pins": [], "calendar": {}, "gs": {"org.x.apps.portal color-scheme": "'default'"}}
        look = apply.caramos(orig, dark, True)
        self.assertEqual(dark, {k: look[k] for k in dark})
        self.assertEqual("'prefer-dark'", look["gs"]["org.x.apps.portal color-scheme"])


class StartMenuTests(unittest.TestCase):
    def test_a_row_scrolled_away_takes_no_click(self) -> None:
        clip = "set_clip_to_allocation(true);   // a row scrolled away takes no press below the frame"
        self.assertEqual(2, (APP / "launcher.js").read_text(encoding="utf-8").count(clip))
        self.assertEqual(1, (APP / "winstart.js").read_text(encoding="utf-8").count(clip))

    def test_the_desktop_labels_have_a_dark_edge(self) -> None:
        engine = vendored("engine")
        self.assertEqual(2, engine.LABEL_SHADOW.count("0 0 2px rgba(0, 0, 0, 0.9)"))
        self.assertIn(engine.LABEL_SHADOW, engine.MACOS_LABELS)
        self.assertEqual(engine.LABEL_SHADOW, engine.XFCE_LABEL_COLOURS["light"]["shadow"])


class StopPanelTests(unittest.TestCase):
    def stop(self, ends_with: str | None) -> list[str]:
        """The steps of stop_panel() with a panel that ends at this step only; None: no panel runs."""
        xfce, steps = vendored("xfce"), []

        def run(args: list[str], **options: object) -> subprocess.CompletedProcess:
            steps.append(" ".join(a for a in args if a in ("--quit", "pkill", "-KILL")))
            if args[1] == "--quit" and ends_with != "--quit":
                raise subprocess.TimeoutExpired(args, options["timeout"])
            return subprocess.CompletedProcess(args, 0)
        with mock.patch.object(xfce.subprocess, "run", run), mock.patch.object(xfce.time, "sleep"), \
                mock.patch.object(xfce, "panel_running", lambda: ends_with is not None and ends_with not in steps):
            xfce.stop_panel()
        return steps

    def test_no_panel_is_left_whatever_it_answers(self) -> None:
        self.assertEqual([], self.stop(None))
        self.assertEqual(["--quit"], self.stop("--quit"))
        self.assertEqual(["--quit", "pkill"], self.stop("pkill"))
        self.assertEqual(["--quit", "pkill", "pkill -KILL"], self.stop("pkill -KILL"))


@unittest.skipUnless(shutil.which("node"), "node is unavailable")
class RightClickTests(unittest.TestCase):
    def run_js(self, steps: str) -> dict:
        return node(FAKES + steps + "\nconsole.log(JSON.stringify(out));", str(APP))

    def test_the_entries(self) -> None:
        out = self.run_js("""
out.vi = labels(appmenu.appItems(app, () => {}));
appmenu.appItems(app, () => ran.push('close'))[1].run(); out.ran = ran;
programs = []; out.noRemover = labels(appmenu.appItems(app, () => {}));
""")
        self.assertEqual(["Đưa ra màn hình nền", "Gỡ cài đặt"], out["vi"])
        self.assertEqual(["Đưa ra màn hình nền"], out["noRemover"])
        self.assertEqual(["close", ["cinnamon-remove-application", "/usr/share/applications/org.x.Zoom.desktop"]],
                         out["ran"])

    def test_an_icon_that_cannot_be_put_there_is_told(self) -> None:
        out = self.run_js("""
const toDesktop = appmenu.appItems(app, () => ran.push('close'))[0].run;
delete files[ZOOM]; toDesktop(); out.told = told; out.errors = errors.length; out.ran = ran;
""")
        # Launchpad covers the whole screen and would hide the notice: the menu the app is in closes first.
        self.assertEqual({"told": ["Chưa đưa được biểu tượng ra màn hình nền"], "errors": 1, "ran": ["close"]}, out)

    def test_a_right_click_and_the_menu_key_open_it(self) -> None:
        for name, cls, make in (("winstart.js", "WinStart", "const button = m._tile(app);"),
                                ("winstart.js", "WinStart", "const button = m._appRow(app);"),
                                ("launchpad.js", "Launchpad", "const button = m._item(app, 0); m.items = [button];")):
            with self.subTest(make):
                out = self.run_js(f"const m = menuOf('{name}', '{cls}'); {make}" + CLICKS)
                self.assertEqual(["on", False], out["left"])
                self.assertEqual(["stop", ["Đưa ra màn hình nền", "Gỡ cài đặt"], [100, 100]], out["right"])
                self.assertEqual([True, None, []], out["added"])
                self.assertEqual(["Gỡ cài đặt"], out["then"])
                self.assertEqual(["stop", None, []], out["esc"])
                self.assertEqual([["Gỡ cài đặt"], [320, 210]], out["key"])

    def test_the_keys_act_in_the_open_menu(self) -> None:
        """Up, Down and Enter moved and started the apps behind it, as on Xfce before xfce4-caramos-plugin 2.23.0."""
        for name, cls, make in (("winstart.js", "WinStart", "const button = m._tile(app);"),
                                ("launchpad.js", "Launchpad", "const button = m._item(app, 0); m.items = [button];")):
            with self.subTest(name):
                out = self.run_js(f"const m = menuOf('{name}', '{cls}'); {make}" + """
const small = () => m._fly || m._menu || null;
m.selected = 0; m._onKey(key('Menu')); m._onKey(key('Enter')); out.closed = [small(), ran.slice()];
m._onKey(key('Menu')); m._onKey(key(0xffe1)); out.shift = !!small();
m._onKey(key('v')); m._onKey(key('v')); out.behind = m.selected; m._onKey(key('Enter')); out.ran = ran;
""")
                self.assertEqual([None, []], out["closed"])
                self.assertTrue(out["shift"])
                self.assertEqual(0, out["behind"])
                self.assertEqual(["close", ["cinnamon-remove-application", "/usr/share/applications/org.x.Zoom.desktop"]],
                                 out["ran"])


if __name__ == "__main__":
    unittest.main()
