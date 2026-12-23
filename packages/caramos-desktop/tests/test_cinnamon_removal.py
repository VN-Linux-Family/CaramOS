"""After a purge of caramos-settings-cinnamon an account of CaramOS's look starts from Mint's Cinnamon (TC-PKG-09, F7 of
docs/caramos-1.7-packages/qa-runs/phase-4b-rest.md: a black desktop and a panel without a Start button).

debian/caramos-settings-cinnamon.d/50-accounts.postrm takes the values that name something of CaramOS's packages out of
the account's dconf database and keeps them in ~/.config/dconf/user.caramos-removed. The databases here are real ones,
made and read by the real dconf. The accounts, runuser, systemd-run and what looks for processes are the test's own, as
in test_xfce_removal.py.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_xfce_removal
from harness import debs, require_tools

PACKAGE = "caramos-settings-cinnamon"
TOP = Path(__file__).resolve().parents[2]
FRAGMENT = TOP / "caramos-desktop/debian/caramos-settings-cinnamon.d/50-accounts.postrm"
MARK = "/* caramos-look-preview */"
DATABASE = ".config/dconf/user"
REMOVED = f"{DATABASE}.caramos-removed"
UNIT = "caramos-cinnamon-after-removal"

# What a look of CaramOS's leaves in an account (vm-cin1, F7), and next to it what the person chose.
GONE = """\
[org/cinnamon]
enabled-applets=['panel1:left:0:Cinnamenu@json:0', 'panel1:center:0:grouped-window-list@cinnamon.org:1', \
'panel1:right:6:caramos-control-center@caramos:24']
enabled-extensions=['caramos-look@caramos']
panel-zone-icon-sizes='[{"panelId": 1, "left": 32, "center": 32, "right": 18}]'
panel-zone-symbolic-icon-sizes='[{"panelId": 1, "left": 20, "center": 20, "right": 16}]'
panel-zone-text-sizes='[{"panelId": 1, "left": 0.0, "center": 0.0, "right": 0.0}]'
panels-autohide=['1:false']
panels-enabled=['1:0:bottom']
panels-height=['1:52']
[org/cinnamon/desktop/background]
picture-uri='file:///usr/share/backgrounds/caramos/default.png'
[org/cinnamon/desktop/interface]
cursor-theme='Bibata-Modern-Classic-CaramOS'
font-name='Be Vietnam Pro 10'
gtk-theme='caramos-dark-CaramOS-Looks-0a1b2c3d'
icon-theme='Tela-circle-dark'
[org/cinnamon/desktop/wm/preferences]
theme='caramos-dark'
titlebar-font='Be Vietnam Pro Bold 10'
[org/cinnamon/theme]
name='caramos-dark'
[org/gnome/desktop/interface]
font-name='Be Vietnam Pro 10'
"""
OWN = """\
[org/cinnamon]
hotcorner-layout=['expo:true:0']
next-applet-id=26
[org/cinnamon/desktop/interface]
text-scaling-factor=1.25
[org/cinnamon/desktop/keybindings/custom-keybindings/custom5]
binding=['<Super>e']
command='caramos-help'
name='Hướng dẫn'
[org/gnome/desktop/interface]
monospace-font-name='Ubuntu Mono 13'
[org/nemo/window-state]
geometry="800x550+1+1 it's"
"""
# A desktop of a person's own: nothing in it needs CaramOS.
ELSEWHERE = """\
[org/cinnamon]
enabled-applets=['panel1:left:0:menu@cinnamon.org:0', 'panel1:right:0:weather@mockturtl:3']
enabled-extensions=['transparent-panels@germanfr']
panels-height=['1:60']
[org/cinnamon/desktop/background]
picture-uri='file:///home/mai/.local/share/caramos/look/walls/hoa.jpg'
[org/cinnamon/desktop/interface]
font-name='Noto Sans 12'
gtk-theme='Mint-Y-Dark'
icon-theme='Papirus'
"""


class RemovalCase(test_xfce_removal.RemovalCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-deb", "fakeroot", "dconf")
        cls.deb = next(deb for deb in debs() if deb.name.startswith(f"{PACKAGE}_"))

    def setUp(self) -> None:
        super().setUp()
        self.root.mint("Cinnamon")
        self.running = self.tmp / "running"  # a line "UID NAME" for each process that is there
        self.running.write_text("", encoding="utf-8")
        self.ended = self.tmp / "pkill.log"
        self.stub("pgrep", f'[ "$1 $3" = "-u -x" ] || exit 99\ngrep -qx "$2 $4" {self.running}\n')
        self.stub("pkill", f'echo "$*" >> {self.ended}\nexit 1\n')

    def desktop(self, name: str, uid: int, settings: str, files: dict[str, str] | None = None, **kwargs) -> Path:
        home = self.account(name, uid, files or {}, **kwargs)
        self.write(home, settings)
        return home

    def write(self, home: Path, settings: str) -> None:
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        (folder / "user").write_text(settings, encoding="utf-8")
        (home / DATABASE).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["dconf", "compile", home / DATABASE, folder], check=True)
        (home / DATABASE).chmod(0o600)

    def settings(self, file: Path) -> str:
        """What a database holds, without the empty lines."""
        profile = self.tmp / "profile"
        profile.write_text(f"file-db:{file}\n", encoding="utf-8")
        text = subprocess.run(["dconf", "dump", "/"], check=True, capture_output=True, text=True,
                              env={"PATH": os.environ["PATH"], "HOME": str(self.tmp), "DCONF_PROFILE": str(profile)}).stdout
        return "".join(line + "\n" for line in text.splitlines() if line)

    def both(self, *texts: str) -> str:
        """Key files joined into one, as dconf prints it."""
        file = self.tmp / "both"
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        for number, text in enumerate(texts):
            (folder / str(number)).write_text(text, encoding="utf-8")
        subprocess.run(["dconf", "compile", file, folder], check=True)
        return self.settings(file)

    def purge(self) -> subprocess.CompletedProcess[str]:
        self.root.install(self.deb)
        result = self.root.purge(PACKAGE)
        self.assertEqual(self.root.status(PACKAGE), "")
        return result


class PurgeTests(RemovalCase):
    def test_a_look_goes_and_the_rest_stays(self) -> None:
        home = self.desktop("lan", 1001, self.both(GONE, OWN))
        result = self.purge()
        self.assertEqual(self.settings(home / DATABASE), self.both(OWN))
        self.assertEqual((home / REMOVED).read_text(encoding="utf-8"), self.both(GONE))
        self.assertEqual([(home / name).stat().st_mode & 0o777 for name in (DATABASE, REMOVED)], [0o600, 0o600])
        self.assertEqual(sorted(path.name for path in (home / ".config/dconf").iterdir()), ["user", "user.caramos-removed"])
        self.assertIn("cinnamon: lan starts from Mint's desktop", result.stdout)
        self.assertEqual(self.asked_for(), ["lan"])
        self.assertFalse(self.started.exists(), "no session is open: nothing waits for one")
        # dconf-service writes its own copy of the database again; one that is left must not bring it all back.
        self.assertEqual(self.ended.read_text(encoding="utf-8").splitlines(),
                         ["-TERM -u 1001 -x dconf-service", "-KILL -u 1001 -x dconf-service"])

    def test_a_desktop_without_a_look_is_not_touched(self) -> None:
        home = self.desktop("mai", 1002, self.both(ELSEWHERE, OWN),
                            {".local/share/cinnamon/applets/weather@mockturtl/applet.js": "// the person's own\n",
                             ".config/gtk-3.0/gtk.css": "menu { border-radius: 0; }\n"})
        empty = self.account("tam", 1003, {})
        before = {path: (path.stat().st_ino, path.stat().st_mtime_ns) for path in home.rglob("*")}
        result = self.purge()
        self.assertEqual({path: (path.stat().st_ino, path.stat().st_mtime_ns) for path in home.rglob("*")}, before)
        self.assertEqual(list(empty.iterdir()), [])
        self.assertNotIn("cinnamon: ", result.stdout)
        self.assertFalse(self.ended.exists(), "nobody's dconf-service ends for nothing")

    def test_value_by_value(self) -> None:
        """One theme picked by hand stays while the others go; the person's own extensions stay in the list; bars are
        only the look's when an applet on them is gone."""
        home = self.desktop("lan", 1001, """\
[org/cinnamon]
enabled-extensions=['transparent-panels@germanfr', 'caramos-look@caramos', 'blur-overview@nailfarmer.nailfarmer.com']
panels-height=['1:60']
[org/cinnamon/desktop/interface]
gtk-theme='Mint-Y-Dark'
icon-theme='Tela-circle-light'
""")
        self.purge()
        self.assertEqual(self.settings(home / DATABASE), """\
[org/cinnamon]
enabled-extensions=['transparent-panels@germanfr']
panels-height=['1:60']
[org/cinnamon/desktop/interface]
gtk-theme='Mint-Y-Dark'
""")
        self.assertEqual((home / REMOVED).read_text(encoding="utf-8"), """\
[org/cinnamon]
enabled-extensions=['transparent-panels@germanfr', 'caramos-look@caramos', 'blur-overview@nailfarmer.nailfarmer.com']
[org/cinnamon/desktop/interface]
icon-theme='Tela-circle-light'
""")

    def test_a_set_of_the_persons_own_stays(self) -> None:
        """Tela-circle and Cinnamon-Delight are public: in another colour, or in the home, they work without CaramOS. The
        folder that CaramOS Looks has there for Lotus's icon is no set."""
        dark = "[org/cinnamon/desktop/interface]\nicon-theme='Tela-circle-dark'\n"
        cases = {
            "another colour": ("[org/cinnamon/desktop/interface]\nicon-theme='Tela-circle-blue'\n", {}, True),
            "icons in the home": (dark, {".local/share/icons/Tela-circle-dark/index.theme": "x"}, True),
            "icons in the old folder": (dark, {".icons/Tela-circle-dark/index.theme": "x"}, True),
            "a changed theme": ("[org/cinnamon/theme]\nname='Cinnamon-Delight-Mine'\n", {}, True),
            "a theme in the home": ("[org/cinnamon/theme]\nname='Cinnamon-Delight'\n",
                                    {".themes/Cinnamon-Delight/cinnamon/cinnamon.css": "x"}, True),
            "no icons": ("[org/cinnamon/desktop/interface]\nicon-theme=''\n", {}, True),
            "Lotus's icon": (dark, {".local/share/icons/Tela-circle-dark/symbolic/status/fcitx-lotus.svg": "x"}, False),
            "the look's frame": ("[org/cinnamon/desktop/wm/preferences]\ntheme='Cinnamon-Delight-CaramOS-Looks-0a1b2c3d'\n",
                                 {".local/share/themes/Cinnamon-Delight-CaramOS-Looks-0a1b2c3d/index.theme": "x"}, False),
        }
        homes = {name: self.desktop(f"a{n}", 2000 + n, text, files)
                 for n, (name, (text, files, _)) in enumerate(cases.items())}
        self.purge()
        for name, (text, _, stays) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.settings(homes[name] / DATABASE), text if stays else "")

    def test_pictures(self) -> None:
        """Those of the packages go, by themselves or as a slideshow; a folder that only begins like ours stays."""
        text = "[org/cinnamon/desktop/background]\npicture-uri='{}'\n"
        folders = [path.name for path in (TOP / "caramos-desktop/payload/caramos-branding/usr/share/backgrounds").iterdir()]
        self.assertIn("CaramOS", folders)
        ours = [f"file:///usr/share/backgrounds/{name}/a.jpg" for name in folders]
        ours += ["xml:///usr/share/cinnamon-background-properties/caramos.xml", "/usr/share/caramos/a.png"]
        others = ["file:///usr/share/backgrounds/caramos-lop10/a.jpg", "file:///usr/share/backgrounds/linuxmint/a.jpg"]
        homes = {uri: self.desktop(f"a{n}", 2000 + n, text.format(uri)) for n, uri in enumerate(ours + others)}
        self.purge()
        for uri, home in homes.items():
            with self.subTest(uri):
                self.assertEqual(self.settings(home / DATABASE), "" if uri in ours else text.format(uri))

    def test_other_programs_values_are_not_ours(self) -> None:
        text = "[org/someone/else]\nicon-theme='caramos-dark'\npicture='/usr/share/backgrounds/caramos/a.jpg'\n"
        home = self.desktop("lan", 1001, text)
        self.purge()
        self.assertEqual(self.settings(home / DATABASE), text)

    def test_nothing_is_left_in_the_database(self) -> None:
        home = self.desktop("lan", 1001, "[org/cinnamon/theme]\nname='Cinnamon-Delight'\n")
        self.purge()
        self.assertEqual(self.settings(home / DATABASE), "")

    def test_the_looks_files_in_the_home(self) -> None:
        """Its copies of Mint's applets would run instead of Mint's, and its gtk.css counts for every program."""
        applets = ".local/share/cinnamon/applets"
        ours = {f"{applets}/calendar@cinnamon.org/applet.js": "// CaramOS looks\n",
                f"{applets}/Cinnamenu@json/5.8/display.js": "caramosStartLayout\n"}
        css = {".config/gtk-3.0/gtk.css": MARK, ".config/gtk-4.0/gtk.css": MARK}
        own = {f"{applets}/weather@mockturtl/applet.js": "// the person's own\n"}
        home = self.desktop("lan", 1001, GONE, {**ours, **css, **own})
        self.purge()
        files = self.files_but_dconf(home)
        self.assertEqual(files, {**{name.replace("/applets/", "/applets.caramos-removed/"): text
                                    for name, text in ours.items()},
                                 **{f"{name}.caramos-removed": text for name, text in css.items()}, **own})

    def files_but_dconf(self, home: Path) -> dict[str, str]:
        dconf = home / ".config/dconf"
        shutil.move(dconf, self.tmp / "moved")
        try:
            return self.files(home)
        finally:
            shutil.move(self.tmp / "moved", dconf)

    def test_a_menu_of_the_persons_own_is_not_gone(self) -> None:
        """Cinnamenu from Cinnamon's own site, in the home: it works without CaramOS."""
        text = "[org/cinnamon]\nenabled-applets=['panel1:left:0:Cinnamenu@json:0']\n"
        home = self.desktop("lan", 1001, text, {".local/share/cinnamon/applets/Cinnamenu@json/applet.js": "// theirs\n"})
        self.purge()
        self.assertEqual(self.settings(home / DATABASE), text)
        self.assertFalse((home / REMOVED).exists())

    def test_gtk_css_stays_for_xfce(self) -> None:
        home = self.desktop("lan", 1001, GONE, {".config/gtk-3.0/gtk.css": MARK})
        self.root.install(self.deb)
        status = self.root.base / test_xfce_removal.harness.ADMINDIR / "status"
        status.write_text(status.read_text(encoding="utf-8") + "\nPackage: caramos-settings-xfce\n"
                          "Status: install ok installed\nMaintainer: x <x@example.invalid>\nArchitecture: all\nVersion: 1\n"
                          "Description: x\n", encoding="utf-8")
        self.root.purge(PACKAGE)
        self.assertTrue((home / ".config/gtk-3.0/gtk.css").exists())
        self.assertTrue((home / REMOVED).exists())

    def test_an_earlier_copy_is_kept(self) -> None:
        home = self.desktop("lan", 1001, GONE)
        (home / REMOVED).write_text("from an earlier purge\n", encoding="utf-8")
        self.purge()
        self.assertEqual((home / REMOVED).read_text(encoding="utf-8"), self.both(GONE))
        self.assertEqual((home / f"{REMOVED}.~1~").read_text(encoding="utf-8"), "from an earlier purge\n")

    def test_a_home_that_is_a_link(self) -> None:
        home = self.desktop("lan", 1001, GONE, home="/data/lan")
        (self.root.base / "home").mkdir(exist_ok=True)
        (self.root.base / "home/lan").symlink_to(home)
        self.passwd.write_text("lan:x:1001:1001::/home/lan:/bin/bash\n", encoding="utf-8")
        self.purge()
        self.assertEqual(self.settings(home / DATABASE), "")

    def test_accounts_that_cannot_be_done(self) -> None:
        """An encrypted home whose owner is logged out has no database to see; one that cannot be written in and one
        that is damaged stay as they are. None of them stops the others, nor the purge."""
        self.account("khoa", 1001, {"Access-Your-Private-Data.desktop": "x"})
        locked, damaged = self.desktop("day", 1002, GONE), self.account("hong", 1003, {DATABASE: "not a database"})
        last = self.desktop("lan", 1004, GONE)
        (locked / ".config/dconf").chmod(0o500)
        self.addCleanup((locked / ".config/dconf").chmod, 0o700)
        result = self.purge()
        self.assertEqual(self.settings(locked / DATABASE), self.both(GONE))
        self.assertEqual((damaged / DATABASE).read_text(encoding="utf-8"), "not a database")
        self.assertIn("cinnamon: the settings of day stay as they are", result.stdout)
        self.assertEqual(self.settings(last / DATABASE), "")

    def test_a_full_drive_changes_nothing(self) -> None:
        """What is written is read again before it takes the place of the old one."""
        home = self.desktop("lan", 1001, self.both(GONE, OWN))
        real = shutil.which("dconf")
        self.stub("dconf", f'[ "$1" != compile ] || {{ : > "$2"; exit 0; }}\nexec {real} "$@"\n')
        result = self.purge()
        self.assertEqual(self.settings(home / DATABASE), self.both(GONE, OWN))
        self.assertEqual([path.name for path in (home / ".config/dconf").iterdir()], ["user"])
        self.assertIn("cinnamon: the settings of lan stay as they are", result.stdout)

    def test_a_reading_that_fails_changes_nothing(self) -> None:
        """An empty answer of a dconf that failed is not a database without settings."""
        real, count = shutil.which("dconf"), self.tmp / "dumps"
        home = self.desktop("lan", 1001, self.both(GONE, OWN))
        for number in (1, 2, 3):
            with self.subTest(number):
                self.root.install(self.deb)
                self.write(home, self.both(GONE, OWN))
                count.write_text("", encoding="utf-8")
                self.stub("dconf", f'if [ "$1" = dump ]; then echo x >> {count}\n'
                          f'[ "$(wc -l < {count})" != {number} ] || exit 1; fi\nexec {real} "$@"\n')
                result = self.root.purge(PACKAGE)
                self.assertGreaterEqual(len(count.read_text(encoding="utf-8").split()), number)
                self.assertEqual(self.settings(home / DATABASE), self.both(GONE, OWN))
                self.assertFalse((home / REMOVED).exists())
                self.assertIn("cinnamon: the settings of lan stay as they are", result.stdout)

    def test_remove_and_upgrade_change_nothing(self) -> None:
        home = self.desktop("lan", 1001, GONE)
        self.root.install(self.deb)
        self.root.install(self.deb)
        self.root.dpkg("--remove", PACKAGE)
        self.assertEqual((self.settings(home / DATABASE), self.asked_for()), (self.both(GONE), []))
        self.root.purge(PACKAGE)
        self.assertEqual(self.settings(home / DATABASE), "")

    def test_the_names_are_those_of_the_packages(self) -> None:
        """Every theme, icon set and pointer that CaramOS's packages put on the computer goes, every value that CaramOS
        has as a default too, and every applet and extension that is not Cinnamon's own."""
        names = {"gtk-theme": [], "icon-theme": []}
        for folder in (TOP / "caramos-artwork/files/usr/share", TOP / "caramos-ota/usr/share"):
            names["gtk-theme"] += [path.name for path in (folder / "themes").glob("*")]
            names["icon-theme"] += [path.name for path in (folder / "icons").glob("*")
                                    if path.name not in ("hicolor", "Bibata-Modern-Classic-CaramOS-base")]
        self.assertTrue(all(names.values()))
        homes = {}
        for key, values in names.items():
            for value in values:
                homes[value] = self.desktop(f"a{len(homes)}", 2000 + len(homes),
                                            f"[org/cinnamon/desktop/interface]\n{key}='{value}'\n")
        xlets = [("applets", path.name) for path in (TOP / "caramos-ota/usr/share/caramos-ota/applets").glob("*@*")]
        xlets += [("extensions", path.name)
                  for path in (TOP / "caramos-ota/usr/share/caramos-ota/customize/extension").glob("*@*")]
        xlets += [(f"{spice['kind']}s", spice["uuid"]) for spice in
                  json.loads((TOP / "caramos-desktop/vendor/spices/sources.json").read_text(encoding="utf-8"))]
        for kind, uuid in xlets:
            value = f"panel1:left:0:{uuid}:3" if kind == "applets" else uuid
            homes[uuid] = self.desktop(f"a{len(homes)}", 2000 + len(homes), f"[org/cinnamon]\nenabled-{kind}=['{value}']\n")
        self.assertGreater(len(homes), 12)
        self.purge()
        for name, home in homes.items():
            with self.subTest(name):
                self.assertEqual(self.settings(home / DATABASE), "")

    def test_nothing_waits_without_an_end(self) -> None:
        calls = [line for line in FRAGMENT.read_text(encoding="utf-8").splitlines()
                 if "runuser -u" in line and not line.startswith("#")]
        self.assertTrue(calls and all("timeout -k 5 30 runuser -u" in line for line in calls), calls)


class OpenSessionTests(RemovalCase):
    bus = test_xfce_removal.OpenSessionTests.bus
    started_with = test_xfce_removal.OpenSessionTests.started_with
    stop = test_xfce_removal.OpenSessionTests.stop

    def session(self, uid: int = 1001) -> None:
        self.running.write_text(f"{uid} cinnamon-sessio\n", encoding="utf-8")
        self.bus(uid)

    def test_the_session_keeps_its_desktop_until_it_ends(self) -> None:
        home = self.desktop("lan", 1001, self.both(GONE, OWN), {".config/gtk-3.0/gtk.css": MARK})
        self.session()
        result = self.purge()
        self.assertEqual(self.settings(home / DATABASE), self.both(GONE, OWN))
        self.assertTrue((home / ".config/gtk-3.0/gtk.css").exists())
        self.assertIn("cinnamon: lan is logged in", result.stdout)
        argv, settings = self.started_with()
        self.assertEqual(argv[:5], ["--user", "--quiet", "--collect", "--no-block", f"--unit={UNIT}"])
        self.assertIn("ExecStopPost=-sh -c ${CARAMOS_PROGRAM}", argv)
        self.assertIn("Before=dbus.service dconf.service", argv)
        self.assertIn("pidwait -u 1001 -x cinnamon-sessio", argv[-1])
        self.assertEqual(self.stop(settings), 10)
        self.assertEqual(self.settings(home / DATABASE), self.both(OWN))
        self.assertEqual((home / REMOVED).read_text(encoding="utf-8"), self.both(GONE))

    def test_without_dconf_cli_at_the_logout(self) -> None:
        """`apt autoremove` in the open session takes it away: the unit has a copy."""
        self.desktop("lan", 1001, GONE)
        self.session()
        self.purge()
        _, settings = self.started_with()
        copy = self.root.base / "run/user/1001/caramos-removal/dconf"
        self.assertEqual(copy.read_bytes(), Path(shutil.which("dconf")).read_bytes())
        self.assertTrue(os.access(copy, os.X_OK))
        self.assertEqual(settings["PATH"].rpartition(":")[2], str(copy.parent))

    def test_installed_again_before_the_logout(self) -> None:
        home = self.desktop("lan", 1001, GONE)
        self.session()
        self.purge()
        _, settings = self.started_with()
        self.root.install(self.deb)
        for state in ("installed", "removed, its settings kept"):
            with self.subTest(state):
                self.assertEqual((self.stop(settings), self.settings(home / DATABASE)), (0, self.both(GONE)))
            self.root.dpkg("--remove", PACKAGE)

    def test_a_second_purge_in_one_session(self) -> None:
        self.desktop("lan", 1001, GONE)
        self.session()
        units = self.root.base / "run/user/1001/systemd/transient"
        units.mkdir(parents=True)
        (units / f"{UNIT}.service").write_text("[Service]\n", encoding="utf-8")
        self.purge()
        self.assertFalse(self.started.exists(), "the unit of the first purge does it")

    def test_when_nothing_can_wait_it_is_done_at_once(self) -> None:
        """Better a program that asks for the theme gets Mint's than a black desktop at the next login."""
        home = self.desktop("lan", 1001, GONE)
        self.session()
        self.stub("systemd-run", "exit 1\n")
        self.purge()
        self.assertEqual(self.settings(home / DATABASE), "")

    def test_a_systemd_that_outlived_the_logout(self) -> None:
        home = self.desktop("lan", 1001, GONE)
        self.bus(1001)
        self.purge()
        self.assertFalse(self.started.exists())
        self.assertEqual(self.settings(home / DATABASE), "")


if __name__ == "__main__":
    unittest.main()
