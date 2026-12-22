"""The list of PPA packages shipped in caramos-ota names, "with this release", the binaries of caramos-desktop."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[3]
CONTROL = ROOT / "packages/caramos-desktop/debian/control"
LIST_FILE = ROOT / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"


class PpaPackageListTests(unittest.TestCase):
    def test_with_this_release_is_the_binaries_of_caramos_desktop(self) -> None:
        control = CONTROL.read_text(encoding="utf-8")
        binaries = re.findall(r"^Package:\s*(\S+)\s*$", control, re.MULTILINE)
        self.assertTrue(binaries)
        listed = json.loads(LIST_FILE.read_text(encoding="utf-8"))["with_this_release"]
        self.assertEqual(sorted(listed), sorted(binaries))

    def test_no_package_is_both_with_this_release_and_listed_alone(self) -> None:
        data = json.loads(LIST_FILE.read_text(encoding="utf-8"))
        self.assertFalse(set(data["with_this_release"]) & set(data["packages"]))


if __name__ == "__main__":
    unittest.main()
