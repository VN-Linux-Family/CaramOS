"""image-versions.tsv: which of our builds an image must have, by the Ubuntu series of its Mint."""

from __future__ import annotations

import unittest

from .test_iso_image import Tmp, check, good_root, iso_image, only, write


class ImageVersionsTests(Tmp):
    def test_the_series_of_the_image_says_which_versions(self) -> None:
        root = good_root(self.dir, "xfce")
        write(root, "etc/os-release", 'UBUNTU_CODENAME="resolute"\n')
        lines = only(check(root, "xfce"), "versions")
        self.assertEqual(sorted(line.split()[2] for line in lines),
                         ["fcitx5-modules", "hunspell-vi", "language-pack-gnome-vi", "language-pack-vi", "libxfce4panel-2.0-4",
                          "xfce4-helpers", "xfce4-panel", "xfce4-settings", "xfce4-taskmanager", "xfdesktop4",
                          "xfdesktop4-data"])
        self.assertIn("needs 4.20.1-1ubuntu3+mint27+caramos3 or higher",
                      next(line for line in lines if line.split()[2] == "xfdesktop4"))
        write(root, "etc/os-release", "UBUNTU_CODENAME=questing\n")
        self.assertEqual(only(check(root, "xfce"), "versions"),
                         ["FAIL versions: image-versions.tsv has no row for the series of etc/os-release, questing"])
        (root / "etc/os-release").unlink()
        self.assertIn("which names none", only(check(root, "xfce"), "versions")[0])

    def test_every_row_can_be_read(self) -> None:
        for number, fields in iso_image._tsv_rows(iso_image.IMAGE_VERSIONS, 5, "five fields"):
            with self.subTest(line=number):
                series, edition, package, minimum, _ = fields
                self.assertIn(series, ("noble", "resolute"))
                self.assertIn(edition, ("both", *iso_image.EDITIONS))
                if minimum == "changelog":
                    self.assertTrue(iso_image.changelog_version(package))


if __name__ == "__main__":
    unittest.main()
