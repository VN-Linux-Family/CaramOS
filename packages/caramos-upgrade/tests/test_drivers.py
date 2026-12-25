"""drivers.py: the packages of drivers that have another name in the new release."""

from __future__ import annotations

import unittest

from caramos_upgrade import drivers

CANON = ["cndrvcups-common", "libxml2:i386", "libicu74:i386", "libc6:i386", "libxml2"]


class DriverTests(unittest.TestCase):
    def test_nothing_for_most(self) -> None:
        self.assertEqual((drivers.comes(["fcitx5"]), drivers.goes(["fcitx5"], [], {})), ([], []))

    def test_broadcom(self) -> None:
        here = ["bcmwl-kernel-source"]
        self.assertEqual(drivers.comes(here), ["broadcom-sta-dkms"])
        self.assertEqual(drivers.goes(here, [], {}), [], "no source has the other one")
        self.assertEqual(drivers.goes(here, ["broadcom-sta-dkms"], {}), here)

    def test_the_libraries_of_canons_driver(self) -> None:
        self.assertEqual(drivers.comes(CANON), ["caramos-canon-capt-libs"])
        depends = {"cndrvcups-common": ["libxml2, libglade2-0"], "libxml2:i386": ["libc6 (>= 2.38), libicu74 (>= 74.1-1~)"],
                   "libicu74:i386": ["libc6"], "libreoffice-core": ["libicu74"]}
        self.assertEqual(drivers.goes(CANON, ["caramos-canon-capt-libs"], depends), ["libxml2:i386", "libicu74:i386"])
        self.assertEqual(drivers.goes(CANON, [], depends), [])

    def test_wine_needs_them_too(self) -> None:
        depends = {"libxml2:i386": ["libicu74"], "wine32:i386": ["libc6, libfoo | libxml2:any (>= 2.9)"]}
        self.assertEqual(drivers.goes(CANON, ["caramos-canon-capt-libs"], depends), [])


if __name__ == "__main__":
    unittest.main()
