"""The list of PPA packages shipped in caramos-ota: "with this release" are the binaries of caramos-desktop, and the
single packages have the numbers of their own changelogs (review R2)."""

from __future__ import annotations

import importlib.util
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[3]
CONTROL = ROOT / "packages/caramos-desktop/debian/control"
LIST_FILE = ROOT / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"
OTA_CHANGELOG = ROOT / "packages/caramos-ota/debian/changelog"
TOOL = ROOT / "packages/caramos-ota/tools/ppa-packages.py"
FIRST_WITH_A_WRITTEN_LIST = "1.7.0-0caramos1"


def load_tool():
    spec = importlib.util.spec_from_file_location("ppa_packages_tool_qa", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ota_release() -> str:
    """caramos-ota's newest real version: a branch build's ~test entry lives in a copy only."""
    versions = re.findall(r"^caramos-ota \(([^()\s]+)\) ", OTA_CHANGELOG.read_text(encoding="utf-8"), re.MULTILINE)
    return next(version for version in versions if "~test" not in version)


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


    def test_the_list_matches_the_changelogs(self) -> None:
        """From 1.7.0 on, the list of caramos-ota at a released number is the one prepare-release.py wrote: every single
        package at the number at the top of its changelog. A pull request that gives a package its own number turns
        this red: between two releases the entry stays UNRELEASED (packages/README.md)."""

        tool = load_tool()
        listed = json.loads(LIST_FILE.read_text(encoding="utf-8"))["packages"]
        repository = tool.repository_versions(ROOT, {})
        self.assertIn("fastfetch", repository)
        if tool.compare_versions(ota_release(), FIRST_WITH_A_WRITTEN_LIST) >= 0:
            for name, version in sorted(repository.items()):
                with self.subTest(name):
                    self.assertEqual(listed.get(name), version, f"{name}: make -C packages/caramos-ota prepare-release")
            folders = tool.package_folders(ROOT)
            for folder in folders:
                if folder.binaries is not None or not folder.released:
                    continue
                with self.subTest(folder.path):
                    # fcitx5, opensc, veyon: only the index names their binaries. Their number is one of the list's,
                    # or below another folder of the same source (veyon below veyon/4.11).
                    newer = [other for other in folders if other.source == folder.source and other.binaries is not None
                             and other.released and tool.compare_versions(folder.version, other.version) < 0]
                    self.assertTrue(folder.version in listed.values() or newer,
                                    f"{folder.path} {folder.version} is not in the list: make prepare-release")
        else:
            for name, version in sorted(listed.items()):
                if name in repository:
                    with self.subTest(name):
                        self.assertLessEqual(tool.compare_versions(version, repository[name]), 0,
                                             f"{name} is listed as {version}, above the repository's "
                                             f"{repository[name]}")


if __name__ == "__main__":
    unittest.main()
