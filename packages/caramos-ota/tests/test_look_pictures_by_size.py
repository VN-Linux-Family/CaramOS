"""A bar of CaramOS Looks after the desktop's size changed in an open session (Cài đặt > Hiển thị, 200 %).

St keeps a picture by its file's name alone, not by the size it drew it for, and cuts a border-image in nine at the new
size: the bar became four circles and two lenses until the next login. The extension gives the pictures a name of their
own for each size. Its own code runs here, with stand-ins for Cinnamon."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "usr/share/caramos-ota/customize/extension/caramos-look@caramos/extension.js"

RUN = r"""
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const [source, home] = process.argv.slice(1);
// Anything of Cinnamon that this test does not look at: callable, and all of its members too.
const any = () => new Proxy(function () {}, {
    get: (t, k) => k === Symbol.toPrimitive ? () => 0 : k === Symbol.iterator ? function* () {} : any(),
    apply: () => any(), construct: () => any(), set: () => true});
const seen = {css: [], notify: null};
const context = {scale_factor: 1, get_theme: () => ({
    load_stylesheet: p => seen.css.push(fs.readFileSync(p, 'utf8')), unload_stylesheet: () => {}}),
    connect: (name, f) => { if (name === 'notify::scale-factor') seen.notify = f; return 1; }, disconnect: () => {}};
const GLib = {build_filenamev: parts => path.join(...parts), get_user_config_dir: () => `${home}/config`,
    get_user_cache_dir: () => `${home}/cache`, get_home_dir: () => home, SOURCE_REMOVE: false, PRIORITY_DEFAULT: 0,
    FileTest: {EXISTS: 1, IS_SYMLINK: 2}, ChecksumType: {MD5: 0}, get_monotonic_time: () => ++GLib.now, now: 0,
    file_get_contents: f => [true, fs.readFileSync(f)], file_set_contents: (f, t) => fs.writeFileSync(f, t),
    mkdir_with_parents: d => fs.mkdirSync(d, {recursive: true}), file_test: f => fs.existsSync(f),
    compute_checksum_for_string: (t, s) => crypto.createHash('md5').update(s).digest('hex'),
    timeout_add: () => 1, timeout_add_seconds: () => 1, idle_add: () => 1, source_remove: () => true};
const over = (known, rest = any()) => new Proxy(known, {get: (t, k) => k in t ? t[k] : rest[k]});
const imports = {gi: over({GLib: over(GLib), St: over({ThemeContext: {get_for_stage: () => context}}),
        Gio: over({File: {new_for_path: f => over({delete: () => fs.unlinkSync(f),
            make_symbolic_link: to => fs.symlinkSync(to, f)})}})}),
    ui: any(), misc: any(), byteArray: {toString: b => b.toString()}, lang: any(), mainloop: any(), signals: any()};
const global = over({stage: {}, logError: e => { throw new Error(e); }});
const at = new Function('imports', 'global', fs.readFileSync(source, 'utf8') +
    '\nreturn {enable, load: () => { try { context = St.ThemeContext.get_for_stage(0); } catch (e) {} load(); }};')(imports, global);
at.load();
context.scale_factor = 2;
at.load();
context.scale_factor = 1;
at.load();
try { at.enable(); } catch (e) { seen.enable = String(e); }
const before = seen.css.length;
if (seen.notify) { seen.notify(); seen.same = seen.css.length - before; context.scale_factor = 2; seen.notify(); }
seen.changed = seen.css.length - before;
console.log(JSON.stringify(seen));
"""


@unittest.skipUnless(shutil.which("node"), "node is unavailable")
class PicturesBySize(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        self.bar = self.home / "config/caramos/look/build/taskbar-1/strip.svg"
        self.frame = self.home / "theme/assets/menu.svg"
        for path in (self.bar, self.frame):
            path.parent.mkdir(parents=True)
            path.write_text(path.name, encoding="utf-8")
        (self.home / "config/caramos/look/cinnamon.css").write_text(
            f'a {{ border-image: url("file://{self.bar}") 28 28 28 28; }}\n'
            f'b {{ border-image: url("file://{self.frame}") 20 20 23 20; color: red; }}\n', encoding="utf-8")
        run = subprocess.run(["node", "-e", RUN, str(EXTENSION), str(self.home)], capture_output=True, text=True)
        self.assertEqual(0, run.returncode, run.stderr)
        self.seen = json.loads(run.stdout)

    def pictures(self, css: str) -> list[Path]:
        return [Path(p) for p in re.findall(r'url\("file://([^"]+)"\)', css)]

    def test_each_size_has_names_of_its_own_for_the_same_pictures(self) -> None:
        small, large, again = (self.pictures(css) for css in self.seen["css"][:3])
        for one, two, three, real in zip(small, large, again, (self.bar, self.frame), strict=True):
            self.assertNotEqual(one, two)
            self.assertEqual(one, three)
            self.assertEqual([real, real], [one.resolve(), two.resolve()])
        self.assertIn(" 20 20 23 20; color: red; }", self.seen["css"][1])

    def test_a_change_of_size_loads_the_stylesheet_again_at_once(self) -> None:
        self.assertEqual(0, self.seen.get("same"), self.seen.get("enable"))
        self.assertEqual(1, self.seen["changed"])


if __name__ == "__main__":
    unittest.main()
