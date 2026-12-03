"""Migration 20261203100000_start_menu_search: Cinnamenu searches with caramosSearch.js (đ folded, every typed word
matched from a word's start, the name first, apps from the App Center for what is not installed), emoji only after
"e ", the home folder only from the third letter once typing pauses.

The ranking itself is JavaScript; SearchTests run it in node when the computer has node (not on Launchpad)."""

from __future__ import annotations

import importlib
import importlib.util
import json
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

migration = importlib.import_module("caramos_ota_update.migrations.20261203100000_start_menu_search.migration")
composing = importlib.import_module("caramos_ota_update.migrations.20261105120100_search_menu_while_composing.migration")

# The lines of Cinnamenu 5.8's applet.js the change goes into, as the Cinnamenu of 2026-10-30 (version 5.7, the
# 1.4.0 and later ISOs) has them.
APPLET = """const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const {_, graphemeBaseChars, searchStr} = require('./utils');
const {Display} = require('./display');

class CinnamenuApplet extends TextIconApplet {
    _doSearch(pattern_raw, thisSearchId) {
        const pattern = graphemeBaseChars(pattern_raw).toLocaleUpperCase().trim();
        let applicationResults = [];
        let fileResults = [];
        if (!PREFIX_USED) {
            applicationResults = this.apps.searchApplications(pattern);
            fileResults = this.searchFavoriteFiles(pattern);
        }
        const showResults = () => {
            let resultsStr = "";
            applicationResults.forEach(result => resultsStr += result.name);
            fileResults.forEach(result => resultsStr += result.name);
            this.display.appsView.populate_init(calculatorResult);
            if (applicationResults.length > 0) {
                this.display.appsView.populate_add(applicationResults, _('Applications'));
            }
            if (fileResults.length > 0) {
                this.display.appsView.populate_add(fileResults, _('Files'));
            }
        };
        //---emoji search------
        if (pattern.length > 2 && this.settings.enableEmojiSearch && !PREFIX_USED ||
                                                    EMOJI_PREFIX && pattern.length >= 4) {
            emojiResults.sort((a, b) => a.score < b.score);
        }
        //----home folder search--------
        Meta.later_add(Meta.LaterType.IDLE, () => {
            if (!(pattern.length > 1 && this.settings.searchHomeFolder && !PREFIX_USED ||
                                                FILE_PREFIX && pattern.length >= 3)) {
                return;
            }
        });
        showResults();
    }
}
"""
# The Cinnamenu of 2025-11-30 (the 1.3.x ISOs): no check for unchanged results, the emoji sort with two spaces.
APPLET_OLD = (APPLET.replace("            applicationResults.forEach(result => resultsStr += result.name);\n", "")
              .replace("emojiResults.sort((a, b) => a.score", "emojiResults.sort((a, b) =>  a.score"))
UTILS = """const graphemeBaseChars = s =>
//decompose and remove discritics
            s.normalize('NFKD').replace(/[\\u0300-\\u036F\\u1AB0-\\u1AFF\\u1DC0-\\u1DFF]/g, "");

const searchStr = (q, str, noFuzzySearch = false, noSubStringSearch = false) => {
    return 0;
};
"""


class PatchTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "Cinnamenu@json"
        self.current = self.root / "5.8"
        self.other = self.root / "4.0"
        for version, applet, utils in ((self.current, APPLET, UTILS), (self.other, "const x = 1;\n", "// old\n")):
            version.mkdir(parents=True)
            (version / "applet.js").write_text(applet, encoding="utf-8")
            (version / "utils.js").write_text(utils, encoding="utf-8")
        for name, value in (("CINNAMENU", self.root), ("SYSTEMD_RUNTIME", Path(folder.name) / "no-systemd")):
            patcher = mock.patch.object(migration, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def read(self, folder: Path, name: str) -> str:
        return (folder / name).read_text(encoding="utf-8")

    def test_cinnamenu_searches_with_caramos_search(self) -> None:
        migration.run(MigrationContext())
        applet, utils = self.read(self.current, "applet.js"), self.read(self.current, "utils.js")
        self.assertEqual(migration.MODULE.read_bytes(), (self.current / "caramosSearch.js").read_bytes())
        self.assertIn("const caramosSearch = require('./caramosSearch');", applet)
        self.assertIn("applicationResults = caramosSearch.searchApps(this, pattern_raw);", applet)
        self.assertIn("caramosAppCenter = caramosSearch.appCenterResults(this, pattern_raw, applicationResults);", applet)
        self.assertNotIn("this.apps.searchApplications(pattern)", applet)
        # The App Center's apps come right below the installed ones, and count when results are compared.
        self.assertLess(applet.index("_('Applications')"), applet.index("caramosAppCenter.title"))
        self.assertLess(applet.index("caramosAppCenter.title"), applet.index("_('Files')"))
        self.assertIn("caramosAppCenter.results.forEach(result => resultsStr += result.name);", applet)
        # Emoji only after "e ", sorted the best first.
        self.assertIn("if (false && this.settings.enableEmojiSearch ||\n"
                      "                                                    EMOJI_PREFIX && pattern.length >= 4) {",
                      applet)
        self.assertIn("emojiResults.sort((a, b) => b.score - a.score);", applet)
        # The home folder from the third letter, 300 ms after the last key.
        self.assertIn("GLib.timeout_add(GLib.PRIORITY_DEFAULT, 300, () => {\n"
                      "            if (!(pattern.length > 2 && this.settings.searchHomeFolder", applet)
        self.assertNotIn("Meta.later_add(Meta.LaterType.IDLE, () => {\n            if (!(pattern.length > 1", applet)
        # utils.js: searchStr is CaramOS's, đ folds to d.
        self.assertIn("require('./caramosSearch'))\n        .textScore(q, str, noFuzzySearch, noSubStringSearch);",
                      utils)
        self.assertIn(".replace(/đ/g, 'd').replace(/Đ/g, 'D');", utils)
        self.assertIn("const cinnamenuSearchStr = (q, str", utils)
        # Another version folder stays as it was.
        self.assertEqual("const x = 1;\n", self.read(self.other, "applet.js"))
        self.assertFalse((self.other / "caramosSearch.js").exists())

    def test_the_cinnamenu_of_the_1_3_isos_too(self) -> None:
        (self.current / "applet.js").write_text(APPLET_OLD, encoding="utf-8")
        migration.run(MigrationContext())
        applet = self.read(self.current, "applet.js")
        self.assertIn("caramosSearch.searchApps(this, pattern_raw)", applet)
        self.assertIn("emojiResults.sort((a, b) => b.score - a.score);", applet)
        self.assertNotIn("caramosAppCenter.results.forEach", applet)   # it had no check for unchanged results

    def test_twice_changes_nothing_more_but_refreshes_the_module(self) -> None:
        migration.run(MigrationContext())
        first = self.read(self.current, "applet.js"), self.read(self.current, "utils.js")
        (self.current / "caramosSearch.js").write_text("// older\n", encoding="utf-8")
        migration.run(MigrationContext())
        self.assertEqual(first, (self.read(self.current, "applet.js"), self.read(self.current, "utils.js")))
        self.assertEqual(migration.MODULE.read_bytes(), (self.current / "caramosSearch.js").read_bytes())

    def test_another_cinnamenu_stays_as_it_is(self) -> None:
        changed = APPLET.replace("this.apps.searchApplications(pattern)", "this.apps.search(pattern)")
        (self.current / "applet.js").write_text(changed, encoding="utf-8")
        migration.run(MigrationContext())
        self.assertEqual(changed, self.read(self.current, "applet.js"))
        self.assertEqual(UTILS, self.read(self.current, "utils.js"))
        self.assertFalse((self.current / "caramosSearch.js").exists())

    def test_dry_run(self) -> None:
        migration.run(MigrationContext(dry_run=True))
        self.assertEqual(APPLET, self.read(self.current, "applet.js"))
        self.assertEqual(UTILS, self.read(self.current, "utils.js"))
        self.assertFalse((self.current / "caramosSearch.js").exists())

    def test_logged_in_users_get_the_new_menu(self) -> None:
        with mock.patch.object(migration, "SYSTEMD_RUNTIME", self.root), \
                mock.patch.object(composing, "_reload_in_sessions") as reload:
            migration.run(MigrationContext())
            migration.run(MigrationContext())
        reload.assert_called_once()

    def test_the_runner_can_load_it(self) -> None:
        # MigrationRunner._load_module does not put the module in sys.modules (a @dataclass fails there).
        spec = importlib.util.spec_from_file_location("caramos_ota_migration_test", migration.MODULE.with_name(
            "migration.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertTrue(callable(module.run))

    def test_the_manifest(self) -> None:
        manifest = json.loads(migration.MODULE.with_name("manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["cinnamon"], manifest["desktops"])
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))


NODE = shutil.which("node")

# Apps as Cinnamon gives them in Vietnamese, with their English names (the desktop file's Name).
APPS = [
    {"id": "cinnamon-settings.desktop", "name": "Cài đặt Hệ thống", "englishName": "System Settings",
     "keywords": ["Tuỳ chỉnh"], "command": ["cinnamon-settings"], "description": "Trung tâm Điều khiển",
     "curated": "control panel, bảng điều khiển, settings"},
    {"id": "cinnamon-settings-keyboard.desktop", "name": "Bàn phím", "englishName": "Keyboard",
     "keywords": ["phím tắt"], "command": ["keyboard"], "description": "Quản lý cài đặt bàn phím và phím tắt"},
    {"id": "org.gnome.Calculator.desktop", "name": "Máy tính bỏ túi", "englishName": "Calculator",
     "keywords": ["tính", "toán"], "command": ["Calculator", "gnome-calculator"], "description": "Thực hiện tính toán",
     "curated": "calculator, tính toán"},
    {"id": "org.gnome.Calendar.desktop", "name": "Lịch", "englishName": "Calendar", "keywords": ["sự kiện", "nhắc"],
     "command": ["Calendar"], "description": "Lịch và nhắc việc"},
    {"id": "org.gnome.clocks.desktop", "name": "Đồng hồ", "englishName": "Clocks", "keywords": ["giờ", "báo thức"],
     "command": ["clocks"], "description": "Đồng hồ thế giới, báo thức"},
    {"id": "cinnamon-settings-power.desktop", "name": "Quản lý Nguồn điện", "englishName": "Power Management",
     "keywords": ["pin"], "command": ["power"], "description": "Quản lý nguồn điện"},
    {"id": "cinnamon-settings-themes.desktop", "name": "Giao diện", "englishName": "Themes", "keywords": [],
     "command": ["themes"], "description": "Chọn giao diện"},
    {"id": "cinnamon-network-panel.desktop", "name": "Mạng", "englishName": "Network", "keywords": ["mạng"],
     "command": ["network"], "description": "Quản lý cài đặt mạng", "curated": "wifi, internet"},
    {"id": "org.fcitx.Fcitx5.Addon.Lotus.Settings.desktop", "name": "Cài đặt Fcitx5 Lotus",
     "englishName": "Fcitx5 Lotus Settings", "keywords": [], "command": ["Settings"], "description": "",
     "curated": "gõ tiếng việt, bộ gõ, unikey, evkey, telex, vni"},
    {"id": "firefox.desktop", "name": "Trình duyệt web Firefox", "englishName": "Firefox Web Browser",
     "keywords": ["internet"], "command": ["firefox"], "description": "Duyệt web"},
    {"id": "gufw.desktop", "name": "Cấu hình tường lửa", "englishName": "Firewall Configuration", "keywords": [],
     "command": ["gufw"], "description": "Cấu hình tường lửa"},
    {"id": "org.gnome.seahorse.Application.desktop", "name": "Mật khẩu và Chìa khóa",
     "englishName": "Passwords and Keys", "keywords": ["password"], "command": ["seahorse"],
     "description": "Quản lý các mật khẩu"},
]
CATALOG = {"apps": [
    {"id": "zalo-full", "name": "Zalo", "summary": {"vi": "Nhắn tin, gọi thoại", "en": "Messages, calls"},
     "install": {"recipe": "zalo-full"}},
    {"id": "google-chrome", "name": "Google Chrome", "summary": {"vi": "Trình duyệt của Google", "en": "Browser"},
     "install": {"recipe": "google-chrome"}},
    {"id": "onlyoffice", "name": "ONLYOFFICE", "summary": {"vi": "Văn bản, bảng tính", "en": "Documents"},
     "install": {"flatpak": "org.onlyoffice.desktopeditors"}},
    {"id": "libreoffice", "name": "LibreOffice", "summary": {"vi": "Bộ văn phòng", "en": "Office suite"},
     "install": {"flatpak": "org.libreoffice.LibreOffice"}},
    {"id": "firefox", "name": "Firefox", "summary": {"vi": "Trình duyệt", "en": "Browser"},
     "install": {"preinstalled": True}},
]}
ALTERNATIVES = {"software": [
    {"slug": "microsoft-word", "name": "Microsoft Word", "keys": ["word", "winword"], "alternatives": [
        {"name": "AbiWord", "flatpak_id": "com.abisource.AbiWord", "is_same": False, "score": 0},
        {"name": "LibreOffice", "flatpak_id": "org.libreoffice.LibreOffice", "is_same": False, "score": 0},
        {"name": "ONLYOFFICE", "flatpak_id": "org.onlyoffice.desktopeditors", "is_same": False, "score": 0}]},
    {"slug": "unikey", "name": "UniKey", "keys": ["unikey"], "alternatives": [
        {"name": "Fcitx 5", "flatpak_id": "org.fcitx.Fcitx5", "is_same": False, "score": 0}]},
    {"slug": "google-chrome", "name": "Google Chrome", "keys": ["chrome"], "alternatives": [
        {"name": "Google Chrome", "flatpak_id": "com.google.Chrome", "is_same": True, "score": 0},
        {"name": "Firefox", "flatpak_id": "org.mozilla.firefox", "is_same": False, "score": 0}]},
]}

RUN = """
const s = require(process.argv[1]);
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const entries = input.apps.map(app => ({id: app.id, name: app.name, fields: s.makeFields(app)}));
const installed = app => !!(app.install && app.install.flatpak === 'org.libreoffice.LibreOffice');
const out = {};
for (const query of input.queries) {
    out[query] = s.rank(query, entries, input.recent).map(result => result.entry.name);
}
for (const query of input.suggest) {
    out['suggest:' + query] = s.suggest(query, input.catalog, input.alternatives, installed)
        .map(item => item.name + (item.instead ? ' / ' + item.instead : ''));
}
for (const [query, text, noTypos, noInside] of input.texts) {
    out['text:' + query + ':' + text] = s.textScore(query, text, noTypos, noInside);
}
out.fold = s.fold('Đường ĐI đến Thư Mục');
out.links = s.suggest('word', input.catalog, input.alternatives, installed).concat(s.suggest('zalo', input.catalog,
    input.alternatives, installed)).map(s.appCenterLink);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "needs node")
class SearchTests(unittest.TestCase):
    results: dict = {}

    @classmethod
    def setUpClass(cls) -> None:
        queries = ["cai dat", "cài đặt", "CAI DAT", "caidat", "dien", "dong ho", "may tinh", "calc", "calculator",
                   "settings", "setings", "nhac", "word", "fire", "unikey", "go tieng viet", "wifi", "control panel",
                   "zzz", "lich"]
        texts = [["CAI DAT", "calendar date", True, False], ["REPORT", "bao-cao-report.docx", True, True],
                 ["EPOR", "reports.docx", True, True], ["DONG", "Đồng hồ", False, False]]
        payload = {"apps": APPS, "queries": queries, "recent": ["org.gnome.Calendar.desktop"],
                   "suggest": ["zalo", "chrome", "word", "unikey", "fire", "lo"], "catalog": CATALOG,
                   "alternatives": ALTERNATIVES, "texts": texts}
        output = subprocess.run([NODE, "-e", RUN, str(migration.MODULE)], input=json.dumps(payload), text=True,
                                capture_output=True, check=True, timeout=60).stdout
        cls.results = json.loads(output)

    def top(self, query: str) -> str:
        found = self.results[query]
        return found[0] if found else ""

    def test_accents_and_d_are_folded(self) -> None:
        self.assertEqual("duong di den thu muc", self.results["fold"])
        for query in ("cai dat", "cài đặt", "CAI DAT", "caidat"):
            self.assertEqual("Cài đặt Hệ thống", self.top(query), query)
            self.assertLess(self.results[query].index("Cài đặt Fcitx5 Lotus"),
                            self.results[query].index("Bàn phím") if "Bàn phím" in self.results[query] else 99)
        self.assertEqual({"Giao diện", "Quản lý Nguồn điện"}, set(self.results["dien"][:2]))
        self.assertEqual("Đồng hồ", self.top("dong ho"))

    def test_names_first_english_names_too(self) -> None:
        self.assertEqual("Máy tính bỏ túi", self.top("may tinh"))
        self.assertEqual("Máy tính bỏ túi", self.top("calc"))
        self.assertEqual("Máy tính bỏ túi", self.top("calculator"))
        self.assertEqual("Cài đặt Hệ thống", self.top("settings"))
        self.assertEqual("Cài đặt Hệ thống", self.top("setings"))       # one letter wrong in a name
        self.assertEqual("Trình duyệt web Firefox", self.top("fire"))
        self.assertEqual("Cài đặt Hệ thống", self.top("control panel"))
        self.assertEqual("Cài đặt Fcitx5 Lotus", self.top("unikey"))
        self.assertEqual("Cài đặt Fcitx5 Lotus", self.top("go tieng viet"))
        self.assertEqual("Mạng", self.top("wifi"))

    def test_no_loose_matches(self) -> None:
        self.assertEqual([], self.results["zzz"])
        self.assertNotIn("Mạng", self.results["word"])                    # Cinnamenu's letters in any order
        self.assertEqual(["Lịch"], self.results["nhac"])                   # nhắc, a keyword of Lịch
        self.assertEqual(0, self.results["text:CAI DAT:calendar date"])   # both words, not one of two
        self.assertEqual(0, self.results["text:EPOR:reports.docx"])        # files: words from their start only
        self.assertGreater(self.results["text:REPORT:bao-cao-report.docx"], 1)
        self.assertGreater(self.results["text:DONG:Đồng hồ"], 1)

    def test_apps_opened_lately_first_among_equals(self) -> None:
        self.assertEqual("Lịch", self.top("lich"))

    def test_apps_from_the_app_center(self) -> None:
        self.assertEqual(["Zalo"], self.results["suggest:zalo"])
        # Chrome itself first, from the catalog (installed its own way), then what stands in for it; Firefox is
        # already on the computer.
        self.assertEqual(["Google Chrome"], self.results["suggest:chrome"])
        # Word: the catalog's apps before one from Flathub only; LibreOffice is installed.
        self.assertEqual(["ONLYOFFICE / Microsoft Word", "AbiWord / Microsoft Word"], self.results["suggest:word"])
        self.assertEqual([], self.results["suggest:unikey"])               # CaramOS types Vietnamese already
        self.assertEqual([], self.results["suggest:fire"])                 # Firefox comes with CaramOS
        self.assertEqual([], self.results["suggest:lo"])                   # too short to suggest anything

    def test_suggestions_open_the_app_center_by_install_links(self) -> None:
        # Flathub ids for apps from Flathub (any App Center), the catalog id for one the App Center installs its own
        # way (App Center 0.7.0): links.parse_link of caramos-app-center takes both.
        self.assertEqual(["caramos-app://install/org.onlyoffice.desktopeditors",
                          "caramos-app://install/com.abisource.AbiWord", "caramos-app://install/zalo-full"],
                         self.results["links"])


@unittest.skipUnless(NODE, "needs node")
class ModuleTests(unittest.TestCase):
    def test_gjs_parses_it_as_node_does(self) -> None:
        # Cinnamon loads the file with gjs; the part outside functions must not use what only node has.
        source = migration.MODULE.read_text(encoding="utf-8")
        self.assertNotIn("require(", source.split("// ---- inside Cinnamon")[0].replace("require('./", ""))
        subprocess.run([NODE, "--check", str(migration.MODULE)], check=True, timeout=60)
        gjs = shutil.which("gjs")
        if gjs:
            check = textwrap.dedent(f"""
                const module = {{exports: {{}}}};
                {source}
                print(Object.keys(module.exports).length);
            """)
            out = subprocess.run([gjs, "-c", check], capture_output=True, text=True, timeout=60)
            self.assertEqual(0, out.returncode, out.stderr)


if __name__ == "__main__":
    unittest.main()
