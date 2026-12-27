"""The installer's slides are in two places: the ISO's own files (config/includes.chroot/usr/share/ubiquity-slideshow)
and this package. The ISO build of 1.x copied the first ones, then migration 1.0.6 copied the package's slides over them,
so an older copy here won: CaramOS 1.6.0 showed the Vietnamese slides to people who installed in English (2026-12-23).
Since 1.7.0 no migration runs while the image is built, but the migration and its copy are still in this package."""

import filecmp
import re
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SLIDES = PACKAGE / "usr/share/caramos-ota/slideshow"
OVERLAY = PACKAGE.parents[1] / "config/includes.chroot/usr/share/ubiquity-slideshow"
LOGO = PACKAGE.parents[1] / "assets/CaramOS_logo_dark.png"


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

    def test_the_slides_promise_only_what_is_true(self):
        # "Completely immune to viruses", "absolute security": no system is (seen on 2.0, 25 December 2026).
        for page in sorted((SLIDES / "slides").rglob("*.html")):
            text = " ".join(page.read_text(encoding="utf-8").lower().split())
            for claim in ("miễn nhiễm", "tuyệt đối", "hoàn hảo", "siêu mượt", "siêu tốc", "ngay lập tức", "song kiều", "immune",
                          "absolute security"):
                self.assertNotIn(claim, text, page.name)

    @unittest.skipUnless(OVERLAY.is_dir(), "the assets are not in the source package")
    def test_nothing_runs_across_the_slides(self):
        """A gold line that ran along the top for ever left a black square in the corner: WebKit without a graphics card, 25 December 2026."""
        for sheet in SLIDES.rglob("*.css"):
            for frames in re.findall(r"@keyframes\s+\w+\s*\{(?:[^{}]*\{[^{}]*\})*", sheet.read_text(encoding="utf-8")):
                self.assertNotRegex(frames, r"\b(left|right|top|bottom)\s*:", sheet.name)

    @unittest.skipUnless(LOGO.is_file(), "the assets are not in the source package")
    def test_the_logo_on_the_dark_card_is_the_one_for_dark_backgrounds(self):
        # The other one writes "OS" in black, which nobody can read there.
        logo = LOGO
        self.assertEqual(logo.read_bytes(), (SLIDES / "slides/screenshots/caramos-logo.png").read_bytes())


if __name__ == "__main__":
    unittest.main()
