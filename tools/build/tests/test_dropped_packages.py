"""What the last image of CaramOS 1.x had and an image of 2.x lacks (dropped-packages.tsv, last-1.x.tsv)."""

from __future__ import annotations

import fnmatch
import re
import tempfile
import unittest
from pathlib import Path

import iso_image

REPO = Path(__file__).resolve().parents[3]
DESKTOP = REPO / "packages/caramos-desktop"
# A command that 1.x had, and the package of Ubuntu 26.04 that has it now.
COMMANDS = {"fdisk": "fdisk", "cfdisk": "fdisk", "sfdisk": "fdisk", "dhclient": "isc-dhcp-client", "last": "wtmpdb",
            "lsmem": "util-linux-extra", "newgrp": "util-linux-extra", "lslogins": "util-linux-extra"}
# Libraries that programs from outside the archive (App Center, pip, AppImages) expect, as they did on 1.x.
LIBRARIES = ("gir1.2-ayatanaappindicator3-0.1",)
PROGRAMS = ("baobab", "yelp", "gnome-online-accounts-gtk", "papirus-icon-theme", "yaru-theme-icon", "humanity-icon-theme")


def had(edition: str) -> set[str]:
    return {f[1] for _, f in iso_image._tsv_rows(iso_image.LAST_1X, 2, "") if f[0] in ("both", edition)}


def recommended(edition: str) -> set[str]:
    """The *.recommends of caramos-desktop-<edition> on resolute: a file below series/ comes before the common one."""
    folder = f"debian/caramos-desktop-{edition}.d"
    files = {path.name: path for top in (DESKTOP, DESKTOP / "series/resolute") for path in (top / folder).glob("*.recommends")}
    return {line.strip() for path in files.values() for line in path.read_text().splitlines()
            if line.strip() and not line.startswith("#")}


class DroppedPackagesTests(unittest.TestCase):
    def test_a_program_that_nobody_explains_is_red(self) -> None:
        for edition in iso_image.EDITIONS:
            with self.subTest(edition):
                self.assertEqual(iso_image.lost_since_1x(had(edition), edition), [])
                [line] = iso_image.lost_since_1x(had(edition) - {"baobab", "file-roller"}, edition)
                self.assertTrue(line.startswith("FAIL lost: baobab was in CaramOS 1.x"), line)

    def test_a_row_of_one_edition_holds_for_that_one(self) -> None:
        self.assertEqual(iso_image.lost_since_1x(had("cinnamon") - {"gnome-terminal"}, "cinnamon"), [])
        with tempfile.TemporaryDirectory() as folder:
            last = Path(folder, "last")
            last.write_text("both\tgnome-terminal\n")
            self.assertEqual(len(iso_image.lost_since_1x((), "xfce", last)), 1)

    def test_no_row_hides_a_program_that_2_0_brings_back(self) -> None:
        rows = [f for _, f in iso_image._tsv_rows(iso_image.DROPPED_PACKAGES, 3, "")]
        for edition, more in (("cinnamon", ()), ("xfce", ("mugshot",))):
            names = recommended(edition)
            self.assertLessEqual({*PROGRAMS, *LIBRARIES, *more}, names)
            known = [f[1] for f in rows if f[0] in ("both", edition)]
            self.assertEqual([n for n in names if any(fnmatch.fnmatchcase(n, one) for one in known)], [])

    def test_the_patterns_are_for_libraries_and_the_like(self) -> None:
        """A pattern that takes a program in would hide its loss."""
        patterns = [f[1] for _, f in iso_image._tsv_rows(iso_image.DROPPED_PACKAGES, 3, "") if "*" in f[1]]
        of_them = {name for name in had("cinnamon") | had("xfce") if any(fnmatch.fnmatchcase(name, one) for one in patterns)}
        parts = re.compile(r"lib|linux-|cpp-13|g\+\+-13|gcc-1[34]|python3\.12|qt5-style-plugin-")
        self.assertEqual([name for name in sorted(of_them) if not parts.match(name) or name.startswith("libreoffice")], [])

    def test_every_row_names_something_of_1_x(self) -> None:
        for _, (edition, one, _) in iso_image._tsv_rows(iso_image.DROPPED_PACKAGES, 3, ""):
            editions = iso_image.EDITIONS if edition == "both" else (edition,)
            self.assertTrue(any(fnmatch.filter(had(e), one) for e in editions), f"{edition} {one}")

    def test_the_list_of_1_x_is_made_from_two_manifests(self) -> None:
        """What a 1.x computer keeps: each manifest without what its installer removes (plan-m27/gaps-review.md, I1)."""
        self.assertEqual(iso_image.last_1x("a\t1\nb:amd64\t2\n", "b:amd64\t2\nc\t3\n", "", ""),
                         "cinnamon\ta\nboth\tb\nxfce\tc\n")
        self.assertEqual(iso_image.last_1x("a\t1\nb:amd64\t2\nd\t1\n", "b:amd64\t2\nc\t3\nd\t1\n", "a\nd\n", "c\n"),
                         "both\tb\nxfce\td\n")

    def test_the_list_of_1_x_is_what_a_computer_keeps(self) -> None:
        for edition in iso_image.EDITIONS:
            with self.subTest(edition):
                self.assertTrue({"fdisk", "casper"} <= had(edition))
                self.assertFalse({"ubiquity", "gparted", "language-pack-de", "mint-live-session"} & had(edition))

    def test_what_the_installer_of_2_0_removes_is_lost(self) -> None:
        for edition in iso_image.EDITIONS:
            with self.subTest(edition):
                self.assertEqual(iso_image.lost_since_1x(had(edition), edition, removed={"ubiquity"}), [])
                [line] = iso_image.lost_since_1x(had(edition), edition, removed={"fdisk", "ubiquity"})
                self.assertTrue(line.startswith("FAIL lost: fdisk was in CaramOS 1.x"), line)

    def test_the_commands_people_type_are_there(self) -> None:
        """What a Vietnamese guide tells a person to type, where Ubuntu 26.04 still has it (plan-m27/use-xfce-report.md)."""
        for edition in iso_image.EDITIONS:
            with self.subTest(edition):
                self.assertLessEqual(set(COMMANDS.values()), recommended(edition))


if __name__ == "__main__":
    unittest.main()
