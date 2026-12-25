"""Tests for cinnamon_patch_check: the newest package across Packages files, and the patch files of caramos-desktop
and caramos-ota's functions on Mint's files."""

from __future__ import annotations

import gzip
import hashlib
import http.client
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import zlib
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import cinnamon_patch_check
from caramos_ota_update import cinnamon_patches

# 6.6.10 is newer than 6.6.4, but sorts below it as text.
BACKPORT = (
    "Package: cinnamon\n"
    "Version: 6.6.10+zena\n"
    "Filename: pool/backport/c/cinnamon/cinnamon_6.6.10+zena_amd64.deb\n"
    "\n"
    "Package: cinnamon-common\n"
    "Version: 6.6.10+zena\n"
    "Filename: pool/backport/c/cinnamon/cinnamon-common_6.6.10+zena_all.deb\n"
    "SHA256: 00\n"
    "Description: Innovative and comfortable desktop\n"
    " Cinnamon is a modern Linux desktop.\n"
)
MAIN = (
    "Package: cinnamon-common\n"
    "Version: 6.6.4+zena\n"
    "Filename: pool/main/c/cinnamon/cinnamon-common_6.6.4+zena_all.deb\n"
)

PANEL = "usr/share/cinnamon/js/ui/panel.js"
INPUT_METHOD = "usr/share/cinnamon/js/misc/inputMethod.js"
SYSTRAY = "usr/share/cinnamon/applets/systray@cinnamon.org/applet.js"


def require_tools(*tools: str) -> None:
    """Skip the calling test or class when one of the tools is not installed; fail it in CI, where a skip would drop
    the only tests of the signature check or of a whole run (TC-CIN-01) behind a green job."""
    missing = [tool for tool in tools if shutil.which(tool) is None]
    if not missing:
        return
    message = f"not installed: {', '.join(missing)}"
    if os.environ.get("CI"):
        raise AssertionError(f"{message}: these tests of TC-CIN-01 must run in CI")
    raise unittest.SkipTest(message)


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


class LatestTest(unittest.TestCase):
    def test_latest_across_components(self) -> None:
        packages = {"main": MAIN, "upstream": "", "backport": BACKPORT}
        self.assertEqual(
            cinnamon_patch_check.latest(packages, "cinnamon-common"),
            ("6.6.10+zena", "pool/backport/c/cinnamon/cinnamon-common_6.6.10+zena_all.deb"),
        )
        # The same whatever the order of the components.
        self.assertEqual(
            cinnamon_patch_check.latest(dict(reversed(packages.items())), "cinnamon-common")[0], "6.6.10+zena"
        )


class FetchTest(unittest.TestCase):
    @staticmethod
    def response(data: bytes) -> mock.MagicMock:
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = data
        return response

    def test_retries_once_after_a_network_error(self) -> None:
        with (
            mock.patch.object(cinnamon_patch_check.urllib.request, "urlopen") as urlopen,
            mock.patch.object(cinnamon_patch_check.time, "sleep") as sleep,
        ):
            urlopen.side_effect = [urllib.error.URLError("reset"), self.response(b"Packages")]
            self.assertEqual(cinnamon_patch_check._fetch("http://mirror.invalid/Packages.gz"), b"Packages")
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once()

    def test_second_error_is_raised(self) -> None:
        with (
            mock.patch.object(cinnamon_patch_check.urllib.request, "urlopen") as urlopen,
            mock.patch.object(cinnamon_patch_check.time, "sleep"),
        ):
            urlopen.side_effect = [TimeoutError("timed out"), urllib.error.URLError("reset")]
            with self.assertRaises(OSError):
                cinnamon_patch_check._fetch("http://mirror.invalid/Packages.gz")
        self.assertEqual(urlopen.call_count, 2)


DESKTOP = Path(cinnamon_patch_check.__file__).resolve().parents[2] / "packages/caramos-desktop"
MINT = DESKTOP / "tests/data/mint-22.3"
XFCE = DESKTOP / "tests/data/noble-xfce"
# The patches on files of packages that are not Mint's: the plugins of Xfce's panel.
NOT_CHECKED = [f"not checked here: {name}-in-panel" for name in ("docklike", "systray", "whiskermenu")]
CALENDAR = "usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js"
CALENDAR_APPLET = "usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js"
NEMO_ACTION = "usr/share/nemo/actions/change-background.nemo_action"


def _mint_index(folder: Path = MINT) -> list[list[str]]:
    lines = (folder / "index.tsv").read_text(encoding="utf-8").splitlines()
    return [line.split("\t") for line in lines if line and not line.startswith("#")]


# Mint 22.3's versions of the four packages, as tests/data/mint-22.3/index.tsv records them.
VERSIONS = {row[1]: row[2] for row in _mint_index() if row[1] in cinnamon_patch_check.PACKAGES}
# path -> patch name for every patched file of the four packages: twelve, eight of them in caramos-ota's restore().
PATCHED = {row[0].lstrip("/"): row[4] for row in _mint_index() if row[4] != "-" and row[1] in VERSIONS}


def _mint_roots(folder: Path) -> dict[str, Path]:
    """A copy of Mint's files of the four packages, as unpacked packages: package -> root."""

    roots = {}
    for package in cinnamon_patch_check.PACKAGES:
        roots[package] = folder / package
        shutil.copytree(MINT / package, roots[package])
    return roots


def _first_context_line(patch: Path) -> str:
    """The first line the patch expects unchanged (a context line), without its leading space."""

    lines = patch.read_text(encoding="utf-8").splitlines(keepends=True)
    start = next(index for index, line in enumerate(lines) if line.startswith("@@"))
    return next(line[1:] for line in lines[start + 1:] if line.startswith(" ") and line.strip())


def _change_line(root: Path, path: str, line: str) -> None:
    """Mint's next version, as far as the test cares: line, which must be in the file once, gets a word more."""

    file = root / path
    text = file.read_text(encoding="utf-8")
    assert text.count(line) == 1, (path, line)
    file.write_text(text.replace(line, line.rstrip("\n") + " changed\n"), encoding="utf-8")


def _copy_patches(folder: Path) -> Path:
    """A copy of patches/, with the .patches lines of debian/ next to it."""

    patches = folder / "patches"
    shutil.copytree(cinnamon_patch_check.PATCHES, patches)
    for file in (DESKTOP / "debian").glob("*.d/*.patches"):
        _write(folder, file.relative_to(DESKTOP).as_posix(), file.read_text(encoding="utf-8"))
    return patches


class PatchFilesTest(unittest.TestCase):
    """check() on Mint 22.3's own files (packages/caramos-desktop/tests/data/mint-22.3), changed as a new Mint would."""

    def setUp(self) -> None:
        require_tools("patch")
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.roots = _mint_roots(self.temp)

    def check(self, patches: Path | None = None) -> list[str]:
        folder = cinnamon_patch_check.PATCHES if patches is None else patches
        return cinnamon_patch_check.check(self.roots, VERSIONS, cinnamon_patch_check.load_patches(folder))

    def test_load_patches(self) -> None:
        patches = [patch for patch in cinnamon_patch_check.load_patches(cinnamon_patch_check.PATCHES)
                   if patch.owner in cinnamon_patch_check.PACKAGES]
        self.assertEqual({patch.path: patch.name for patch in patches}, PATCHED)
        for patch in patches:
            with self.subTest(path=patch.path):
                # The .1x- forms are not patches to check. Three have one for Mint 27's Cinnamon, which a computer of 1.x
                # meets in the middle of its upgrade.
                series = (["1.6"] if patch.name == "mintreport-look" else
                          ["6.6", "6.8"] if patch.name in ("lunar", "running-dot", "taskbar-room") else ["6.6"])
                self.assertEqual(sorted(patch.files), series)
                for file in patch.files.values():
                    self.assertEqual(file.name, f"{Path(patch.path).name}.patch")

    def test_a_broken_patch_folder_is_refused(self) -> None:
        # A bug of the checkout, never a report about Mint: main() lets it out as a traceback, exit 2.
        cases = {
            "x/6.6/a.patch": "--- a/../etc/a\n+++ b/../etc/a\n",
            "y/6.6/b.patch": "--- a/usr/b\n+++ b/usr/b\n--- a/usr/c\n+++ b/usr/c\n",
            "z/latest/c.patch": "--- a/usr/c\n+++ b/usr/c\n",
        }
        for path, text in cases.items():
            with self.subTest(path=path):
                folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
                _write(folder, path, text)
                with self.assertRaises(ValueError):
                    cinnamon_patch_check.load_patches(folder)

    def test_a_missing_or_empty_patch_folder_is_refused(self) -> None:
        # A check that looked at nothing never says that all is well: each case is a bug of the checkout, exit 2.
        def remove_patches(folder: Path) -> None:
            for file in folder.glob("*.patch"):
                file.unlink()

        cases: dict[str, tuple[Callable[[Path], None], str]] = {
            "patches/ missing": (shutil.rmtree, "patches: no patch file"),
            "patches/ empty": (
                lambda patches: [shutil.rmtree(name) for name in patches.iterdir() if name.is_dir()],
                "patches: no patch file",
            ),
            "a name without a series": (
                lambda patches: shutil.rmtree(patches / "tray-order/6.6"), "tray-order: no series folder"
            ),
            "an empty series": (lambda patches: remove_patches(patches / "taskbar-room/6.6"),
                                "taskbar-room/6.6: no patch file"),
            "a series with only a diff to an older form": (
                lambda patches: (patches / "tray-order/6.6/applet.js.patch").unlink(), "tray-order/6.6: no patch file"
            ),
        }
        for case, (spoil, message) in cases.items():
            with self.subTest(case=case):
                patches = _copy_patches(Path(self.enterContext(tempfile.TemporaryDirectory())))
                spoil(patches)
                with self.assertRaisesRegex(ValueError, re.escape(message)):
                    cinnamon_patch_check.patches_to_check(patches)

    def test_a_function_without_a_patch_is_refused(self) -> None:
        # lunar/ gone: the two calendar files would leave the comparison, and the run would stay green.
        patches = _copy_patches(self.temp)
        shutil.rmtree(patches / "lunar")
        self.assertEqual(len(cinnamon_patch_check.load_patches(patches)), 10 + len(NOT_CHECKED))
        message = f"no patch file for caramos-ota's change of {CALENDAR_APPLET}, {CALENDAR}"
        with self.assertRaisesRegex(ValueError, f"^{re.escape(message)}$"):
            cinnamon_patch_check.patches_to_check(patches)
        with self.assertRaisesRegex(ValueError, re.escape(message)):
            cinnamon_patch_check.check(self.roots, VERSIONS, cinnamon_patch_check.load_patches(patches))

        def fetch(url: str) -> bytes:
            raise AssertionError(f"nothing is downloaded for a broken checkout: {url}")

        with mock.patch.object(cinnamon_patch_check, "PATCHES", patches), self.assertRaisesRegex(ValueError, CALENDAR):
            cinnamon_patch_check.main(["--mirror", MIRROR], fetch=fetch)

    def test_the_owner_is_the_one_of_the_line(self) -> None:
        # Not a guess from the path: a file of Cinnamon's folder that another package ships is not Mint's to check.
        owners = {patch.path: patch.owner for patch in
                  cinnamon_patch_check.load_patches(cinnamon_patch_check.PATCHES)}
        rows = _mint_index() + _mint_index(XFCE)
        self.assertEqual(owners, {row[0].lstrip("/"): row[1] for row in rows if row[4] != "-"})
        patches = _copy_patches(self.temp)
        lines = self.temp / "debian/caramos-settings-cinnamon.d/20-code.patches"
        text = lines.read_text(encoding="utf-8")
        lines.write_text(text.replace("panel.js cinnamon-common", "panel.js another-package"), encoding="utf-8")
        loaded = cinnamon_patch_check.load_patches(patches)
        self.assertEqual(
            cinnamon_patch_check.not_checked(loaded), sorted([*NOT_CHECKED, "not checked here: taskbar-room"])
        )

    def test_a_patch_without_a_line_is_refused(self) -> None:
        patches = _copy_patches(self.temp)
        lines = self.temp / "debian/caramos-settings-cinnamon.d/20-code.patches"
        text = lines.read_text(encoding="utf-8")
        for case, new in (
            ("no line", "".join(line for line in text.splitlines(True) if not line.startswith("taskbar-room "))),
            ("another name", text.replace("taskbar-room /", "tray-order /")),
        ):
            with self.subTest(case):
                lines.write_text(new, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, f"taskbar-room: no .patches line names {re.escape(PANEL)}"):
                    cinnamon_patch_check.patches_to_check(patches)
        lines.write_text("taskbar-room panel.js\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "20-code.patches: <name> <target path> <owner>"):
            cinnamon_patch_check.load_patches(patches)

    def test_file_name_and_target_agree(self) -> None:
        patches = _copy_patches(self.temp)
        patch = patches / "hidden-password/6.6/inputMethod.js.patch"
        patch.write_text(patch.read_text(encoding="utf-8").replace("misc/inputMethod.js", "misc/other.js"),
                         encoding="utf-8")
        message = "inputMethod.js.patch: the patch of usr/share/cinnamon/js/misc/other.js"
        with self.assertRaisesRegex(ValueError, re.escape(message)):
            cinnamon_patch_check.load_patches(patches)

    def test_all_apply_to_mints_files(self) -> None:
        self.assertEqual(len(PATCHED), 12)
        self.assertEqual(self.check(), [])

    def test_a_patched_file_is_refused(self) -> None:
        # As on machines: patch --forward exits 1 on a file that has the patch already, and leaves an empty output.
        patch = cinnamon_patch_check.PATCHES / "taskbar-room/6.6/panel.js.patch"
        patched = cinnamon_patch_check.apply(patch, (self.roots["cinnamon-common"] / PANEL).read_text(encoding="utf-8"))
        self.assertIsNotNone(patched)
        self.assertIsNone(cinnamon_patch_check.apply(patch, patched))
        (self.roots["cinnamon-common"] / PANEL).write_text(patched, encoding="utf-8")
        self.assertEqual(self.check(), [f"taskbar-room: {PANEL}"])  # the function leaves its own result as it is

    def test_a_changed_line_is_reported(self) -> None:
        panel_patch = cinnamon_patch_check.PATCHES / "taskbar-room/6.6/panel.js.patch"
        _change_line(self.roots["cinnamon-common"], PANEL, _first_context_line(panel_patch))
        failures = self.check()
        self.assertIn(f"taskbar-room: {PANEL}", failures)
        self.assertEqual([line for line in failures if not line.startswith("taskbar-room:")], [])

    def test_a_group_is_reported_together(self) -> None:
        calendar_patch = cinnamon_patch_check.PATCHES / "lunar/6.6/calendar.js.patch"
        _change_line(self.roots["cinnamon-common"], CALENDAR, _first_context_line(calendar_patch))
        failures = self.check()
        # applet.js alone still takes its patch, but it calls what the patch of calendar.js adds: both are named.
        self.assertIn(f"lunar: {CALENDAR}", failures)
        self.assertIn(f"lunar: {CALENDAR_APPLET}", failures)
        self.assertEqual([line for line in failures if not line.startswith("lunar:")], [])

    def test_only_the_function_fails(self) -> None:
        # Mint writes the line taskbar-room's function looks for a second time, far from the patch's place: the patch
        # still applies, the function finds two places and changes nothing.
        anchor = "            if (totalCenteredNaturalWidth < allocWidth) {\n"
        with (self.roots["cinnamon-common"] / PANEL).open("a", encoding="utf-8") as panel:
            panel.write(f"function another() {{\n{anchor}            }}\n}}\n")
        self.assertEqual(self.check(), [f"taskbar-room: caramos-ota's change does not apply: {PANEL}"])

    def test_different_bytes_are_reported(self) -> None:
        patches = _copy_patches(self.temp)
        patch = patches / "nemo-menu-spaces/6.6/change-background.nemo_action.patch"
        lines = patch.read_text(encoding="utf-8").splitlines(keepends=True)
        added = next(index for index, line in enumerate(lines) if line.startswith("+") and not line.startswith("+++"))
        lines[added] = lines[added].rstrip("\n") + " more\n"
        patch.write_text("".join(lines), encoding="utf-8")
        self.assertEqual(
            self.check(patches), [f"nemo-menu-spaces: the patch and caramos-ota's change differ: {NEMO_ACTION}"]
        )

    def test_missing_file_is_reported(self) -> None:
        (self.roots["cinnamon-common"] / INPUT_METHOD).unlink()
        self.assertEqual(
            self.check(),
            [
                f"hidden-password: {INPUT_METHOD}",
                f"hidden-password: caramos-ota's change does not apply: {INPUT_METHOD}",
            ],
        )

    def test_mintreport_is_checked(self) -> None:
        # mintreport is no part of restore(): only its patches are checked, and nothing compares them.
        app = "usr/lib/linuxmint/mintreport/app.py"
        _change_line(self.roots["mintreport"], app, "            .logo-box {\n")
        self.assertEqual(self.check(), [])  # a -U0 patch: a changed neighbour does not stop it
        text = (self.roots["mintreport"] / app).read_text(encoding="utf-8")
        ui = "usr/share/linuxmint/mintreport/mintreport.ui"
        # The background of the logo, and the name beside CaramOS's version.
        for old, new in (("#86be43", "#86be44"), ('distribution = "Linux Mint"', 'distribution = "Mint"')):
            with self.subTest(old):
                self.assertEqual(text.count(old), 1)
                (self.roots["mintreport"] / app).write_text(text.replace(old, new), encoding="utf-8")
                # Its two files are one group, as for every name.
                self.assertEqual(self.check(), [f"mintreport-look: {app}", f"mintreport-look: {ui}"])

    def test_symlinked_file_or_parent_is_refused(self) -> None:
        # A path that goes through a symlink of the package may lead out of it: it is never read.
        outside = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = self.roots["cinnamon-common"]
        text = (root / SYSTRAY).read_text(encoding="utf-8")
        parts = SYSTRAY.split("/")
        for depth in range(1, len(parts) + 1):
            link, below = "/".join(parts[:depth]), "/".join(parts[depth:])
            with self.subTest(link=link):
                shutil.rmtree(root)
                shutil.copytree(MINT / "cinnamon-common", root)
                target = outside / str(depth)
                if below:
                    _write(target, below, text)
                else:
                    target.write_text(text, encoding="utf-8")
                if (root / link).is_dir():
                    shutil.rmtree(root / link)
                else:
                    (root / link).unlink()
                (root / link).symlink_to(target)
                self.assertEqual((root / SYSTRAY).read_text(encoding="utf-8"), text)  # the link does lead there
                self.assertIn(f"tray-order: {SYSTRAY}", self.check())

    def test_xfce_patches_are_named_not_checked(self) -> None:
        loaded = cinnamon_patch_check.load_patches(cinnamon_patch_check.PATCHES)
        self.assertEqual(cinnamon_patch_check.not_checked(loaded), NOT_CHECKED)
        self.assertEqual(cinnamon_patch_check.check(self.roots, VERSIONS, loaded), [])


class SeriesTest(unittest.TestCase):
    """B-PATCHCMD's rule: the owner's own major.minor, then the older series, newest first, compared as versions."""

    FILES = {"6.6": Path("6.6/a.patch"), "6.8": Path("6.8/a.patch"), "6.10": Path("6.10/a.patch")}

    def test_newer_series_wins_and_older_is_tried(self) -> None:
        pick, candidates = cinnamon_patch_check.pick, cinnamon_patch_check.candidates
        self.assertEqual(pick(self.FILES, "6.10.1+zena"), self.FILES["6.10"])
        self.assertEqual(pick(self.FILES, "7.0"), self.FILES["6.10"])
        self.assertEqual(pick(self.FILES, "6.9.2"), self.FILES["6.8"])  # 6.10 is newer than Cinnamon 6.9: never tried
        self.assertEqual(pick(self.FILES, "1:6.6.4+zena"), self.FILES["6.6"])  # an epoch is no part of the series
        self.assertIsNone(pick(self.FILES, "6.4.8"))
        self.assertIsNone(pick(self.FILES, "unknown"))
        self.assertEqual(candidates(self.FILES, "7.0"), [self.FILES["6.10"], self.FILES["6.8"], self.FILES["6.6"]])
        self.assertEqual(candidates(self.FILES, "6.8.3"), [self.FILES["6.8"], self.FILES["6.6"]])

    def test_check_tries_the_older_series(self) -> None:
        require_tools("patch")
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        roots, patches = _mint_roots(temp), _copy_patches(temp)
        newer = patches / "taskbar-room/6.10/panel.js.patch"
        newer.parent.mkdir()
        older = (patches / "taskbar-room/6.6/panel.js.patch").read_text(encoding="utf-8")
        context = _first_context_line(patches / "taskbar-room/6.6/panel.js.patch")
        versions = dict(VERSIONS, **{"cinnamon-common": "6.10.1+zena"})

        def problems() -> list[str]:  # without what calls the patched code: these are the files of 6.6
            return cinnamon_patch_check.compare(roots, versions, cinnamon_patch_check.load_patches(patches)).lines

        # A 6.10 patch that does not fit Mint's file: 6.6's is tried next, and fits.
        newer.write_text(older.replace(f" {context}", f" {context.rstrip()} 6.10\n", 1), encoding="utf-8")
        self.assertEqual(problems(), [])
        # A 6.10 patch that fits but gives other bytes wins over 6.6's: the newest that fits is the one used.
        newer.write_text(older.replace("caramosGap = Math.round(8", "caramosGap = Math.round(9"), encoding="utf-8")
        self.assertEqual(problems(), [f"taskbar-room: the patch and caramos-ota's change differ: {PANEL}"])


MINT_27 = DESKTOP / "tests/data/mint-27"
MAIN_JS = "usr/share/cinnamon/js/ui/main.js"


def _fits_and_breaks(patches: Path) -> None:
    """Change the patch of 6.6 so that it fits Cinnamon 6.8: only a blank in a line around it keeps it out. It would ask
    for the variable `vertical`, which 6.8 does not have, and the panel would be empty."""

    patch = patches / "taskbar-room/6.6/panel.js.patch"
    text = patch.read_text(encoding="utf-8")
    assert text.count("leftWidth  = (") == 1
    patch.write_text(text.replace("leftWidth  = (", "leftWidth = ("), encoding="utf-8")


class Mint27Test(unittest.TestCase):
    """The patches of the series resolute on Mint 27's own files, and what calls the patched code (patch_callers.py)."""

    def setUp(self) -> None:
        require_tools("patch")
        self.packages = cinnamon_patch_check.packages_of("adrien")
        self.roots = {name: MINT_27 / name for name in self.packages}
        self.versions = {row[1]: row[2] for row in _mint_index(MINT_27)}
        self.patches = cinnamon_patch_check.load_patches(cinnamon_patch_check.PATCHES, "resolute")
        self.callers = cinnamon_patch_check.callers_to_check(cinnamon_patch_check.PATCHES, self.patches)

    def problems(self, patches=None, callers=None) -> list[str]:
        return cinnamon_patch_check.compare(self.roots, self.versions, patches or self.patches,
                                            callers or self.callers, functions=False, packages=self.packages,
                                            gone=cinnamon_patch_check.GONE_IN_27).lines

    def test_all_apply_and_are_called(self) -> None:
        patched = {row[0].lstrip("/"): row[4] for row in _mint_index(MINT_27)
                   if row[4] != "-" and row[1] in self.packages}
        gone = cinnamon_patch_check.GONE_IN_27
        self.assertEqual({patch.path: patch.name for patch in self.patches
                          if patch.owner in self.packages and patch.name not in gone}, patched)
        self.assertEqual(self.problems(), [])

    def test_every_patched_program_of_mint_is_looked_at(self) -> None:
        """Mint 27's own programs too: without its patch the account form makes accounts without a password."""
        self.assertLessEqual({"mintsysadm", "unfold", "velocitty", "xepub", "superlight"}, set(self.packages))
        not_mints = {patch.owner for patch in self.patches} - set(self.packages)
        self.assertEqual({owner for owner in not_mints if not owner.startswith("xfce4-")},
                         {"libgarcon-common", "mugshot", "pavucontrol", "thunar-volman", "udisks2", "xfdashboard"})   # Ubuntu's
        self.assertEqual(cinnamon_patch_check.packages_of("zena"), cinnamon_patch_check.PACKAGES)

    def test_a_patch_of_a_package_nobody_knows_is_refused(self) -> None:
        """A patch for one more program must not go unchecked, with one line in a log that nobody reads."""
        more = self.patches[0]._replace(name="new-patch", owner="new-program")
        with self.assertRaisesRegex(ValueError, "new-patch: new-program"):
            cinnamon_patch_check.require_known([*self.patches, more], self.packages)

    def test_a_file_that_comes_back(self) -> None:
        """Cinnamon 6.8 has no page for the account details. Should Mint bring one again, its patch counts again."""
        [patch] = [patch for patch in self.patches if patch.name in cinnamon_patch_check.GONE_IN_27]
        with tempfile.TemporaryDirectory() as folder:
            self.roots["cinnamon-common"] = Path(folder, "cinnamon-common")
            shutil.copytree(MINT_27 / "cinnamon-common", self.roots["cinnamon-common"])
            _write(self.roots["cinnamon-common"], patch.path, "another page\n")
            self.assertEqual(self.problems(), [f"shown-password: {patch.path}"])

    def test_the_lock_screen_of_6_8_asks_with_a_password_box(self) -> None:
        """hidden-password-fcitx knows St.PasswordEntry, also while its eye shows the text. Another box needs a look."""
        page = "usr/share/cinnamon/js/ui/screensaver/unlockDialog.js"
        with tempfile.TemporaryDirectory() as folder:
            root = self.roots["cinnamon-common"] = Path(folder, "cinnamon-common")
            shutil.copytree(MINT_27 / "cinnamon-common", root)
            text = (root / page).read_text(encoding="utf-8")
            (root / page).write_text(text.replace("new St.PasswordEntry(", "new St.Entry("), encoding="utf-8")
            self.assertEqual(self.problems(),
                             [f"hidden-password-fcitx: {page}: St.PasswordEntry is wanted, not St.Entry"])

    def test_a_new_mintsysadm_that_the_patch_does_not_fit(self) -> None:
        [patch] = [patch for patch in self.patches if patch.name == "mintsysadm-password"]
        with tempfile.TemporaryDirectory() as folder:
            self.roots["mintsysadm"] = Path(folder, "mintsysadm")
            shutil.copytree(MINT_27 / "mintsysadm", self.roots["mintsysadm"])
            text = (self.roots["mintsysadm"] / patch.path).read_text(encoding="utf-8")
            line = next(line[1:] for line in patch.files["1.1"].read_text(encoding="utf-8").splitlines()
                        if line.startswith("-") and not line.startswith("---") and text.count(line[1:] + "\n") == 1)
            _change_line(self.roots["mintsysadm"], patch.path, line + "\n")
            self.assertEqual(self.problems(), [f"mintsysadm-password: {patch.path}"])

    def test_the_patches_of_noble_do_not_do(self) -> None:
        """Without series/resolute/ System Reports loses the name. The hidden password fits, and does nothing, because
        Cinnamon 6.8 makes another input method for Fcitx: with what was known of 6.6 the check says so."""
        noble = cinnamon_patch_check.load_patches(cinnamon_patch_check.PATCHES, "noble")
        self.assertEqual({line.split(":")[0] for line in self.problems(noble)}, {"mintreport-look"})
        known = [caller for caller in self.callers if caller.since == (6, 6)]
        self.assertIn(f"hidden-password: {MAIN_JS}: InputMethod.InputMethod is wanted, not "
                      "FcitxInputMethod.FcitxInputMethod InputMethod.InputMethod", self.problems(noble, known))

    def test_the_packages_of_1_x_halfway_through_the_upgrade(self) -> None:
        """Mint 27's Cinnamon can be there while our packages are still those of noble: a patch of theirs that goes in has
        to work there. One that does not go in leaves Mint's file, which is no fault."""
        def halfway(patches: Path) -> list[str]:
            return cinnamon_patch_check.halfway(
                self.roots, self.versions, cinnamon_patch_check.load_patches(patches, "noble"), self.callers)

        self.assertEqual(halfway(cinnamon_patch_check.PATCHES), [])
        with tempfile.TemporaryDirectory() as folder:
            patches = _copy_patches(Path(folder))
            for name in ("running-dot", "taskbar-room"):
                shutil.rmtree(patches / name / "6.8")
            self.assertEqual(halfway(patches), [])  # those of 6.6 do not fit: Mint's own files are used
            _fits_and_breaks(patches)
            self.assertEqual(halfway(patches), [f"taskbar-room: {PANEL}: isVertical is wanted, not vertical"])

    def test_a_patch_without_a_caller_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            patches = _copy_patches(Path(folder))
            table = patches / "callers.tsv"
            rows = table.read_text(encoding="utf-8").splitlines(keepends=True)
            table.write_text("".join(row for row in rows if not row.startswith("lunar\t")), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "no row says what calls lunar"):
                cinnamon_patch_check.callers_to_check(patches, self.patches)
            for broken in ("a\tb\n", "a\t6.6\t/x\tno group\tx\n", "a\t6.6\t/x\t(x)\t\n"):
                table.write_text(broken, encoding="utf-8")
                with self.subTest(broken), self.assertRaisesRegex(ValueError, "callers.tsv:1: "):
                    cinnamon_patch_check.patch_callers.load(table)


class FunctionsMatchRestoreTest(unittest.TestCase):
    """FUNCTIONS is written by hand: it must name the migrations restore() runs, in the order it runs them, for the
    files restore() changes."""

    @staticmethod
    def migrations_used(call) -> list[str]:
        used: list[str] = []

        def record(name: str) -> mock.MagicMock:
            used.append(name)
            return mock.MagicMock()

        call(record)
        return list(dict.fromkeys(used))

    def test_functions_cover_restore(self) -> None:
        def run_restore(record) -> None:
            with mock.patch.object(cinnamon_patches, "_migration", side_effect=record):
                cinnamon_patches.restore(mock.MagicMock())

        def run_functions(record) -> None:
            with mock.patch.object(cinnamon_patch_check, "_migration", side_effect=record):
                for function in cinnamon_patch_check.FUNCTIONS.values():
                    function("")

        restored = self.migrations_used(run_restore)
        self.assertEqual(len(restored), 7, restored)
        self.assertEqual(self.migrations_used(run_functions), restored)
        self.assertEqual(set(cinnamon_patch_check.FUNCTIONS), {path.lstrip("/") for path in cinnamon_patches.TARGETS})

    def test_each_file_has_its_own_migration(self) -> None:
        expected = {
            "running-dot": cinnamon_patches.TASKBAR_MIGRATION,
            "wallpaper-collection": cinnamon_patches.WALLPAPER_MIGRATION,
            "lunar": cinnamon_patches.LUNAR_MIGRATION,
            "hidden-password": cinnamon_patches.PASSWORD_MIGRATION,
            "tray-order": cinnamon_patches.TRAY_ORDER_MIGRATION,
            "nemo-menu-spaces": cinnamon_patches.NEMO_SPACES_MIGRATION,
            "taskbar-room": cinnamon_patches.TASKBAR_ROOM_MIGRATION,
        }
        for path, function in cinnamon_patch_check.FUNCTIONS.items():
            with self.subTest(path=path):

                def run_function(record, function=function) -> None:
                    with mock.patch.object(cinnamon_patch_check, "_migration", side_effect=record):
                        function("")

                self.assertEqual(self.migrations_used(run_function), [expected[PATCHED[path]]])


class WholeRunTest(unittest.TestCase):
    """main() on packages built from Mint's files, served by a fake mirror; the signature check is
    ReleaseSignatureTest's."""

    def setUp(self) -> None:
        require_tools("dpkg", "dpkg-deb", "patch")
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.roots = _mint_roots(self.temp / "trees")
        self.versions, self.dist = VERSIONS, "zena"

    def deb(self, package: str) -> bytes:
        tree = self.roots[package]
        control = (
            f"Package: {package}\nVersion: {self.versions[package]}\nArchitecture: all\nMaintainer: x <x@example.org>\n"
            "Description: x\n"
        )
        _write(tree, "DEBIAN/control", control)
        deb = self.temp / f"{package}.deb"
        subprocess.run(["dpkg-deb", "--root-owner-group", "-b", tree, deb], check=True, capture_output=True)
        return deb.read_bytes()

    def run_main(self, patches: Path | None = None) -> tuple[int, list[str]]:
        debs = {name: self.deb(name) for name in cinnamon_patch_check.packages_of(self.dist)}
        index = "\n".join(
            f"Package: {name}\nVersion: {self.versions[name]}\nFilename: pool/{name}.deb\n"
            f"SHA256: {hashlib.sha256(data).hexdigest()}\n"
            for name, data in debs.items()
        )
        packages = {f"{name}/binary-amd64/Packages.gz": gzip.compress(b"") for name in cinnamon_patch_check.COMPONENTS}
        packages["main/binary-amd64/Packages.gz"] = gzip.compress(index.encode())
        files = {f"{MIRROR}/pool/{name}.deb": data for name, data in debs.items()}
        url = f"{MIRROR}/dists/{self.dist}"
        files |= {f"{url}/{path}": data for path, data in packages.items()}
        files |= {f"{url}/Release": _release(packages), f"{url}/Release.gpg": b"signature"}
        out = io.StringIO()
        folder = cinnamon_patch_check.PATCHES if patches is None else patches
        with redirect_stdout(out), redirect_stderr(out), mock.patch.object(cinnamon_patch_check, "PATCHES", folder):
            status = cinnamon_patch_check.main(
                ["--mirror", MIRROR, "--dist", self.dist], fetch=files.__getitem__,
                verify=lambda release, signature, keyring: "FINGERPRINT"
            )
        return status, out.getvalue().splitlines()

    def test_a_good_run(self) -> None:
        versions = ", ".join(f"{name} {VERSIONS[name]}" for name in cinnamon_patch_check.PACKAGES)
        self.assertEqual(
            self.run_main(),
            (
                0,
                [
                    "Release signed by FINGERPRINT",
                    *NOT_CHECKED,
                    f"12 patched files apply to {versions}; 8 equal caramos-ota's changes",
                ],
            ),
        )

    def test_mint_27_with_the_packages_of_both_series(self) -> None:
        self.versions = {row[1]: row[2] for row in _mint_index(MINT_27)}
        self.dist = "adrien"
        shutil.rmtree(self.temp / "trees")
        for package in cinnamon_patch_check.packages_of("adrien"):
            self.roots[package] = self.temp / "trees" / package
            shutil.copytree(MINT_27 / package, self.roots[package])
        patches = _copy_patches(self.temp)
        shutil.copytree(DESKTOP / "series", self.temp / "series", symlinks=True)
        status, lines = self.run_main(patches)
        self.assertEqual(status, 0, lines)
        self.assertRegex(lines[-1], "^35 patched files apply to .*mintsysadm 1.1.4")
        self.assertEqual([line for line in lines if line.startswith("not checked here: ")],
                         sorted([*NOT_CHECKED, *(f"not checked here: vietnamese-{name}" for name in (
                             "garcon", "mugshot", "pavucontrol", "thunar-volman", "udisks", "xfce4-terminal", "xfdashboard"))]))
        shutil.rmtree(patches / "taskbar-room/6.8")
        shutil.copytree(DESKTOP / "patches/taskbar-room/6.8", self.temp / "series/resolute/patches/taskbar-room/6.8")
        _fits_and_breaks(patches)
        status, lines = self.run_main(patches)
        self.assertEqual(status, 1, lines)
        self.assertIn(f"with noble's packages: taskbar-room: {PANEL}: isVertical is wanted, not vertical", lines)

    def test_a_changed_line_exits_1(self) -> None:
        panel_patch = cinnamon_patch_check.PATCHES / "taskbar-room/6.6/panel.js.patch"
        _change_line(self.roots["cinnamon-common"], PANEL, _first_context_line(panel_patch))
        versions = ", ".join(f"{name} {VERSIONS[name]}" for name in cinnamon_patch_check.PACKAGES)
        status, lines = self.run_main()
        self.assertEqual(status, 1, lines)
        self.assertEqual(lines[0], "Release signed by FINGERPRINT")
        self.assertIn(f"taskbar-room: {PANEL}", lines)
        self.assertEqual(
            lines[-1], f"1 of 12 patched files do not apply to {versions}; 7 of 8 equal caramos-ota's changes"
        )

    def test_each_kind_of_line_exits_1(self) -> None:
        cases = {
            "function": f"taskbar-room: caramos-ota's change does not apply: {PANEL}",
            "differ": f"nemo-menu-spaces: the patch and caramos-ota's change differ: {NEMO_ACTION}",
        }
        for kind, expected in cases.items():
            with self.subTest(kind=kind):
                shutil.rmtree(self.temp)
                self.temp.mkdir()
                self.roots = _mint_roots(self.temp / "trees")
                patches = _copy_patches(self.temp)
                if kind == "function":
                    with (self.roots["cinnamon-common"] / PANEL).open("a", encoding="utf-8") as panel:
                        panel.write("            if (totalCenteredNaturalWidth < allocWidth) {\n")
                else:
                    patch = patches / "nemo-menu-spaces/6.6/change-background.nemo_action.patch"
                    text = patch.read_text(encoding="utf-8")
                    plus = next(
                        line for line in text.splitlines() if line.startswith("+") and not line.startswith("+++")
                    )
                    patch.write_text(text.replace(plus, plus + " more"), encoding="utf-8")
                status, lines = self.run_main(patches)
                self.assertEqual(status, 1, lines)
                self.assertEqual(lines[1:-1], [*NOT_CHECKED, expected])
                self.assertRegex(lines[-1], r"^0 of 12 patched files do not apply to .*; 7 of 8 equal caramos-ota's")

    def test_a_mirror_that_is_down_exits_2_without_an_issue(self) -> None:
        # The workflow opens an issue only for exit 1; exit 2 turns the run red.
        def fetch(url: str) -> bytes:
            raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))

        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            status = cinnamon_patch_check.main(["--mirror", MIRROR], fetch=fetch)
        self.assertEqual(status, 2, out.getvalue())
        self.assertEqual(out.getvalue().splitlines(), ["error: <urlopen error [Errno 111] Connection refused>"])


class ScriptTest(unittest.TestCase):
    """The file run as the daily workflow runs it, from the checkout: plain python3 with PYTHONPATH, as today, or
    python3 -I, which ignores PYTHONPATH and does not put the script's folder on sys.path."""

    SCRIPT = Path(cinnamon_patch_check.__file__).resolve()

    def run_script(self, *python: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        # A mirror that does not answer: nothing listens on port 9 of this machine (the discard port).
        return subprocess.run(
            [sys.executable, *python, str(self.SCRIPT), "--mirror", "http://127.0.0.1:9"],
            capture_output=True, text=True, check=False, cwd=self.SCRIPT.parents[2],
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), **env},
        )

    def test_a_mirror_that_is_down_exits_2(self) -> None:
        runs = {
            "today": ((), {"PYTHONPATH": "packages/caramos-ota/usr/lib/python3/dist-packages"}),
            "isolated": (("-I",), {}),
        }
        for name, (python, env) in runs.items():
            with self.subTest(run=name):
                result = self.run_script(*python, env=env)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertRegex(result.stderr, r"^error: <urlopen error \[Errno 111\] Connection refused>\n$")

    def test_isolated_run_uses_the_checkouts_caramos_ota(self) -> None:
        code = (
            "import runpy, sys; sys.argv = [sys.argv[1], '--help']; "
            "runpy.run_path(sys.argv[0], run_name='__main__')"
        )
        probe = (
            "import sys, atexit; atexit.register(lambda: print(sys.modules['caramos_ota_update'].__file__))"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-c", f"{probe}; {code}", str(self.SCRIPT)],
            capture_output=True, text=True, check=False, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = self.SCRIPT.parents[2] / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update"
        self.assertEqual(Path(result.stdout.splitlines()[-1]).parent, expected)


def _gpg(home: Path, *args: str, data: bytes | None = None) -> bytes:
    env = dict(os.environ, GNUPGHOME=str(home))
    return subprocess.run(
        ["gpg", "--batch", "--quiet", *args], input=data, env=env, check=True, capture_output=True
    ).stdout


def _release(files: dict[str, bytes]) -> bytes:
    """A Release file of Mint's layout whose SHA256 field lists files (path -> content)."""

    lines = ["Origin: linuxmint", "Suite: zena", "Codename: zena", "MD5Sum:"]
    lines += [f" {hashlib.md5(data).hexdigest()} {len(data)} {path}" for path, data in files.items()]
    lines.append("SHA256:")
    lines += [f" {hashlib.sha256(data).hexdigest()} {len(data)} {path}" for path, data in files.items()]
    return ("\n".join(lines) + "\n").encode()


MIRROR = "http://mirror.invalid"
DIST_URL = f"{MIRROR}/dists/zena"
PACKAGES_GZ = {
    component: gzip.compress(f"Package: {component}-only\nVersion: 1\n".encode())
    for component in cinnamon_patch_check.COMPONENTS
}


def _run_main(fetch, keyring: Path) -> tuple[int, str]:
    """main() against a fake mirror: (exit status, stdout and stderr)."""

    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        status = cinnamon_patch_check.main(["--mirror", MIRROR], fetch=fetch, keyring=keyring)
    return status, out.getvalue()


class RequireToolsTest(unittest.TestCase):
    """The signature tests skip without gpg on a workstation, and fail in CI instead."""

    def test_skip_on_a_workstation(self) -> None:
        with mock.patch.object(shutil, "which", return_value=None), mock.patch.dict(os.environ):
            os.environ.pop("CI", None)
            with self.assertRaisesRegex(unittest.SkipTest, "not installed: gpg, gpgv"):
                require_tools("gpg", "gpgv")

    def test_fail_in_ci(self) -> None:
        with mock.patch.object(shutil, "which", return_value=None), mock.patch.dict(os.environ, {"CI": "true"}):
            with self.assertRaisesRegex(AssertionError, "not installed: gpg-agent"):
                require_tools("gpg-agent")

    def test_nothing_missing(self) -> None:
        with mock.patch.object(shutil, "which", return_value="/usr/bin/gpg"), mock.patch.dict(os.environ, {"CI": "1"}):
            require_tools("gpg")


class ReleaseSignatureTest(unittest.TestCase):
    """Release is checked with gpgv against a keyring, then each Packages.gz against Release's SHA256 field."""

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("gpg", "gpgv", "gpg-agent")
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.homes: dict[str, Path] = {}
        cls.key_ids: dict[str, str] = {}
        cls.keyrings: dict[str, Path] = {}
        # "expired" lives in 2020: made and signing with gpg's faked clock, a key valid for one day.
        cls.faked = {"expired": ["--faked-system-time", "20200101T000000"]}
        for name in ("mint", "other", "revoked", "expired"):
            home = root / name
            home.mkdir(mode=0o700)
            user = f"{name} <{name}@example.org>"
            expiry = "1d" if name == "expired" else "never"
            faked = cls.faked.get(name, [])
            _gpg(home, *faked, "--passphrase", "", "--quick-gen-key", user, "ed25519", "sign", expiry)
            cls.homes[name] = home
            colons = _gpg(home, "--with-colons", "--list-keys").decode().splitlines()
            cls.key_ids[name] = [line for line in colons if line.startswith("fpr:")][0].split(":")[9]
        cls.keyring = root / "mint.gpg"
        cls.keyring.write_bytes(_gpg(cls.homes["mint"], "--export"))
        cls.signatures = {name: cls.sign_as(name, b"Release") for name in ("revoked", "expired")}
        # Revoke "revoked" after it signed, with the certificate gpg wrote for it ("-----BEGIN" behind a ":").
        certificate = cls.homes["revoked"] / "openpgp-revocs.d" / f"{cls.key_ids['revoked']}.rev"
        _gpg(cls.homes["revoked"], "--import", data=certificate.read_bytes().replace(b":-----BEGIN", b"-----BEGIN"))
        for name in ("revoked", "expired"):
            cls.keyrings[name] = root / f"{name}.gpg"
            cls.keyrings[name].write_bytes(_gpg(cls.homes[name], "--export"))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    @classmethod
    def sign_as(cls, signer: str, data: bytes) -> bytes:
        faked = cls.faked.get(signer, [])
        return _gpg(cls.homes[signer], *faked, "--armor", "--detach-sign", "--output", "-", data=data)

    def sign(self, data: bytes, signer: str = "mint") -> bytes:
        return self.sign_as(signer, data)

    def serve(self, release: bytes, signature: bytes, packages: dict[str, bytes] | None = None):
        files = {f"{DIST_URL}/Release": release, f"{DIST_URL}/Release.gpg": signature}
        for component, data in (PACKAGES_GZ if packages is None else packages).items():
            files[f"{DIST_URL}/{component}/binary-amd64/Packages.gz"] = data
        self.fetched: list[str] = []

        def fetch(url: str) -> bytes:
            self.fetched.append(url)
            return files[url]

        return fetch

    def run_main(self, fetch) -> tuple[int, str]:
        return _run_main(fetch, self.keyring)

    def good_release(self) -> bytes:
        return _release({f"{component}/binary-amd64/Packages.gz": data for component, data in PACKAGES_GZ.items()})

    def test_good_signature_gives_hashes(self) -> None:
        release = self.good_release()
        signer, hashes = cinnamon_patch_check.release_hashes(release, self.sign(release), self.keyring)
        self.assertEqual(signer, self.key_ids["mint"])
        data = PACKAGES_GZ["main"]
        self.assertEqual(hashes["main/binary-amd64/Packages.gz"], (hashlib.sha256(data).hexdigest(), len(data)))
        self.assertEqual(len(hashes), len(PACKAGES_GZ))

    def test_matching_packages_are_read(self) -> None:
        release = self.good_release()
        signer, texts = cinnamon_patch_check._packages_files(
            MIRROR, "zena", self.serve(release, self.sign(release)), keyring=self.keyring
        )
        self.assertEqual(signer, self.key_ids["mint"])
        self.assertEqual(texts["main"], "Package: main-only\nVersion: 1\n")
        self.assertEqual(self.fetched.count(f"{DIST_URL}/Release"), 1)

    def test_bad_signature_exits_2(self) -> None:
        release = self.good_release()
        status, output = self.run_main(self.serve(release, self.sign(release, signer="other")))
        self.assertEqual(status, 2, output)
        self.assertIn(f"Release: bad signature (signer {self.key_ids['other'][-16:]}: ERRSIG, NO_PUBKEY)", output)
        self.assertFalse([url for url in self.fetched if url.endswith("Packages.gz")])

    def test_tampered_release_exits_2(self) -> None:
        release = self.good_release()
        signature = self.sign(release)
        status, output = self.run_main(self.serve(release.replace(b"zena", b"zenb"), signature))
        self.assertEqual(status, 2, output)
        self.assertIn(f"Release: bad signature (signer {self.key_ids['mint'][-16:]}: BADSIG)", output)

    def test_revoked_key_exits_2(self) -> None:
        # gpgv says VALIDSIG and exits 0 for this signature; REVKEYSIG is what refuses it.
        refused = rf"^Release: bad signature \(signer {self.key_ids['revoked'][-16:]}: REVKEYSIG\)$"
        with self.assertRaisesRegex(cinnamon_patch_check.ReleaseError, refused):
            cinnamon_patch_check.gpgv(b"Release", self.signatures["revoked"], self.keyrings["revoked"])
        files = {f"{DIST_URL}/Release": b"Release", f"{DIST_URL}/Release.gpg": self.signatures["revoked"]}
        status, output = _run_main(files.__getitem__, self.keyrings["revoked"])
        self.assertEqual(status, 2, output)
        self.assertIn("REVKEYSIG", output)

    def test_expired_key_exits_2(self) -> None:
        refused = rf"^Release: bad signature \(signer {self.key_ids['expired'][-16:]}: EXPKEYSIG\)$"
        with self.assertRaisesRegex(cinnamon_patch_check.ReleaseError, refused):
            cinnamon_patch_check.gpgv(b"Release", self.signatures["expired"], self.keyrings["expired"])
        files = {f"{DIST_URL}/Release": b"Release", f"{DIST_URL}/Release.gpg": self.signatures["expired"]}
        status, output = _run_main(files.__getitem__, self.keyrings["expired"])
        self.assertEqual(status, 2, output)
        self.assertIn("EXPKEYSIG", output)

    def test_unsigned_exits_2(self) -> None:
        status, output = self.run_main(self.serve(self.good_release(), b""))
        self.assertEqual(status, 2, output)
        self.assertIn("Release: no signature", output)

    def test_hash_mismatch_exits_2(self) -> None:
        release = self.good_release()
        packages = dict(PACKAGES_GZ, backport=gzip.compress(b"Package: cinnamon-common\nVersion: 99\n"))
        status, output = self.run_main(self.serve(release, self.sign(release), packages))
        self.assertEqual(status, 2, output)
        self.assertIn("backport/binary-amd64/Packages.gz", output)
        self.assertIn("not the one in Release", output)

    def test_packages_missing_from_release_exits_2(self) -> None:
        release = _release({"main/binary-amd64/Packages.gz": PACKAGES_GZ["main"]})
        status, output = self.run_main(self.serve(release, self.sign(release)))
        self.assertEqual(status, 2, output)
        self.assertIn("upstream/binary-amd64/Packages.gz: not in Release", output)


class CommittedKeyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("gpg")

    def test_committed_key_fingerprint(self) -> None:
        readme = (Path(cinnamon_patch_check.__file__).parent / "keys/README.md").read_text(encoding="utf-8")
        written = re.findall(r"^Fingerprint of the committed key: `([0-9A-F]{40})`$", readme, re.MULTILINE)
        self.assertEqual(len(written), 1, "keys/README.md names the committed key's fingerprint once")
        with tempfile.TemporaryDirectory() as home:
            os.chmod(home, 0o700)
            colons = _gpg(Path(home), "--with-colons", "--show-keys", str(cinnamon_patch_check.MINT_KEYRING)).decode()
        lines = colons.splitlines()
        self.assertEqual([line.split(":")[4] for line in lines if line.startswith("pub:")], [written[0][-16:]])
        primary = lines[[line.startswith("pub:") for line in lines].index(True) + 1]
        self.assertEqual(primary.split(":")[9], written[0])



class BrokenDownloadTest(unittest.TestCase):
    """A connection closed early or a truncated gzip stream is a failed download: exit 2, never 1."""

    def test_broken_download_exits_2(self) -> None:
        for error in (EOFError(), zlib.error("bad data"), http.client.IncompleteRead(b"par", 10)):
            with self.subTest(error=type(error).__name__):

                def fetch(url: str, error=error) -> bytes:
                    raise error

                status, output = _run_main(fetch, Path("/nonexistent/keyring.gpg"))
                self.assertEqual(status, 2, output)
                self.assertRegex(output, r"^error: \S", "the error line says what broke")

    def test_retries_broken_download(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"Release"
        with (
            mock.patch.object(cinnamon_patch_check.urllib.request, "urlopen") as urlopen,
            mock.patch.object(cinnamon_patch_check.time, "sleep"),
        ):
            urlopen.side_effect = [http.client.IncompleteRead(b"Rel", 4), response]
            self.assertEqual(cinnamon_patch_check._fetch(f"{DIST_URL}/Release"), b"Release")
        self.assertEqual(urlopen.call_count, 2)


# Runs argv[1] as a script with argv[2:] in front of sys.path. With -I and -S the interpreter has nothing else to
# import from but the standard library: no environment, no user site, and not the host's dist-packages, where a CaramOS
# or a developer's machine has a caramos_ota_update of its own.
RUN_ISOLATED = """
import runpy, sys
script, sys.path[:0] = sys.argv[1], sys.argv[2:]
sys.argv = [script]
runpy.run_path(script, run_name="__main__")
"""


class CrashTest(unittest.TestCase):
    """Run as the daily workflow runs it, anything unexpected exits 2 (a red run, no issue), never 1 (an issue)."""

    def run_copy(
        self, mint_archive_text: str, modules: Path, patches: bool = True
    ) -> subprocess.CompletedProcess[str]:
        """Run a copy of cinnamon_patch_check.py next to mint_archive_text, with caramos_ota_update from modules, in a
        checkout of its own that has a copy of the patches, or none."""

        checkout = Path(tempfile.mkdtemp(prefix="cinnamon-patch-check-crash-"))
        self.addCleanup(shutil.rmtree, checkout, True)
        temp = checkout / "tools/qa"
        temp.mkdir(parents=True)
        if patches:
            _copy_patches(checkout / "packages/caramos-desktop")
        (temp / "cinnamon_patch_check.py").write_bytes(Path(cinnamon_patch_check.__file__).read_bytes())
        (temp / "patch_callers.py").write_bytes(Path(cinnamon_patch_check.patch_callers.__file__).read_bytes())
        (temp / "mint_archive.py").write_text(mint_archive_text, encoding="utf-8")
        script = str(temp / "cinnamon_patch_check.py")
        return subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", RUN_ISOLATED, script, str(temp), str(modules)],
            capture_output=True, text=True, check=False, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )

    def test_the_copy_never_uses_the_hosts_caramos_ota(self) -> None:
        real = Path(cinnamon_patch_check.mint_archive.__file__).read_text(encoding="utf-8")
        result = self.run_copy(real, Path("/nonexistent"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("No module named 'caramos_ota_update'", result.stderr)

    def test_crash_in_main_exits_2(self) -> None:
        real = Path(cinnamon_patch_check.mint_archive.__file__).read_text(encoding="utf-8")
        crashing = real + "\n\ndef fetch(url, user_agent):\n    raise RuntimeError('a bug in fetch')\n"
        result = self.run_copy(crashing, Path(cinnamon_patches.__file__).resolve().parents[1])
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("RuntimeError: a bug in fetch", result.stderr)

    def test_a_missing_patch_folder_exits_2(self) -> None:
        # Before anything is downloaded: fetch would fail the run differently.
        real = Path(cinnamon_patch_check.mint_archive.__file__).read_text(encoding="utf-8")
        crashing = real + "\n\ndef fetch(url, user_agent):\n    raise RuntimeError('a bug in fetch')\n"
        result = self.run_copy(crashing, Path(cinnamon_patches.__file__).resolve().parents[1], patches=False)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertRegex(result.stderr, r"ValueError: \S*/packages/caramos-desktop/patches: no patch file\n$")
        self.assertNotIn("a bug in fetch", result.stderr)

    def test_crash_at_import_exits_2(self) -> None:
        # A caramos_ota_update whose cinnamon_patches fails to import, as a refactor in 2d could make it.
        stub = Path(tempfile.mkdtemp(prefix="cinnamon-patch-check-stub-"))
        self.addCleanup(shutil.rmtree, stub, True)
        (stub / "caramos_ota_update").mkdir()
        (stub / "caramos_ota_update/__init__.py").write_text("", encoding="utf-8")
        (stub / "caramos_ota_update/cinnamon_patches.py").write_text(
            "raise RuntimeError('a bug in cinnamon_patches')\n", encoding="utf-8"
        )
        real = Path(cinnamon_patch_check.mint_archive.__file__).read_text(encoding="utf-8")
        result = self.run_copy(real, stub)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("RuntimeError: a bug in cinnamon_patches", result.stderr)


if __name__ == "__main__":
    unittest.main()
