"""After a purge of caramos-settings-xfce an account of CaramOS's look starts from Mint's Xfce (I2 of the first Xfce
trial of 1.7.0, qa.md A4 and TC-PKG-09: "the computer starts and logs in like plain Mint").

debian/caramos-settings-xfce.d/50-accounts.postrm sets the account's files aside that cannot stand without our files:
xfce4-panel.xml with a plugin of ours or a bar that holds a plugin the file does not name, xsettings.xml with a theme
layer of CaramOS Looks, and the look's own gtk.css. It runs as the account. Here the accounts come from a getent that
reads a file of the test, runuser runs the command as the test's own user and writes down whom it was asked for, and
systemd-run writes down what it was given. All of them stand before the system's in PATH.
"""

from __future__ import annotations

import os
import shutil
import socket
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import harness
from harness import FakeRoot, debs, require_tools

PACKAGE = "caramos-settings-xfce"
FRAGMENT = Path(__file__).resolve().parents[1] / "debian/caramos-settings-xfce.d/50-accounts.postrm"
CHANNELS = ".config/xfce4/xfconf/xfce-perchannel-xml"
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
        self.assertEqual(self.files(home), expected)
        self.assertEqual(self.asked_for(), ["lan"])
        self.assertIn("xfce: lan starts from Mint's panel and theme", result.stdout)
        self.assertFalse(self.started.exists(), "no session is open: nothing waits for one")

    def test_bars_that_borrow_our_plugins(self) -> None:
        home = self.account("khach", 1002, {f"{CHANNELS}/xfce4-panel.xml": BORROWED_PANEL})
        self.purge()
        self.assertEqual(self.files(home), {f"{CHANNELS}/xfce4-panel.xml.caramos-removed": BORROWED_PANEL})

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
            # the same bytes: the copy that is there already is this one
            "xsettings.xml.caramos-removed": LAYER_SETTINGS})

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
        self.assertEqual(argv[:4], ["--user", "--quiet", "--collect", "--unit=caramos-xfce-after-removal"])
        self.assertEqual(argv[-1], "true")
        for wanted in ("RemainAfterExit=yes", "Before=dbus.service", "ExecStop=-sh -c ${CARAMOS_PROGRAM}"):
            self.assertIn(wanted, argv)
        environment = self.started.with_name("systemd-run.env").read_text(encoding="utf-8")
        self.assertIn(f"DBUS_SESSION_BUS_ADDRESS=unix:path={self.root.base}/run/user/1001/bus", environment)
        self.assertEqual(settings["CARAMOS_XFCONF"], f"{home}/{CHANNELS}")
        self.assertEqual(settings["CARAMOS_CONFIG"], f"{home}/.config")
        # xfconfd of the open session writes its copy at the logout; the stop of the unit then sets it aside too.
        (home / CHANNELS / "xfce4-panel.xml").write_text(LOOK_PANEL + "<!-- at the logout -->\n", encoding="utf-8")
        (home / CHANNELS / "xsettings.xml").write_text(LAYER_SETTINGS, encoding="utf-8")
        stop = subprocess.run(["sh", "-c", settings["CARAMOS_PROGRAM"]], check=False,
                              env={"PATH": os.environ["PATH"], "CARAMOS_XFCONF": settings["CARAMOS_XFCONF"],
                                   "CARAMOS_CONFIG": settings["CARAMOS_CONFIG"]})
        self.assertEqual(stop.returncode, 10)
        self.assertEqual(self.files(home / CHANNELS), {
            "xfce4-desktop.xml": "<channel name=\"xfce4-desktop\"/>\n",
            "xfce4-panel.xml.caramos-removed": LOOK_PANEL,
            "xfce4-panel.xml.caramos-removed.1": LOOK_PANEL + "<!-- at the logout -->\n",
            "xsettings.xml.caramos-removed": LAYER_SETTINGS})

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
