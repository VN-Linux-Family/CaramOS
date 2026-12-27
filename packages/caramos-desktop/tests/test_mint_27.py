"""The packages for Ubuntu resolute on the files of Linux Mint 27 (tests/data/mint-27), the real .deb files in fake
roots: a new computer of each edition, and one that comes from Mint 22.3 with our packages of noble's Mint in place.

What a cut, a failed call or somebody else's diversion leaves is tested on Mint 22.3's files (test_cinnamon_real_files.py,
test_xfce_plugins.py): the scripts are the same.
"""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from fakepkg import SERIES, make_deb
from harness import UNATTENDED, FakeRoot, debs, ota_deb
from realfiles import PRISTINE, PRISTINE_27, PRISTINE_XFCE, MintFile
from test_seed_in_fakeroot import deb_of

COMMON = "caramos-settings-common"
NEW = ("unfold", "xepub", "clockenstein-calendar", "clockenstein-clocks")  # programs that Mint 22.3 does not have
OWNERS = {
    "Cinnamon": ("cinnamon-common", "cinnamon", "nemo-data", "mint-artwork", "mintreport", "mintsysadm", *NEW, "velocitty", "superlight"),
    "Xfce": ("xfce4-whiskermenu-plugin", "xfce4-docklike-plugin", "xfce4-panel", "gvfs-backends", "mintreport", "mintsysadm",
             "xfce4-terminal", *NEW),
}
# Mint 27's own programs, whose names in the menu are in Vietnamese with the packages for resolute.
VIETNAMESE = tuple(f"vietnamese-{name}" for name in ("calendar", "clocks", "unfold", "xepub", "velocitty", "superlight", "screenshot",
                                                      "xfce4-terminal", "mintsysadm"))
SETTINGS = {"Cinnamon": "caramos-settings-cinnamon", "Xfce": "caramos-settings-xfce"}
# Patches of 22.3's versions that do not fit any more, each with the one that does the same on Mint 27.
FOLLOWED = {"mintreport-look": "mintreport-name"}
# Both editions have the three programs whose words these patches let through (test_vietnamese_words.py).
WORDS = ("captain-buttons", "mintsysadm-menu", "vietnamese-udisks")
OWNERS = {edition: tuple(dict.fromkeys((*packages, "captain", "mintsysadm", "udisks2"))) for edition, packages in OWNERS.items()}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Computers(unittest.TestCase):
    """What both classes make their computers with."""

    maxDiff = None

    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-mint-27-")))

    def owners(self, edition: str, items: list[MintFile]) -> list[Path]:
        """Mint's packages with the files of these items."""
        made = []
        for package in OWNERS[edition]:
            files = {item.path: item.file.read_bytes() for item in items if item.package == package}
            if not files:
                continue
            version = next(item.version for item in items if item.package == package)
            made.append(make_deb(Path(tempfile.mkdtemp(dir=self.folder)), package, files, version=version))
        return made

    def computer(self, edition: str, items: list[MintFile]) -> tuple[FakeRoot, str]:
        """A Mint with those files and our packages, and what the installation of ours printed."""
        root = FakeRoot(Path(tempfile.mkdtemp(dir=self.folder)) / "root")
        self.addCleanup(root.close)
        root.mint(edition)
        root.extract(ota_deb())
        root.install(*self.owners(edition, items))
        ours = [deb_of(package, debs()) for package in (COMMON, SETTINGS[edition])]
        return root, root.install(*UNATTENDED, *ours).stdout


@unittest.skipUnless(SERIES == "resolute", "these are the packages for resolute")
class Mint27Tests(Computers):
    def assertPatched(self, root: FakeRoot, edition: str) -> None:
        """Every file of Mint 27 that has a patch is the patched one, and Mint's own is kept beside it."""
        items = [item for item in PRISTINE_27 if item.package in OWNERS[edition] and item.patch]
        self.assertGreater(len(items), 3)
        diversions = root.diversions()
        for item in items:
            with self.subTest(path=item.path):
                self.assertEqual(sha256(root.base / item.path[1:]), item.patched_sha256)
                kept, package = diversions[item.path]
                self.assertEqual(sha256(root.base / kept[1:]), sha256(item.file))
                self.assertIn(package, (COMMON, SETTINGS[edition]))
        for package in (COMMON, SETTINGS[edition]):
            self.assertEqual(root.status(package), "ii")

    def test_a_new_computer(self) -> None:
        for edition in OWNERS:
            with self.subTest(edition=edition):
                root, output = self.computer(edition, PRISTINE_27)
                self.assertPatched(root, edition)
                self.assertNotIn("skipped", output)
                self.assertNotIn("failed", output)

    def test_a_computer_that_comes_from_22_3(self) -> None:
        """Our packages arrive first, or Mint's do: in the middle of the upgrade both happen."""
        older = [*PRISTINE, *PRISTINE_XFCE]
        for edition in OWNERS:
            with self.subTest(edition=edition):
                root, output = self.computer(edition, older)
                for item in older:
                    if item.package in OWNERS[edition] and item.patch and item.patch not in FOLLOWED:
                        self.assertEqual(sha256(root.base / item.path[1:]), item.patched_sha256, item.path)
                # A patch for a file that only Mint 27 has, or that fits only its form, waits without a harm.
                self.assertNotIn("failed", output)
                for package in self.owners(edition, PRISTINE_27):
                    output = root.install(*UNATTENDED, package).stdout
                    self.assertNotIn("skipped", output)
                self.assertPatched(root, edition)
                root.purge(SETTINGS[edition], COMMON)
                for item in PRISTINE_27:
                    if item.package in OWNERS[edition]:
                        self.assertEqual(sha256(root.base / item.path[1:]), sha256(item.file), item.path)


@unittest.skipUnless(SERIES == "noble", "these are the packages of 1.x")
class HalfwayTests(Computers):
    """The packages of 1.x with Mint 27's files: in the middle of the upgrade, after a cut there, and for good on a
    computer that somebody upgraded without our update source."""

    # What only the packages for resolute change. Without them the file is Mint's own.
    ONLY_LATER = ("hidden-password-fcitx", "driver-notice", "modal-dialogs", "home-title", "mintreport-name", "mintsysadm-password", "account-password",
                  "clocks-start-service", "calendar-start-service", "calendar-server-quiet", "notices", "lock-screen-words", *VIETNAMESE)
    PANEL = "/usr/share/cinnamon/js/ui/panel.js"

    def assertGood(self, root: FakeRoot, edition: str) -> None:
        """Every file is the one that Mint 27 needs, or Mint 27's own."""
        items = [item for item in PRISTINE_27 if item.package in OWNERS[edition] and item.patch]
        self.assertGreater(len(items), 3)
        for item in items:
            with self.subTest(path=item.path):
                wanted = sha256(item.file) if item.patch in (*self.ONLY_LATER, *WORDS) else item.patched_sha256
                self.assertEqual(sha256(root.base / item.path[1:]), wanted)

    def test_mints_packages_come_first(self) -> None:
        for edition in OWNERS:
            with self.subTest(edition=edition):
                root, _ = self.computer(edition, [*PRISTINE, *PRISTINE_XFCE])
                for package in self.owners(edition, PRISTINE_27):
                    self.assertNotIn("failed", root.install(*UNATTENDED, package).stdout)
                self.assertGood(root, edition)

    def test_a_cut_before_our_triggers_ran(self) -> None:
        """dpkg has unpacked Cinnamon 6.8, and the file in use is still the patched one of 6.6. `dpkg --configure -a`,
        with which the upgrade has to go on, runs the triggers that wait."""
        root, _ = self.computer("Cinnamon", PRISTINE)
        panel = root.base / self.PANEL[1:]
        before = sha256(panel)
        for package in self.owners("Cinnamon", PRISTINE_27):
            done = root.dpkg(*UNATTENDED, "--no-triggers", "--unpack", str(package))
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sha256(panel), before)
        done = root.dpkg(*UNATTENDED, "--configure", "-a")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertGood(root, "Cinnamon")


if __name__ == "__main__":
    unittest.main()
