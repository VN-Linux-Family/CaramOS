"""What a person met on CaramOS 2.0 and 1.7.0 did not have, in the files of the packages for resolute: what the use of
both editions of 2.0 found."""

from __future__ import annotations

import ast
import configparser
import gettext
import os
import re
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
import unittest.mock
import xml.etree.ElementTree
from pathlib import Path

import harness
from fakepkg import PACKAGE_DIR, composed_deb, make_deb
from harness import FakeRoot
from realfiles import PRISTINE_27, apply_patch

sys.path.insert(0, str(PACKAGE_DIR / "tools"))
import series  # noqa: E402


def lines(binary: str, kind: str) -> list[str]:
    """The lines of every <NN>-<area>.<kind> of debian/<binary>.d/ in a build for resolute."""
    found = series.entries(PACKAGE_DIR, f"debian/{binary}.d", "resolute")
    return [line.strip() for name, path in sorted(found.items()) if name.endswith(f".{kind}")
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]


def hidden(binary: str) -> dict[str, str]:
    """Target -> owner of the .hide lines."""
    return {line.split()[0]: line.split()[1] for line in lines(binary, "hide")}


class FirstLoginTests(unittest.TestCase):
    def test_no_network_notice_over_the_welcome_window(self) -> None:
        """nm-applet of Mint 27 says "You are now connected" at the first login, over the welcome window's button. The
        fragment that both series have (gschema/60-xfce.override) keeps it still, and nothing of resolute says it
        again: tools/join_schemas.py refuses that. Xfce only: on Cinnamon nm-applet stays there for passwords."""
        for name in ("noble", "resolute"):
            with self.subTest(series=name):
                joined = subprocess.run([sys.executable, "-I", str(PACKAGE_DIR / "tools/join_schemas.py"),
                                         str(PACKAGE_DIR / "gschema"), "/dev/stdout"], capture_output=True, text=True,
                                        check=True, env=dict(os.environ, CARAMOS_SERIES=name)).stdout
                self.assertIn("[org.gnome.nm-applet:XFCE]\nshow-applet=false\ndisable-connected-notifications=true\n",
                              joined)


class UnfinishedKernelTests(unittest.TestCase):
    """update-grub by hand, beside a kernel that dpkg could not finish because a driver does not build for it: Ubuntu's
    script put that kernel first in the menu, without an initrd, and the next start failed (UP-2). The boot menu's other
    writers are kept away from it by lib/boot.sh."""

    SETTING = PACKAGE_DIR / "series/resolute/payload/caramos-branding/etc/default/grub.d/70_caramos-kernel.cfg"

    def top_level(self, kernels: dict[str, tuple[str, bool]], own: str = "", **script: str) -> str:
        """GRUB_TOP_LEVEL after GRUB has read the setting, with these kernels: release -> state in dpkg, has an initrd.
        `script`: the environment of the package's script that writes the menu."""
        with tempfile.TemporaryDirectory(prefix="caramos-kernel-") as folder:
            base = Path(folder)
            (base / "boot").mkdir()
            (base / "bin").mkdir()
            for release, (state, initrd) in kernels.items():
                (base / f"boot/vmlinuz-{release}").write_text("kernel", encoding="utf-8")
                if initrd:
                    (base / f"boot/initrd.img-{release}").write_text("initrd", encoding="utf-8")
                if state:
                    (base / f"state-linux-image-{release}").write_text(f"{state} ", encoding="utf-8")
            query = base / "bin/dpkg-query"   # says what it knows, and fails for a package that it does not know
            query.write_text(f'#!/bin/sh\nshift 3; code=0; for p; do cat "{base}/state-$p" 2>/dev/null || code=1; done; exit $code\n',
                             encoding="utf-8")
            query.chmod(0o755)
            (base / "setting").write_text(self.SETTING.read_text(encoding="utf-8").replace("/boot/", f"{base}/boot/"),
                                          encoding="utf-8")
            # grub-mkconfig runs with -e, and its output is the menu: nothing may be said there.
            done = subprocess.run(["sh", "-e", "-c", f'{own}\n. "$1"\nprintf "<%s>" "${{GRUB_TOP_LEVEL-}}"; set', "sh", str(base / "setting")],
                                  env={"PATH": f"{base}/bin:/usr/bin:/bin", **script}, capture_output=True, text=True, check=True)
            said, _, variables = done.stdout.partition(">")
            self.assertEqual(done.stderr, "")
            self.assertNotIn("caramos_", variables)
            return said.removeprefix("<").replace(f"{base}/boot/vmlinuz-", "")

    def test_the_menu_starts_a_kernel_that_can_start(self) -> None:
        good = ("installed", True)
        for state in ("unpacked", "half-configured", "half-installed", "triggers-pending", "triggers-awaited"):
            with self.subTest(state=state):
                self.assertEqual(self.top_level({"7.0.0-9-generic": good, "7.0.0-14-generic": good,
                                                 "7.3.0-2-generic": (state, False)}), "7.0.0-14-generic")
        self.assertEqual(self.top_level({"7.0.0-9-generic": good, "7.0.0-14-generic": ("unpacked", False),
                                         "7.3.0-2-generic": ("half-configured", False)}), "7.0.0-9-generic")

    def test_every_other_menu_stays_as_grub_makes_it(self) -> None:
        good, stuck = ("installed", True), ("half-configured", False)
        for name, kernels in {
                "whole": {"7.0.0-14-generic": good, "7.3.0-2-generic": good},
                "being finished, with its initrd": {"7.0.0-14-generic": good, "7.3.0-2-generic": ("half-configured", True)},
                "a person's own, not from a package": {"7.0.0-14-generic": good, "7.9.1-mine": ("", False)},
                "a person's own package": {"7.0.0-14-generic": good, "7.9.1-mine": ("installed", False)},
                "the unfinished one is old": {"7.0.0-14-generic": stuck, "7.3.0-2-generic": good},
                "no other can start": {"7.3.0-2-generic": stuck}, "one of the person's own behind it":
                {"7.0.0-1-mine": ("installed", False), "7.3.0-2-generic": stuck}, "no kernel": {}}.items():
            with self.subTest(name):
                self.assertEqual(self.top_level(kernels), "")
        self.assertEqual(self.top_level({"7.0.0-14-generic": good, "7.3.0-2-generic": stuck}, "GRUB_TOP_LEVEL=mine"), "mine")

    def test_a_kernel_without_an_initrd_on_purpose_is_first_when_it_is_installed(self) -> None:
        """The package of a kernel built by hand (make bindeb-pkg) writes the menu from its own script. dpkg calls it half
        configured then, nobody writes the menu again after it, and only INITRD=No says that it needs no initrd."""
        good, new = ("installed", True), ("half-configured", False)
        kernels = {"7.0.0-14-generic": good, "7.9.1-mine": new}
        self.assertEqual(self.top_level(kernels, DPKG_MAINTSCRIPT_PACKAGE="linux-image-7.9.1-mine", INITRD="No"), "")
        # One that does want an initrd and has none, and an unfinished one beside the package that is being installed.
        self.assertEqual(self.top_level(kernels, DPKG_MAINTSCRIPT_PACKAGE="linux-image-7.9.1-mine", INITRD="Yes"),
                         "7.0.0-14-generic")
        self.assertEqual(self.top_level({**kernels, "7.10.0-2-generic": new}, INITRD="No",
                                        DPKG_MAINTSCRIPT_PACKAGE="linux-image-7.9.1-mine"), "")
        self.assertEqual(self.top_level({"7.0.0-14-generic": good, "7.10.0-2-generic": new}, INITRD="No",
                                        DPKG_MAINTSCRIPT_PACKAGE="linux-image-7.0.0-1-mine"), "7.0.0-14-generic")

    def test_the_kernel_kept_for_a_driver_wins(self) -> None:
        # caramos-ota's old_kernel.py names it in a file that GRUB reads after this one.
        self.assertLess(self.SETTING.name, "zz-caramos-old-kernel.cfg")


class FirefoxFirstStartTests(unittest.TestCase):
    def test_no_tab_with_an_english_page(self) -> None:
        """At Firefox's first start Mozilla's privacy notice, an English page, opened in a tab behind the welcome page.
        With an empty address Firefox says it in its own bar, in the session's language."""
        name = "payload/caramos-settings-common/usr/lib/firefox/defaults/pref/caramos.js"
        text = (PACKAGE_DIR / "series/resolute" / name).read_text(encoding="utf-8")
        prefs = [line for line in text.splitlines() if line and not line.startswith("//")]
        self.assertEqual(['pref("datareporting.policy.firstRunURL", "");'], prefs)


class FixedWidthFontTests(unittest.TestCase):
    def test_the_fixed_width_font_has_the_letters_of_vietnamese(self) -> None:
        """Ubuntu 26.04 draws DejaVu Sans Mono, the default of Mint 27, with the hook of "ể", "ổ" and "ử" beside the letter
        (terminal, text editor). Noto Sans Mono comes first for "monospace", so its file stands before DejaVu's 57-."""
        name = "payload/caramos-settings-common/etc/fonts/conf.d/56-caramos-monospace.conf"
        self.assertFalse((PACKAGE_DIR / name).exists(), "1.x draws DejaVu right and keeps it")
        alias = xml.etree.ElementTree.parse(PACKAGE_DIR / "series/resolute" / name).getroot().find("alias")
        assert alias is not None
        self.assertEqual((alias.findtext("family"), alias.findtext("prefer/family")), ("monospace", "Noto Sans Mono"))
        self.assertIn("fonts-noto-mono", lines("caramos-settings-common", "recommends"))


class LoginAccountsTests(unittest.TestCase):
    """The login screen, on Xfce also the lock screen, shows the accounts. A computer from 1.x with automatic login keeps
    the lightdm.conf that the installer changed, and lightdm 1.32 of Ubuntu 26.04 hides the accounts in a file of its own."""

    OURS = "etc/lightdm/lightdm.conf.d/10-caramos-login-accounts.conf"
    # lightdm 1.32.0+mint1+mint27, without the comments.
    DEBIAN = "[Seat:*]\ngreeter-hide-users=true\nsession-wrapper=/etc/X11/Xsession\n"
    SHIPPED = "[LightDM]\n\n[Seat:*]\ngreeter-hide-users=false\ngreeter-show-manual-login=false\n\n[XDMCPServer]\n\n[VNCServer]\n"
    # What Ubiquity of 1.x leaves for "log in automatically".
    INSTALLER = "[Seat:*]\nautologin-guest=false\nautologin-user=an\nautologin-user-timeout=0\n"

    def seat(self, main: str, **files: str) -> dict[str, str]:
        """[Seat:*] as lightdm puts it together (common/configuration.c): the .conf files of /usr/share, then of /etc,
        each folder by name, then /etc/lightdm/lightdm.conf; the last word counts."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            payload = PACKAGE_DIR / "series/resolute/payload/caramos-settings-common"
            shutil.copytree(payload / "etc/lightdm", root / "etc/lightdm")
            parts = root / "etc/lightdm/lightdm.conf.d"
            (parts / "01_debian.conf").write_text(self.DEBIAN, encoding="utf-8")
            for name, text in files.items():
                (parts / f"{name.lstrip('_')}.conf").write_text(text, encoding="utf-8")
            (root / "etc/lightdm/lightdm.conf").write_text(main, encoding="utf-8")
            shutil.copytree(PACKAGE_DIR.parent / "caramos-ota/usr/share/lightdm", root / "usr/share/lightdm")
            read = configparser.ConfigParser(interpolation=None)
            for path in (*sorted((root / "usr/share/lightdm/lightdm.conf.d").glob("*.conf")), *sorted(parts.glob("*.conf")),
                         root / "etc/lightdm/lightdm.conf"):
                read.read(path, encoding="utf-8")
            return dict(read["Seat:*"])

    def test_the_accounts_are_shown(self) -> None:
        for name, main in (("automatic login from 1.x", self.INSTALLER), ("lightdm's own", self.SHIPPED), ("empty", "")):
            with self.subTest(name):
                self.assertEqual(self.seat(main)["greeter-hide-users"], "false")
        self.assertEqual(self.seat(self.INSTALLER)["autologin-user"], "an")

    def test_an_administrator_has_the_last_word(self) -> None:
        for main in (self.INSTALLER + "greeter-hide-users=true\n", self.SHIPPED.replace("users=false", "users=true")):
            self.assertEqual(self.seat(main)["greeter-hide-users"], "true")
        # A file of a higher number wins only where lightdm.conf itself says nothing about the accounts.
        hide = "[Seat:*]\ngreeter-hide-users=true\n"
        self.assertEqual(self.seat(self.INSTALLER, _50_school=hide)["greeter-hide-users"], "true")
        self.assertEqual(self.seat(self.SHIPPED, _50_school=hide)["greeter-hide-users"], "false")

    def test_nothing_else_is_said_and_1_x_has_no_such_file(self) -> None:
        read = configparser.ConfigParser(interpolation=None)
        read.read(PACKAGE_DIR / "series/resolute/payload/caramos-settings-common" / self.OURS, encoding="utf-8")
        self.assertEqual({name: dict(read[name]) for name in read.sections()}, {"Seat:*": {"greeter-hide-users": "false"}})
        self.assertFalse((PACKAGE_DIR / "payload/caramos-settings-common" / self.OURS).exists())


def in_use(path: str) -> str:
    """A file of Mint 27 as a computer with CaramOS 2.0 has it."""
    item = next(item for item in PRISTINE_27 if item.path == path)
    if item.patch is None:
        return item.file.read_text(encoding="utf-8")
    content = apply_patch(item.patch_file, item.file.read_bytes())
    assert content is not None, item.patch_file
    return content.decode()


class SystemInformationTests(unittest.TestCase):
    """mintreport 1.6.10 draws CaramOS's symbolic logo, a disc with a star cut out, as one white disc on green; 1.7.0
    shows the coloured logo on grey. Two of its rows are English: Mint has no Vietnamese for them yet."""

    def test_the_logo_of_1_7_0(self) -> None:
        self.assertIn('<property name="icon-name">caramos</property>', in_use("/usr/share/linuxmint/mintreport/mintreport.ui"))
        self.assertIn("background-color: shade(@theme_bg_color, 0.96);", in_use("/usr/lib/linuxmint/mintreport/app.py"))

    def test_every_row_in_vietnamese(self) -> None:
        code = in_use("/usr/lib/linuxmint/mintreport/app.py")
        start = code.index("# CARAMOS_VIETNAMESE_START")
        block = code[start:code.index("# CARAMOS_VIETNAMESE_END")]
        for language, mint, wanted in (("vi_VN.UTF-8", {}, {"Storage": "Ổ cứng", "Desktop Environment": "Môi trường đồ họa",
                                                           "Memory": "Bộ nhớ"}),
                                       ("vi_VN.UTF-8", {"Storage": "Dung lượng"}, {"Storage": "Dung lượng"}),
                                       ("en_US.UTF-8", {}, {"Storage": "Storage"})):
            names = {"_": lambda text, mint=mint: {"Memory": "Bộ nhớ", **mint}.get(text, text),
                     "GLib": type("GLib", (), {"get_language_names": staticmethod(lambda language=language: [language])})}
            exec(block, names)
            with self.subTest(language=language, mint=mint):
                self.assertEqual({text: names["_"](text) for text in wanted}, wanted)


class ArchivesTests(unittest.TestCase):
    def test_one_archive_manager(self) -> None:
        """Mint 27's is Unfold. A computer from 1.x, or an image with nemo-fileroller, also has File Roller: two entries
        in the menu ("Trình nén tập tin" and "Archive Manager") and two "Compress" in Files' right-click menu."""
        self.assertEqual(hidden("caramos-settings-common"), {
            "/usr/share/applications/org.gnome.FileRoller.desktop": "file-roller",
            "/usr/lib/x86_64-linux-gnu/nemo/extensions-3.0/libnemo-fileroller.so": "nemo-fileroller",
        } | {path: owner for path, owner in hidden("caramos-settings-common").items() if "roller" not in path})
        self.assertNotIn("nemo-fileroller", lines("caramos-desktop-xfce", "recommends"))


class HiddenWhileTests(unittest.TestCase):
    """A program that CaramOS hides for another one is back when that one goes: else a person who removes Unfold, or a
    computer without polkit-gnome (it is only recommended), has no program for it at all."""

    CASES = (("caramos-settings-common", "70-archives.hide", "/usr/share/applications/org.gnome.FileRoller.desktop",
              "file-roller", "/usr/bin/unfold"),
             ("caramos-settings-common", "70-archives.hide",
              "/usr/lib/x86_64-linux-gnu/nemo/extensions-3.0/libnemo-fileroller.so", "nemo-fileroller", "/usr/bin/unfold"),
             ("caramos-settings-xfce", "30-password.hide", "/etc/xdg/autostart/xfce-polkit.desktop", "xfce-polkit",
              "/usr/lib/policykit-1-gnome/polkit-gnome-authentication-agent-1"))

    def test_hidden_only_while_the_other_one_is_there(self) -> None:
        for binary, area, path, owner, instead in self.CASES:
            with self.subTest(path), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                text = (PACKAGE_DIR / f"series/resolute/debian/{binary}.d/{area}").read_text(encoding="utf-8")
                ours = composed_deb(folder, "ours", areas={area: text})
                control = {"conffiles": f"{path}\n"} if path.startswith("/etc/") else {}
                hidden_one = make_deb(folder, owner, {path: "one\n"}, **control)
                newer = make_deb(folder, owner, {path: "two\n"}, version="2", **control)
                other = make_deb(folder, "other", {instead: "x\n"})
                root = FakeRoot(folder / "root")
                self.addCleanup(root.close)
                root.mint()
                there, away = root.base / path.lstrip("/"), root.base / f"{path.lstrip('/')}.distrib"
                root.install(hidden_one, ours)
                self.assertTrue(there.exists(), "nothing does its work: it stays")
                root.install(other)
                self.assertEqual((there.exists(), away.exists()), (False, True))
                root.install(newer)
                self.assertFalse(there.exists(), "after an update of its package")
                root.dpkg("--remove", "other")
                self.assertEqual((there.read_text(), away.exists()), ("two\n", False))
                root.install(other)
                self.assertFalse(there.exists())
                root.purge("ours")
                self.assertEqual((there.read_text(), away.exists()), ("two\n", False))
                self.assertEqual(root.diversions(), {})


class GtkForBothTests(unittest.TestCase):
    """Wine or Steam bring GTK 3 for i386, and Linux Mint 27 builds GTK 3 for amd64 alone: caramos-upgrade took Ubuntu's
    for both, and without a pin apt kept all of GTK 3 back on CaramOS 2 for ever."""

    PIN = "etc/apt/preferences.d/caramos-gtk3-i386.pref"
    LIBRARY = "/usr/lib/i386-linux-gnu/libgtk-3.so.0"

    def i386_deb(self, folder: Path) -> Path:
        deb = make_deb(folder, "libgtk-3-0t64", {self.LIBRARY: "gtk\n"})
        tree = folder / "gtk-i386"
        subprocess.run(["dpkg-deb", "-R", str(deb), str(tree)], check=True)
        control = tree / "DEBIAN/control"
        control.write_text(control.read_text(encoding="utf-8").replace("Architecture: all", "Architecture: i386"),
                           encoding="utf-8")
        built = folder / "libgtk-3-0t64_1_i386.deb"
        subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(built)], check=True, capture_output=True)
        return built

    def test_the_pin_is_there_while_gtk_for_i386_is(self) -> None:
        areas = {name: (PACKAGE_DIR / "series/resolute/debian/caramos-settings-common.d" / name).read_text(encoding="utf-8")
                 for name in ("75-gtk3-i386.postinst", "75-gtk3-i386.postrm", "75-gtk3-i386.triggers")}
        # Synced before the rename: zeros in this file after a power cut would stop apt for good.
        self.assertIn('caramos_settle "$new" "$pin"', areas["75-gtk3-i386.postinst"])
        self.assertNotIn("mv ", areas["75-gtk3-i386.postinst"])
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ours = composed_deb(folder, "ours", areas=areas)
            gtk = self.i386_deb(folder)
            root = FakeRoot(folder / "root")
            self.addCleanup(root.close)
            root.mint()
            pin = root.base / self.PIN
            root.install(ours)
            self.assertFalse(pin.exists(), "a computer without programs for i386 keeps Mint's GTK 3")
            root.dpkg("--add-architecture", "i386")
            root.install(gtk)
            self.assertIn("Package: src:gtk+3.0\nPin: release o=Ubuntu\nPin-Priority: 701\n", pin.read_text(encoding="utf-8"))
            root.install(ours)
            self.assertTrue(pin.exists(), "a new version of ours keeps it")
            root.dpkg("--remove", "libgtk-3-0t64:i386")
            self.assertFalse(pin.exists(), "Wine and Steam are gone: Mint's GTK 3 again")
            root.install(gtk)
            self.assertTrue(pin.exists())
            root.purge("ours")
            self.assertFalse(pin.exists())
            self.assertEqual(sorted(path.name for path in (root.base / "etc/apt").iterdir() if path.is_file()), [])


class CoreutilsLinksTests(unittest.TestCase):
    """The installer made a file of its own of each of the 115 names of coreutils: 1.3 GB on every computer that has
    been installed with one of the first images of 2.0."""

    FOLDER = "usr/lib/cargo/bin/coreutils"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        area = PACKAGE_DIR / "series/resolute/debian/caramos-settings-common.d"
        self.areas = {name: (area / name).read_text(encoding="utf-8")
                      for name in ("76-coreutils-links.postinst", "76-coreutils-links.triggers")}
        self.root = FakeRoot(self.folder / "root")
        self.addCleanup(self.root.close)
        self.root.mint()
        self.commands = self.root.base / self.FOLDER

    def coreutils(self, version: str) -> Path:
        return make_deb(self.folder, "rust-coreutils", {f"/{self.FOLDER}/{name}": f"program {version}\n" for name in ("cat", "ls", "sleep")},
                        version=version)

    def alone(self) -> None:
        """What the installer left: the same names, each with a file of its own, of the same time."""
        for path in self.commands.iterdir():
            content = path.read_bytes()
            path.unlink()
            path.write_bytes(content)
            path.chmod(0o644)
            os.utime(path, (1_700_000_000, 1_700_000_000))

    def inodes(self) -> int:
        self.assertEqual({path.name for path in self.commands.iterdir()}, {"cat", "ls", "sleep"})
        self.assertEqual(len({path.read_text() for path in self.commands.iterdir()}), 1)
        return len({path.stat().st_ino for path in self.commands.iterdir()})

    def test_the_names_are_one_file_again(self) -> None:
        self.root.install(composed_deb(self.folder, "ours", areas=self.areas))  # a computer without them: nothing to do
        self.root.install(self.coreutils("1"))
        self.alone()
        self.assertEqual(self.inodes(), 3)
        (self.commands / "ls.hardlink-temporary").write_text("a power cut came in between\n")
        self.root.install(composed_deb(self.folder, "ours", areas=self.areas, version="2"))
        self.assertEqual(self.inodes(), 1)
        self.root.install(self.coreutils("2"))  # an update: the trigger looks again
        self.assertEqual(self.inodes(), 1)
        self.assertEqual((self.commands / "ls").read_text(), "program 2\n")

    def test_it_never_fails_a_package(self) -> None:
        self.root.install(self.coreutils("1"))
        self.alone()
        tools = self.folder / "bin"
        tools.mkdir()
        (tools / "hardlink").write_text("#!/bin/sh\nexit 1\n")
        (tools / "hardlink").chmod(0o755)
        with unittest.mock.patch.object(harness, "PATH", f"{tools}:{harness.PATH}"):
            self.root.install(composed_deb(self.folder, "ours", areas=self.areas))
        self.assertEqual(self.inodes(), 3)


class ClockServiceTests(unittest.TestCase):
    """Mint 27 starts clockenstein-daemon and its agent (73 to 87 MB) at every login. On 2.0 they start for an account that
    has an alarm, an event or an online calendar, and as soon as one is made; whoever has one never misses it."""

    PROGRAM = "/usr/libexec/caramos/caramos-clock-service"
    PAYLOAD = PACKAGE_DIR / "series/resolute/payload/caramos-settings-common"
    # The tables of clockenstein 2.0.9, with the columns that count here.
    ALARMS = "CREATE TABLE alarms (id TEXT PRIMARY KEY NOT NULL, enabled INTEGER NOT NULL)"
    CALENDARS = ("CREATE TABLE accounts (provider TEXT NOT NULL, id TEXT NOT NULL);"
                 "CREATE TABLE calendars (provider TEXT NOT NULL, id TEXT NOT NULL);"
                 "CREATE TABLE events (provider TEXT NOT NULL, uid TEXT NOT NULL);"
                 "INSERT INTO accounts VALUES ('local', 'local'); INSERT INTO calendars VALUES ('local', 'personal')")

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.data = self.home / ".local/share/clockenstein"

    def database(self, name: str, *scripts: str) -> Path:
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / name).unlink(missing_ok=True)
        connection = sqlite3.connect(self.data / name)
        for script in scripts:
            connection.executescript(script)
        connection.close()
        return self.data / name

    def needed(self, **variables: str) -> bool:
        # XDG_DATA_HOME: clockenstein does not follow it.
        done = subprocess.run([sys.executable, "-IS", str(self.PAYLOAD / self.PROGRAM.lstrip("/")), "needed"], check=False,
                              env={"HOME": str(self.home), "XDG_DATA_HOME": "/nowhere", **variables}, capture_output=True, text=True)
        self.assertEqual((done.stdout, done.stderr), ("", ""))
        self.assertIn(done.returncode, (0, 1))
        return done.returncode == 0

    def test_nothing_to_be_reminded_of(self) -> None:
        self.assertFalse(self.needed())
        self.database("alarms.db", self.ALARMS)  # both apps were opened, and nothing was made
        self.database("calendars.db", self.CALENDARS)
        self.assertFalse(self.needed())
        self.database("alarms.db", self.ALARMS, "INSERT INTO alarms VALUES ('a', 0)")
        self.assertFalse(self.needed())

    def test_everything_that_counts(self) -> None:
        for name, script in (("alarms.db", "INSERT INTO alarms VALUES ('off', 0), ('on', 1)"),
                             ("calendars.db", "INSERT INTO events VALUES ('local', 'e')"),
                             ("calendars.db", "INSERT INTO accounts VALUES ('google', 'g')"),
                             ("calendars.db", "INSERT INTO accounts VALUES ('caldav', 'c')")):
            with self.subTest(script):
                self.database("alarms.db", self.ALARMS)
                self.database("calendars.db", self.CALENDARS)
                self.assertFalse(self.needed())
                self.database(name, self.ALARMS if name == "alarms.db" else self.CALENDARS, script)
                self.assertTrue(self.needed())
        other = self.home / "a % folder?#"
        self.data.rename(other)
        self.assertFalse(self.needed())
        self.assertTrue(self.needed(CLOCKENSTEIN_DATA_DIR=str(other)))

    def test_in_doubt_it_starts(self) -> None:
        for name, script in (("alarms.db", self.ALARMS), ("calendars.db", self.CALENDARS)):
            with self.subTest(name, what="damaged"):
                self.database(name, script).write_bytes(b"not a database, but somebody's alarms\n" * 200)
                self.assertTrue(self.needed())
            with self.subTest(name, what="empty file"):
                (self.data / name).write_bytes(b"")
                self.assertTrue(self.needed())
            with self.subTest(name, what="another form"):
                self.database(name, "CREATE TABLE something_new (id TEXT)")
                self.assertTrue(self.needed())
            with self.subTest(name, what="a link to nowhere"):
                (self.data / name).unlink()
                (self.data / name).symlink_to("/nowhere/data.db")
                self.assertTrue(self.needed())
            with self.subTest(name, what="locked"):
                holder = sqlite3.connect(self.database(name, script), isolation_level=None)
                holder.execute("BEGIN EXCLUSIVE")
                self.assertTrue(self.needed())
                holder.close()
            (self.data / name).unlink()
        self.assertFalse(self.needed())

    def test_the_login_starts_it(self) -> None:
        entry = (self.PAYLOAD / "etc/xdg/autostart/caramos-clock-service.desktop").read_text(encoding="utf-8")
        self.assertIn(f"\nExec={self.PROGRAM}\n", entry)
        self.assertNotIn("OnlyShowIn", entry)  # both editions
        for name in ("daemon", "notification-agent"):
            self.assertEqual(hidden("caramos-settings-common")[f"/etc/xdg/autostart/clockenstein-{name}.desktop"],
                             f"clockenstein-{name}")
        dropin = (self.PAYLOAD / "usr/lib/systemd/user/clockenstein-daemon.service.d/caramos.conf").read_text(encoding="utf-8")
        self.assertIn("\n[Unit]\nWants=clockenstein-notification-agent.service\n", dropin)
        started = ("/usr/bin/systemctl", ["systemctl", "--user", "start", "clockenstein-daemon.service",
                                          "clockenstein-notification-agent.service"])
        for alarms, calls in ((0, []), (1, [started])):
            with self.subTest(alarms=alarms):
                self.database("alarms.db", self.ALARMS, f"INSERT INTO alarms VALUES ('a', {alarms})")
                with (unittest.mock.patch.dict(os.environ, {"CLOCKENSTEIN_DATA_DIR": str(self.data)}),
                      unittest.mock.patch.object(os, "execv") as execv, unittest.mock.patch.object(sys, "argv", ["program"])):
                    runpy.run_path(str(self.PAYLOAD / self.PROGRAM.lstrip("/")), run_name="__main__")
                self.assertEqual([call.args for call in execv.call_args_list], calls)

    def test_the_apps_start_it(self) -> None:
        """Without the service they say in red that "the daemon is not running". Its start must never keep the app away."""
        for name in ("clocks", "calendar"):
            with self.subTest(name):
                script = in_use(f"/usr/bin/clockenstein-{name}")
                log = self.home / name
                for old, new in (("/usr/bin/systemctl", f"{log}.d/systemctl"), ("/usr/bin/python3", f"{log}.d/python3")):
                    self.assertEqual(script.count(old), 1)
                    script = script.replace(old, new)
                Path(f"{log}.d").mkdir()
                for program in ("systemctl", "python3"):
                    fake = Path(f"{log}.d", program)
                    fake.write_text(f'#!/bin/sh\necho {program} "$@" >> {log}\nexit {int(program == "systemctl")}\n')
                    fake.chmod(0o755)
                subprocess.run(["sh", "-c", script, "app", "--date", "a b"], check=True)
                self.assertEqual(log.read_text().splitlines(), [
                    "systemctl --user --no-block start clockenstein-daemon.service",
                    f"python3 /usr/share/clockenstein/{name}/{name}_app.py --date a b"])

    def test_an_alarm_without_a_name_has_a_vietnamese_title(self) -> None:
        """Its window said "Alarm" (26/12/2026); a name that somebody gave stays as it is."""
        service = in_use("/usr/share/clockenstein/daemon/daemon.py")
        self.assertIn("\nimport gettext\n", service)
        label = re.search(r"^        label = (.+)$", service, re.MULTILINE).group(1)
        with unittest.mock.patch.object(gettext, "dgettext", side_effect=lambda domain, text: f"{domain}: {text}"):
            for alarm, title in (({}, "clockenstein: Alarm"), ({"label": ""}, "clockenstein: Alarm"), ({"label": "Tea"}, "Tea")):
                self.assertEqual(eval(label, {"alarm": alarm, "gettext": gettext}), title)
        catalog = (PACKAGE_DIR / "series/resolute/po/clockenstein/vi.po").read_text(encoding="utf-8")
        self.assertIn('msgid "Alarm"\nmsgstr "Báo thức"\n', catalog)

    def test_the_bar_does_not_start_it_for_nothing(self) -> None:
        """The calendar applet's server connected to the service at every login and so started it. The applet needs that server
        also without events: an activation that fails would leave it without events until the next login."""
        self.assertNotIn("org.cinnamon.CalendarServer", "\n".join(
            lines("caramos-settings-cinnamon", "replace") + lines("caramos-settings-cinnamon", "hide")))
        tree = ast.parse(in_use("/usr/libexec/cinnamon/cinnamon-calendar-server.py"))
        server = next(node for node in tree.body if getattr(node, "name", "") == "CalendarServer")
        parts = [next(node for node in tree.body if getattr(node, "name", "") == "caramos_clock_needed"),
                 next(node for node in server.body if getattr(node, "name", "") == "start_clockenstein")]
        for status, flag in ((0, "NONE"), (1, "DO_NOT_AUTO_START"), (2, "NONE"), (OSError(), "NONE")):
            with self.subTest(status=status):
                gio, run = unittest.mock.MagicMock(), unittest.mock.MagicMock()
                run.run.side_effect = [status if isinstance(status, OSError) else types.SimpleNamespace(returncode=status)]
                run.SubprocessError = subprocess.SubprocessError
                space = dict.fromkeys(("CLOCKENSTEIN_BUS_NAME", "CLOCKENSTEIN_BUS_PATH", "CLOCKENSTEIN_BUS_INTERFACE"), "x")
                space.update(Gio=gio, subprocess=run)
                exec(compile(ast.Module(parts, []), "server", "exec"), space)  # noqa: S102
                space["start_clockenstein"](unittest.mock.MagicMock())
                self.assertEqual(run.run.call_args.args[0], [self.PROGRAM, "needed"])
                self.assertIs(gio.DBusProxy.new_for_bus.call_args.args[1], getattr(gio.DBusProxyFlags, flag))


class TimersTests(unittest.TestCase):
    def test_the_check_of_xfs_drives_only_where_there_is_one(self) -> None:
        dropin = PACKAGE_DIR / ("series/resolute/payload/caramos-settings-common/usr/lib/systemd/system/"
                                "xfs_scrub_all.timer.d/caramos.conf")
        self.assertIn("\n[Unit]\nConditionPathExistsGlob=/sys/fs/xfs/*/log\n", dropin.read_text(encoding="utf-8"))


class TerminalTests(unittest.TestCase):
    def test_xfce_calls_the_terminal_as_cinnamon_does(self) -> None:
        """xfce4-terminal has no Vietnamese name of its own, so the Start menu took "Dòng lệnh" from xfce4-caramos-plugin,
        which 1.x shares; on 2.0 both editions say "Trình dòng lệnh", and the plugin leaves a name of its own alone."""
        entry = in_use("/usr/share/applications/xfce4-terminal.desktop")
        self.assertIn("\nName[vi]=Trình dòng lệnh\n", entry)
        self.assertNotRegex("\n".join(line for line in entry.splitlines() if "[vi]=" in line and "Keywords" not in line),
                            r"(?i)\bterminal\b")


class TaskbarTests(unittest.TestCase):
    # The window class each of Mint 27's new Python programs gives itself (the name of its script, not its id), as the
    # use of 2.0 Xfce saw them.
    CLASSES = {
        "/usr/share/applications/org.x.clockenstein.Calendar.desktop": "Calendar_app.py",
        "/usr/share/applications/org.x.clockenstein.Clocks.desktop": "Clocks_app.py",
        "/usr/share/applications/org.x.Xepub.desktop": "Main.py",
        "/usr/share/applications/mintsysadm-settings-user.desktop": "Settings_user.py",
    }

    def test_the_taskbar_of_xfce_finds_their_icons(self) -> None:
        """xfce4-docklike-plugin finds a window's entry by its class, then by the entry's id, name or command; without
        a match it draws application-x-executable, a blank sheet. StartupWMClass gives the match."""
        for path, window_class in self.CLASSES.items():
            with self.subTest(path=path):
                entry = in_use(path)
                self.assertEqual([line for line in entry.splitlines() if line.startswith("StartupWMClass=")],
                                 [f"StartupWMClass={window_class}"])

    def test_account_details_in_vietnamese(self) -> None:
        entry = in_use("/usr/share/applications/mintsysadm-settings-user.desktop")
        self.assertIn("\nName[vi]=Thông tin tài khoản\n", entry)


class PasswordWindowTests(unittest.TestCase):
    def test_xfce_asks_for_the_password_as_1_7_0_did(self) -> None:
        """Mint 27 Xfce asks with xfce-polkit, in English and without a margin; 1.7.0 asked with polkit-gnome, whose
        Vietnamese comes with language-pack-gnome-vi-base, as on 26.04. Only one agent may start."""
        self.assertIn("policykit-1-gnome", lines("caramos-desktop-xfce", "recommends"))
        self.assertEqual(hidden("caramos-settings-xfce").get("/etc/xdg/autostart/xfce-polkit.desktop"), "xfce-polkit")

    def test_the_password_box_takes_plain_letters(self) -> None:
        """lab-20, fault 5: with IBus and its Vietnamese on, the password was typed with tone marks, in clear letters,
        and refused. polkit-gnome's window has nothing to type but the password: GTK's own simple input method."""
        import configparser

        entry = (PACKAGE_DIR / "payload/caramos-settings-xfce/usr/share/caramos/xfce/autostart"
                 / "polkit-gnome-authentication-agent-1.desktop")
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string(entry.read_text(encoding="utf-8"))
        keys = dict(parser["Desktop Entry"])
        agent = "/usr/lib/policykit-1-gnome/polkit-gnome-authentication-agent-1"
        self.assertEqual({"exec": f"env GTK_IM_MODULE=gtk-im-context-simple {agent}", "tryexec": agent}, keys)
        rule = PACKAGE_DIR / "series/resolute/debian/caramos-settings-xfce.d/30-password.hide"
        self.assertIn(f"while:{agent}", rule.read_text(encoding="utf-8"), "the agent that stays")

    def test_cinnamon_keeps_its_own(self) -> None:
        self.assertNotIn("policykit-1-gnome", lines("caramos-desktop-cinnamon", "recommends"))


class VideoRendererTests(unittest.TestCase):
    """Mint 27's /etc/X11/Xsession.d/01mint (ubuntu-system-adjustments) sets GSK_RENDERER=ngl when the CPU draws OpenGL,
    and caramos-ota's 90caramos-gtk4-renderer leaves a value that is already set: on a computer without a graphics
    card driver an enlarged video got black lines and went almost black in full screen; 1.7.0 draws it with cairo."""

    MINT = "export GSK_RENDERER\nif [ -z \"$GSK_RENDERER\" ]; then GSK_RENDERER=ngl; fi\n"  # 01mint where eglinfo says llvmpipe

    def session(self, tmp: Path, before: str = "") -> str:
        """GSK_RENDERER after the files of Xsession.d ran in run-parts order, on a computer without a graphics card."""
        folder, cards = tmp / "Xsession.d", tmp / "drm"
        folder.mkdir()
        cards.mkdir()
        (folder / "01mint").write_text(self.MINT, encoding="utf-8")
        ours = (PACKAGE_DIR.parent / "caramos-ota/etc/X11/Xsession.d/90caramos-gtk4-renderer").read_text(encoding="utf-8")
        (folder / "90caramos-gtk4-renderer").write_text(ours.replace("/sys/class/drm", str(cards)), encoding="utf-8")
        for path in series.entries(PACKAGE_DIR, "payload/caramos-settings-common/etc/X11/Xsession.d", "resolute").values():
            text = path.read_text(encoding="utf-8")
            if "GSK_RENDERER" not in text:  # the others of the package have nothing to do with it
                continue
            text = text.replace("/etc/X11/Xsession.d", str(folder))
            (folder / path.name).write_text(text, encoding="utf-8")
        script = before + "".join(f". '{path}'\n" for path in sorted(folder.iterdir())) + 'printf %s "$GSK_RENDERER"'
        env = {key: value for key, value in os.environ.items() if not key.startswith(("GSK_", "CARAMOS_GSK"))}
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=True, env=env).stdout

    def test_cairo_comes_before_mint_s_choice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.session(Path(tmp)), "cairo")

    def test_a_value_set_before_stays(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.session(Path(tmp), "GSK_RENDERER=gl; export GSK_RENDERER\n"), "gl")


class VideoPlayerTests(unittest.TestCase):
    """Without a graphics card driver a film in Celluloid was black in 7 of 10 starts in full screen (26/12): mpv's way
    to enlarge a picture fails where the processor runs OpenGL, its simplest way to draw does not."""

    def started(self, *arguments: str, **environ: str) -> list[str]:
        """What Celluloid is started with, its own name first."""
        line, = (each.split() for each in lines("caramos-settings-common", "replace") if "celluloid" in each)
        self.assertEqual(["/usr/bin/celluloid", "celluloid"], line[:2])
        program = PACKAGE_DIR / f"series/resolute/payload/caramos-settings-common{line[2]}"
        self.assertTrue(os.access(program, os.X_OK))
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real"  # bash, as only a program of its own sees the name it was started by
            real.symlink_to("/bin/bash")
            text = program.read_text(encoding="utf-8")
            self.assertEqual(1, text.count(' /usr/bin/celluloid.distrib "$@"'))
            text = text.replace(' /usr/bin/celluloid.distrib "$@"',
                                f""" '{real}' -c 'printf "%s\\n" "$BASH_ARGV0" "$@"' celluloid "$@\"""")
            return subprocess.run(["bash", "-c", text, "x", *arguments], capture_output=True, text=True, check=True,
                                  env={"PATH": "/usr/bin:/bin", **environ}).stdout.splitlines()

    def test_the_simplest_way_to_draw_without_a_graphics_card(self) -> None:
        self.assertEqual(["celluloid", "--mpv-gpu-dumb-mode=yes", "phim có dấu.mkv"],
                         self.started("phim có dấu.mkv", CARAMOS_GSK_RENDERER="cairo", GSK_RENDERER="cairo"))
        self.assertEqual(["celluloid", "--mpv-gpu-dumb-mode=yes", "--gapplication-service"],  # as D-Bus starts it
                         self.started("--gapplication-service", CARAMOS_GSK_RENDERER="cairo"))

    def test_nothing_changes_with_one(self) -> None:
        self.assertEqual(["celluloid", "phim.mkv"], self.started("phim.mkv"))
        self.assertEqual(["celluloid"], self.started(GSK_RENDERER="cairo"))  # chosen by the person


class _Stub(types.ModuleType):
    """A module of stand-ins: a capitalised name is a class, anything else does nothing."""

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        value = type(name, (), {"__init__": lambda self, *a, **k: None}) if name[:1].isupper() else (lambda *a, **k: (lambda f: f) if not a else a[0])
        setattr(self, name, value)
        return value


class NewAccountTests(unittest.TestCase):
    """Mint 27's users page (mintsysadm) made a new account without a password unless its home was encrypted, and said
    nothing: anybody then got in from the login screen (tester of m20-use-c, picture new-user-no-password-20)."""

    def page(self, language: str) -> types.ModuleType:
        stubs = {name: _Stub(name) for name in ("gi", "gi.repository", "xapp", "xapp.SettingsWidgets", "xapp.threading",
                                                 "xapp.util", "common", "common.user", "common.widgets")}
        stubs["xapp.util"].l10n = lambda domain: (lambda text: text)
        for name, stub in stubs.items():  # import a.b binds a, and reads b from it
            if "." in name:
                parent, _, child = name.rpartition(".")
                setattr(stubs[parent], child, stub)
        modes = types.SimpleNamespace(REGULAR="REGULAR", NONE="NONE")
        stubs["gi.repository"].AccountsService = types.SimpleNamespace(
            UserPasswordMode=modes, UserAccountType=types.SimpleNamespace(ADMINISTRATOR="admin", STANDARD="standard"),
            UserManager=types.SimpleNamespace(get_default=lambda: None))
        stubs["gi.repository"].Gtk, stubs["gi.repository"].Gdk = _Stub("Gtk"), _Stub("Gdk")
        stubs["gi.repository"].GLib = types.SimpleNamespace(
            get_language_names=lambda: [*os.environ.get("LANGUAGE", "").split(":"), "C"])
        stubs["gi.repository"].Gtk.ResponseType = types.SimpleNamespace(OK="ok", CANCEL="cancel", NONE="none")
        module = types.ModuleType("page_users")
        saved = {name: sys.modules.get(name) for name in stubs}
        sys.modules.update(stubs)
        old = os.environ.get("LANGUAGE")
        os.environ["LANGUAGE"] = language
        try:
            exec(compile(in_use("/usr/lib/linuxmint/mintsysadm/page_users.py"), "page_users.py", "exec"), module.__dict__)
        finally:
            for name, value in saved.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value
            if old is None:
                os.environ.pop("LANGUAGE", None)
            else:
                os.environ["LANGUAGE"] = old
        return module

    def add(self, encrypted: bool) -> list[tuple]:
        """What the page asks of AccountsService when "Add" is pressed in its form."""
        page, done = self.page("en"), []

        class Entry:
            def __init__(self, text): self.text = text
            def get_text(self): return self.text

        class Switch:
            def __init__(self, on): self.on = on
            def get_active(self): return self.on

        class Form:
            def __init__(self, parent):
                self.administrator_switch, self.encrypt_home_switch = Switch(False), Switch(encrypted)
                self.realname_entry, self.username_entry = Entry("An"), Entry("an")
                self.password_entry = Entry("xin-chao-123")
            def run(self): return "ok"
            def destroy(self): pass

        class User:
            def set_password(self, password, hint): done.append(("password", password))
            def set_password_mode(self, mode): done.append(("mode", mode))
            def get_uid(self): return 1001

        class Accounts:
            def create_user(self, *args): done.append(("create",) + args); return User()

        page.NewUserDialog = Form
        widget = object.__new__(page.UsersWidget)
        widget.window, widget.accountService, widget.load_users = None, Accounts(), lambda: None
        with unittest.mock.patch.object(page.subprocess, "Popen"), unittest.mock.patch.object(page.subprocess, "call"):
            widget.on_user_addition(None)
        return done

    def test_every_new_account_has_its_password(self) -> None:
        for encrypted in (False, True):
            with self.subTest(encrypted=encrypted):
                done = self.add(encrypted)
                self.assertIn(("password", "xin-chao-123"), done)
                self.assertIn(("mode", "REGULAR"), done)
                self.assertNotIn(("mode", "NONE"), done)

    def test_the_form_says_it_in_vietnamese(self) -> None:
        page = self.page("vi_VN:vi")
        with unittest.mock.patch.dict(os.environ, {"LANGUAGE": "vi_VN:vi"}):
            self.assertEqual(page._("Password"), "Mật khẩu")
            self.assertTrue(page._("The new account signs in with this password. Write it down and give it to the person "
                                   "who will use it; they can change it later.").startswith("Tài khoản mới đăng nhập"))
        with unittest.mock.patch.dict(os.environ, {"LANGUAGE": "en_US:en"}):
            self.assertEqual(page._("Password"), "Password")


class MovedLinesTests(unittest.TestCase):
    """An update of Mint's program moves its lines. A patch then fits where its lines went, or not at all and Mint's
    file stays. An added block without a line around it lands on the old line number: with ten more lines above it, the
    password was asked for in the form and never set, or the page did not start."""

    PATHS = ("/usr/lib/linuxmint/mintsysadm/page_users.py", "/usr/lib/linuxmint/mintreport/app.py")

    def test_the_patch_follows_or_stays_away(self) -> None:
        for path in self.PATHS:
            item = next(item for item in PRISTINE_27 if item.path == path)
            old = item.file.read_text(encoding="utf-8").splitlines(keepends=True)
            wanted = [line for line in in_use(path).splitlines(keepends=True)]
            # Between two top-level lines, where a comment changes nothing.
            places = [number for number, line in enumerate(old) if line.startswith(("import ", "class ", "def ", "_ = "))]
            for number in places:
                moved = "".join(old[:number] + ["# moved\n"] * 10 + old[number:])
                with self.subTest(path=path, line=number + 1):
                    result = apply_patch(item.patch_file, moved.encode())
                    if result is not None:
                        self.assertEqual([line for line in result.decode().splitlines(keepends=True) if line != "# moved\n"],
                                         wanted)


if __name__ == "__main__":
    unittest.main()
