"""The names of the locale. LANG="vi_VN", as the installer of the 1.7 ISOs left it, is the old TCVN to the X library:
caramos-settings-common (55-locale.postinst) makes it vi_VN.UTF-8 on computers in use, the installer's 60caramos_language
on new ones. The installer also takes the decimal comma out of a system in another language.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from fakepkg import PACKAGE_DIR, composed_deb
from harness import FakeRoot, require_tools

PACKAGE = "caramos-settings-common"
AREA = "55-locale.postinst"
REPO = PACKAGE_DIR.parents[1]
LIVE = REPO / "config/includes.chroot/usr/lib"

LOCALE = "/etc/default/locale"
CONF = "/etc/locale.conf"
# What Ubiquity wrote with a 1.7 ISO: Vietnamese, and English in Vietnam.
OF_THE_ISO = 'LANG="vi_VN"\nLANGUAGE="vi_VN:vi"\nLC_TIME="vi_VN"\nLC_PAPER=vi_VN\n'
CURED = 'LANG="vi_VN.UTF-8"\nLANGUAGE="vi_VN:vi"\nLC_TIME="vi_VN.UTF-8"\nLC_PAPER=vi_VN.UTF-8\n'
ENGLISH = 'LANG="en_US.UTF-8"\nLANGUAGE="vi_VN:vi"\nLC_NUMERIC="vi_VN"\nLC_TIME="vi_VN"\nLC_MONETARY="vi_VN"\n'


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-locale-")
        self.addCleanup(tmp.cleanup)
        self.root = FakeRoot(Path(tmp.name))
        self.addCleanup(self.root.close)

    def on_disk(self, path: str) -> Path:
        return self.root.base / path.lstrip("/")

    def link(self) -> None:
        """As on Mint: /etc/default/locale is a link to /etc/locale.conf."""
        self.on_disk(LOCALE).parent.mkdir(parents=True, exist_ok=True)
        self.on_disk(LOCALE).symlink_to("../locale.conf")


class PackageTests(Case):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools()
        tmp = tempfile.TemporaryDirectory(prefix="caramos-locale-debs-")
        cls.addClassCleanup(tmp.cleanup)
        area = (PACKAGE_DIR / f"debian/{PACKAGE}.d" / AREA).read_text(encoding="utf-8")
        cls.debs = [composed_deb(Path(tmp.name), PACKAGE, version=version, areas={AREA: area}) for version in ("1", "2")]

    def setUp(self) -> None:
        super().setUp()
        self.root.mint()

    def test_the_link_stays_and_the_file_behind_it_is_cured(self) -> None:
        self.root.write(CONF, OF_THE_ISO)
        self.link()
        self.on_disk(CONF).chmod(0o640)
        said = self.root.install(self.debs[0]).stdout
        self.assertIn("locale: /etc/locale.conf says vi_VN.UTF-8 now, not vi_VN\n", said)
        self.assertTrue(self.on_disk(LOCALE).is_symlink())
        self.assertEqual(self.root.read(CONF), CURED)
        self.assertEqual(self.on_disk(CONF).stat().st_mode & 0o777, 0o640)
        written = self.on_disk(CONF).stat().st_mtime_ns
        self.assertNotIn("locale:", self.root.install(self.debs[1]).stdout)
        self.assertEqual(self.on_disk(CONF).stat().st_mtime_ns, written)

    def test_two_files(self) -> None:
        self.root.write(CONF, "LANG=vi_VN\n")
        self.root.write(LOCALE, OF_THE_ISO)
        self.root.install(self.debs[0])
        self.assertEqual((self.root.read(CONF), self.root.read(LOCALE)), ("LANG=vi_VN.UTF-8\n", CURED))

    def test_a_file_that_cannot_be_replaced_does_not_stop_apt(self) -> None:
        self.root.write(CONF, OF_THE_ISO)
        # A folder of that name with something in it stands in for whatever makes the writing fail.
        self.root.write(CONF + ".caramos-new/of-somebody", "x")
        said = self.root.install(self.debs[0]).stdout
        self.assertIn("locale: /etc/locale.conf could not be written", said)
        self.assertEqual(self.root.read(CONF), OF_THE_ISO)

    def test_what_a_person_chose_stays(self) -> None:
        for text in (CURED, "LANG=vi_VN.TCVN\n", "# LANG=vi_VN\nLANG=en_US.UTF-8\n", "LANG=vi_VN.UTF-8 # own\n", ""):
            with self.subTest(text=text):
                self.root.write(CONF, text)
                self.root.install(self.debs[0])
                self.assertEqual(self.root.read(CONF), text)
                self.assertFalse(self.on_disk(LOCALE).exists())


@unittest.skipUnless(LIVE.is_dir(), "the source package has no config/")
class InstallerTests(Case):
    def install_system(self, text: str) -> None:
        self.root.write(LOCALE, text)
        self.root.write("/etc/timezone", "Asia/Ho_Chi_Minh\n")
        self.root.write("/tmp/cmdline", "boot=casper\n")
        run = subprocess.run(
            ["sh", str(LIVE / "ubiquity/target-config/60caramos_language")], capture_output=True, text=True, check=False,
            env={"PATH": os.environ["PATH"], "CARAMOS_TARGET": str(self.root.base), "CARAMOS_LIB": str(LIVE / "caramos"),
                 "CARAMOS_CMDLINE": str(self.on_disk("/tmp/cmdline"))})
        self.assertEqual((run.returncode, run.stdout), (0, ""), run.stderr)

    def test_vietnamese_names_its_encoding(self) -> None:
        self.root.write(CONF, "LANG=vi_VN\nLANGUAGE=vi_VN:vi\n")
        self.install_system(OF_THE_ISO)
        self.assertEqual(self.root.read(LOCALE), CURED)
        self.assertEqual(self.root.read(CONF), "LANG=vi_VN.UTF-8\nLANGUAGE=vi_VN:vi\n")

    def test_english_in_vietnam_writes_numbers_the_english_way(self) -> None:
        self.root.write(CONF, "LANG=vi_VN.UTF-8\nLANGUAGE=vi_VN:vi\n")
        self.install_system(ENGLISH)
        self.assertTrue(self.on_disk(LOCALE).is_symlink())
        self.assertEqual(self.root.read(CONF),
                         'LANG="en_US.UTF-8"\nLC_TIME="vi_VN.UTF-8"\nLC_MONETARY="vi_VN.UTF-8"\n')


if __name__ == "__main__":
    unittest.main()
