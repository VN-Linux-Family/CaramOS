"""Owner (17/12): "làm lại tất cả icon của caramos để đồng bộ"; the pictures the owner chose on 18/12. Every CaramOS app
in the menu has its own icon (assets/app-icons/make.py), installed by the package as hicolor PNGs at every size,
never a theme's stock icon, and no SVG of the same name: the icon theme would take that one first."""
import pathlib
import re
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
APPS = ROOT / "usr/share/applications"
HICOLOR = ROOT / "usr/share/icons/hicolor"
INSTALL = (ROOT / "debian/install").read_text(encoding="utf-8")
SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
# Icons of this package for apps whose menu entries come from elsewhere (CaramOS Looks' caramos-customize.desktop).
OTHERS = ("caramos-customize",)


def png_header(path):
    """(width, height, colour type) of a PNG file."""

    data = path.read_bytes()[:26]
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR", path
    width, height = struct.unpack(">II", data[16:24])
    return width, height, data[25]


class AppIconsTest(unittest.TestCase):
    def icons(self):
        shown = [d for d in sorted(APPS.glob("caramos-*.desktop")) if "NoDisplay=true" not in d.read_text(encoding="utf-8")]
        self.assertGreaterEqual(len(shown), 8)
        names = {re.search(r"^Icon=(.+)$", d.read_text(encoding="utf-8"), re.M).group(1): d.name for d in shown}
        names.update({name: name for name in OTHERS})
        return names

    def test_every_caramos_app_in_the_menu_has_its_own_icon_at_every_size(self):
        for icon, where in self.icons().items():
            self.assertTrue(icon.startswith("caramos-"), where)
            for size in SIZES:
                png = HICOLOR / f"{size}x{size}/apps/{icon}.png"
                self.assertTrue(png.is_file(), png)
                self.assertEqual((size, size, 6), png_header(png), png)   # RGBA: the tile's round corners are clear
                self.assertIn(f"usr/share/icons/hicolor/{size}x{size}/apps/{icon}.png "
                              f"usr/share/icons/hicolor/{size}x{size}/apps/\n", INSTALL, icon)

    def test_no_svg_of_the_same_name(self):
        for icon in self.icons():
            self.assertEqual([], list(HICOLOR.glob(f"*/*/{icon}.svg")), icon)
            self.assertNotIn(f"/{icon}.svg ", INSTALL, icon)
