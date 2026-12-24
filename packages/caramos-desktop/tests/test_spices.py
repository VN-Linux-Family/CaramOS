"""The Start menu (Cinnamenu), Weather and Blur Overview: vendor/spices/ and what tools/spices.py builds from it
(TC-CIN-05, decision B-skel).

The built tree is checked first, without a package build; the tests at the end read the real .deb. The four CaramOS
patches of the Start menu are compared with caramos-ota's migrations in
tools/qa/tests/test_spice_patches_match_migrations.py, because this package's tests do not have caramos-ota's code.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path

from harness import FakeRoot, debs, ota_deb, require_tools

PACKAGE_DIR = Path(__file__).resolve().parents[1]
TOOL = PACKAGE_DIR / "tools/spices.py"
SOURCE = PACKAGE_DIR / "vendor/spices"
sys.path.append(str(TOOL.parent))  # last, so that no name of that folder hides one of these tests

import spices  # noqa: E402

PACKAGE = "caramos-settings-cinnamon"
START_MENU, WEATHER, BLUR = "Cinnamenu@json", "weather@mockturtl", "blur-overview@nailfarmer.nailfarmer.com"
FOLDERS = {
    START_MENU: f"usr/share/cinnamon/applets/{START_MENU}",
    WEATHER: f"usr/share/cinnamon/applets/{WEATHER}",
    BLUR: f"usr/share/cinnamon/extensions/{BLUR}",
}
LOCALE = "usr/share/locale"
SKEL_LOCALE = "etc/skel/.local/share/locale"

# The five files of the Start menu that CaramOS changes, as every machine on 1.5.4 has them (the ISO, sha256).
START_MENU_ON_MACHINES = {
    "5.8/applet.js": "1b046eb9b84b757b2b1cc84d55dafdbbab0fa8ead86439595624351b74e545b4",
    "5.8/appsview.js": "2605be1369f49896e0466c509d77a2c1eb92ca09c38fd2589b6bb16a26233640",
    "5.8/display.js": "d7e0882d78e31cbc87ae0c8b769f8c52e50756391010483fc06da9837933c89e",
    "5.8/utils.js": "5e3a81448c9a21a56334487fcee27ab81b1d04b857653f02dce6f8cca8cb3b0f",
    "5.8/caramosSearch.js": "86b9eb979d007a921f3774f958336c4fc4dddfafb9f8a789c904b0d3ed8390ba",
}
# What 1.6.0 changes after that (data/known-checksums.tsv, ota:1.6.0).
START_MENU_SINCE_1_6_0 = {
    "5.8/applet.js": "e94b1648486aa3a3ed9df0e2461219e413291da668ab8d00ff1ee3a5a8585cce",
    "5.8/categoriesview.js": "cd61cd335e07e2b7e10f5f9a772aedc2a08679478ce0567be20e31f8d16a92ef",
}
# Cinnamon compares the md5 of this file with the one it kept in each account's settings of the Start menu.
SETTINGS_ON_MACHINES = "f005719f497b604dded8d3dd6c027cf391c1df0a3ec19b51add3b6d63f4abdf6"
# Upstream files that are not kept because nobody clearly allows passing them on or because nothing uses them
# (sources.json has the reasons), by git object id. They are not in this repository; the ids are enough to notice them,
# and to prove everything next to them.
# CaramOS's logo is at 5.8/icon.png on every machine, so the id of upstream's file there is not known.
LEFT_OUT = {
    START_MENU: {
        "5.8/icon.png": None,
        "icon.svg": "aae7aec78edae1f1937bb640e6967667bff46186",
        "icons/ask.png": "d383f581b18c4785fec996b047a0f2da042354b3",
        "icons/bing_icon.png": "c3f055fa97bd3803ccc41afb22ed278cac8d2530",
        "icons/brave.png": "2404a7579797064388896ab5e7db1eba948c1bdf",
        "icons/duckgo_icon.png": "f7b0d938432ceda5f1d4ab94706db45338316392",
        "icons/ecosia.png": "9dd537d783b56b8fecd0eb7ca6893fde1ecaed94",
        "icons/google_icon.png": "e2978db07a5f4b3dc737d6af67df2215f9ae3914",
        "icons/qwant.png": "a5a4682c1382102c7427d6bf296ddceeca9c4ff0",
        "icons/search.png": "d9d6d8f480628e1ab93de22effe89b7e360dca55",
        "icons/startpage.png": "fc60d0b189800ed48a8fc67e5efd70292fb56f45",
        "icons/yahoo_icon.png": "967a759281671c712fdbe2a246655b274c5bfe66",
    },
    WEATHER: {
        "icons/custom-up-arrow-symbolic.svg": "7a97e79a613185f55bef1808aec336e3d264a027",
        "icons/custom-down-arrow-symbolic.svg": "7086ff5c278f50209529c76b7fc2e327a61e6875",
        "icons/custom-left-arrow-symbolic.svg": "ba563de8338a294fc71fe833b93a659d43008264",
        "icons/custom-right-arrow-symbolic.svg": "c3e84a23c8ada52876fd2a2a3c75519813451e89",
        "arrow-icons/north-arrow-weather-symbolic.svg": "db3af8a4293eea2322c8424cf3b8ee5e8df4cfcb",
        "arrow-icons/north-east-arrow-weather-symbolic.svg": "269a08e72e809c193323d475dd742f89f2cc00da",
        "arrow-icons/east-arrow-weather-symbolic.svg": "bf822fc2f59138a4411294f5f1a2a6e33eecc3e6",
        "arrow-icons/south-east-arrow-weather-symbolic.svg": "38c556790e6cd342a71b1caa2aedf345373a6069",
        "arrow-icons/south-arrow-weather-symbolic.svg": "6dfd14087a67b67630a82f39828f14abae4e083b",
        "arrow-icons/south-west-arrow-weather-symbolic.svg": "111e67c2d3f1b72f0fad0502b9fc139a99a02efb",
        "arrow-icons/west-arrow-weather-symbolic.svg": "43ad746f716ba0c4e1056780e8ff9c4c3bee7b10",
        "arrow-icons/north-west-arrow-weather-symbolic.svg": "1015e24a3971af099de4f3858d8b17fa63b9088d",
    },
    BLUR: {},
}
LEFT_OUT_IDS = {oid for paths in LEFT_OUT.values() for oid in paths.values() if oid}
# The commit's ids of the folders where some files are kept and some of these are not.
COMMIT_FOLDERS = {
    (WEATHER, "icons"): "1de92175bd95a17a45a3f769af0ee70f21f16d14",
    (WEATHER, "arrow-icons"): "049d3909517e728a38242d26b54e542b471c58cb",
}
# The one upstream file that is another revision than the pinned commit's (vendor/spices/README.md).
OTHER_REVISION = {START_MENU: {"po/da.po": "bfa79a554908818de8c6699a001aa4807d2e59c8"}, WEATHER: {}, BLUR: {}}
LOGO = "/usr/share/pixmaps/caramos-logo.png"
LOGO_SHA256 = "881260054c28567070a85d1daf69d8e55c38a6183d8bc88f6e514734b95be44c"
# Started by the applets by their path, so they must be executable.
PROGRAMS = {
    f"{FOLDERS[START_MENU]}/5.8/search.py",
    f"{FOLDERS[START_MENU]}/5.8/searchHistory.py",
    f"{FOLDERS[START_MENU]}/5.8/getFavicons.py",
    f"{FOLDERS[START_MENU]}/5.8/rar.sh",
    f"{FOLDERS[WEATHER]}/3.8/AlertsWindow.py",
    f"{FOLDERS[WEATHER]}/3.8/LogSaver.py",
}
LANGUAGES = {START_MENU: 42, WEATHER: 38, BLUR: 16}
# The catalogs that new home folders get a link to.
NEW_HOME_LINKS = [f"vi/LC_MESSAGES/{uuid}.mo" for uuid in FOLDERS]
# One text of each program that shows texts, in English and in the Vietnamese its catalog has.
TEXTS = {
    f"{FOLDERS[START_MENU]}/5.8/utils.js": ("All applications", "Tất cả ứng dụng"),
    f"{FOLDERS[START_MENU]}/5.8/search.py": ("Stop", "Dừng"),
    f"{FOLDERS[WEATHER]}/3.8/weather-applet.js": ("Feels Like", "Cảm giác như"),
    f"{FOLDERS[WEATHER]}/3.8/AlertsWindow.py": ("Weather Applet Alerts", "Cảnh báo Tiện ích Thời tiết"),
    f"{FOLDERS[WEATHER]}/3.8/LogSaver.py": ("Save to File", "Lưu vào Tệp"),
}

# How the running applets look a text up: Cinnamon's gettext is the C library's.
JS_LOOKUP = """
import json, locale, sys
folder, bound, asked, texts = json.load(sys.stdin)
locale.setlocale(locale.LC_ALL, "")
locale.bindtextdomain(bound, folder)
locale.bind_textdomain_codeset(bound, "UTF-8")
print(json.dumps([locale.dgettext(asked, text) for text in texts]))
"""
# How the Python programs do: they call gettext.install() and then _().
PY_LOOKUP = """
import gettext, json, sys
folder, domain, _, texts = json.load(sys.stdin)
gettext.install(domain, folder)
print(json.dumps([__builtins__.__dict__["_"](text) for text in texts]))
"""

# What a build is told by its changelog, a test by `make test` (tools/series.py).
SERIES = {"CARAMOS_SERIES": os.environ["CARAMOS_SERIES"]} if os.environ.get("CARAMOS_SERIES") else {}
BUILT: Path  # the tree built once for all tests that only read it


def run_tool(out: Path, tool: Path = TOOL) -> subprocess.CompletedProcess[str]:
    """tools/spices.py as debian/build.d/20-spices runs it, in an environment like Launchpad's."""
    env = {"PATH": "/usr/bin:/bin", "HOME": "/sbuild-nonexistent", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", **SERIES}
    command = [sys.executable, "-I", str(tool), "build", str(out)]
    return subprocess.run(command, capture_output=True, text=True, env=env, check=False)


def setUpModule() -> None:
    global BUILT
    require_tools("git", "msgfmt", "patch")
    BUILT = Path(unittest.enterModuleContext(tempfile.TemporaryDirectory(prefix="caramos-spices-"))) / "tree"
    result = run_tool(BUILT)
    if result.returncode != 0 or result.stdout or result.stderr:
        raise AssertionError(f"exit {result.returncode}\n{result.stdout}{result.stderr}")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def files(top: Path) -> dict[str, Path]:
    """Every file and link below top, by its path from there."""
    return {str(path.relative_to(top)): path for path in sorted(top.rglob("*")) if path.is_symlink() or path.is_file()}


def snapshot(top: Path) -> dict[str, tuple[int, bytes | str]]:
    """Path -> mode and content (or the target of a link) of everything below top."""
    found: dict[str, tuple[int, bytes | str]] = {}
    for path in sorted(top.rglob("*")):
        mode = stat.S_IMODE(path.lstat().st_mode)
        content = os.readlink(path) if path.is_symlink() else path.read_bytes() if path.is_file() else ""
        found[str(path.relative_to(top))] = (mode, content)
    return found


def shipped(top: Path) -> dict[str, tuple[int, bytes | str]]:
    """The files of snapshot(top), without what dh_strip_nondeterminism writes again in a .deb: the dates inside
    pictures and catalogs."""
    found = {name: item for name, item in snapshot(top).items() if not (top / name).is_dir()}
    return {name: (mode, "" if name.endswith((".png", ".mo")) else content) for name, (mode, content) in found.items()}


def built_texts() -> Iterator[tuple[str, str]]:
    """Path and content of every text file of the built applets and extension."""
    for folder in FOLDERS.values():
        for name, path in files(BUILT / folder).items():
            if path.suffix != ".png":
                yield f"{folder}/{name}", path.read_text(encoding="utf-8", errors="replace")


def lookup(program: str, texts: list[str], language: str, top: Path | None = None) -> list[str]:
    """What program shows for texts in a session of that language (vi_VN), in a home folder that has nothing.

    The domain and the folder are the ones written in the built program, only below top (the built tree).
    """
    top = top or BUILT
    content = (top / program).read_text(encoding="utf-8")
    if program.endswith(".py"):
        [(asked, folder)] = re.findall(r'^gettext\.install\("([^"]+)", "([^"]+)"\)$', content, re.M)
        bound, script = asked, PY_LOOKUP
    else:
        [(bound, folder)] = re.findall(r"""\bbindtextdomain\(["']([^"']+)["'], ["']([^"']+)["']\)""", content)
        [asked] = re.findall(r"""\bdgettext\(["']([^"']+)["'], str\)""", content)
        script = JS_LOOKUP
    with (
        tempfile.TemporaryDirectory(prefix="caramos-empty-home-") as home,
        tempfile.TemporaryDirectory(prefix="caramos-locales-") as locales,
    ):
        # The C library translates nothing in the C locale. No other one is sure to be installed, so C.UTF-8's data
        # stands in under the name of the language, which is all that gettext reads of it.
        Path(locales, f"{language}.UTF-8").symlink_to("/usr/lib/locale/C.utf8")
        env = {"PATH": "/usr/bin:/bin", "HOME": home, "LOCPATH": locales, "LANG": f"{language}.UTF-8"}
        request = json.dumps([str(top) + folder, bound, asked, texts])
        result = subprocess.run(
            [sys.executable, "-I", "-c", script], input=request, capture_output=True, text=True, env=env, check=True
        )
        if list(Path(home).iterdir()):
            raise AssertionError(f"{program} left something in the home folder")
    return json.loads(result.stdout)


def catalog_texts(po: Path) -> dict[str, str]:
    """msgid -> msgstr of a .po file, without the header and what is not translated."""
    plain = subprocess.run(
        ["msgattrib", "--translated", "--no-fuzzy", "--no-wrap", "--no-location", str(po)],
        capture_output=True,
        check=True,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"},
    ).stdout.decode("utf-8")
    pairs = re.findall(r'^msgid ((?:".*"\n)+)msgstr ((?:".*"(?:\n|$))+)', plain, re.M)
    joined = [["".join(json.loads(line) for line in part.splitlines()) for part in pair] for pair in pairs]
    return {msgid: msgstr for msgid, msgstr in joined if msgid}


def git_object(content: bytes) -> str:
    """The git object id of a file with that content, as `git hash-object` gives it."""
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()


def git_entries(folder: Path, missing: dict[str, str] | None = None) -> tuple[dict[str, str], str]:
    """Name -> git object id of what is directly in folder, and the id of folder itself: `git hash-object` for a file,
    `git mktree` for a folder. missing: files that are not there, by name, whose ids count for the id of folder."""
    with tempfile.TemporaryDirectory(prefix="caramos-git-") as repository:
        env = {"PATH": "/usr/bin:/bin", "HOME": repository, "GIT_CONFIG_NOSYSTEM": "1"}

        def git(*args: str, text: str = "") -> str:
            command = ["git", "-C", repository, *args]
            return subprocess.run(command, input=text, capture_output=True, text=True, env=env, check=True).stdout

        git("init", "-q", "--bare")
        regular = [path for path in files(folder).values() if not path.is_symlink()]
        blobs = git("hash-object", "--no-filters", "--stdin-paths", text="".join(f"{path}\n" for path in regular))
        ids = dict(zip(regular, blobs.splitlines(), strict=True))

        def tree(rows: dict[str, tuple[str, str, str]]) -> str:
            text = "".join(f"{' '.join(row)}\t{name}\n" for name, row in rows.items())
            return git("mktree", "--missing", text=text).strip()

        def entries(of: Path) -> dict[str, tuple[str, str, str]]:
            """Name -> mode, type and id."""
            result = {}
            for path in of.iterdir():
                if path.is_symlink():
                    target = git("hash-object", "--no-filters", "--stdin", text=os.readlink(path)).strip()
                    result[path.name] = ("120000", "blob", target)
                elif path.is_dir():
                    result[path.name] = ("040000", "tree", tree(entries(path)))
                else:
                    result[path.name] = ("100755" if path.stat().st_mode & 0o100 else "100644", "blob", ids[path])
            return result

        found = entries(folder)
        whole = found | {name: ("100644", "blob", oid) for name, oid in (missing or {}).items()}
        return {name: row[2] for name, row in found.items()}, tree(whole)


class SourceTest(unittest.TestCase):
    """vendor/spices/: others' files as they published them, and CaramOS's changes next to them."""

    def test_upstream_is_the_pinned_commit(self) -> None:
        """An entry with the commit's git object id is what a download of that commit has. An entry that holds an
        exception cannot have that id: there each file has its own, and nothing may be missing or added."""
        for spice in spices.read_sources(SOURCE):
            uuid, folder = spice["uuid"], SOURCE / "upstream" / spice["uuid"]
            exceptions = {*LEFT_OUT[uuid], *OTHER_REVISION[uuid]}
            self.assertEqual(set(spice["exceptions"]), exceptions)
            by_file = {name for name, ids in spice["keep"].items() if isinstance(ids, dict)}
            # Nothing of a folder may be kept: then it is not in "keep".
            self.assertEqual(by_file, {name.split("/")[0] for name in exceptions if "/" in name} & set(spice["keep"]))
            actual, _ = git_entries(folder)
            self.assertEqual(set(actual), set(spice["keep"]))
            for name, expected in spice["keep"].items():
                with self.subTest(uuid=uuid, entry=name):
                    self.assertEqual(git_entries(folder / name)[0] if name in by_file else actual[name], expected)

    def test_the_exceptions(self) -> None:
        for spice in spices.read_sources(SOURCE):
            uuid = spice["uuid"]
            for path, reason in spice["exceptions"].items():
                with self.subTest(uuid=uuid, path=path):
                    folder, _, name = path.rpartition("/")
                    kept = spice["keep"].get(folder, {}) if folder else spice["keep"]
                    if path in LEFT_OUT[uuid]:
                        self.assertRegex(reason, r"^not kept: ")
                        self.assertNotIn(name, kept)
                    else:
                        self.assertRegex(reason, r"^from the CaramOS 1\.5\.4 ISO\b")
                        self.assertEqual(kept[name], OTHER_REVISION[uuid][path])

    def test_what_is_next_to_a_left_out_file_is_the_commits(self) -> None:
        """With the ids of the files that are not kept, a folder has the id it has in the commit. So every file that is
        kept there is the commit's."""
        for (uuid, name), expected in COMMIT_FOLDERS.items():
            with self.subTest(uuid=uuid, folder=name):
                missing = {Path(path).name: oid for path, oid in LEFT_OUT[uuid].items() if path.startswith(f"{name}/")}
                self.assertEqual(git_entries(SOURCE / "upstream" / uuid / name, missing)[1], expected)

    def test_no_left_out_file_is_in_the_repository(self) -> None:
        """The repository is public: a file here is passed on, also when no package has it. Under any name, and
        anywhere below vendor/."""
        for path in files(PACKAGE_DIR / "vendor").values():
            if not path.is_symlink():
                self.assertNotIn(git_object(path.read_bytes()), LEFT_OUT_IDS, path)
        for spice in spices.read_sources(SOURCE):
            for name, reason in spice["exceptions"].items():
                if reason.startswith("not kept: "):
                    path = SOURCE / "upstream" / spice["uuid"] / name
                    self.assertFalse(path.exists() or path.is_symlink(), path)

    def test_start_menu_is_what_machines_run(self) -> None:
        """The patches of the five migrations give the bytes that are on machines: 01 to 04 on 1.5.4, 07 too since
        1.6.0."""
        patches = spices.patch_files(SOURCE, START_MENU)
        with tempfile.TemporaryDirectory(prefix="caramos-spices-") as folder:
            spices.unpack(SOURCE, START_MENU, Path(folder))
            for patch in patches[:4]:
                spices.apply_patch(patch, Path(folder))
            found = {name: sha256(Path(folder, name)) for name in START_MENU_ON_MACHINES}
            spices.apply_patch(patches[6], Path(folder))
            names = START_MENU_ON_MACHINES | START_MENU_SINCE_1_6_0
            since = {name: sha256(Path(folder, name)) for name in names}
        self.assertEqual(found, START_MENU_ON_MACHINES)
        self.assertEqual(since, names)

    def test_translation_patches_change_only_where_texts_come_from(self) -> None:
        changed = {
            START_MENU: {
                "5.8/utils.js": [
                    "Gettext.bindtextdomain('caramos-cinnamenu', '/usr/share/locale');",
                    "return Gettext.dgettext('caramos-cinnamenu', str);",
                ],
                "5.8/search.py": ['gettext.install("Cinnamenu@json", "/usr/share/locale")'],
            },
            WEATHER: {
                "3.8/weather-applet.js": [
                    'let result = imports.gettext.dgettext("caramos-weather", str);',
                    'imports.gettext.bindtextdomain("caramos-weather", "/usr/share/locale");',
                ],
                "3.8/AlertsWindow.py": ['gettext.install("weather@mockturtl", "/usr/share/locale")'],
                "3.8/LogSaver.py": ['gettext.install("weather@mockturtl", "/usr/share/locale")'],
            },
        }
        for uuid, expected in changed.items():
            with self.subTest(uuid=uuid), tempfile.TemporaryDirectory(prefix="caramos-spices-") as folder:
                self.assertEqual(self.changed_lines(uuid, "translations-from-the-system", Path(folder)), expected)

    def test_web_search_has_the_magnifier_of_the_icon_theme(self) -> None:
        """The engines' logos are not kept. In their place is a symbolic icon, for every engine: it takes the colour of
        the text, so it is seen on a light and on a dark menu."""
        with tempfile.TemporaryDirectory(prefix="caramos-spices-") as folder:
            lines = ["const gicon = new Gio.ThemedIcon({", "name: 'edit-find-symbolic'"]
            changed = self.changed_lines(START_MENU, "web-search-without-logos", Path(folder))
            self.assertEqual(changed, {"5.8/applet.js": lines})
        for name, path in files(BUILT / FOLDERS[START_MENU] / "5.8").items():
            if path.suffix == ".js" and name != "caramosSearch.js":  # which has the icons of the App Center
                self.assertNotIn("/icons/", path.read_text("utf-8"), name)

    def changed_lines(self, uuid: str, name: str, folder: Path) -> dict[str, list[str]]:
        """File -> the new text of each line that the patch NN-<name>.patch changes, on top of the ones before it."""
        spices.unpack(SOURCE, uuid, folder)
        for patch in spices.patch_files(SOURCE, uuid):
            before = snapshot(folder)
            spices.apply_patch(patch, folder)
            if patch.name[3:] == f"{name}.patch":
                break
        else:
            self.fail(f"no patch {name} for {uuid}")
        found = {}
        for path, (_, new) in snapshot(folder).items():
            if new != before[path][1]:
                pairs = zip(before[path][1].splitlines(), new.splitlines(), strict=True)
                found[path] = [line.decode().strip() for old, line in pairs if line != old]
        return found

    def test_blur_overview_and_weather_have_no_other_change(self) -> None:
        self.assertEqual(spices.patch_files(SOURCE, BLUR), [])
        self.assertFalse((SOURCE / "files" / BLUR).exists())
        self.assertEqual(len(spices.patch_files(SOURCE, WEATHER)), 1)
        self.assertEqual(len(files(SOURCE / "files" / WEATHER)), 12)  # test_arrows_are_the_icon_sets_own


class SettingsFileTest(unittest.TestCase):
    """Review Focus 4: one other byte, and Cinnamon rebuilds the Start menu's settings of every account."""

    def test_start_menu_settings_file_is_todays(self) -> None:
        built = BUILT / FOLDERS[START_MENU] / "5.8/settings-schema.json"
        self.assertEqual(sha256(built), SETTINGS_ON_MACHINES)
        ours = json.loads(built.read_text("utf-8"))
        theirs = json.loads((SOURCE / f"upstream/{START_MENU}/5.8/settings-schema.json").read_text("utf-8"))
        self.assertEqual(list(ours), list(theirs))
        differ = {}
        for key, value in theirs.items():
            for name in {*value, *ours[key]}:
                if ours[key].get(name) != value.get(name):
                    differ[key, name] = ours[key].get(name)
        expected = {
            ("menu-icon-custom", "default"): True,
            ("menu-icon", "default"): LOGO,
            ("menu-icon", "default_icon"): LOGO,
            ("menu-label", "default"): "",
        }
        self.assertEqual(differ, expected)
        # As hook 0170 of the ISO build writes the file.
        for (key, name), value in differ.items():
            theirs[key][name] = value
        self.assertEqual(json.dumps(theirs, indent=4, ensure_ascii=False) + "\n", built.read_text("utf-8"))

    def test_the_other_settings_files_are_upstreams(self) -> None:
        for uuid, folder in ((WEATHER, "3.8"), (BLUR, "6.0"), (BLUR, ".")):
            name = f"{folder}/settings-schema.json"
            with self.subTest(uuid=uuid, name=name):
                upstream = SOURCE / "upstream" / uuid / name
                self.assertEqual((BUILT / FOLDERS[uuid] / name).read_bytes(), upstream.read_bytes())


class TranslationsTest(unittest.TestCase):
    """Review Focus 5: an account whose home folder has no catalogs."""

    def test_start_menu_speaks_vietnamese(self) -> None:
        for program, (english, vietnamese) in TEXTS.items():
            with self.subTest(program=program):
                self.assertEqual(lookup(program, [english], "vi_VN"), [vietnamese])
                self.assertEqual(lookup(program, [english], "en_US"), [english])

    def test_every_translated_text_is_found(self) -> None:
        """Each program that shows texts finds everything its Vietnamese catalog has, not only one text."""
        for program in TEXTS:
            uuid = next(uuid for uuid, folder in FOLDERS.items() if program.startswith(f"{folder}/"))
            texts = catalog_texts(SOURCE / "upstream" / uuid / "po/vi.po")
            with self.subTest(program=program):
                self.assertGreater(len(texts), 100)
                self.assertEqual(lookup(program, list(texts), "vi_VN"), list(texts.values()))

    def test_no_program_looks_in_the_home(self) -> None:
        """Every catalog a program opens is in the system folder. In a program that runs inside Cinnamon the domain is
        not the uuid: Cinnamon points that one at the home folder after the applet has started (appletManager.js)."""
        opens = {}
        for path, content in built_texts():
            with self.subTest(path=path):
                self.assertNotIn(".local/share/locale", content)
                self.assertNotRegex(content, r"get_user_data_dir\(\) \+ '/locale'")
                calls = re.findall(r"\b(?:bindtextdomain|gettext\.(?:install|translation))\([^\n]*", content)
                if calls:
                    opens[path] = calls
                for call in calls:
                    self.assertRegex(call, r"""^[\w.]+\(["'][^"']+["'], ["']/usr/share/locale["']\)""")
                if path.endswith(".js"):
                    self.assertNotRegex(content, r"\bd?n?gettext\((?:UUID|[\"'][^\"']*@)")
        self.assertEqual(set(opens), set(TEXTS))

    def test_every_catalog_is_built(self) -> None:
        domains = {START_MENU: "caramos-cinnamenu", WEATHER: "caramos-weather", BLUR: None}
        self.assertEqual({spice["uuid"]: spice["domain"] for spice in spices.read_sources(SOURCE)}, domains)
        expected = {}
        for uuid, count in LANGUAGES.items():
            languages = [path.stem for path in (SOURCE / "upstream" / uuid / "po").glob("*.po")]
            with self.subTest(uuid=uuid):
                self.assertEqual(len(languages), count)
            for language in languages:
                folder = f"{language}/LC_MESSAGES"
                expected[f"{folder}/{uuid}.mo"] = None
                if domains[uuid]:
                    expected[f"{folder}/{domains[uuid]}.mo"] = f"{uuid}.mo"
        built = {name: os.readlink(path) if path.is_symlink() else None for name, path in files(BUILT / LOCALE).items()}
        self.assertEqual(built, expected)
        # `msgfmt -c` says something about none of them: setUpModule takes any output of the tool for a failure.

    def test_new_vietnamese_homes_have_three_links(self) -> None:
        """Three places in Cinnamon look for an applet's catalog in the home folder only: its About window, its
        shortcuts in the keyboard settings, and "Remove '...'" in its menu. Links, so that they show the texts of
        today's package; absolute ones, because they are copied from /etc/skel to /home/<name>."""
        links = {name: os.readlink(path) for name, path in files(BUILT / SKEL_LOCALE).items()}
        self.assertEqual(links, {name: f"/{LOCALE}/{name}" for name in NEW_HOME_LINKS})
        for name in NEW_HOME_LINKS:
            self.assertTrue((BUILT / LOCALE / name).is_file())
        self.assertEqual([path.name for path in (BUILT / "etc").iterdir()], ["skel"])


class BuiltTreeTest(unittest.TestCase):
    def test_programs_stay_executable(self) -> None:
        found = {name for name, path in files(BUILT).items() if not path.is_symlink() and path.stat().st_mode & 0o111}
        self.assertEqual(found, PROGRAMS)

    def test_no_unused_version_folder(self) -> None:
        """Cinnamon 6.6 loads the highest version folder up to its own, so an older one would never run."""
        expected = {START_MENU: {"5.8"}, WEATHER: {"3.8", "icons", "arrow-icons"}, BLUR: {"6.0"}}
        for uuid, folders in expected.items():
            with self.subTest(uuid=uuid):
                self.assertEqual({path.name for path in (BUILT / FOLDERS[uuid]).iterdir() if path.is_dir()}, folders)

    def test_only_what_runs_is_shipped(self) -> None:
        """No translation sources and no licence files: the licences are in the package's copyright file."""
        names = {path.name for path in BUILT.rglob("*")}
        self.assertFalse(names & {"po", "LICENSE", "licence.txt"})
        self.assertFalse([name for name in names if name.endswith((".po", ".pot", ".patch", ".orig", ".rej"))])
        places = tuple(f"{folder}/" for folder in (LOCALE, SKEL_LOCALE, *FOLDERS.values()))
        self.assertFalse([name for name in files(BUILT) if not name.startswith(places)])

    def test_the_start_menu_has_the_caramos_logo(self) -> None:
        for name in ("icon.png", "icon-symbolic.png", "5.8/icon.png", "5.8/icon-symbolic.png"):
            with self.subTest(name=name):
                self.assertEqual(sha256(BUILT / FOLDERS[START_MENU] / name), LOGO_SHA256)
        self.assertEqual(sha256(PACKAGE_DIR.parent / f"caramos-ota{LOGO}"), LOGO_SHA256)

    def test_arrows_are_the_icon_sets_own(self) -> None:
        """Weather's twelve arrows are one of its own icon set, turned round: that set draws its arrows in four sizes.
        The drawing board is cut to the arrow, so that it is as large as the ones before. An arrow of the wind points
        where its name says, and Weather asks for the side that the wind blows to."""
        turned = {
            "icons/custom-up-arrow": 0,
            "icons/custom-right-arrow": 90,
            "icons/custom-down-arrow": 180,
            "icons/custom-left-arrow": 270,
            "arrow-icons/north-arrow-weather": 0,
            "arrow-icons/north-east-arrow-weather": 45,
            "arrow-icons/east-arrow-weather": 90,
            "arrow-icons/south-east-arrow-weather": 135,
            "arrow-icons/south-arrow-weather": 180,
            "arrow-icons/south-west-arrow-weather": 225,
            "arrow-icons/west-arrow-weather": 270,
            "arrow-icons/north-west-arrow-weather": 315,
        }
        self.assertEqual({f"{name}-symbolic.svg" for name in turned}, set(LEFT_OUT[WEATHER]))
        arrow = (SOURCE / "upstream" / WEATHER / "icons/direction-up-symbolic.svg").read_text("utf-8")
        before, board, after = arrow.partition('viewBox="0 0 30 30"')
        self.assertTrue(board and after.count("<path d=") == 1)
        for name, angle in turned.items():
            with self.subTest(name=name):
                rotation = f'<path transform="rotate({angle} 15 13.75)" d=' if angle else "<path d="
                expected = f'{before}viewBox="7 5.75 16 16"{after.replace("<path d=", rotation)}'
                self.assertEqual((BUILT / FOLDERS[WEATHER] / f"{name}-symbolic.svg").read_text("utf-8"), expected)

    def test_no_left_out_file_is_in_the_package(self) -> None:
        for path in files(BUILT).values():
            if not path.is_symlink():
                self.assertNotIn(git_object(path.read_bytes()), LEFT_OUT_IDS, path)
        for path, content in built_texts():
            self.assertNotRegex(content, r"(?i)roundicons|flaticon|\bicon\.svg", path)

    def test_every_shipped_file_has_a_licence(self) -> None:
        text = (PACKAGE_DIR / "debian/copyright.d/30-spices").read_text("utf-8")
        patterns = " ".join(re.findall(r"^Files:((?:.*\n)(?: .*\n)*)", text, re.M)).split()
        for name in files(BUILT):
            self.assertTrue(any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns), name)
        # The text of every licence a stanza names is here, in debian/copyright or in an area joined before this one
        # (GPL-2+ is in 2c's 20-originals); every text here is named by a stanza here.
        named = {name for line in re.findall(r"^License: (.+)$", text, re.M) for name in line.split(" and ")}
        own = set(re.findall(r"^License: (\S+)\n ", text, re.M))
        before = [PACKAGE_DIR / "debian/copyright"]
        areas = sorted((PACKAGE_DIR / "debian/copyright.d").glob("[0-9][0-9]-*"))
        before += [path for path in areas if path.name < "30-spices"]
        earlier = {name for path in before for name in re.findall(r"^License: (\S+)\n ", path.read_text("utf-8"), re.M)}
        self.assertEqual(named - own - earlier, set())
        self.assertEqual(own - named, set())

    def test_build_is_reproducible(self) -> None:
        """The same source gives the same tree, also for somebody whose umask is another."""
        with tempfile.TemporaryDirectory(prefix="caramos-spices-") as folder:
            before = os.umask(0o077)
            try:
                result = run_tool(Path(folder, "again"))
            finally:
                os.umask(before)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(snapshot(Path(folder, "again")), snapshot(BUILT))


class RefusalTest(unittest.TestCase):
    """The build stops and says why, instead of shipping an applet without CaramOS's change or its translations."""

    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-spices-")))
        self.source = self.folder / "vendor/spices"
        self.tool = self.folder / "tools/spices.py"
        self.tool.parent.mkdir()
        shutil.copy(TOOL, self.tool)
        shutil.copy(TOOL.with_name("series.py"), self.tool.parent)
        self.write("sources.json", json.dumps([{"uuid": "a@b", "kind": "applet", "domain": None, "skel": []}]))
        self.write("upstream/a@b/applet.js", "one\ntwo\nthree\n")
        self.write("upstream/a@b/po/vi.po", 'msgid ""\nmsgstr "Content-Type: text/plain; charset=UTF-8\\n"\n')
        hunk = "@@ -1,3 +1,3 @@\n one\n-two\n+2\n three\n"
        self.write("patches/a@b/01-two.patch", f"--- a/applet.js\n+++ b/applet.js\n{hunk}")

    def write(self, name: str, content: str) -> None:
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_the_small_source_builds(self) -> None:
        result = run_tool(self.folder / "out", self.tool)
        self.assertEqual(result.returncode, 0, result.stderr)
        built = self.folder / "out/usr/share/cinnamon/applets/a@b/applet.js"
        self.assertEqual(built.read_text("utf-8"), "one\n2\nthree\n")

    def test_a_patch_that_does_not_fit(self) -> None:
        self.write("upstream/a@b/applet.js", "one\nTWO\nthree\n")
        result = run_tool(self.folder / "out", self.tool)
        self.assertEqual(result.returncode, 1)
        self.assertIn("a@b/01-two.patch", result.stderr)

    def test_a_patch_that_fits_at_another_line_only(self) -> None:
        """The sources are fixed: a shift means that somebody changed one, and patch says so with exit 0."""
        self.write("upstream/a@b/applet.js", "zero\none\ntwo\nthree\n")
        result = run_tool(self.folder / "out", self.tool)
        self.assertEqual(result.returncode, 1)
        self.assertIn("a@b/01-two.patch", result.stderr)
        self.assertIn("offset 1 line", result.stderr)

    def test_a_patch_that_is_in_already(self) -> None:
        self.write("upstream/a@b/applet.js", "one\n2\nthree\n")
        result = run_tool(self.folder / "out", self.tool)
        self.assertEqual(result.returncode, 1)
        self.assertIn("a@b/01-two.patch", result.stderr)

    def test_a_link_for_a_language_without_a_catalog(self) -> None:
        self.write("sources.json", json.dumps([{"uuid": "a@b", "kind": "applet", "domain": None, "skel": ["da"]}]))
        result = run_tool(self.folder / "out", self.tool)
        self.assertEqual(result.returncode, 1)
        self.assertIn("a@b has no catalog for da", result.stderr)

    def test_a_catalog_msgfmt_refuses(self) -> None:
        self.write("upstream/a@b/po/vi.po", 'msgid "one"\nmsgstr "một\n')
        result = run_tool(self.folder / "out", self.tool)
        self.assertEqual(result.returncode, 1)
        self.assertIn("a@b/po/vi.po", result.stderr)


class PackageFilesTest(unittest.TestCase):
    def test_build_step(self) -> None:
        """debian/rules runs debian/build.d/<NN>-<name> in the package folder, before dh_install."""
        step = PACKAGE_DIR / "debian/build.d/20-spices"
        self.assertTrue(step.stat().st_mode & 0o100)
        with tempfile.TemporaryDirectory(prefix="caramos-spices-") as folder:
            for name in ("tools", "vendor", "series"):
                Path(folder, name).symlink_to(PACKAGE_DIR / name)
            Path(folder, "debian/build.d").mkdir(parents=True)
            shutil.copy(step, Path(folder, "debian/build.d"))
            shutil.copy(PACKAGE_DIR / "debian/changelog", Path(folder, "debian"))
            env = {"PATH": "/usr/bin:/bin", "HOME": "/sbuild-nonexistent", "LC_ALL": "C.UTF-8", **SERIES}
            subprocess.run(["debian/build.d/20-spices"], cwd=folder, env=env, check=True)
            self.assertEqual(snapshot(Path(folder, "debian", PACKAGE)), snapshot(BUILT))

    def test_python_is_a_dependency(self) -> None:
        lines = (PACKAGE_DIR / f"debian/{PACKAGE}.d/30-spices.depends").read_text("utf-8").splitlines()
        self.assertEqual([line for line in lines if line and not line.startswith("#")], ["python3"])

    def test_every_licence_has_its_text_once(self) -> None:
        """The joined copyright: each licence that a stanza names has one paragraph with its text. 20-originals (2c)
        keeps GPL-2+, which its own stanzas name too; 30-spices keeps Expat, BSD-2-clause, OFL-1.1 and GPL-3."""
        paragraphs = [(PACKAGE_DIR / "debian/copyright").read_text("utf-8")]
        for path in sorted((PACKAGE_DIR / "debian/copyright.d").glob("[0-9][0-9]-*")):
            paragraphs.append(path.read_text("utf-8"))
        texts, named = [], set()
        for paragraph in "\n\n".join(paragraphs).split("\n\n"):
            match = re.search(r"^License:[ \t]*(.*)\n?((?:[ \t].*\n?)*)", paragraph, re.MULTILINE)
            if match is None:
                continue
            name, text = match[1].strip(), match[2].strip()
            if not re.search(r"^Files:", paragraph, re.MULTILINE):
                texts.append(name)
            elif not text:  # a stanza with the text in place needs no paragraph of its own
                named.update(re.split(r"\s+(?:and|or)\s+", name))
        self.assertEqual(sorted(set(texts)), sorted(texts), "a licence text stands twice")
        self.assertEqual(named - set(texts), set(), "a licence without its text")


class DebTest(unittest.TestCase):
    """The real .deb."""

    def setUp(self) -> None:
        require_tools("fakeroot", "dpkg-deb")
        [self.deb] = [deb for deb in debs() if deb.name.startswith(f"{PACKAGE}_")]
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-spices-deb-")))

    def unpacked(self) -> Path:
        tree = self.folder / "tree"
        subprocess.run(["dpkg-deb", "-x", str(self.deb), str(tree)], check=True)
        return tree

    def test_shipped_paths(self) -> None:
        """What the tool built is in the .deb, with the same bytes and modes, and three links for new home folders."""
        tree = self.unpacked()
        in_the_deb = shipped(tree)
        for path, expected in shipped(BUILT).items():
            with self.subTest(path=path):
                self.assertEqual(in_the_deb.get(path), expected)
        links = {f"{SKEL_LOCALE}/{name}" for name in NEW_HOME_LINKS}
        self.assertEqual({path for path in in_the_deb if path.startswith("etc/skel/.local/")}, links)
        for name in (START_MENU, "caramos-cinnamenu"):
            self.assertIn(f"{LOCALE}/vi/LC_MESSAGES/{name}.mo", in_the_deb)
        # The file that no step of the package build may touch.
        settings = tree / FOLDERS[START_MENU] / "5.8/settings-schema.json"
        self.assertEqual(sha256(settings), SETTINGS_ON_MACHINES)

    def test_the_deb_speaks_vietnamese(self) -> None:
        tree = self.unpacked()
        for program, (english, vietnamese) in TEXTS.items():
            with self.subTest(program=program):
                self.assertEqual(lookup(program, [english], "vi_VN", tree), [vietnamese])
                self.assertEqual(lookup(program, [english], "en_US", tree), [english])

    def test_programs_stay_executable_in_the_deb(self) -> None:
        tree = self.unpacked()
        for path in PROGRAMS:
            with self.subTest(path=path):
                self.assertEqual(stat.S_IMODE((tree / path).stat().st_mode), 0o755)

    def test_dependency_and_licences_are_joined(self) -> None:
        command = ["dpkg-deb", "-f", str(self.deb), "Depends"]
        depends = subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip().split(", ")
        self.assertIn("python3", depends)
        copyright_text = (self.unpacked() / f"usr/share/doc/{PACKAGE}/copyright").read_text("utf-8")
        self.assertIn((PACKAGE_DIR / "debian/copyright.d/30-spices").read_text("utf-8").strip(), copyright_text)

    def test_old_copy_is_replaced(self) -> None:
        """A 1.x machine has the applets as files that no package owns: the package's own take their place."""
        [common] = [deb for deb in debs() if deb.name.startswith("caramos-settings-common_")]
        root = FakeRoot(self.folder / "root")
        self.addCleanup(root.close)
        root.extract(ota_deb())
        root.mint()  # caramos_edition_guard refuses a machine without the edition
        for folder in FOLDERS.values():
            for name in files(BUILT / folder):
                old = root.base / folder / name
                old.parent.mkdir(parents=True, exist_ok=True)
                old.write_text("the file of CaramOS 1.5.4\n", encoding="utf-8")
        old_version = root.base / FOLDERS[START_MENU] / "4.0/applet.js"  # the package has no such file
        old_version.parent.mkdir()
        old_version.write_text("the file of CaramOS 1.5.4\n", encoding="utf-8")
        # Migration 20261016220000 wrote the catalogs of every language into /etc/skel, as files.
        catalogs = root.base / SKEL_LOCALE
        for name in (*NEW_HOME_LINKS, f"da/LC_MESSAGES/{WEATHER}.mo"):
            (catalogs / name).parent.mkdir(parents=True, exist_ok=True)
            (catalogs / name).write_text("a catalog of CaramOS 1.5.4\n", encoding="utf-8")
        root.install(common, self.deb)
        self.assertEqual(root.status(PACKAGE), "ii")
        installed = shipped(root.base)
        for path, expected in shipped(BUILT).items():
            with self.subTest(path=path):
                self.assertEqual(installed[path], expected)
        self.assertTrue(old_version.exists())
        for name in NEW_HOME_LINKS:
            self.assertEqual(os.readlink(catalogs / name), f"/{LOCALE}/{name}")
        self.assertFalse((catalogs / f"da/LC_MESSAGES/{WEATHER}.mo").is_symlink())  # data/leftovers/, at the handover


if __name__ == "__main__":
    unittest.main()
