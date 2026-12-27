"""The installer's slides are in two places: the ISO's own files (config/includes.chroot/usr/share/ubiquity-slideshow)
and this package. The ISO build of 1.x copied the first ones, then migration 1.0.6 copied the package's slides over them,
so an older copy here won: CaramOS 1.6.0 showed the Vietnamese slides to people who installed in English (2026-12-23).
Since 1.7.0 no migration runs while the image is built, but the migration and its copy are still in this package."""

import filecmp
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SLIDES = PACKAGE / "usr/share/caramos-ota/slideshow"
OVERLAY = PACKAGE.parents[1] / "config/includes.chroot/usr/share/ubiquity-slideshow"


def files(root):
    return {str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()}


class InstallerSlidesTest(unittest.TestCase):
    @unittest.skipUnless(OVERLAY.is_dir(), "the ISO overlay is not in the source package")
    def test_the_package_has_the_same_slides_as_the_iso_overlay(self):
        self.assertEqual(files(OVERLAY), files(SLIDES))
        _same, different, errors = filecmp.cmpfiles(OVERLAY, SLIDES, files(OVERLAY), shallow=False)
        self.assertEqual([], different + errors)

    def test_english_installs_get_the_english_slides(self):
        index = (SLIDES / "slides/index.html").read_text(encoding="utf-8")
        self.assertIn("locale=vi", index)
        for name in ("welcome", "apps", "windows_apps", "updates", "community"):
            self.assertIn(f'"en/{name}.html"', index)
            self.assertTrue((SLIDES / f"slides/en/{name}.html").is_file(), name)
        # Ubiquity sends #locale=vi only when this folder is there.
        self.assertTrue((SLIDES / "slides/l10n/vi").is_dir())

    def test_the_slides_promise_nothing_that_is_not_true(self):
        """The slide about updates said "miễn nhiễm hoàn toàn với virus" and "Bảo Mật Tuyệt Đối" (final-1703); no system is."""
        for path in sorted((SLIDES / "slides").rglob("*.html")):
            text = path.read_text(encoding="utf-8").lower()
            for words in ("miễn nhiễm", "tuyệt đối", "immune", "absolute"):
                with self.subTest(path=path.name, words=words):
                    self.assertNotIn(words, text)


if __name__ == "__main__":
    unittest.main()
