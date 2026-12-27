"""The Start menus of Cinnamon with Vietnamese typing on: "term" comes as "tẻm" and still finds the terminal, in the menus
of CaramOS Looks and in the classic one of CaramOS 2.x (the resolute patches of Cinnamenu)."""

from __future__ import annotations

import json
import re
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
APPS = [["Trình dòng lệnh", "Terminal", "shell;prompt"], ["Màn hình", "Display", "resolution"], ["Bàn phím", "Keyboard", ""],
        ["Ghi chú", "Notes", "window"], ["Máy in", "Printers", ""], ["Trình soạn thảo", "Text Editor", "word"],
        ["Khôi phục", "Timeshift", "backup"]]
RUN = """
const search = require(process.argv[1]);
const {apps, queries, catalog} = JSON.parse(require('fs').readFileSync(0));
const entries = apps.map(([name, englishName, keywords]) =>
    ({id: englishName, name, fields: search.makeFields({name, englishName, keywords})}));
const out = {};
for (const query of queries) out[query] = search.rank(query, entries).map(found => found.entry.id);
out.suggest = search.suggest('photóhop', catalog, null, () => false).map(found => found.name);
// 1.0 is STRONG_SUGGESTION: a suggestion that strong takes the weaker apps of the menu out of the list.
out.strong = ['tẻm', 'term'].map(query => search.suggest(query, catalog, null, () => false).some(found => found.score >= 1.0));
console.log(JSON.stringify(out));
"""
FOUND = {"tẻm": "Terminal", "tẻminal": "Terminal", "TẺM": "Terminal", "díplay": "Display", "keyboảd": "Keyboard",
         "nóte": "Notes", "timéhift": "Timeshift", "timéhìt": "Timeshift", "ưindow": "Notes", "ửod": "Text Editor",
         "wỏd": "Text Editor", "term": "Terminal", "màn hình": "Display", "máy in": "Printers"}


@unittest.skipUnless(NODE, "needs node")
class TelexSearchTests(unittest.TestCase):
    def check(self, module: Path) -> None:
        queries = [*FOUND, "tềm", "wíd"]
        catalog = {"apps": [{"id": "photoshop", "name": "Photoshop"}, {"id": "wezterm", "name": "WezTerm"}]}
        payload = {"apps": APPS, "queries": queries, "catalog": catalog}
        result = subprocess.run([NODE, "-e", RUN, str(module)], input=json.dumps(payload), text=True, capture_output=True,
                                timeout=60)
        self.assertEqual("", result.stderr)
        found = json.loads(result.stdout)
        self.assertEqual({query: [name] for query, name in FOUND.items()}, {query: found[query] for query in FOUND})
        self.assertEqual(([], []), (found["tềm"], found["wíd"]))  # no key of these marks makes a word of a name
        self.assertEqual(["Photoshop"], found["suggest"])
        # WezTerm found through "tẻm" does not push the terminal of the menu out, as it does for "term" typed so.
        self.assertEqual([False, True], found["strong"])

    def test_the_menus_of_caramos_looks(self) -> None:
        self.check(LOOKS / "caramosSearch.js")

    def test_these_menus_search_what_was_typed_with_its_marks(self) -> None:
        for name in ("launcher.js", "launchpad.js", "winstart.js"):
            text = (LOOKS / name).read_text(encoding="utf-8")
            with self.subTest(name):
                self.assertEqual(["typed", "typed"], re.findall(r"caramosSearch\.(?:rank|appCenterApps)\((\w+),", text))
                self.assertIn("const q = fold(typed);", text)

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


if __name__ == "__main__":
    unittest.main()
