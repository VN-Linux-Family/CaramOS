"""Vietnamese typing that starts switched off (plan-phase-2e Task 8): what the ISO's 60caramos_language and live-english
do for somebody who does not type Vietnamese, now that /etc/skel/.config/fcitx5/config is a conffile of
caramos-settings-common.

The two scripts and what they use are files of the live medium (config/includes.chroot/usr/lib). They write in the
accounts that are there, and leave a script of the login for the accounts made later; the package's file stays as dpkg
put it. The real scripts run here on a fake root.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness import FakeRoot
from test_input_method import PACKAGE, SKEL_CONFIG, input_method_deb, shipped

REPO = Path(__file__).resolve().parents[3]
LIBRARY = REPO / "config/includes.chroot/usr/lib/caramos"
LANGUAGE = REPO / "config/includes.chroot/usr/lib/ubiquity/target-config/60caramos_language"
XSESSION = "/etc/X11/Xsession.d/95caramos-typing-off"
MARK = ".local/state/caramos/typing-off"
CONFIG = ".config/fcitx5/config"
ON = shipped(SKEL_CONFIG)
OFF = ON.replace(b"\nActiveByDefault=True\n", b"\nActiveByDefault=False\n")


@unittest.skipUnless(LIBRARY.is_dir(), "the source package has no config/")
class TypingOffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-typing-off-debs-")
        cls.addClassCleanup(tmp.cleanup)
        cls.package = input_method_deb(Path(tmp.name))
        cls.newer_config = ON.replace(b"\nDefaultPageSize=5\n", b"\nDefaultPageSize=7\n")
        cls.newer = input_method_deb(Path(tmp.name), "2", {SKEL_CONFIG: cls.newer_config})

    def setUp(self) -> None:
        self.assertNotEqual(OFF, ON)
        self.assertNotEqual(self.newer_config, ON)
        tmp = tempfile.TemporaryDirectory(prefix="caramos-typing-off-")
        self.addCleanup(tmp.cleanup)
        self.root = FakeRoot(Path(tmp.name))
        self.addCleanup(self.root.close)
        self.root.mint()
        for folder in ("etc/systemd/system", "var/lib/systemd", "etc/X11/Xsession.d", "home"):
            (self.root.base / folder).mkdir(parents=True, exist_ok=True)
        self.root.install(self.package)

    def account(self, name: str) -> Path:
        """The home of a new account, as useradd makes it."""
        home = self.root.base / "home" / name
        shutil.copytree(self.root.base / "etc/skel", home, symlinks=True)
        return home

    def installed_in(self, lang: str, zone: str = "Europe/London", boot: str = "quiet splash") -> None:
        """What Ubiquity leaves on the disk, then our script of its target-config."""
        self.root.write("/etc/default/locale", f"LANG={lang}\n")
        self.root.write("/etc/timezone", f"{zone}\n")
        self.root.write("/tmp/cmdline", f"boot=casper {boot}\n")
        result = subprocess.run(
            ["sh", str(LANGUAGE)], capture_output=True, text=True, check=False,
            env={"PATH": os.environ["PATH"], "CARAMOS_TARGET": str(self.root.base), "CARAMOS_LIB": str(LIBRARY),
                 "CARAMOS_CMDLINE": str(self.root.base / "tmp/cmdline")})
        self.assertEqual(result.returncode, 0, result.stderr)

    def login(self, home: Path) -> None:
        """The script of the login, sourced under `set -e` as Xsession does; it says nothing, and the login goes on."""
        script = 'set -e; set -- cinnamon-session; . "$SCRIPT"; echo "and then $*"; set'
        env = {"PATH": os.environ["PATH"], "HOME": str(home), "CARAMOS_ROOT": str(self.root.base),
               "SCRIPT": str(self.root.base / XSESSION.lstrip("/"))}
        result = subprocess.run(["sh", "-c", script], env=env, capture_output=True, text=True, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        first, _, variables = result.stdout.partition("\n")
        self.assertEqual(first, "and then cinnamon-session")
        names = {line.split("=", 1)[0] for line in variables.splitlines() if "=" in line}
        self.assertEqual({name for name in names if "caramos" in name.lower()} - {"CARAMOS_ROOT"}, set())

    def skel_has(self, content: bytes) -> None:
        skel = self.root.base / "etc/skel/.config/fcitx5"
        self.assertEqual((skel / "config").read_bytes(), content)
        self.assertEqual(sorted(path.name for path in skel.iterdir() if path.name.startswith("config")), ["config"])

    def test_no_question_after_an_english_installation(self) -> None:
        """caramos-settings-common brings another config later: no question (dpkg's input is closed here, so a question
        is an error), and no .dpkg-dist beside the file."""
        home = self.account("sam")
        self.installed_in("en_US.UTF-8")
        self.assertEqual((home / CONFIG).read_bytes(), OFF)
        self.skel_has(ON)
        self.root.install(self.newer)
        self.assertEqual(self.root.status(PACKAGE), "ii")
        self.skel_has(self.newer_config)
        self.assertEqual((home / CONFIG).read_bytes(), OFF)

    def test_a_later_account_starts_with_typing_off(self) -> None:
        self.installed_in("en_US.UTF-8")
        for config, name in ((ON, "ann"), (self.newer_config, "ben")):
            with self.subTest(name=name):
                home = self.account(name)
                self.login(home)
                self.assertEqual((home / CONFIG).read_bytes(),
                                 config.replace(b"\nActiveByDefault=True\n", b"\nActiveByDefault=False\n"))
                self.assertTrue((home / MARK).is_file())
            self.root.install(self.newer)  # the next account comes after an update

    def test_it_acts_once(self) -> None:
        """Somebody who switches typing on has the file of /etc/skel again, byte for byte."""
        self.installed_in("en_US.UTF-8")
        home = self.account("ann")
        self.login(home)
        (home / CONFIG).write_bytes(ON)
        self.login(home)
        self.assertEqual((home / CONFIG).read_bytes(), ON)

    def test_a_persons_own_file_stays(self) -> None:
        self.installed_in("en_US.UTF-8")
        home = self.account("ann")
        own = ON.replace(b"DefaultPageSize=5", b"DefaultPageSize=9")
        (home / CONFIG).write_bytes(own)
        self.login(home)
        self.assertEqual((home / CONFIG).read_bytes(), own)
        self.assertTrue((home / MARK).is_file())  # and never looks again
        (home / CONFIG).write_bytes(ON)
        self.login(home)
        self.assertEqual((home / CONFIG).read_bytes(), ON)

    def test_a_home_without_the_config_starts_with_typing_off(self) -> None:
        """A home that was not made from /etc/skel (on a server, or brought along from another computer). The autostart
        entry caramos-fcitx5-lotus-enable gives it the package's config, with typing on, unless there is one by then."""
        self.installed_in("en_US.UTF-8")
        bare = self.root.base / "home/ann"
        bare.mkdir()
        profile = self.account("ben")  # used Fcitx elsewhere, without a config of its own
        (profile / CONFIG).unlink()
        (profile / ".config/fcitx5/profile").write_text("[Groups/0]\nName=Mine\n", encoding="utf-8")
        (profile / ".config/fcitx5/config.new").write_text("mine", encoding="utf-8")
        for home in (bare, profile):
            with self.subTest(home=home.name):
                self.login(home)
                self.assertEqual((home / CONFIG).read_bytes(), OFF)
                self.assertEqual(sorted(path.name for path in (home / ".config/fcitx5").iterdir() if "config" in path.name),
                                 ["config", "config.new"] if home == profile else ["config"])
                self.assertTrue((home / MARK).is_file())
        self.assertEqual((profile / ".config/fcitx5/profile").read_text(encoding="utf-8"), "[Groups/0]\nName=Mine\n")
        self.assertEqual((profile / ".config/fcitx5/config.new").read_text(encoding="utf-8"), "mine")
        self.skel_has(ON)

    def test_a_link_that_leads_nowhere_now_stays(self) -> None:
        # As for the autostart entry: a person's own file, on a disk that is not there today.
        self.installed_in("en_US.UTF-8")
        home = self.account("ann")
        (home / CONFIG).unlink()
        (home / CONFIG).symlink_to("/media/ann/dotfiles/config")
        self.login(home)
        self.assertEqual(os.readlink(home / CONFIG), "/media/ann/dotfiles/config")

    def test_a_home_that_cannot_be_written_logs_in(self) -> None:
        self.installed_in("en_US.UTF-8")
        home = self.account("ann")
        (home / ".local").write_text("a file where the folder should be\n", encoding="utf-8")
        self.login(home)
        self.login(self.root.base / "home/nobody-has-this")

    def test_vietnamese_installation_has_no_such_file(self) -> None:
        home = self.account("lan")
        for lang, zone, boot, off in (("vi_VN.UTF-8", "Europe/London", "quiet", False),
                                      ("en_US.UTF-8", "Asia/Ho_Chi_Minh", "quiet", False),  # a school lab
                                      ("en_US.UTF-8", "Asia/Ho_Chi_Minh", "caramos.language=en quiet", True)):
            with self.subTest(lang=lang, zone=zone, boot=boot):
                self.installed_in(lang, zone, boot)
                self.assertEqual((self.root.base / XSESSION.lstrip("/")).exists(), off)
                self.assertEqual((home / CONFIG).read_bytes(), OFF if off else ON)
                self.skel_has(ON)

    def test_the_live_session_in_english(self) -> None:
        home = self.account("caram")
        self.root.write("/etc/default/locale", "LANG=vi_VN.UTF-8\nLANGUAGE=vi_VN:vi\n")
        subprocess.run(["sh", str(LIBRARY / "live-english")], check=True,
                       env={"PATH": os.environ["PATH"], "CARAMOS_ROOT": str(self.root.base), "CARAMOS_LIB": str(LIBRARY)})
        self.assertEqual(self.root.read("/etc/default/locale"), "LANG=en_US.UTF-8\n")
        self.assertEqual((home / CONFIG).read_bytes(), OFF)
        self.skel_has(ON)
        script = self.root.base / XSESSION.lstrip("/")
        self.assertEqual(script.stat().st_mode & 0o777, 0o644)


if __name__ == "__main__":
    unittest.main()
