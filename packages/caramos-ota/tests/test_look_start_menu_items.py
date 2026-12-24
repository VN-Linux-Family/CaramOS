"""CaramOS Looks on Cinnamon: the Start menu of the CaramOS look gets "Gỡ cài đặt", "Đưa ra màn hình nền" and a power
button (H-1290, H-1291).

A right click on an app offered only the pin; the classic menu had uninstall and the desktop icon, and nobody found
where to shut the computer down. Uninstall goes through cinnamon-remove-application, which ends in CaramOS's guard
(remove-application of caramos-ota); the power entries let Cinnamon ask (no --no-prompt). The Hyprland look's square
launcher has no power button, also for an account that has used it since 1.6.0: the refresh after the update writes
launcher.json again. The tests of caramos-looks (87587a9, PR 391, tests/test_launcher_menus.py) against the shipped
copy, and the refresh's own."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_customize_packaging import APP, vendored

FAKES = r"""
const fs = require('fs');
let ran = [], lang = 'vi', programs = ['cinnamon-remove-application'], files = {}, desktop = '/h/a/Desktop', errors = [];
const GLib = {build_filenamev: a => a.join('/'), get_user_config_dir: () => '/h/a/.config', get_home_dir: () => '/h/a',
    get_language_names: () => [lang], path_get_basename: p => p.split('/').pop(), UserDirectory: {DIRECTORY_DESKTOP: 0},
    get_user_special_dir: () => desktop, find_program_in_path: p => (programs.includes(p) ? '/usr/bin/' + p : null),
    file_get_contents: () => { throw new Error('no file'); }};
const file = p => ({query_exists: () => p in files, get_path: () => p,
    copy: (to) => { if (!(p in files)) throw new Error('no such file'); if (to.get_path() in files) throw new Error('exists');
                    files[to.get_path()] = {of: p, mode: 0o644}; },
    set_attribute_uint32: (name, value) => { if (name === 'unix::mode') files[p].mode = value; }});
const Gio = {File: {new_for_path: file}, FileCopyFlags: {NONE: 0}, FileQueryInfoFlags: {NONE: 0}};
const app = {get_id: () => 'org.x.Zoom.desktop', get_nodisplay: () => false,
             get_app_info: () => ({get_filename: () => '/usr/share/applications/org.x.Zoom.desktop'})};
const known = {'org.x.Zoom.desktop': app};
files['/usr/share/applications/org.x.Zoom.desktop'] = {};
const imports = {gi: {GLib, Gio, Clutter: {}, GdkPixbuf: {}, Pango: {}, St: {},
                      Cinnamon: {AppSystem: {get_default: () => ({lookup_app: id => known[id] || null})}}},
                 ui: {main: {}}, misc: {util: {spawn: argv => ran.push(argv)}}};
const recent = require(require('path').join(require('path').dirname(process.argv[1]), 'recent.js'));
const make = () => {
    const L = new Function('imports', 'require', 'global', fs.readFileSync(process.argv[1], 'utf8') + '\nreturn Launcher;')(
        imports, name => (name === './recent' ? recent : {}), {logError: e => errors.push(String(e))});
    const menu = Object.create(L.prototype);
    Object.assign(menu, {o: {pins: 'nemo.desktop'}, cols: 5, close: () => ran.push('close'), _pinned: () => [],
                         _togglePin: id => ran.push(['pin', id])});
    return menu;
};
const labels = items => items.map(i => i.label);
const out = {};
"""


# The engine's own refresh, without the parts that need a desktop or make pictures.
REFRESH = """
import sys
from unittest import mock
sys.path.insert(0, sys.argv[1])
import apply, engine
with mock.patch.object(engine, "desktop", return_value=sys.argv[2]), mock.patch.object(engine, "extension_files"), \\
        mock.patch.object(engine, "refresh_glass"), mock.patch.object(engine, "refresh_layer"), \\
        mock.patch.object(engine, "heights_again"), mock.patch.object(engine, "xfce_beside", return_value=False), \\
        mock.patch("xfce.put_back_set_aside"), \\
        mock.patch.multiple(apply, refresh_copies=lambda: [], drop_mac_app_tiles=mock.DEFAULT, put_back_set_aside=mock.DEFAULT,
                            mac_solid_tray=mock.DEFAULT, round_app_icons=mock.DEFAULT):
    engine.refresh()
"""


class StartMenuItemsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.node = shutil.which("node")

    def run_js(self, steps: str) -> dict:
        if not self.node:
            self.skipTest("node is unavailable")
        r = subprocess.run([self.node, "-e", FAKES + steps + "\nconsole.log(JSON.stringify(out));", str(APP / "launcher.js")],
                           capture_output=True, text=True, check=False)
        self.assertEqual(0, r.returncode, r.stderr)
        return json.loads(r.stdout)

    def test_a_right_click_offers_pin_desktop_and_uninstall(self) -> None:
        out = self.run_js("""
out.vi = labels(make()._appItems(app));
lang = 'en_US'; out.en = labels(make()._appItems(app));
const pinned = make(); pinned._pinned = () => [app]; out.pinned = labels(pinned._appItems(app))[0];
""")
        self.assertEqual({"vi": ["Ghim lên đầu menu", "Đưa ra màn hình nền", "Gỡ cài đặt"],
                          "en": ["Pin to the top", "Add to the desktop", "Uninstall"], "pinned": "Unpin"}, out)

    def test_uninstall_goes_through_cinnamons_program(self) -> None:
        out = self.run_js("""
make()._appItems(app)[2].run(); out.ran = ran;
programs = []; out.without = labels(make()._appItems(app));
""")
        self.assertEqual(["close", ["cinnamon-remove-application", "/usr/share/applications/org.x.Zoom.desktop"]],
                         out["ran"])
        self.assertEqual(["Ghim lên đầu menu", "Đưa ra màn hình nền"], out["without"])

    def test_an_icon_on_the_desktop_runs_and_is_offered_once(self) -> None:
        out = self.run_js("""
const menu = make(); menu._appItems(app)[1].run(); out.icon = files['/h/a/Desktop/org.x.Zoom.desktop'];
out.again = labels(menu._appItems(app)); out.errors = errors;
desktop = '/h/a'; delete files['/h/a/Desktop/org.x.Zoom.desktop']; out.homeIsDesktop = labels(menu._appItems(app));
desktop = null; out.noDesktop = labels(menu._appItems(app));
""")
        self.assertEqual({"of": "/usr/share/applications/org.x.Zoom.desktop", "mode": 0o755}, out["icon"])
        two = ["Ghim lên đầu menu", "Gỡ cài đặt"]
        self.assertEqual((two, [], two, two), (out["again"], out["errors"], out["homeIsDesktop"], out["noDesktop"]))

    def test_no_pin_where_the_look_has_no_pins(self) -> None:
        out = self.run_js("const menu = make(); menu.o = {}; out.items = labels(menu._appItems(app)); "
                          "out.none = menu._appItems({});")
        self.assertEqual({"items": ["Đưa ra màn hình nền", "Gỡ cài đặt"], "none": []}, out)

    def test_the_power_button_asks_before_it_ends_the_session(self) -> None:
        out = self.run_js("""
const items = make()._powerItems(); out.labels = labels(items); items.forEach(i => i.run()); out.ran = ran;
""")
        self.assertEqual(["Ngủ", "Khởi động lại", "Tắt máy", "Đăng xuất"], out["labels"])
        self.assertEqual([["systemctl", "suspend"], ["cinnamon-session-quit", "--reboot"],
                          ["cinnamon-session-quit", "--power-off"], ["cinnamon-session-quit", "--logout"]],
                         [r for r in out["ran"] if r != "close"])
        self.assertEqual(4, out["ran"].count("close"))

    def test_every_launcher_but_the_square_one_has_the_power_button(self) -> None:
        engine = vendored("engine")
        mods = engine.load_modules()
        for name, power in (("caramos", None), ("caramos-dark", None), ("hypr-dark", False), ("hypr-light", False)):
            look = engine.load_preset(name)
            sel = engine.resolve(mods, look["modules"], look["variant"])
            self.assertIs(power, engine.launcher_js_options(sel).get("power"), name)

    def test_the_small_menu_is_of_the_square_frame_and_of_the_font_chosen(self) -> None:
        engine = vendored("engine")
        mods = engine.load_modules()

        def css(name: str) -> str:
            look = engine.load_preset(name)
            return engine.compose(mods, engine.resolve(mods, look["modules"], look["variant"]), look["variant"],
                                  build=False)[0]
        square = css("hypr-dark")
        menu = square[square.rindex(".caramos-ln-menu {"):]
        self.assertIn("border: 2px solid #b4befe;", menu[:140])
        self.assertIn("border-radius: 0;", menu[:140])
        self.assertIn('.caramos-ln-menu { font-family: "Noto Sans Mono"; }', square)
        self.assertEqual(1, css("caramos-dark").count(".caramos-ln-menu {"))


class RefreshTests(unittest.TestCase):
    """The first login after the update (97caramos-look-refresh, engine.py refresh)."""

    def setUp(self) -> None:
        self.engine = vendored("engine")
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-power-")))
        self.conf = self.home / ".config/caramos/look"
        self.conf.mkdir(parents=True)

    def refresh(self, preset: str, desktop: str, launcher: dict | None = None) -> Path:
        look = self.engine.load_preset(preset)
        active = {"schema": 1, "preset": preset, "restore": False, "variant": look["variant"], "modules": look["modules"]}
        (self.conf / "active.json").write_text(json.dumps(active), encoding="utf-8")
        if launcher is not None:  # launcher.json as 1.6.0 wrote it when the look was put on
            (self.conf / "launcher.json").write_text(json.dumps(launcher), encoding="utf-8")
        env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([sys.executable, "-c", REFRESH, str(APP), desktop], capture_output=True, text=True,
                           timeout=120, env=env, check=False)
        self.assertEqual(0, r.returncode, r.stderr)
        return self.conf / "launcher.json"

    def options(self, preset: str) -> dict:
        mods = self.engine.load_modules()
        look = self.engine.load_preset(preset)
        return self.engine.launcher_options(self.engine.resolve(mods, look["modules"], look["variant"]))

    def test_a_hyprland_look_of_1_6_loses_the_power_button(self) -> None:
        for preset in ("hypr-dark", "hypr-light"):
            with self.subTest(preset):
                before = self.options(preset)
                self.assertNotIn("power", before)
                written = json.loads(self.refresh(preset, "cinnamon", before).read_text(encoding="utf-8"))
                self.assertEqual({**before, "power": False}, written)

    def test_the_other_launchers_keep_their_options(self) -> None:
        for preset in ("caramos", "caramos-dark"):
            with self.subTest(preset):
                before = self.options(preset)
                path = self.refresh(preset, "cinnamon", before or None)
                self.assertEqual(before, json.loads(path.read_text(encoding="utf-8")) if path.exists() else {})

    def test_xfce_gets_the_moon_of_sleep(self) -> None:
        """caramos-launcher shows "Ngủ" with this picture; until 1.7.0 only a change of look put it there."""
        self.refresh("caramos", "xfce")
        moon = self.home / ".local/share/caramos/look/ws-sleep-symbolic.svg"
        self.assertEqual((APP / "ws-sleep-symbolic.svg").read_bytes(), moon.read_bytes())


if __name__ == "__main__":
    unittest.main()
