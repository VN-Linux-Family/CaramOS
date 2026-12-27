"""After a purge of caramos-settings-xfce an account of CaramOS's look starts from Mint's Xfce (I2 of the first Xfce
trial of 1.7.0, qa.md A4 and TC-PKG-09: "the computer starts and logs in like plain Mint").

debian/caramos-settings-xfce.d/50-accounts.postrm sets the account's files aside that cannot stand without our files:
xfce4-panel.xml with a plugin of ours or a bar that borrows from our defaults, the theme names of an xsettings.xml with
a theme layer of CaramOS Looks, and the look's own gtk.css. It runs as the account. Here the accounts come from a getent that
reads a file of the test, runuser runs the command as the test's own user and writes down whom it was asked for, and
systemd-run writes down what it was given. All of them stand before the system's in PATH.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

import harness
from harness import FakeRoot, debs, require_tools

PACKAGE = "caramos-settings-xfce"
FRAGMENT = Path(__file__).resolve().parents[1] / "debian/caramos-settings-xfce.d/50-accounts.postrm"
CHANNELS = ".config/xfce4/xfconf/xfce-perchannel-xml"
# Panel files as xfconfd 4.18 wrote them over CaramOS's defaults (and Mint's behind them) in a container of noble: it
# writes every property of the defaults too, as <property name="..." type="empty"/>.
XFCONFD = Path(__file__).resolve().parent / "data/xfconfd"
MARK = "/* caramos-look-preview */"

# The panel of an account that got CaramOS's look: only what the look changed (vm-xfce1, I2).
LOOK_PANEL = """<?xml version="1.0" encoding="UTF-8"?>

<channel name="xfce4-panel" version="1.0">
  <property name="panels" type="array">
    <value type="int" value="1"/>
    <value type="int" value="2"/>
    <property name="panel-1" type="empty">
      <property name="plugin-ids" type="array">
        <value type="int" value="1"/>
        <value type="int" value="3"/>
        <value type="int" value="5"/>
      </property>
      <property name="size" type="uint" value="48"/>
    </property>
    <property name="panel-2" type="empty">
      <property name="plugin-ids" type="array">
        <value type="int" value="2"/>
      </property>
    </property>
  </property>
  <property name="plugins" type="empty">
    <property name="plugin-1" type="string" value="caramos-launcher"/>
    <property name="plugin-6" type="string" value="caramos-feedback"/>
  </property>
</channel>
"""
# Bars whose plugins 3 and 5 are CaramOS's tray and Control Center in our defaults, and launchers in Mint's.
BORROWED_PANEL = LOOK_PANEL.replace('value="caramos-launcher"', 'value="whiskermenu"').replace(
    '    <property name="plugin-6" type="string" value="caramos-feedback"/>\n', "")
# A whole panel of the person's own: every plugin is named, none of them ours.
OWN_PANEL = """<?xml version="1.0" encoding="UTF-8"?>

<channel name="xfce4-panel" version="1.0">
  <property name="configver" type="int" value="2"/>
  <property name="panels" type="array">
    <value type="int" value="1"/>
    <property name="panel-1" type="empty">
      <property name="position" type="string" value="p=8;x=0;y=0"/>
      <property name="plugin-ids" type="array">
        <value type="int" value="1"/>
        <value type="int" value="2"/>
      </property>
    </property>
  </property>
  <property name="plugins" type="empty">
    <property name="plugin-1" type="string" value="whiskermenu">
      <property name="button-title" type="string" value="caramos-launcher"/>
    </property>
    <property name="plugin-2" type="string" value="tasklist">
      <property name="grouping" type="uint" value="1"/>
    </property>
  </property>
</channel>
"""
# Only the height of a bar changed: nothing of ours is in it.
SIZE_ONLY = """<?xml version="1.0" encoding="UTF-8"?>

<channel name="xfce4-panel" version="1.0">
  <property name="panels" type="empty">
    <property name="panel-3" type="empty">
      <property name="size" type="uint" value="60"/>
    </property>
  </property>
</channel>
"""
LAYER_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>

<channel name="xsettings" version="1.0">
  <property name="Net" type="empty">
    <property name="ThemeName" type="string" value="caramos-look-a"/>
    <property name="IconThemeName" type="string" value="Tela-circle-dark"/>
  </property>
</channel>
"""
# With what the person chose besides: the size of the text, the font.
SIZED_SETTINGS = LAYER_SETTINGS.replace("  </property>\n</channel>", """    <property name="CursorBlink" type="empty"/>
  </property>
  <property name="Xft" type="empty">
    <property name="DPI" type="int" value="144"/>
  </property>
  <property name="Gtk" type="empty">
    <property name="CursorThemeName" type="string" value="Bibata-Modern-Classic"/>
    <property name="FontName" type="string" value="Noto Sans 12"/>
  </property>
</channel>""")
# The rest of a file of the look's: its theme, icons and pointer are gone, everything else is there.
THEMES = re.compile(r'    <property name="(?:Theme|IconTheme|CursorTheme)Name" [^\n]*\n')
OWN_SETTINGS = LAYER_SETTINGS.replace("caramos-look-a", "Mint-Y-Dark")
LOOK_CSS = f"{MARK}\n#XfcePanelWindowWrapper {{ background-image: none; }}\n"
OWN_CSS = "menu { border-radius: 0; }\n"


class RemovalCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-deb", "fakeroot")
        cls.deb = next(deb for deb in debs() if deb.name.startswith(f"{PACKAGE}_"))

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-xfce-removal-")))
        self.root = FakeRoot(self.tmp / "root")
        self.addCleanup(self.root.close)
        self.root.mint("Xfce")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.passwd = self.tmp / "passwd"
        self.passwd.write_text("", encoding="utf-8")
        self.asked = self.tmp / "runuser.log"
        self.started = self.tmp / "systemd-run"
        self.stub("getent", f'[ "$1" = passwd ] || exit 2\n[ -e {self.tmp}/getent-fails ] && exit 2\ncat {self.passwd}\n')
        self.stub("runuser", f'[ "$1" = -u ] && [ "$3" = -- ] || exit 99\n[ -e {self.tmp}/runuser-fails ] && exit 1\n'
                             f'printf "%s\\n" "$2" >> {self.asked}\nshift 3\nexec "$@"\n')
        self.stub("systemd-run", f'printf "%s\\0" "$@" > {self.started}\nenv > {self.started}.env\n')
        patch = mock.patch.object(harness, "PATH", f"{self.bin}:{harness.PATH}")
        patch.start()
        self.addCleanup(patch.stop)

    def stub(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
        path.chmod(0o755)

    def account(self, name: str, uid: int, files: dict[str, str], shell: str = "/bin/bash",
                home: str | None = None) -> Path:
        home = home or f"/home/{name}"
        with self.passwd.open("a", encoding="utf-8") as passwd:
            passwd.write(f"{name}:x:{uid}:{uid}:{name}:{home}:{shell}\n")
        folder = self.root.base / home[1:]
        for path, text in files.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text, encoding="utf-8")
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def files(self, home: Path) -> dict[str, str]:
        """Every file and link below the home, by its path in it: a link as `-> target`."""
        out = {}
        for path in sorted(home.rglob("*")):
            name = str(path.relative_to(home))
            if path.is_symlink():
                out[name] = f"-> {os.readlink(path)}"
            elif path.is_file():
                out[name] = path.read_text(encoding="utf-8")
        return out

    def purge(self) -> subprocess.CompletedProcess[str]:
        self.root.install(self.deb)
        result = self.root.purge(PACKAGE)
        self.assertEqual(self.root.status(PACKAGE), "")
        return result

    def asked_for(self) -> list[str]:
        return self.asked.read_text(encoding="utf-8").split() if self.asked.exists() else []

    def new_look(self, name: str = "lan", uid: int = 1001) -> Path:
        return self.account(name, uid, {f"{CHANNELS}/xfce4-panel.xml": LOOK_PANEL,
                                        f"{CHANNELS}/xsettings.xml": LAYER_SETTINGS,
                                        f"{CHANNELS}/xfce4-desktop.xml": "<channel name=\"xfce4-desktop\"/>\n",
                                        ".config/gtk-3.0/gtk.css": LOOK_CSS, ".config/gtk-4.0/gtk.css": LOOK_CSS,
                                        ".config/caramos/look/active.json": "{}\n"})


class PurgeTests(RemovalCase):
    def test_new_look_starts_from_mints_files(self) -> None:
        home = self.new_look()
        before = self.files(home)
        result = self.purge()
        moved = {f"{CHANNELS}/xfce4-panel.xml", f"{CHANNELS}/xsettings.xml", ".config/gtk-3.0/gtk.css",
                 ".config/gtk-4.0/gtk.css"}
        expected = {(f"{name}.caramos-removed" if name in moved else name): text for name, text in before.items()}
        expected[f"{CHANNELS}/xsettings.xml"] = THEMES.sub("", LAYER_SETTINGS)
        self.assertEqual(self.files(home), expected)
        self.assertEqual(self.asked_for(), ["lan"])
        self.assertIn("xfce: lan starts from Mint's panel and theme", result.stdout)
        self.assertFalse(self.started.exists(), "no session is open: nothing waits for one")

    def test_bars_that_borrow_our_plugins(self) -> None:
        home = self.account("khach", 1002, {f"{CHANNELS}/xfce4-panel.xml": BORROWED_PANEL})
        self.purge()
        self.assertEqual(self.files(home), {f"{CHANNELS}/xfce4-panel.xml.caramos-removed": BORROWED_PANEL})

    def test_bars_that_borrow_as_xfconfd_writes_them(self) -> None:
        """A clock put next to our tray and Control Center (their plugins are in the file, but empty), and the middle
        bar taken away (the right one holds what our defaults say, and nothing in Mint's)."""
        texts = {name: (XFCONFD / f"{name}.xml").read_text(encoding="utf-8")
                 for name in ("bar-with-a-clock", "without-the-middle-bar")}
        homes = {name: self.account(f"khach{uid}", uid, {f"{CHANNELS}/xfce4-panel.xml": text})
                 for uid, (name, text) in enumerate(texts.items(), 1002)}
        self.purge()
        for name, home in homes.items():
            with self.subTest(name):
                self.assertEqual(self.files(home), {f"{CHANNELS}/xfce4-panel.xml.caramos-removed": texts[name]})

    def test_one_bar_of_the_persons_own_over_our_defaults_stays(self) -> None:
        """Every plugin of the only bar in use has its value; what the defaults say of the other bars does not count."""
        text = (XFCONFD / "without-the-middle-bar.xml").read_text(encoding="utf-8")
        for old, new in (
            ('    <value type="int" value="3"/>\n', ""),
            ('      <property name="plugin-ids" type="empty"/>\n', '''      <property name="plugin-ids" type="array">
        <value type="int" value="20"/>
        <value type="int" value="21"/>
      </property>\n'''),
            ('  <property name="plugins" type="empty">\n', '''  <property name="plugins" type="empty">
    <property name="plugin-20" type="string" value="applicationsmenu"/>
    <property name="plugin-21" type="string" value="tasklist"/>\n'''),
        ):
            self.assertIn(old, text)
            text = text.replace(old, new, 1)
        home = self.account("caram", 1000, {f"{CHANNELS}/xfce4-panel.xml": text})
        self.purge()
        self.assertEqual(self.files(home), {f"{CHANNELS}/xfce4-panel.xml": text})

    def test_text_size_and_font_stay(self) -> None:
        home = self.account("lan", 1001, {f"{CHANNELS}/xsettings.xml": SIZED_SETTINGS})
        (home / CHANNELS / "xsettings.xml").chmod(0o600)
        self.purge()
        left = THEMES.sub("", SIZED_SETTINGS)
        self.assertEqual(self.files(home), {f"{CHANNELS}/xsettings.xml": left,
                                            f"{CHANNELS}/xsettings.xml.caramos-removed": SIZED_SETTINGS})
        self.assertIn('name="DPI" type="int" value="144"', left)
        self.assertNotIn("ThemeName", left)
        ElementTree.fromstring(left)
        self.assertEqual((home / CHANNELS / "xsettings.xml").stat().st_mode & 0o777, 0o600)

    def test_settings_that_cannot_be_taken_apart_go_whole(self) -> None:
        """A theme line that is not written as xfconfd does: the file goes, a half of it never stays."""
        text = LAYER_SETTINGS.replace('value="caramos-look-a"/>', 'value="caramos-look-a"></property>')
        home = self.account("lan", 1001, {f"{CHANNELS}/xsettings.xml": text})
        self.purge()
        self.assertEqual(self.files(home), {f"{CHANNELS}/xsettings.xml.caramos-removed": text})

    def cinnamon(self, status: str) -> None:
        """caramos-settings-cinnamon in dpkg's list, with this status."""
        path = self.root.base / harness.ADMINDIR / "status"
        path.write_text(path.read_text(encoding="utf-8") + "\nPackage: caramos-settings-cinnamon\n"
                        f"Status: {status}\nMaintainer: x <x@example.invalid>\nArchitecture: all\nVersion: 1\n"
                        "Description: x\n", encoding="utf-8")

    def test_gtk_css_stays_for_cinnamon(self) -> None:
        """Both desktops read ~/.config/gtk-*/gtk.css, and the look writes the same file for both."""
        for status, stays in (("install ok installed", True), ("install ok unpacked", True),
                              ("purge ok config-files", False)):
            with self.subTest(status):
                name = status.split()[-1].replace("-", "")
                home = self.new_look(name, 1001 + len(self.asked_for()))
                self.root.install(self.deb)
                self.cinnamon(status)
                self.root.purge(PACKAGE)
                files = self.files(home)
                for css in (".config/gtk-3.0/gtk.css", ".config/gtk-4.0/gtk.css"):
                    self.assertEqual(files.get(css if stays else f"{css}.caramos-removed"), LOOK_CSS)
                self.assertIn(f"{CHANNELS}/xfce4-panel.xml.caramos-removed", files)
                self.drop_cinnamon()
                shutil.rmtree(home)
                self.passwd.write_text("", encoding="utf-8")

    def drop_cinnamon(self) -> None:
        path = self.root.base / harness.ADMINDIR / "status"
        stanzas = path.read_text(encoding="utf-8").split("\n\n")
        path.write_text("\n\n".join(s for s in stanzas if "Package: caramos-settings-cinnamon\n" not in s + "\n"),
                        encoding="utf-8")

    def test_what_stands_alone_stays(self) -> None:
        own = self.account("caram", 1000, {f"{CHANNELS}/xfce4-panel.xml": OWN_PANEL,
                                           f"{CHANNELS}/xsettings.xml": OWN_SETTINGS,
                                           ".config/gtk-3.0/gtk.css": OWN_CSS})
        size = self.account("mai", 1003, {f"{CHANNELS}/xfce4-panel.xml": SIZE_ONLY})
        before = (self.files(own), self.files(size))
        self.purge()
        self.assertEqual((self.files(own), self.files(size)), before)
        self.assertEqual(sorted(self.asked_for()), ["caram", "mai"])

    def test_only_people_with_a_home(self) -> None:
        homes = [self.account("daemon1", 999, {f"{CHANNELS}/xfce4-panel.xml": LOOK_PANEL}),
                 self.account("nobody2", 65534, {f"{CHANNELS}/xfce4-panel.xml": LOOK_PANEL}),
                 self.account("locked", 1004, {f"{CHANNELS}/xfce4-panel.xml": LOOK_PANEL}, shell="/usr/sbin/nologin"),
                 self.account("relative", 1005, {f"{CHANNELS}/xfce4-panel.xml": LOOK_PANEL}, home="/srv/x")]
        with self.passwd.open("a", encoding="utf-8") as passwd:
            passwd.write("relative2:x:1006:1006::srv/y:/bin/bash\n")  # not an absolute home
            passwd.write("gone:x:1007:1007::/home/gone:/bin/bash\n")  # a home that is not mounted
            passwd.write("odd:x:10x:1008::/home/odd:/bin/bash\n")
        before = [self.files(home) for home in homes]
        self.purge()
        self.assertEqual([self.files(home) for home in homes[:3]], before[:3])
        self.assertEqual(self.asked_for(), ["relative"])  # /srv/x is a home like any other

    def test_links_folders_and_unreadable_files_stay(self) -> None:
        home = self.account("lan", 1001, {"elsewhere/panel.xml": LOOK_PANEL, f"{CHANNELS}/xsettings.xml/x": "",
                                          ".config/gtk-3.0/gtk.css": LOOK_CSS})
        (home / CHANNELS / "xfce4-panel.xml").symlink_to(home / "elsewhere/panel.xml")
        (home / ".config/gtk-3.0/gtk.css").chmod(0)
        self.addCleanup((home / ".config/gtk-3.0/gtk.css").chmod, 0o644)
        self.purge()
        self.assertTrue((home / CHANNELS / "xfce4-panel.xml").is_symlink())
        self.assertTrue((home / CHANNELS / "xsettings.xml").is_dir())
        self.assertTrue((home / ".config/gtk-3.0/gtk.css").exists())
        self.assertEqual(sorted(path.name for path in home.rglob("*.caramos-removed*")), [])

    def test_an_earlier_copy_is_kept(self) -> None:
        home = self.account("lan", 1001, {f"{CHANNELS}/xfce4-panel.xml": LOOK_PANEL,
                                          f"{CHANNELS}/xfce4-panel.xml.caramos-removed": "from an earlier purge\n",
                                          f"{CHANNELS}/xfce4-panel.xml.caramos-removed.1": "and one before it\n",
                                          f"{CHANNELS}/xsettings.xml": LAYER_SETTINGS,
                                          f"{CHANNELS}/xsettings.xml.caramos-removed": LAYER_SETTINGS})
        self.purge()
        self.assertEqual(self.files(home / CHANNELS), {
            "xfce4-panel.xml.caramos-removed": "from an earlier purge\n",
            "xfce4-panel.xml.caramos-removed.1": "and one before it\n",
            "xfce4-panel.xml.caramos-removed.2": LOOK_PANEL,
            "xsettings.xml": THEMES.sub("", LAYER_SETTINGS),
            # the same bytes: the copy that is there already is this one
            "xsettings.xml.caramos-removed": LAYER_SETTINGS})

    def test_a_copy_that_is_the_same_gets_the_time_of_this_purge(self) -> None:
        """CaramOS Looks builds the look again when a copy is newer than the look (customize/xfce.py,
        set_aside_at_removal()): also after a second purge, when xfconfd had written the same file again."""
        home = self.new_look()
        copy = home / CHANNELS / "xfce4-panel.xml.caramos-removed"
        copy.write_text(LOOK_PANEL, encoding="utf-8")
        file = (home / CHANNELS / "xfce4-panel.xml").stat()
        before = copy.stat().st_ctime_ns
        self.purge()
        self.assertEqual([path.name for path in home.rglob("xfce4-panel.xml*")], [copy.name])
        self.assertEqual(copy.stat().st_ino, file.st_ino)
        self.assertGreater(copy.stat().st_ctime_ns, before)

    def test_remove_and_upgrade_change_nothing(self) -> None:
        home = self.new_look()
        before = self.files(home)
        self.root.install(self.deb)
        self.root.install(self.deb)  # the same version again: an upgrade's scripts
        self.root.dpkg("--remove", PACKAGE)
        self.assertEqual(self.root.status(PACKAGE), "rc")
        self.assertEqual((self.files(home), self.asked_for()), (before, []))
        self.root.purge(PACKAGE)
        self.assertIn(f"{CHANNELS}/xfce4-panel.xml.caramos-removed", self.files(home))

    def test_accounts_that_cannot_be_read(self) -> None:
        home = self.new_look()
        before = self.files(home)
        (self.tmp / "getent-fails").touch()
        result = self.purge()
        self.assertIn("xfce: the accounts cannot be read", result.stdout)
        self.assertEqual((self.files(home), self.asked_for()), (before, []))

    def test_a_failure_never_fails_the_purge(self) -> None:
        home = self.new_look()
        before = self.files(home)
        (self.tmp / "runuser-fails").touch()
        result = self.purge()  # FakeRoot._checked: dpkg ended well
        self.assertIn("xfce: the Xfce settings of lan could not be looked at (exit status 1)", result.stdout)
        self.assertEqual(self.files(home), before)

    def test_a_file_that_cannot_be_renamed_is_in_the_log(self) -> None:
        home = self.new_look()
        folder = home / ".config/gtk-3.0"
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)
        result = self.purge()
        self.assertIn("xfce: not every old file of lan could be set aside", result.stdout)
        self.assertEqual((folder / "gtk.css").read_text(encoding="utf-8"), LOOK_CSS)
        self.assertIn(f"{CHANNELS}/xfce4-panel.xml.caramos-removed", self.files(home))

    def test_an_account_that_does_not_answer(self) -> None:
        """Everything that runs as an account ends after half a minute, so nothing holds the purge."""
        self.new_look()
        limits = self.tmp / "timeout.log"
        self.stub("timeout", f'echo "$*" | head -n 1 >> {limits}\nexit 124\n')
        result = self.purge()
        self.assertIn("xfce: the Xfce settings of lan could not be looked at (exit status 124)", result.stdout)
        self.assertTrue(limits.read_text(encoding="utf-8").startswith("-k 5 30 runuser -u lan -- "))
        calls = [line for line in FRAGMENT.read_text(encoding="utf-8").splitlines()
                 if "runuser -u" in line and not line.startswith("#")]
        self.assertTrue(calls and all("setsid -w timeout -k 5 30 runuser -u" in line for line in calls), calls)

    def test_needs_no_file_of_a_package(self) -> None:
        """caramos-ota, caramos-settings-common and the rest may be purged in the same run, before this package."""
        text = FRAGMENT.read_text(encoding="utf-8")
        for word in ("/usr/", "/etc/", "caramos_real", "python3", "xfconf-query", "caramos-package-helper"):
            self.assertNotIn(word, text)


class OpenSessionTests(RemovalCase):
    def bus(self, uid: int) -> None:
        """A socket at /run/user/<uid>/bus of the root: the account's systemd --user is there."""
        folder = self.root.base / f"run/user/{uid}"
        folder.mkdir(parents=True)
        here = os.getcwd()
        os.chdir(folder)  # a path in the socket's address may be 107 bytes at most
        try:
            server = socket.socket(socket.AF_UNIX)
            server.bind("bus")
        finally:
            os.chdir(here)
        self.addCleanup(server.close)
        self.assertTrue(stat.S_ISSOCK((folder / "bus").stat().st_mode))

    def started_with(self) -> tuple[list[str], dict[str, str]]:
        argv = self.started.read_bytes().decode().split("\0")[:-1]
        settings = {}
        for arg in argv:
            if arg.startswith("--setenv="):
                name, _, value = arg.removeprefix("--setenv=").partition("=")
                settings[name] = value
        return argv, settings

    def test_the_end_of_the_session_does_it_again(self) -> None:
        home = self.new_look()
        self.bus(1001)
        self.purge()
        argv, settings = self.started_with()
        self.assertEqual(argv[:5], ["--user", "--quiet", "--collect", "--no-block",
                                    "--unit=caramos-xfce-after-removal"])
        for wanted in ("Before=dbus.service", "ExecStopPost=-sh -c ${CARAMOS_PROGRAM}"):
            self.assertIn(wanted, argv)
        environment = self.started.with_name("systemd-run.env").read_text(encoding="utf-8")
        self.assertIn(f"DBUS_SESSION_BUS_ADDRESS=unix:path={self.root.base}/run/user/1001/bus", environment)
        self.assertEqual(settings["CARAMOS_XFCONF"], f"{home}/{CHANNELS}")
        self.assertEqual(settings["CARAMOS_CONFIG"], f"{home}/.config")
        # xfconfd of the open session writes its copy at the logout; the stop of the unit then sets it aside too.
        (home / CHANNELS / "xfce4-panel.xml").write_text(LOOK_PANEL + "<!-- at the logout -->\n", encoding="utf-8")
        (home / CHANNELS / "xsettings.xml").write_text(LAYER_SETTINGS, encoding="utf-8")
        self.assertEqual(self.stop(settings), 10)
        self.assertEqual(self.files(home / CHANNELS), {
            "xfce4-desktop.xml": "<channel name=\"xfce4-desktop\"/>\n",
            "xfce4-panel.xml.caramos-removed": LOOK_PANEL,
            "xfce4-panel.xml.caramos-removed.1": LOOK_PANEL + "<!-- at the logout -->\n",
            "xsettings.xml": THEMES.sub("", LAYER_SETTINGS),
            "xsettings.xml.caramos-removed": LAYER_SETTINGS})

    def test_the_unit_waits_for_the_session_not_for_systemd(self) -> None:
        """Seen on a real machine (qa-runs/phase-4b-rest.md, F2): GeoClue's agent outlives the logout, systemd --user and
        xfconfd with it, and a unit that waited for the end of systemd --user never ran before the next login."""
        self.new_look()
        self.bus(1001)
        self.purge()
        argv, _ = self.started_with()
        self.assertNotIn("RemainAfterExit=yes", argv)
        # Of pidwait, not of a question every second: after a logout with automatic login the next session is there within
        # a second. It waits for the processes it found, and ends with 1 when there is none.
        asked = self.tmp / "pidwait.log"
        for status in (0, 1):
            self.stub("pidwait", f'echo "$*" >> {asked}\nexit {status}\n')
            waited = subprocess.run(argv[argv.index("sh"):], check=False, capture_output=True, timeout=60,
                                    env={"PATH": f"{self.bin}:{os.environ['PATH']}"})
            self.assertEqual((waited.returncode, waited.stdout + waited.stderr), (0, b""))
        self.assertEqual(asked.read_text(encoding="utf-8").splitlines(), ["-u 1001 -x xfce4-session"] * 2)

    def test_the_xfconfd_of_the_session_ends_first(self) -> None:
        """What it still has to write is set aside with the rest, and one that has read the files of before goes as well,
        also when nothing of the account is set aside any more. Installed again: the files stay, xfconfd ends."""
        home = self.new_look()
        panel = home / CHANNELS / "xfce4-panel.xml"
        self.bus(1001)
        self.purge()
        _, settings = self.started_with()
        written = self.tmp / "in-memory.xml"
        written.write_text(LOOK_PANEL + "<!-- written at the end -->\n", encoding="utf-8")
        log = self.tmp / "pkill.log"
        self.stub("pkill", f'echo "$*" >> {log}\n[ "$1" != -TERM ] || cp {written} {panel}\n')
        self.stub("pgrep", "exit 1\n")
        uid = os.getuid()
        self.assertEqual(self.stop(settings), 10)
        self.assertFalse(panel.exists())
        self.assertEqual(panel.with_name("xfce4-panel.xml.caramos-removed.1").read_text(encoding="utf-8"),
                         written.read_text(encoding="utf-8"))
        self.assertEqual(log.read_text(encoding="utf-8").splitlines(),
                         [f"-TERM -u {uid} -x xfconfd", f"-KILL -u {uid} -x xfconfd"])
        log.unlink()
        self.root.install(self.deb)
        self.assertEqual(self.stop(settings), 0)
        self.assertEqual(panel.read_text(encoding="utf-8"), written.read_text(encoding="utf-8"))
        self.assertEqual(log.read_text(encoding="utf-8").splitlines(), [f"-TERM -u {uid} -x xfconfd"])

    def stop(self, settings: dict[str, str]) -> int:
        """The unit's ExecStopPost, with what systemd-run was given and nothing else. pkill never reaches the desktop of
        who runs the tests."""
        if not (self.bin / "pkill").exists():
            self.stub("pkill", "exit 1\n")
        return subprocess.run(["sh", "-c", settings["CARAMOS_PROGRAM"]], check=False,
                              env={"PATH": f"{self.bin}:{os.environ['PATH']}", **{
                                  k: v for k, v in settings.items() if k != "CARAMOS_PROGRAM"}}).returncode

    def test_installed_again_in_the_open_session(self) -> None:
        """The packages are back before the logout: the session's files are the look's again, and stay."""
        home = self.new_look()
        self.bus(1001)
        self.purge()
        _, settings = self.started_with()
        self.root.install(self.deb)
        (home / CHANNELS / "xfce4-panel.xml").write_text(LOOK_PANEL, encoding="utf-8")
        (home / CHANNELS / "xsettings.xml").write_text(LAYER_SETTINGS, encoding="utf-8")
        (home / ".config/gtk-3.0/gtk.css").write_text(LOOK_CSS, encoding="utf-8")
        before = self.files(home)
        for state in ("installed", "removed, its settings kept"):
            with self.subTest(state):
                self.assertEqual((self.stop(settings), self.files(home)), (0, before))
            self.root.dpkg("--remove", PACKAGE)
        self.root.purge(PACKAGE)  # a second purge in that session: the unit of the first one is still there
        (home / CHANNELS / "xfce4-panel.xml").write_text(LOOK_PANEL + "<!-- later -->\n", encoding="utf-8")
        self.assertEqual(self.stop(settings), 10)
        self.assertFalse((home / CHANNELS / "xfce4-panel.xml").exists())

    def test_a_second_purge_in_one_session(self) -> None:
        """The unit of the first purge is still there, as systemd's own file says: it does the work, and systemd-run,
        which would refuse a name that is in use, is not asked again."""
        self.new_look()
        self.bus(1001)
        units = self.root.base / "run/user/1001/systemd/transient"
        units.mkdir(parents=True)
        (units / "caramos-xfce-after-removal.service").write_text("[Service]\n", encoding="utf-8")
        result = self.purge()
        self.assertIn("xfce: lan starts from Mint's panel and theme", result.stdout)
        self.assertNotIn("nothing could be set up", result.stdout)
        self.assertFalse(self.started.exists())

    def test_an_account_without_our_files_gets_no_unit(self) -> None:
        self.account("caram", 1000, {f"{CHANNELS}/xfce4-panel.xml": OWN_PANEL})
        self.bus(1000)
        self.purge()
        self.assertFalse(self.started.exists())

    def test_without_systemd_run(self) -> None:
        self.new_look()
        self.bus(1001)
        self.stub("systemd-run", "exit 1\n")
        result = self.purge()
        self.assertIn("xfce: lan is logged in, and nothing could be set up", result.stdout)


if __name__ == "__main__":
    unittest.main()
