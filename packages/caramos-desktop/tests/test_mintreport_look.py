"""CaramOS's logo in System Reports, on both editions (TC-MS-08, 09): the real caramos-settings-common on the files of
Mint 22.3's mintreport (tests/data/mint-22.3), on a new system and on a machine of 1.x.

What a cut or a failed call leaves is tested in test_patches.py, on small packages with the same library.
"""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from fakepkg import make_deb
from harness import UNATTENDED, FakeRoot, debs, ota_deb, require_strace
from realfiles import FORMS, PRISTINE, apply_patch, form_bytes
from test_seed_in_fakeroot import LEDGER, RELEASE_FILE, deb_of

PACKAGE = "caramos-settings-common"
EDITIONS = ("Cinnamon", "Xfce")
TARGETS = {item.path: item for item in PRISTINE if item.package == "mintreport"}
CONTENTS = {path: item.file.read_bytes() for path, item in TARGETS.items()}
APP = "/usr/lib/linuxmint/mintreport/app.py"
UI = "/usr/share/linuxmint/mintreport/mintreport.ui"
# As Mint ships them; what a checkout gives the files of tests/data depends on its umask.
MODES = {APP: 0o755, UI: 0o644}
APPLIED = "patch: applied mintreport-look (1.6)"
# A line at the top of each file, as a new version of mintreport could have it.
NEW_TOP = {APP: b"# a line of the new version\n", UI: b"<!-- a line of the new version -->\n"}


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def patched(path: str, content: bytes | None = None) -> bytes:
    """mintreport's file, Mint 22.3's when no content is given, with today's patch."""
    result = apply_patch(TARGETS[path].patch_file, CONTENTS[path] if content is None else content)
    if result is None:
        raise AssertionError(f"the patch of {path} does not apply")
    return result


def files(root: FakeRoot) -> dict[str, tuple[int, str]]:
    """Every file and link of the computer, outside dpkg's own: target path -> (mode, content or where it leads)."""
    found = {}
    for path in root.base.rglob("*"):
        target = f"/{path.relative_to(root.base)}"
        if (path.is_symlink() or path.is_file()) and not target.startswith(("/var/lib/dpkg/", "/var/log/", "/tmp/")):
            content = os.readlink(path) if path.is_symlink() else sha256(path.read_bytes())
            found[target] = (path.lstat().st_mode, content)
    return found


class MintreportLookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-mintreport-")))
        self.common = deb_of(PACKAGE, debs())

    def mintreport(self, version: str = "1.6.0", contents: dict[str, bytes] | None = None) -> Path:
        payload = {path: (content, MODES[path]) for path, content in (contents or CONTENTS).items()}
        return make_deb(self.folder, "mintreport", payload, version=version)

    def computer(self, edition: str = "Cinnamon", *packages: Path, traced: bool = False) -> FakeRoot:
        """A Mint of that edition with these packages, and with caramos-ota's files, which our postinst needs."""
        root = FakeRoot(Path(tempfile.mkdtemp(dir=self.folder)) / "root", traced=traced)
        self.addCleanup(root.close)
        root.mint(edition)
        root.extract(ota_deb())
        if packages:
            root.install(*packages)
        return root

    def install(self, root: FakeRoot, *packages: Path) -> str:
        return root.install(*UNATTENDED, *packages).stdout

    def content(self, root: FakeRoot, path: str) -> bytes:
        return (root.base / path.lstrip("/")).read_bytes()

    def assertLook(self, root: FakeRoot, contents: dict[str, bytes] | None = None) -> None:
        """Both files are today's patch on mintreport's own, which are at .real, with its modes."""
        for path in TARGETS:
            owners = (contents or CONTENTS)[path]
            self.assertEqual(self.content(root, f"{path}.real"), owners, path)
            self.assertEqual(self.content(root, path), patched(path, owners), path)
            self.assertEqual(stat.S_IMODE((root.base / path.lstrip("/")).lstat().st_mode), MODES[path], path)
            self.assertEqual(root.diversions()[path], (f"{path}.real", PACKAGE))

    def assertNoFolders(self, root: FakeRoot) -> None:
        for path in TARGETS:
            self.assertFalse((root.base / path.lstrip("/")).parent.exists(), path)

    def assertNotDiverted(self, root: FakeRoot) -> None:
        self.assertEqual([path for path in root.diversions() if path in TARGETS], [])

    def test_logo_and_colour(self) -> None:
        require_strace()
        self.assertEqual(set(TARGETS), {APP, UI})
        for edition in EDITIONS:
            with self.subTest(edition):
                root = self.computer(edition, self.mintreport(), traced=True)
                output = self.install(root, self.common)
                self.assertEqual([line for line in output.splitlines() if "patch: " in line], [APPLIED])
                self.assertLook(root)
                for path, item in TARGETS.items():
                    self.assertEqual(sha256(self.content(root, path)), item.patched_sha256, path)
                self.assertTrue(root.writes, "strace saw no writing call: the trace is not working")

    def test_logo_is_the_brandings(self) -> None:
        # GTK finds an icon name that no theme has in /usr/share/pixmaps.
        icons = ET.fromstring(patched(UI)).iterfind(".//object[@class='GtkImage']/property[@name='icon-name']")
        self.assertIn("caramos", [icon.text for icon in icons])
        listed = subprocess.run(["dpkg-deb", "-c", str(deb_of("caramos-branding", debs()))],
                                capture_output=True, text=True, check=True).stdout
        self.assertIn(" ./usr/share/pixmaps/caramos.png\n", listed)

    def test_1x_text_edit_goes(self) -> None:
        # Both 1.5.4 ISOs have these two files, and no later release of 1.x changed them.
        [form] = [form for form in FORMS if form.path == APP]
        self.assertTrue(form.sha256.startswith("d0557a7f"))
        for edition in EDITIONS:
            with self.subTest(edition):
                root = self.computer(edition, self.mintreport())
                root.write(APP, form_bytes(form), MODES[APP])
                root.write(UI, patched(UI))
                self.assertIn('distribution = "CaramOS"', root.read(APP))
                output = self.install(root, self.common)
                self.assertEqual([line for line in output.splitlines() if "patch: " in line], [APPLIED])
                self.assertLook(root)
                self.assertIn('distribution = "Linux Mint"', root.read(APP))
                self.assertNotIn("CaramOS", root.read(APP))

    def test_trigger_changes_only_the_two_files(self) -> None:
        root = self.computer("Cinnamon", self.mintreport())
        self.install(root, self.common)
        seeded = [root.base / LEDGER, root.base / RELEASE_FILE]
        before = files(root)
        stamps = [(path.stat().st_ino, path.stat().st_mtime_ns) for path in seeded]

        new = {path: NEW_TOP[path] + content for path, content in CONTENTS.items()}
        output = self.install(root, self.mintreport("1.6.1", new))
        self.assertIn(f"{APPLIED}\n", output)
        self.assertNotIn("seed:", output)
        self.assertLook(root, new)
        self.assertEqual((root.status("mintreport"), root.status(PACKAGE)), ("ii", "ii"))
        after = files(root)
        changed = {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
        self.assertEqual(changed, {*TARGETS, *(f"{path}.real" for path in TARGETS)})
        self.assertEqual([(path.stat().st_ino, path.stat().st_mtime_ns) for path in seeded], stamps)

    def test_both_or_neither(self) -> None:
        # A new background of Mint's: CaramOS's logo never stands on it, nor Mint's logo on CaramOS's grey.
        root = self.computer("Cinnamon", self.mintreport())
        self.install(root, self.common)
        new = CONTENTS | {APP: CONTENTS[APP].replace(b"#86be43", b"#86be44")}
        output = self.install(root, self.mintreport("1.6.1", new))
        self.assertIn("patch: skipped mintreport-look, using upstream\n", output)
        self.assertEqual({path: self.content(root, path) for path in TARGETS}, new)

    def test_computer_without_mintreport(self) -> None:
        for edition in EDITIONS:
            with self.subTest(edition):
                root = self.computer(edition)
                output = self.install(root, self.common)
                self.assertNotIn("patch:", output)
                self.assertNoFolders(root)
                # It comes later, and goes again.
                self.assertIn(f"{APPLIED}\n", self.install(root, self.mintreport()))
                self.assertLook(root)
                root.purge("mintreport")
                self.assertNoFolders(root)
                self.assertEqual(root.status(PACKAGE), "ii")
                root.purge(PACKAGE)
                self.assertNoFolders(root)
                self.assertNotDiverted(root)

    def test_removed(self) -> None:
        root = self.computer("Cinnamon", self.mintreport())
        before = files(root)
        self.install(root, self.common)
        self.assertLook(root)
        result = root.dpkg("--remove", PACKAGE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        after = files(root)
        for path in TARGETS:
            self.assertEqual(after[path], before[path], path)
            self.assertNotIn(f"{path}.real", after)
        self.assertNotDiverted(root)


if __name__ == "__main__":
    unittest.main()
