"""CaramOS's logo and name in System Reports, on both editions (TC-MS-08, 09): the real caramos-settings-common on the
files of Mint 22.3's mintreport (tests/data/mint-22.3), on a new system and on a machine of 1.x.

What a cut or a failed call leaves is tested in test_patches.py, on small packages with the same library.
"""

from __future__ import annotations

import hashlib
import itertools
import os
import re
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fakepkg import SERIES, make_deb
from harness import UNATTENDED, FakeRoot, debs, ota_deb, require_strace
from realfiles import FORMS, PRISTINE, PRISTINE_27, apply_patch, form_bytes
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
VERSION_FILE = "/etc/linuxmint/info"
# The statements of app.py that make the row "Operating System" of the first page, in the middle of a long method.
SYSTEM_ROW = re.compile(
    r'^ +with open\("/etc/linuxmint/info"\) as f:\n.*?^ +infos\.append\(\(_\("Operating System"\), .*?\n', re.M | re.S
)
# Those of the row "Desktop Environment".
DESKTOP_ROW = re.compile(r'^ +desktop = os\.getenv\("XDG_CURRENT_DESKTOP"\)\n.*?^ +infos\.append\(\(_\("Desktop Environment"\), .*?\n',
                         re.M | re.S)
# caramos-ota writes that file with CaramOS's version in the place of Mint's.
WRITE_VERSION = """\
import sys
sys.path.insert(0, sys.argv[1])
from caramos_ota_update.version_metadata import linuxmint_info_content
sys.stdout.write(linuxmint_info_content(sys.argv[2], sys.argv[3]))
"""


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


def give_version(root: FakeRoot, version: str, edition: str) -> None:
    """The computer is this version of CaramOS, as caramos-ota's own function writes it."""
    ota = str(root.base / "usr/lib/python3/dist-packages")
    text = subprocess.run([sys.executable, "-I", "-B", "-c", WRITE_VERSION, ota, version, edition],
                          capture_output=True, text=True, check=True).stdout
    root.write(VERSION_FILE, text)


def operating_system(root: FakeRoot) -> str:
    """What the first page of System Reports says after "Operating System": the installed app.py's own statements."""
    [statements] = SYSTEM_ROW.findall(root.read(APP))
    rows: list[tuple[str, str]] = []
    here = {
        "_": lambda text: text,
        "infos": rows,
        "open": lambda path: (root.base / path.lstrip("/")).open(encoding="utf-8"),
        "os": SimpleNamespace(path=SimpleNamespace(exists=lambda path: (root.base / path.lstrip("/")).exists())),
        "platform": SimpleNamespace(machine=lambda: "x86_64"),
    }
    exec(compile(textwrap.dedent(statements), APP, "exec"), here)  # Mint's file of tests/data, with our patch
    [(title, value)] = rows
    assert title == "Operating System", title
    return value


class DesktopRowTests(unittest.TestCase):
    def test_the_desktops_version_without_the_sessions_word(self) -> None:
        """Only what Cinnamon itself starts has CINNAMON_VERSION: from the tray's icon the page said "Cinnamon None"."""
        [mint_27] = [item for item in PRISTINE_27 if item.path == APP]
        for mint, app in (("22.3", patched(APP)), ("27", apply_patch(mint_27.patch_file, mint_27.file.read_bytes()))):
            [statements] = DESKTOP_ROW.findall(app.decode("utf-8"))
            self.assertIn("import subprocess\n", app.decode("utf-8"))
            for told, desktop, shown in (("6.6.4", "X-Cinnamon", "Cinnamon 6.6.4"), (None, "X-Cinnamon", "Cinnamon 6.6.3"),
                                         (None, "XFCE", "XFCE")):
                with self.subTest(mint=mint, told=told, desktop=desktop):
                    rows: list[tuple[str, str]] = []
                    session = {"XDG_CURRENT_DESKTOP": desktop, "CINNAMON_VERSION": told}
                    asked = mock.Mock(return_value="Cinnamon 6.6.3")
                    exec(compile(textwrap.dedent(statements), APP, "exec"),
                         {"_": lambda text: text, "infos": rows, "os": SimpleNamespace(getenv=session.get),
                          "subprocess": SimpleNamespace(getoutput=asked)})
                    self.assertEqual([("Desktop Environment", shown)], rows)
                    self.assertEqual([mock.call("cinnamon --version")] * (shown == "Cinnamon 6.6.3"), asked.mock_calls)


@unittest.skipIf(SERIES == "resolute", "its package has another patch, for Mint 27's mintreport: test_mint_27.py")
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

    def test_operating_system_is_caramos(self) -> None:
        # The number is CaramOS's: Mint's name beside it would name a Mint release that does not exist.
        for edition in EDITIONS:
            with self.subTest(edition):
                root = self.computer(edition, self.mintreport())
                give_version(root, "1.7.0", edition)
                self.assertEqual(operating_system(root), f"Linux Mint 1.7.0 - {edition} 64-bit")
                self.install(root, self.common)
                self.assertEqual(operating_system(root), f"CaramOS 1.7.0 - {edition} 64-bit")

    def test_1x_other_text_edits_go(self) -> None:
        # v1_0_2 wrote "CaramOS" for "Linux Mint" wherever a file had it, in a comment too: only the name beside the
        # version stays. Every ISO since 1.0.10 has the first pair of files, and no later release of 1.x changed them; a
        # computer installed from the ISO of 1.0.1 has the second, with mintreport's own window file.
        forms = {form.sha256[:8]: form for form in FORMS if form.path == APP}
        windows = {"d0557a7f": patched(UI), "0a4f3e76": CONTENTS[UI]}
        self.assertEqual(set(forms), set(windows))
        for (name, form), edition in itertools.product(forms.items(), EDITIONS):
            with self.subTest(edition, form=name):
                root = self.computer(edition, self.mintreport())
                root.write(APP, form_bytes(form), MODES[APP])
                root.write(UI, windows[name])
                self.assertIn("# Add info about the CaramOS release\n", root.read(APP))
                output = self.install(root, self.common)
                self.assertEqual([line for line in output.splitlines() if "patch: " in line], [APPLIED])
                self.assertLook(root)
                self.assertEqual([line.strip() for line in root.read(APP).splitlines() if "CaramOS" in line],
                                 ['distribution = "CaramOS"'])
                self.assertIn("# Add info about the Linux Mint release\n", root.read(APP))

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
        # A new background of Mint's: CaramOS's logo never stands on it, nor Mint's logo on CaramOS's grey. The same
        # when Mint writes the line of the name another way.
        for old, changed in ((b"#86be43", b"#86be44"), (b'distribution = "Linux Mint"', b'distribution = "Mint"')):
            with self.subTest(old):
                root = self.computer("Cinnamon", self.mintreport())
                self.install(root, self.common)
                new = CONTENTS | {APP: CONTENTS[APP].replace(old, changed)}
                self.assertNotEqual(new, CONTENTS)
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
