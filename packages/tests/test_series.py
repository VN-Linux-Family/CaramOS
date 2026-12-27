"""The numbers of a package that is built for noble and for resolute (packages/README.md, "Hai series").

A wrong one is not seen before computers are upgraded: a build that sorts too low never arrives, one that sorts too high
keeps the next one away. dpkg itself compares here, and make says the numbers.

    python3 -B -m unittest discover -s packages/tests
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[1]
TOP = PACKAGES.parent
sys.path.insert(0, str(TOP / "tools/release"))
import ppa  # noqa: E402
import series_list  # noqa: E402

tool = series_list.tool
# Our own sources: one changelog for both series.
OWN = ("caramos-artwork", "caramos-business", "caramos-gtk-trim", "caramos-ky-so", "fastfetch",
       "printer-driver-captdriver", "veyon/4.11", "xfce4-caramos-plugin")
# Ubuntu's or Mint's source with patches: what noble and resolute (Mint 27) have themselves, and the security update of
# resolute that would come next.
REBUILT = {
    "fcitx5": ("5.1.7-1build3", "5.1.19-1", "5.1.19-1ubuntu0.1"),
    "opensc": ("0.25.0~rc1-1ubuntu0.2", "0.27.0~rc1-1", "0.27.0~rc1-1ubuntu0.1"),
    "xfce4-docklike-plugin": (None, "0.5.1-2", "0.5.1-2ubuntu0.1"),
    "xfce4-panel": ("4.18.4-1ubuntu0.1", "4.20.7-1", "4.20.7-1ubuntu0.1"),
    "xfdesktop4": ("4.18.1-1build3", "4.20.1-1ubuntu3+mint27", "4.20.1-1ubuntu3.1"),
}
# Ubuntu's source with a patch, for resolute alone: what resolute has itself, and its security update that would come next.
PATCHED_FOR_RESOLUTE = {
    "xfce4-settings": ("4.20.1-1ubuntu2", "4.20.1-1ubuntu2.1"),
    "xfce4-taskmanager": ("1.5.8-1build1", "1.5.8-1build2"),
}

# What a computer of 1.x has before it goes to 2.0: the main PPA on 24 December 2026, then 1.7.0.1's list
# (ppa_packages.json), then what 1.7.0.4 leaves; 1.7.0.2 and 1.7.0.3 change no number here. A higher number for noble comes in here.
LEFT_BY_1X = {
    "caramos-artwork": ("0.2", "0.2.1"),
    "caramos-business": ("0.4.3", "0.4.4", "0.4.5", "0.4.6"),
    "caramos-gtk-trim": ("1.0.0",),
    "caramos-ky-so": ("0.1.1", "0.1.2"),
    "fastfetch": ("2.71.0-0caramos1", "2.71.0-0caramos2"),
    "fcitx5": ("5.1.7-1build3+caramos2",),
    "opensc": ("0.25.0~rc1-1ubuntu0.2+caramos1",),
    "printer-driver-captdriver": ("0.2.1~git20260813.f2d2da8-0caramos1",),
    "veyon": ("4.11.7+repack1-0caramos1", "4.11.7+repack1-0caramos3"),
    "xfce4-caramos-plugin": ("2.22.0", "2.23.0", "2.23.1", "2.24.0", "2.24.1", "2.25.0"),
    "xfce4-docklike-plugin": ("0.4.2-0caramos3",),
    "xfce4-panel": ("4.18.4-1ubuntu0.1+caramos1", "4.18.4-1ubuntu0.1+caramos2"),
    "xfdesktop4": ("4.18.1-1build3+caramos1", "4.18.1-1build3+caramos2", "4.18.1-1build3+caramos3"),
}

# Debian's source built again for resolute alone, because resolute's own does not build for Linux 7.3: what resolute has
# itself, and Debian's version the build is made of.
RESOLUTE_ONLY = {
    "broadcom-sta": ("6.30.223.271-29ubuntu1", "6.30.223.271-33"),
    "evdi": ("1.14.15+dfsg-0ubuntu1", "1.15.1+dfsg-1"),
}


def make(folder: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    environment = {name: value for name, value in os.environ.items()
                   if name not in ("MAKEFLAGS", "MAKELEVEL", "SERIES")}
    return subprocess.run(["make", "-s", "--no-print-directory", "-C", str(PACKAGES / folder), *arguments],
                          capture_output=True, text=True, env=environment, check=False)


@unittest.skipUnless(shutil.which("make") and shutil.which("dpkg-parsechangelog"), "make or dpkg-dev is not installed")
class Numbers(unittest.TestCase):
    def version(self, folder: str, *arguments: str) -> str:
        result = make(folder, "print-version", *arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.split()[1]

    def assert_rising(self, *versions: str) -> None:
        for low, high in zip(versions, versions[1:]):
            status = subprocess.run(["dpkg", "--compare-versions", low, "lt", high], check=False).returncode
            self.assertEqual(status, 0, f"{low} is not lower than {high}")

    def test_our_own_sources(self):
        for folder in OWN:
            with self.subTest(folder):
                noble = self.version(folder)
                self.assertNotIn("+26.04", noble)
                resolute = self.version(folder, "SERIES=resolute")
                again = self.version(folder, "SERIES=resolute", "SERIES_BUILD=2")
                self.assertEqual(resolute, noble + "+26.04.1")
                # The next number of a changelog is one higher in its last place.
                head = noble.rstrip("0123456789")
                self.assert_rising(noble, resolute, again, f"{head}{int(noble[len(head):]) + 1}")

    def test_the_sources_of_ubuntu_with_patches(self):
        for folder, (noble_ubuntu, resolute_ubuntu, security) in REBUILT.items():
            with self.subTest(folder):
                noble, resolute = self.version(folder), self.version(folder, "SERIES=resolute")
                if noble_ubuntu:
                    self.assert_rising(noble_ubuntu, noble)
                self.assert_rising(noble, resolute_ubuntu, resolute, security)
                # A rebuild by Ubuntu without any change does not take our patches away.
                if "ubuntu" not in resolute_ubuntu:
                    self.assert_rising(resolute_ubuntu, resolute_ubuntu + "build1", resolute)

    def test_a_patch_of_noble_has_its_twin(self):
        """1.7.0 gave docklike a second patch (apps with pkexec) and Mint 27's build did not have it: the two lists of
        patches lie in two files, and nothing else compares them."""

        # Xfce cured the tray icons itself in 4.20.4, so resolute's panel has the other patch alone.
        cured = {"caramos-tray-icons-in-their-place.patch"}
        for folder in ("xfce4-docklike-plugin", "xfce4-panel", "xfdesktop4"):
            noble = (PACKAGES / folder / "debian/patches/series").read_text(encoding="utf-8").split()
            recipe = (PACKAGES / folder / "series/resolute/recipe.mk").read_text(encoding="utf-8")
            for patch in (name for name in noble if name.startswith("caramos-") and name not in cured):
                with self.subTest(folder, patch=patch):
                    self.assertIn(f"/{patch}", recipe)
                    self.assertTrue((PACKAGES / folder / "series/resolute/patches" / patch).is_file())

    def test_debian_sources_for_resolute_alone(self):
        """Above resolute's own and an Ubuntu sync of Debian's (build1), below an Ubuntu change of it (ubuntu0.1,
        ubuntu1) and Debian's next revision: with "+caramos1" an Ubuntu change would never arrive."""

        for folder, (resolute_ubuntu, debian) in RESOLUTE_ONLY.items():
            with self.subTest(folder):
                ours = self.version(folder)
                self.assertEqual(ours, self.version(folder, "SERIES=resolute"))
                self.assertEqual(ours, f"{debian}caramos1")
                head, revision = debian.rsplit("-", 1)
                self.assert_rising(resolute_ubuntu, debian, f"{debian}build1", ours, f"{debian}ubuntu0.1",
                                   f"{debian}ubuntu1", f"{head}-{int(revision) + 1}")
                self.assertIn("is not built for noble", make(folder, "print-version", "SERIES=noble").stderr)

    def test_ubuntu_s_source_with_a_patch_for_resolute_alone(self):
        rows = {row.source: row.version for row in series_list.rows(TOP, ppa.BY_UBUNTU["resolute"])}
        for source, (theirs, security) in PATCHED_FOR_RESOLUTE.items():
            with self.subTest(source):
                self.assert_rising(theirs, theirs + "build1", rows[source], security)

    def test_no_package_is_forgotten_here(self):
        """Every package that goes to the computers of resolute is in one of the tables above, or has a test of its own."""

        tested = {*OWN, *REBUILT, *RESOLUTE_ONLY, *PATCHED_FOR_RESOLUTE, "fcitx5-lotus", "caramos-canon-capt-libs"}
        folders = {row.folder.removeprefix("packages/") for row in series_list.rows(TOP, ppa.BY_UBUNTU["resolute"])}
        self.assertEqual(folders - set(tool.OWN_RELEASE), tested)

    def test_a_computer_that_comes_up_from_1x_gets_an_upgrade(self):
        """What 1.7.0.1 to 1.7.0.4 leave on a computer, against what 2.0 has: never the same number, never a lower one."""

        rows = {row.source: row.version for row in series_list.rows(TOP, ppa.BY_UBUNTU["resolute"])}
        for source, versions in LEFT_BY_1X.items():
            for version in versions:
                with self.subTest(source, version=version):
                    self.assert_rising(version, rows[source])
        noble = {row.source for row in series_list.rows(TOP, ppa.OLDEST)} - set(tool.OWN_RELEASE)
        self.assertEqual(noble & rows.keys(), LEFT_BY_1X.keys(), "a package for both series has no row in LEFT_BY_1X")

    def test_the_package_for_linux_mint(self):
        """caramos-convert goes to no PPA: one file for Mint 22 and 27, so one number without +26.04, above 1.x's last."""

        line = (PACKAGES / "caramos-convert/debian/changelog").read_text(encoding="utf-8").splitlines()[0]
        version, distribution = re.match(r"caramos-convert \(([^)]+)\) (\S+);", line).groups()
        self.assertEqual(distribution, "noble")
        self.assertNotIn("+", version)
        self.assert_rising("1.0.1", "1.0.2", "1.0.3", version)

    def test_the_numbers_of_the_releases(self):
        """caramos-ota and caramos-desktop: from 1.7.0.1 or a hotfix after it, through the test builds of 2.0.0, to 2.0.0."""

        for last in ("1.7.0-0caramos1", "1.7.0.1-0caramos1", "1.7.0.1-0caramos2", "1.7.0.2-0caramos1", "1.7.0.3-0caramos1",
                     "1.7.0.4-0caramos1"):
            self.assert_rising(last, "2.0.0~test0-0caramos1", "2.0.0~test1-0caramos1", "2.0.0~test2-0caramos1",
                               "2.0.0-0caramos1", "2.0.0-0caramos2", "2.0.0.1-0caramos1")
        # Why the release commit comes before the evening: a tree that still says 1.7.0.1 gives a number BELOW 1.7.0.1.
        self.assert_rising("1.7.0.1~test1-0caramos1+26.04.1", "1.7.0.1-0caramos1")

    def test_canon_libraries_for_resolute_alone(self):
        folder = "caramos-canon-capt-libs"
        first = (PACKAGES / folder / "debian/changelog").read_text(encoding="utf-8").splitlines()[0]
        self.assertRegex(first, r"^caramos-canon-capt-libs \([^)+~]+\) resolute;")
        self.assertEqual(self.version(folder), first.split("(")[1].split(")")[0])
        self.assertIn("is not built for noble", make(folder, "print-version", "SERIES=noble").stderr)

    def test_canon_libraries_only_come_with_canon_s_driver(self):
        """The package answers for libxml2, which Ubuntu 26.04 no longer has. Without this dependency apt would bring it
        for any old .deb that asks for libxml2: the program would install and then not start."""

        control = (PACKAGES / "caramos-canon-capt-libs/debian/control").read_text(encoding="utf-8")
        binary = control.partition("\nPackage: ")[2]
        fields = dict(re.findall(r"^([A-Za-z-]+): (.*)$", binary, re.MULTILINE))
        self.assertIn("libxml2 (=", fields["Provides"])
        self.assertIn("cndrvcups-common", [name.strip() for name in fields["Depends"].split(",")])

    def test_canon_libraries_bring_icu_s_whole_licence(self):
        """Ubuntu's copyright file of ICU 74 leaves out the notices of the code that ICU took from others."""

        debian = PACKAGES / "caramos-canon-capt-libs/debian"
        licence = (debian / "icu-LICENSE").read_text(encoding="utf-8")
        for owner in ("2016-2023 Unicode, Inc.", "Google Inc.", "Nara Institute of Science"):
            self.assertIn(owner, licence)
        self.assertIn("debian/icu-LICENSE $(DOCDIR)/", (debian / "rules").read_text(encoding="utf-8"))

    def test_lotus(self):
        lotus = self.version("fcitx5-lotus")
        theirs = lotus.split("+")[0]
        self.assert_rising(theirs, lotus, f"{theirs[:-1]}{int(theirs[-1]) + 1}")
        self.assertIn("is not built for noble", make("fcitx5-lotus", "print-version", "SERIES=noble").stderr)

    def test_xfce4_settings(self):
        """Ubuntu's 4.20.1 with patches, for resolute alone: above Ubuntu's and its rebuild, below its security update."""

        ours = self.version("xfce4-settings")
        self.assertEqual(ours, self.version("xfce4-settings", "SERIES=resolute"))
        self.assert_rising("4.18.4-0ubuntu3", "4.20.1-1ubuntu2", ours, "4.20.1-1ubuntu2.1", "4.20.1-1ubuntu3")
        self.assertIn("is not built for noble", make("xfce4-settings", "print-version", "SERIES=noble").stderr)
        first = (PACKAGES / "xfce4-settings/debian/changelog").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(first, f"xfce4-settings ({ours}) resolute; urgency=medium")

    def test_xfce4_taskmanager(self):
        """Ubuntu's 1.5.8 with patches, for resolute alone, like xfce4-settings."""

        ours = self.version("xfce4-taskmanager")
        self.assert_rising("1.5.7-1build2", "1.5.8-1build1", ours, "1.5.8-1build1.1", "1.5.8-1build2")
        self.assertIn("is not built for noble", make("xfce4-taskmanager", "print-version", "SERIES=noble").stderr)
        first = (PACKAGES / "xfce4-taskmanager/debian/changelog").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(first, f"xfce4-taskmanager ({ours}) resolute; urgency=medium")

    def test_the_environment_does_not_choose(self):
        """A SERIES that another program exported (veyon-upstream.yml: same or new) is not make's."""

        for folder, series in (("fcitx5", "noble"), ("caramos-ky-so", "noble"), ("fcitx5-lotus", "resolute")):
            for value in ("new", "noble", "resolute"):
                with self.subTest(folder=folder, value=value):
                    result = subprocess.run(
                        ["make", "-s", "--no-print-directory", "-C", str(PACKAGES / folder), "print-version"],
                        capture_output=True, text=True, check=False,
                        env={**{name: text for name, text in os.environ.items() if name not in ("MAKEFLAGS", "MAKELEVEL")},
                             "SERIES": value})
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, make(folder, "print-version").stdout)
                    self.assertEqual("+26.04." in result.stdout, series == "resolute", result.stdout)
        self.assertIn("is not built for noble", make("fcitx5-lotus", "print-version", "SERIES=noble").stderr)

    def test_only_resolute_is_built_as_resolute(self):
        """debian/rules: an UNRELEASED entry (a branch's build) gets noble's layout (rebuilds-review.md, Minor 3)."""

        cases = (("caramos-business", "execute_after_dh_install", "usr/lib/systemd"),
                 ("xfce4-caramos-plugin", "override_dh_gencontrol", "-UMulti-Arch"),
                 ("caramos-ky-so", "override_dh_gencontrol", "caramos:opensc=0.27"))
        for folder, target, resolute in cases:
            for distribution in ("noble", "UNRELEASED", "resolute"):
                with self.subTest(folder=folder, distribution=distribution):
                    result = subprocess.run(["make", "-s", "-n", "-C", str(PACKAGES / folder), "-f", "debian/rules",
                                             f"DEB_DISTRIBUTION={distribution}", target],
                                            capture_output=True, text=True, check=False)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(resolute in result.stdout, distribution == "resolute", result.stdout)

    def test_another_series_is_refused(self):
        result = make("fcitx5", "print-version", "SERIES=jammy")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("noble or resolute", result.stderr)

    def test_the_stamp_changes_the_first_line_alone(self):
        text = (PACKAGES / "caramos-gtk-trim/debian/changelog").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as folder:
            tree = Path(folder) / "tree/debian"
            tree.mkdir(parents=True)
            (tree / "changelog").write_text(text, encoding="utf-8")
            makefile = Path(folder) / "Makefile"
            makefile.write_text(f"include {PACKAGES}/series.mk\nhelp:\n\t$(call stamp-series,tree)\n", encoding="utf-8")
            for series, first in (("noble", text.splitlines()[0]),
                                  ("resolute", "caramos-gtk-trim (1.0.0+26.04.1) resolute; urgency=medium")):
                with self.subTest(series):
                    result = subprocess.run(["make", "-s", "-C", folder, f"SERIES={series}"], capture_output=True,
                                            text=True, check=False)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    lines = (tree / "changelog").read_text(encoding="utf-8").splitlines()
                    self.assertEqual(lines[0], first)
                    self.assertEqual(lines[1:], text.splitlines()[1:])


class NameOfTheSeriesTests(unittest.TestCase):
    def test_the_packages_of_26_04_ask_for_a_caramos_ota_of_26_04(self) -> None:
        """One built for 24.04, whatever its number, writes "Linux Mint 22.3" for caramos-branding on a computer with Mint 27."""

        rules = (PACKAGES / "caramos-ota/debian/rules").read_text(encoding="utf-8")
        name = re.search(r"-V'caramos:Provides=\$\(if \$\(filter resolute,\$\(SUITE\)\),(\S+)\)'", rules)[1]
        self.assertIn("\nProvides: ${caramos:Provides}\n", (PACKAGES / "caramos-ota/debian/control").read_text(encoding="utf-8"))
        parts = PACKAGES / "caramos-desktop/series/resolute/debian"
        for package in ("caramos-branding", "caramos-settings-common"):
            with self.subTest(package):
                self.assertEqual((parts / f"{package}.d/15-ota.depends").read_text(encoding="utf-8"), f"{name}\n")


if __name__ == "__main__":
    unittest.main()
