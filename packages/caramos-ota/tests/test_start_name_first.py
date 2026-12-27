"""An app called exactly what is typed comes first in the Start menus of Cinnamon, then those whose name begins so: also
before an app opened a minute ago, and a page of the settings before an app that has the words among its keywords only."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOOKS = ROOT / "usr/share/caramos-ota/customize"
DESKTOP = ROOT.parent / "caramos-desktop"
MENU = "Cinnamenu@json"
NODE = shutil.which("node")
# Name, English name, keywords, curated words. The first is the app opened last.
APPS = [["Dung lượng ổ đĩa", "Disk Usage Analyzer", "", "trợ năng"], ["Trợ năng cho màn hình", "Screen Access", "", ""],
        ["Trợ năng", "Accessibility", "", ""], ["Bộ trợ năng", "Kit", "", ""], ["Ghi chú", "Notes", "", ""],
        ["Notes Extra", "Notes Extra", "", ""]]
RUN = """
const search = require(process.argv[1]);
const {apps, queries} = JSON.parse(require('fs').readFileSync(0));
const entries = apps.map(([name, englishName, keywords, curated]) =>
    ({id: englishName, name, fields: search.makeFields({name, englishName, keywords, curated})}));
const out = {found: {}, sorted: true, settings: []};
for (const query of queries) {
    const found = search.rank(query, entries, [apps[0][1], apps[5][1]]);
    out.found[query] = found.map(result => result.entry.name);
    // Cinnamenu sorts by the score once more.
    out.sorted = out.sorted && found.every((result, i) => i === 0 || found[i - 1].score >= result.score);
}
if (search.settingsFirst) {
    const apps = [{name: 'Dung lượng ổ đĩa'}, {name: 'Trợ năng nhanh'}];
    out.settings = [['trợ năng', apps.slice(0, 1)], ['trợ n', apps.slice(0, 1)], ['trợ năng', apps], ['trợ n', apps],
                    ['đĩa', apps]].map(([typed, some]) => search.settingsFirst(typed, some, [{name: 'Trợ năng'}]));
}
// Mint 27's page for accessibility has another name; people type the word of their telephone.
const id = 'cinnamon-settings-accessibility.desktop';
const page = {id, name: 'Khả năng Truy cập', fields: search.makeFields({name: 'Khả năng Truy cập', englishName: 'Accessibility',
              keywords: 'kính phóng đại;nói chuyện;truy cập', curated: search.EXTRA_KEYWORDS[id] || ''})};
out.page = ['trợ năng', 'tro nang'].map(typed => search.rank(typed, [page]).length);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "needs node")
class NameFirstTests(unittest.TestCase):
    def check(self, module: Path) -> dict:
        queries = ["trợ năng", "tro nang", "tronang", "trợ n", "notes"]
        result = subprocess.run([NODE, "-e", RUN, str(module)], input=json.dumps({"apps": APPS, "queries": queries}),
                                text=True, capture_output=True, timeout=60)
        self.assertEqual("", result.stderr)
        out = json.loads(result.stdout)
        for query in ("trợ năng", "tro nang", "tronang", "trợ n"):
            with self.subTest(query):
                self.assertEqual(["Trợ năng", "Trợ năng cho màn hình"], out["found"][query][:2])
        # The English name is a name too: exactly it before one that begins so and was opened lately.
        self.assertEqual("Ghi chú", out["found"]["notes"][0])
        self.assertTrue(out["sorted"])
        self.assertEqual([1, 1], out["page"])
        return out

    def test_the_menus_of_caramos_looks(self) -> None:
        out = self.check(LOOKS / "caramosSearch.js")
        # The Windows Start has the settings in a group of their own: above the apps when a name there fits better.
        self.assertEqual([True, True, True, False, False], out["settings"])

    @unittest.skipUnless(DESKTOP.is_dir(), "caramos-desktop is not in the source package")
    def test_the_classic_menu(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "5.8/caramosSearch.js"
            target.parent.mkdir()
            shutil.copy(DESKTOP / f"vendor/spices/files/{MENU}/5.8/caramosSearch.js", target)
            for patch in sorted((DESKTOP / f"series/resolute/vendor/spices/patches/{MENU}").glob("*.patch")):
                if "caramosSearch.js" not in patch.read_text(encoding="utf-8"):
                    continue  # for another file of the menu
                subprocess.run(["patch", "-p1", "--fuzz=0", "--quiet", f"--directory={folder}", f"--input={patch}"], check=True)
            self.check(target)


class WindowsStartTests(unittest.TestCase):
    def test_the_windows_start_asks_which_group_comes_first(self) -> None:
        text = (LOOKS / "winstart.js").read_text(encoding="utf-8")
        self.assertIn("caramosSearch.settingsFirst(typed, apps, settings)", text)
        # Its settings are found by their own text: with the words people type for them, as everywhere else.
        self.assertRegex(text, r"hay: fold\(`[^`]*\$\{caramosSearch\.EXTRA_KEYWORDS\[id\] \|\| ''\}`\)")
        self.assertIn("caramosSearch.nameMatch(typed, b.name) - caramosSearch.nameMatch(typed, a.name)", text)


if __name__ == "__main__":
    unittest.main()
