"""The menu, Files and new homes (2c Task 12, TC-DEF-07): the hidden menu entries, the check in front of the Start
menu's "Uninstall", the wrappers of the Bluetooth applet and the calendar reminders, the three actions of Files, and
what a new home folder starts with.

Everything here reads or installs the built .deb files ($CARAMOS_DESKTOP_DEBS; `make test` sets it).
"""

from __future__ import annotations

import configparser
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
from pathlib import Path

from fakepkg import make_deb
from harness import UNATTENDED, FakeRoot, debs, ota_deb, require_tools
from test_divert import frozen_points

PACKAGE_DIR = Path(__file__).resolve().parents[1]
APP_CENTER = PACKAGE_DIR.parent / "caramos-app-center"
PACKAGE = "caramos-settings-common"

# The folder each session reads first: Cinnamon, Cinnamon with software rendering, Xfce.
MENUS = tuple(f"usr/share/{session}/applications" for session in ("cinnamon", "cinnamon2d", "xfce4"))
# What the packages' own entries say: mintupdate, mintinstall and mintwelcome of Linux Mint 22.3, fcitx5, fcitx5-migrator
# and kbd-layout-viewer5 of the CaramOS 1.5.4 ISO. The last two have no Vietnamese name.
MINT_TOOL = "Application;System;Settings;XFCE;X-XFCE-SettingsDialog;X-XFCE-SystemSettings;"
ENTRIES = {
    "mintupdate": {
        "Name": "Update Manager",
        "Name[vi]": "Trình Quản lý Cập nhật",
        "Exec": "mintupdate",
        "Icon": "mintupdate",
        "Categories": MINT_TOOL,
    },
    "mintinstall": {
        "Name": "Software Manager",
        "Name[vi]": "Trình Quản lý Phần mềm",
        "Exec": "mintinstall",
        "Icon": "mintinstall",
        "Categories": MINT_TOOL,
    },
    "mintwelcome": {
        "Name": "Welcome Screen",
        "Name[vi]": "Màn hình Chào mừng",
        "Exec": "mintwelcome",
        "Icon": "mintwelcome",
        "Categories": "GNOME;GTK;Settings;DesktopSettings;",
    },
    "org.fcitx.Fcitx5": {
        "Name": "Fcitx 5",
        "Name[vi]": "Fcitx 5",
        "Exec": "/usr/bin/fcitx5",
        "Icon": "fcitx",
        "Categories": "System;Utility;",
    },
    "org.fcitx.fcitx5-migrator": {
        "Name": "Fcitx 5 Migration Wizard",
        "Exec": "fcitx5-migrator",
        "Icon": "fcitx",
        "Categories": "Settings;",
    },
    "kbd-layout-viewer5": {
        "Name": "Keyboard layout viewer",
        "Exec": "kbd-layout-viewer5",
        "Icon": "input-keyboard",
        "Categories": "Qt;KDE;Utility;",
    },
}

UNINSTALL = "/usr/bin/mint-remove-application"
# The package that ships each target of 50-menu.replace: `dpkg -S` in both CaramOS 1.5.4 ISOs
# (docs/caramos-1.7-packages/research/file-owners.md) and mint-common 2.5.1 of Linux Mint's zena, whose newest version
# tools/qa/original_copies_check.py looks at every day.
TARGET_OWNERS = {UNINSTALL: "mint-common"}
OWN_UNINSTALL = "/usr/libexec/caramos/mint-remove-application"
CHECK = "/usr/share/caramos-ota/remove-application/caramos-remove-application"
MINTS_PROGRAM = '#!/bin/sh\necho "Mint removes: $*"\n'

LIBEXEC = "usr/libexec/caramos"
PRIMER = "etc/X11/Xsession.d/60caramos-prime-gtk-visuals"
ACTIONS = "usr/share/nemo/actions"
COPY_PATH = "copy-path-to-clipboard@claudiux"
SHORTCUT = "create-desktop-shortcut@anaximeno"
KDE_CONNECT = "send-with-kdeconnect@rcalixte"
EMPTY = hashlib.sha256(b"").hexdigest()
# Path in the package -> (sha256, mode). The contents are those of the CaramOS 1.5.4 ISO, of the overlay (nemo.desktop)
# and of migration 20261215220000 (the Bluetooth wrapper).
SAME_AS_1X = {
    f"{LIBEXEC}/caramos-blueman-applet": ("2a7cc26355790542", 0o755),
    # caramos-evolution-alarm-notify ends with its session since the first Xfce trial of 1.7.0 (M6), otherwise the same as
    # 1.x's: tests/test_session_wrappers.py.
    PRIMER: ("1cedbf6b8185b1d5", 0o644),
    f"{ACTIONS}/{COPY_PATH}.nemo_action": ("3ac703f9a5d93f4c", 0o644),
    f"{ACTIONS}/{COPY_PATH}/copy-pah.sh": ("954086e099651fe6", 0o755),
    f"{ACTIONS}/{COPY_PATH}/icon.png": ("34ec31f99dce6b83", 0o644),
    f"{ACTIONS}/{COPY_PATH}/metadata.json": ("14667ed1269128d6", 0o644),
    f"{ACTIONS}/{SHORTCUT}.nemo_action": ("c4498c79565795ce", 0o644),
    f"{ACTIONS}/{SHORTCUT}/action.py": ("9d1d2bb987c326c9", 0o755),
    f"{ACTIONS}/{SHORTCUT}/aui.py": ("1996fdf715fefee1", 0o644),
    f"{ACTIONS}/{SHORTCUT}/check.sh": ("aab5e787ecb0b5ad", 0o755),
    f"{ACTIONS}/{SHORTCUT}/helpers.py": ("48a4c2d6783d828d", 0o644),
    f"{ACTIONS}/{SHORTCUT}/icon.png": ("fdb0bdade228998e", 0o644),
    f"{ACTIONS}/{SHORTCUT}/metadata.json": ("5bec06283cbfbb43", 0o644),
    f"{ACTIONS}/{KDE_CONNECT}.nemo_action": ("0208e525d7dddf20", 0o644),
    f"{ACTIONS}/{KDE_CONNECT}/icon.png": ("23ec1656fabdb40f", 0o644),
    f"{ACTIONS}/{KDE_CONNECT}/metadata.json": ("28ad06a692b2e7f0", 0o644),
    f"{ACTIONS}/{KDE_CONNECT}/send-with-kdeconnect@rcalixte.sh": ("019f1ed575b501fc", 0o755),
    "etc/skel/Desktop/nemo.desktop": ("62e0c1e2f8605c36", 0o755),
    "etc/skel/.linuxmint/mintwelcome/norun.flag": (EMPTY[:16], 0o644),
}
# The default apps of a new account. In 1.x three of its five programs existed on neither ISO: Celluloid and the text
# editor had a wrong name, and the browser was Chrome, which a person may install later.
DEFAULT_APPS = ".config/mimeapps.list"
OLD_DEFAULT_APPS = "5e5798b64963c0732872836714e7a169f8afadabc82b191a003ceae22a8a56d7"
OLD_NAMES = {
    "firefox.desktop": "google-chrome.desktop",
    "io.github.celluloid_player.Celluloid.desktop": "celluloid.desktop",
    "org.x.editor.desktop": "xed.desktop",
}
# text.py is the one file of the actions that CaramOS changes: where its translations are.
CHANGED = f"{ACTIONS}/{SHORTCUT}/text.py"
LANGUAGES = (
    "bg_BG ca cs da de es eu fi fr hr hu it ja nl pt pt_BR ru tr uk vi zh_CN"  # the 21 that a 1.5.4 home has
).split()

SKELETON = {
    "Desktop/caramos-app-center.desktop",
    "Desktop/nemo.desktop",
    ".config/mimeapps.list",
    ".linuxmint/mintwelcome/norun.flag",
}
# The input method's share (2c Task 9): all of it, or, before that area is there, nothing.
INPUT_METHOD_SKELETON = {
    ".config/environment.d/90-fcitx5-lotus.conf",
    ".config/fcitx5/conf/lotus.conf",
    ".config/fcitx5/config",
    ".config/fcitx5/profile",
    ".xinputrc",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entry(path: Path) -> dict[str, str]:
    """The [Desktop Entry] or [Nemo Action] group of a file."""
    parser = configparser.RawConfigParser(strict=True, delimiters=("=",), comment_prefixes=("#",))
    parser.optionxform = str
    parser.read_string(path.read_text(encoding="utf-8"))
    return dict(parser[parser.sections()[0]])


class DebCase(unittest.TestCase):
    """The files of the built caramos-settings-common, unpacked once."""

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-deb", "fakeroot", "gio")
        [cls.deb] = [deb for deb in debs() if deb.name.startswith(f"{PACKAGE}_")]
        cls.tree = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="caramos-menu-")))
        subprocess.run(["dpkg-deb", "-x", str(cls.deb), str(cls.tree)], check=True)

    def files_below(self, folder: str) -> set[str]:
        top = self.tree / folder
        return {path.relative_to(top).as_posix() for path in top.rglob("*") if path.is_symlink() or not path.is_dir()}


class MenuTests(DebCase):
    def test_same_six_in_three_folders(self) -> None:
        for menu in MENUS:
            with self.subTest(menu=menu):
                self.assertEqual(self.files_below(menu), {f"{name}.desktop" for name in ENTRIES})
                for name in ENTRIES:
                    copy, first = (self.tree / folder / f"{name}.desktop" for folder in (menu, MENUS[0]))
                    self.assertFalse(copy.is_symlink())
                    self.assertEqual(copy.read_bytes(), first.read_bytes(), name)

    def test_hidden_entries_still_start(self) -> None:
        for name, expected in ENTRIES.items():
            with self.subTest(name=name):
                path = self.tree / MENUS[0] / f"{name}.desktop"
                self.assertEqual(entry(path), {"Type": "Application", **expected, "NoDisplay": "true"})
                comments = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("#")]
                self.assertEqual(len(comments), 1)
                self.assertIn(f"/usr/share/applications/{name}.desktop", comments[0])

    def test_no_usr_local(self) -> None:
        for deb in debs():
            with self.subTest(deb=deb.name):
                listing = subprocess.run(["dpkg-deb", "-c", str(deb)], capture_output=True, text=True, check=True)
                self.assertEqual([line for line in listing.stdout.splitlines() if "./usr/local" in line], [])


class UninstallTests(DebCase):
    """"Uninstall" of the Start menu, in a fake root with a mint-common."""

    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-uninstall-")))

    def root(self, *, traced: bool = False) -> FakeRoot:
        root = FakeRoot(self.folder / "root", traced=traced)
        self.addCleanup(root.close)
        root.mint()
        root.extract(ota_deb())
        root.install(make_deb(self.folder, "mint-common", {UNINSTALL: (MINTS_PROGRAM, 0o755)}))
        return root

    def diversions(self, root: FakeRoot) -> dict[str, tuple[str, str]]:
        """Every diversion but those of the two patched files of mintreport, which test_mintreport_look looks at."""
        return {path: by for path, by in root.diversions().items() if "/linuxmint/mintreport/" not in path}

    def uninstall(self, root: FakeRoot, *args: str) -> str:
        """What the Start menu's command prints. The programs it names are those of the fake root."""
        program = self.folder / "uninstall"
        program.write_text(root.read(UNINSTALL).replace("/usr/", f"{root.base}/usr/"), encoding="utf-8")
        result = subprocess.run(["sh", str(program), *args], capture_output=True, text=True, check=True)
        return result.stdout

    def test_uninstall_goes_through_the_check(self) -> None:
        root = self.root(traced=True)
        root.install(self.deb)
        self.assertEqual(os.readlink(root.base / UNINSTALL[1:]), "../libexec/caramos/mint-remove-application")
        self.assertEqual(root.read(UNINSTALL), root.read(OWN_UNINSTALL))
        self.assertEqual(stat.S_IMODE((root.base / OWN_UNINSTALL[1:]).stat().st_mode), 0o755)
        self.assertEqual(self.diversions(root), {UNINSTALL: (f"{UNINSTALL}.distrib", PACKAGE)})
        self.assertEqual(root.read(f"{UNINSTALL}.distrib"), MINTS_PROGRAM)
        self.assertTrue(os.access(root.base / CHECK[1:], os.X_OK), "caramos-ota has no check at that path any more")

        root.write(CHECK, '#!/bin/sh\nprintf "[%s]" checked "$@"\n', 0o755)
        self.assertEqual(self.uninstall(root, "/usr/share/applications/a b.desktop", "x"),
                         "[checked][/usr/share/applications/a b.desktop][x]")
        (root.base / CHECK[1:]).unlink()
        self.assertEqual(self.uninstall(root, "/usr/share/applications/a.desktop"),
                         "Mint removes: /usr/share/applications/a.desktop\n")

    def test_1x_local_diversion_taken_over(self) -> None:
        """What migration 20261215120000 left: a local diversion, and its own script at Mint's path."""
        root = self.root()
        subprocess.run(
            ["fakeroot", "dpkg-divert", f"--root={root.base}", f"--admindir={root.admindir}", "--local", "--rename",
             "--divert", f"{UNINSTALL}.distrib", "--add", UNINSTALL],
            env=root.env(), capture_output=True, text=True, check=True)
        root.write(UNINSTALL, "#!/bin/sh\n# the script of the migration\n", 0o755)
        self.assertEqual(root.diversions(), {UNINSTALL: (f"{UNINSTALL}.distrib", "LOCAL")})
        before = os.lstat(root.base / f"{UNINSTALL}.distrib"[1:])

        result = root.install(self.deb)
        self.assertIn(f"divert: took over the local diversion of {UNINSTALL}\n", result.stdout)
        self.assertEqual(self.diversions(root), {UNINSTALL: (f"{UNINSTALL}.distrib", PACKAGE)})
        after = os.lstat(root.base / f"{UNINSTALL}.distrib"[1:])
        self.assertEqual((after.st_ino, after.st_mtime_ns, after.st_mode),
                         (before.st_ino, before.st_mtime_ns, before.st_mode))
        self.assertEqual(root.read(UNINSTALL), root.read(OWN_UNINSTALL))

    def test_owner_is_the_package_that_ships_the_target(self) -> None:
        """The fake mint-common of the other tests has the right name whatever the .replace line says."""
        lines = (PACKAGE_DIR / f"debian/{PACKAGE}.d/50-menu.replace").read_text(encoding="utf-8").splitlines()
        rows = [line.split()[:2] for line in lines if line.strip() and not line.startswith("#")]
        self.assertEqual(dict(rows), TARGET_OWNERS)

    def test_removed(self) -> None:
        root = self.root()
        root.install(self.deb)
        result = root.dpkg("--remove", PACKAGE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(root.diversions(), {})
        self.assertFalse((root.base / UNINSTALL[1:]).is_symlink())
        self.assertEqual(root.read(UNINSTALL), MINTS_PROGRAM)
        self.assertFalse(os.path.lexists(root.base / f"{UNINSTALL}.distrib"[1:]))

    def test_removed_when_mints_program_cannot_come_back(self) -> None:
        """Somebody locked it (chattr +i), or has a folder there: the removal ends all the same, with nothing of ours
        at Mint's path."""
        for case in ("locked", "a folder"):
            with self.subTest(case=case):
                root = self.root()
                root.install(self.deb)
                diverted = root.base / f"{UNINSTALL}.distrib"[1:]
                if case == "locked":
                    for script in ("prerm", "postrm"):
                        path = root.admindir / f"info/{PACKAGE}.{script}"
                        first, _, rest = path.read_text(encoding="utf-8").partition("\n")
                        path.write_text(f"{first}\n{frozen_points(f'{UNINSTALL}.distrib')}{rest}", encoding="utf-8")
                else:
                    diverted.unlink()
                    root.write(f"{UNINSTALL}.distrib/inside", "in a folder\n")
                result = root.dpkg("--purge", PACKAGE)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(f"divert: {UNINSTALL}.distrib cannot be changed, left alone\n", result.stdout)
                self.assertEqual(root.diversions(), {})
                if case == "locked":
                    self.assertEqual((root.read(UNINSTALL), diverted.read_text(encoding="utf-8")), (MINTS_PROGRAM,) * 2)
                else:
                    self.assertFalse(os.path.lexists(root.base / UNINSTALL[1:]))
                    self.assertEqual(root.read(f"{UNINSTALL}.distrib/inside"), "in a folder\n")
                shutil.rmtree(root.base)


class ProgramTests(DebCase):
    def test_wrappers(self) -> None:
        """The files that are what 1.x machines have, the two wrappers among them, and every shell script parses."""
        for path, (digest, mode) in SAME_AS_1X.items():
            with self.subTest(path=path):
                self.assertEqual(sha256(self.tree / path)[:16], digest)
                self.assertEqual(stat.S_IMODE((self.tree / path).stat().st_mode), mode)
        for path in (f"{LIBEXEC}/caramos-blueman-applet", f"{LIBEXEC}/caramos-evolution-alarm-notify",
                     f"{LIBEXEC}/mint-remove-application", PRIMER):
            with self.subTest(syntax=path):
                subprocess.run(["sh", "-n", str(self.tree / path)], check=True)


class FilesTests(DebCase):
    def test_nothing_else_in_the_folders(self) -> None:
        """No catalogs, no template and no second .nemo_action next to the scripts, as the ISO had them."""
        expected = {path for path in SAME_AS_1X if path.startswith(f"{ACTIONS}/")} | {CHANGED}
        self.assertEqual({f"{ACTIONS}/{name}" for name in self.files_below(ACTIONS)}, expected)
        self.assertEqual(stat.S_IMODE((self.tree / CHANGED).stat().st_mode), 0o644)

    def test_actions_name_only_files_that_are_there(self) -> None:
        """Every file that an Exec= or a Conditions= names is in this package or in caramos-ota."""
        listing = subprocess.run(["dpkg-deb", "-c", str(ota_deb())], capture_output=True, text=True, check=True).stdout
        ota = {line.split()[5].lstrip(".") for line in listing.splitlines()}
        for uuid in (COPY_PATH, SHORTCUT, KDE_CONNECT):
            action = entry(self.tree / ACTIONS / f"{uuid}.nemo_action")
            text = f"{action['Exec']} {action.get('Conditions', '')}"
            named = re.findall(r"/usr/share/[^\s\"'>]+", text)
            named += [f"/{ACTIONS}/{path}" for path in re.findall(r"<([^\s>]+)", text)]
            with self.subTest(uuid=uuid):
                self.assertTrue(named)
                for path in named:
                    self.assertTrue(os.access(self.tree / path[1:], os.X_OK) or path in ota, path)

    def test_actions_speak_vietnamese(self) -> None:
        for uuid in (COPY_PATH, SHORTCUT, KDE_CONNECT):
            with self.subTest(uuid=uuid):
                action = entry(self.tree / ACTIONS / f"{uuid}.nemo_action")
                self.assertTrue(action["Name[vi]"] and action["Comment[vi]"])

    def texts(self, language: str, home: Path) -> list[str]:
        """The three texts of text.py in a session of that language, against the catalogs of the package."""
        program = (
            "import gettext, json, sys\n"
            "bind = gettext.bindtextdomain\n"
            "gettext.bindtextdomain = lambda domain, folder: bind(domain, sys.argv[2] + folder)\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import text\n"
            "print(json.dumps([text.ACTION_TITLE, text.SHORTCUTS_NOT_CREATED_MESSAGE,\n"
            "                  text.FILE_ALREADY_EXISTS_AT_THE_DESKTOP_FOLDER]))\n"
        )
        env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LANGUAGE": language}
        command = [sys.executable, "-B", "-c", program, str(self.tree / ACTIONS / SHORTCUT), str(self.tree)]
        result = subprocess.run(command, env=env, capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    def test_actions_work_without_the_home(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            vietnamese = self.texts("vi", Path(home))
            english = self.texts("en", Path(home))
        self.assertEqual(vietnamese[0], "Tạo lối tắt trên màn hình")
        self.assertEqual(english[0], "Create a desktop shortcut")
        for one, other in zip(vietnamese, english, strict=True):
            self.assertNotEqual(one, other)

    def test_every_language_is_there(self) -> None:
        name = f"LC_MESSAGES/{SHORTCUT}.mo"
        found = {path.split("/", 1)[0] for path in self.files_below("usr/share/locale") if path.endswith(name)}
        self.assertEqual(sorted(found), sorted(LANGUAGES))

    def test_caramos_ota_reads_the_same_catalogs(self) -> None:
        """caramos-desktop-shortcut of caramos-ota takes its message from the folder that has the catalogs here."""
        program = "usr/share/caramos-ota/desktop-shortcut/caramos-desktop-shortcut"
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["dpkg-deb", "-x", str(ota_deb()), tmp], check=True)
            text = (Path(tmp) / program).read_text(encoding="utf-8")
        [folder] = re.findall(r'^SYSTEM_LOCALE = "/(.+)"$', text, re.MULTILINE)
        for language in LANGUAGES:
            self.assertTrue((self.tree / folder / language / f"LC_MESSAGES/{SHORTCUT}.mo").is_file(), language)


class NewHomeTests(DebCase):
    def test_new_home(self) -> None:
        found = self.files_below("etc/skel")
        self.assertEqual(found - INPUT_METHOD_SKELETON, SKELETON)
        self.assertIn(found & INPUT_METHOD_SKELETON, (set(), INPUT_METHOD_SKELETON))

    def defaults(self) -> dict[str, str]:
        parser = configparser.RawConfigParser(strict=True, delimiters=("=",))
        parser.optionxform = str
        parser.read_string((self.tree / "etc/skel" / DEFAULT_APPS).read_text(encoding="utf-8"))
        return dict(parser["Default Applications"])

    def test_default_apps_with_chrome_installed(self) -> None:
        """What GLib opens in a new account when the programs of the ISO, Chrome and another one that opens everything
        are there. test_names_exist.py has the names of the ISO's programs."""
        defaults = self.defaults()
        self.assertEqual({kind for kind, name in defaults.items() if name == "firefox.desktop"},
                         {"text/html", *(f"x-scheme-handler/{name}" for name in ("http", "https", "about", "unknown"))})
        with tempfile.TemporaryDirectory(prefix="caramos-default-apps-") as folder:
            apps = Path(folder) / "applications"
            apps.mkdir()
            for name in {*defaults.values(), "google-chrome.desktop", "aaa.desktop"}:
                (apps / name).write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec=/bin/true\n"
                                         f"MimeType={';'.join(defaults)};\n", encoding="utf-8")
            env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "HOME": folder, "XDG_DATA_HOME": f"{folder}/none",
                   "XDG_DATA_DIRS": folder, "XDG_CONFIG_HOME": str(self.tree / "etc/skel/.config"),
                   "XDG_CONFIG_DIRS": f"{folder}/none"}
            for kind, name in defaults.items():
                with self.subTest(kind=kind):
                    result = subprocess.run(["gio", "mime", kind], env=env, capture_output=True, text=True, check=True)
                    self.assertTrue(result.stdout.splitlines()[0].endswith(f": {name}"), result.stdout)

    def test_default_apps_of_1x_are_replaced(self) -> None:
        """The skeleton's list of 1.x becomes the new one; a list that a person or a school wrote stays, and so does
        the one in every home."""
        old = (self.tree / "etc/skel" / DEFAULT_APPS).read_text(encoding="utf-8")
        for new_name, old_name in OLD_NAMES.items():
            old = old.replace(f"={new_name}", f"={old_name}")
        self.assertEqual(hashlib.sha256(old.encode()).hexdigest(), OLD_DEFAULT_APPS)
        for name, before in {"1.x": old, "own": old + "text/csv=org.x.editor.desktop\n"}.items():
            with self.subTest(list=name), tempfile.TemporaryDirectory(prefix="caramos-default-apps-") as folder:
                root = FakeRoot(Path(folder))
                self.addCleanup(root.close)
                root.mint()
                root.extract(ota_deb())
                root.write(f"/etc/skel/{DEFAULT_APPS}", before)
                root.write(f"/home/an/{DEFAULT_APPS}", old)
                result = root.dpkg(*UNATTENDED, "--install", str(self.deb))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                shipped = (self.tree / "etc/skel" / DEFAULT_APPS).read_text(encoding="utf-8")
                self.assertEqual(root.read(f"/etc/skel/{DEFAULT_APPS}"), shipped if name == "1.x" else before)
                self.assertEqual(root.read(f"/home/an/{DEFAULT_APPS}"), old)

    def test_desktop_launcher_is_the_app_centers(self) -> None:
        """When this is red, the App Center has a new entry: copy it to payload/, as the message says."""
        original = APP_CENTER / "usr/share/applications/caramos-app-center.desktop"
        if not original.is_file():
            missing = f"{original} is missing: git submodule update --init packages/caramos-app-center"
            if os.environ.get("CI"):
                self.fail(missing)
            self.skipTest(missing)
        shipped = self.tree / "etc/skel/Desktop/caramos-app-center.desktop"
        self.assertEqual(shipped.read_text(encoding="utf-8"), original.read_text(encoding="utf-8"),
                         f"copy {original} to payload/{PACKAGE}/etc/skel/Desktop/ (mode 0755)")
        self.assertEqual(stat.S_IMODE(shipped.stat().st_mode), 0o755)


if __name__ == "__main__":
    unittest.main()
