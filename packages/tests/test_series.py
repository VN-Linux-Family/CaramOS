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
import tempfile
import unittest
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[1]
# Our own sources: one changelog for both series.
OWN = ("caramos-artwork", "caramos-business", "caramos-gtk-trim", "caramos-ky-so", "fastfetch",
       "printer-driver-captdriver", "veyon/4.11", "xfce4-caramos-plugin")
# Ubuntu's or Mint's source with patches: what noble and resolute (Mint 27) have themselves, and the security update of
# resolute that would come next.
REBUILT = {
    "fcitx5": ("5.1.7-1build3", "5.1.19-1", "5.1.19-1ubuntu0.1"),
    "opensc": ("0.25.0~rc1-1ubuntu0.2", "0.27.0~rc1-1", "0.27.0~rc1-1ubuntu0.1"),
    "xfce4-docklike-plugin": (None, "0.5.1-2", "0.5.1-2ubuntu0.1"),
    "xfdesktop4": ("4.18.1-1build3", "4.20.1-1ubuntu3+mint27", "4.20.1-1ubuntu3.1"),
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

        for folder in ("xfce4-docklike-plugin", "xfdesktop4"):
            noble = (PACKAGES / folder / "debian/patches/series").read_text(encoding="utf-8").split()
            recipe = (PACKAGES / folder / "series/resolute/recipe.mk").read_text(encoding="utf-8")
            for patch in (name for name in noble if name.startswith("caramos-")):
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


if __name__ == "__main__":
    unittest.main()
