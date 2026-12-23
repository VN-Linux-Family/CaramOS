"""Version rules for caramos-desktop and caramos-ota (PKG-04)."""

from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[2]
DESKTOP_CHANGELOG = PACKAGES / "caramos-desktop/debian/changelog"
OTA_CHANGELOG = PACKAGES / "caramos-ota/debian/changelog"
HEADER_RE = re.compile(r"^(?P<package>[a-z0-9][a-z0-9.+-]*) \((?P<version>[^)]+)\) ", re.MULTILINE)
SERIES_SUFFIX_RE = re.compile(r"~\d\d\.\d\d")
NO_DPKG = "dpkg is not installed, so dpkg --compare-versions cannot run"
# A caramos-desktop tree built alone, as on Launchpad, has no caramos-ota beside it.
NO_OTA = f"{OTA_CHANGELOG} is missing: caramos-desktop is not inside the CaramOS repository"


def changelog_versions(path: Path) -> list[str]:
    return [match["version"] for match in HEADER_RE.finditer(path.read_text(encoding="utf-8"))]


def dpkg_lt(left: str, right: str) -> bool:
    result = subprocess.run(["dpkg", "--compare-versions", left, "lt", right], check=False)
    return result.returncode == 0


class VersionTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("dpkg"), NO_DPKG)
    def test_release_order(self) -> None:
        for older, newer in (
            ("1.6.0-0caramos1", "1.7.0~test1-0caramos1"),
            ("1.7.0~test1-0caramos1", "1.7.0-0caramos1"),
            ("1.7.0-0caramos1", "1.7.0.1-0caramos1"),
        ):
            with self.subTest(older=older, newer=newer):
                self.assertTrue(dpkg_lt(older, newer), f"{older} is not lt {newer}")

    @unittest.skipUnless(shutil.which("dpkg"), NO_DPKG)
    @unittest.skipUnless(OTA_CHANGELOG.is_file(), NO_OTA)
    def test_above_caramos_ota_1_6(self) -> None:
        ota_1_6 = [version for version in changelog_versions(OTA_CHANGELOG) if version.startswith("1.6.")]
        if not ota_1_6:
            self.skipTest("caramos-ota has no 1.6.x entry yet: this branch has not merged main after 1.6.0")
        desktop = changelog_versions(DESKTOP_CHANGELOG)[0]
        self.assertTrue(dpkg_lt(ota_1_6[0], desktop), f"caramos-ota {ota_1_6[0]} is not lt caramos-desktop {desktop}")

    def test_the_first_release_says_what_it_brings(self) -> None:
        """The entry of 1.7.0 is there since the first day of the work and prepare-release leaves it as it is, so its text
        is what people read about the six packages (Launchpad, `apt changelog`)."""

        entry = re.search(r"^caramos-desktop \(1\.7\.0-0caramos1\) .*?^ -- ", DESKTOP_CHANGELOG.read_text(encoding="utf-8"),
                          re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(entry, "caramos-desktop's changelog has no entry 1.7.0-0caramos1")
        control = (PACKAGES / "caramos-desktop/debian/control").read_text(encoding="utf-8")
        packages = re.findall(r"^Package: (\S+)$", control, re.MULTILINE)
        self.assertEqual(len(packages), 6)
        self.assertEqual([name for name in packages if name not in entry[0]], [], "not named in the entry of 1.7.0")

    def test_no_series_suffix(self) -> None:
        for path in (DESKTOP_CHANGELOG, OTA_CHANGELOG):
            with self.subTest(changelog=str(path.relative_to(PACKAGES))):
                if not path.is_file():
                    self.skipTest(NO_OTA)
                version = changelog_versions(path)[0]
                self.assertIsNone(SERIES_SUFFIX_RE.search(version), version)
                self.assertNotIn("noble", version)


if __name__ == "__main__":
    unittest.main()
