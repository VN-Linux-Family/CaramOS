"""A release of CaramOS 2.x from the same repository: its changelog entries, its package list and its update source are
resolute's (tools/prepare-release.py, tools/ppa-packages.py, debian/rules)."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from test_prepare_release import LIST, patch_release_paths, prepare_release, write_release_tree
from test_release_packages import ROOT, Tree, index, load_tool

tool = load_tool()
NOBLE, RESOLUTE = tool.series_table.ALL
SERIES_MK = "SERIES ?= noble\nSERIES_SUFFIX := $(if $(filter resolute,$(SERIES)),+26.04.1)\n"
MAKEFILE = """\
include {up}/series.mk
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)
print-version:
\t@echo {source} $(VERSION)
"""


class ListTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = Tree(self)
        self.top = self.repository.top
        self.repository.write("packages/series.mk", SERIES_MK)

    def both(self, folder: str, source: str, version: str, *binaries: str, distribution: str = "noble") -> None:
        self.repository.package(folder, source, version, *binaries, distribution=distribution)
        up = "/".join([".."] * len(Path(folder).parts))
        self.repository.write(f"packages/{folder}/Makefile", MAKEFILE.format(up=up, source=source))

    def list_of(self, release: str, *there: tuple[str, ...]) -> tuple[dict[str, str], str]:
        with contextlib.redirect_stderr(io.StringIO()) as said:
            data = tool.build(release, tool.parse_index(index(*there)), {}, self.top / "none.json", self.top)
        self.assertEqual(release, data["release"])
        return data["packages"], said.getvalue()

    def test_each_release_lists_what_its_series_gets(self) -> None:
        self.both("caramos-ky-so", "caramos-ky-so", "0.1.4")
        self.both("veyon/4.11", "veyon", "4.11.7+repack1-0caramos1", "veyon-master")
        self.repository.package("printer", "printer", "1.0-1")   # its Makefile knows no other series
        noble, said = self.list_of("1.7.1", ("other", "1.0"))
        self.assertEqual({"caramos-ky-so": "0.1.4", "veyon-master": "4.11.7+repack1-0caramos1", "printer": "1.0-1",
                          "other": "1.0"}, noble)
        self.assertEqual("", said)
        resolute, said = self.list_of("2.0.0", ("caramos-ky-so", "0.1.3+26.04.1"))
        self.assertEqual({"caramos-ky-so": "0.1.4+26.04.1", "veyon-master": "4.11.7+repack1-0caramos1+26.04.1"},
                         resolute)
        self.assertIn("left out packages/printer: its Makefile builds it for noble only, not for resolute", said)

    def test_a_package_of_the_newer_series_only(self) -> None:
        self.both("new", "new", "3.0", distribution="resolute")
        self.assertNotIn("new", self.list_of("1.7.1", ("other", "1.0"))[0])
        self.assertEqual("3.0", self.list_of("2.0.0", ("other", "1.0"))[0]["new"])

    def test_an_unreleased_change_stops_both(self) -> None:
        self.both("caramos-ky-so", "caramos-ky-so", "0.1.4", distribution="UNRELEASED")
        for release in ("1.7.1", "2.0.0"):
            with self.subTest(release), self.assertRaisesRegex(tool.Stop, "UNRELEASED"):
                self.list_of(release, ("caramos-ky-so", "0.1.3"))

    def test_a_test_build_for_the_other_series_starts_an_empty_list(self) -> None:
        self.both("caramos-ky-so", "caramos-ky-so", "0.1.4")
        listed = {"caramos-ky-so": "0.1.3", "fcitx5": "5.1.7-1build3+caramos2"}
        self.assertEqual({"caramos-ky-so": "0.1.4", "fcitx5": "5.1.7-1build3+caramos2"},
                         tool.list_of_a_test_build("1.7.0", listed, self.top, NOBLE))
        self.assertEqual({"caramos-ky-so": "0.1.4+26.04.1"},
                         tool.list_of_a_test_build("1.7.0", listed, self.top, RESOLUTE))

    def test_whose_index_is_read(self) -> None:
        self.assertIn("/dists/noble/main/", tool.index_url("1.7.0.1"))
        self.assertIn("/dists/resolute/main/", tool.index_url("2.0.0"))
        with self.assertRaisesRegex(tool.ToolError, "3.0.0: no Ubuntu series"):
            tool.index_url("3.0.0")


class PrepareTests(unittest.TestCase):
    def test_a_release_of_2x(self) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-prepare-2x-") as folder:
            root = Path(folder)
            write_release_tree(root)
            with patch_release_paths(root):
                prepare_release.prepare("2.0.0", check=False)
                prepare_release.prepare("2.0.0", check=True)
            for name in ("caramos-ota", "caramos-desktop"):
                first = (root / f"packages/{name}/debian/changelog").read_text(encoding="utf-8").splitlines()[0]
                self.assertEqual(f"{name} (2.0.0-0caramos1) resolute; urgency=medium", first)
            self.assertEqual("2.0.0", json.loads((root / LIST).read_text(encoding="utf-8"))["release"])


class UpdateSourceTests(unittest.TestCase):
    def suite(self, distribution: str) -> str:
        with tempfile.TemporaryDirectory(prefix="caramos-rules-") as folder:
            tree = Path(folder)
            (tree / "debian").mkdir()
            (tree / "usr").symlink_to(ROOT / "usr")
            shutil.copy(ROOT / "debian/rules", tree / "debian/rules")
            (tree / "debian/changelog").write_text(
                f"caramos-ota (1.0) {distribution}; urgency=medium\n\n  * Entry.\n\n"
                " -- Someone <someone@example.invalid>  Sun, 20 Dec 2026 10:00:00 +0700\n", encoding="utf-8")
            return subprocess.run(["make", "-s", "-f", "debian/rules", "--eval", "show:;@echo '$(SUITE)'", "show"],
                                  cwd=tree, capture_output=True, text=True, check=True).stdout.strip()

    def test_the_package_names_the_suite_of_its_series(self) -> None:
        for distribution, suite in (("noble", "noble"), ("resolute", "resolute"), ("UNRELEASED", "noble"),
                                    ("jammy", "")):   # an empty one stops the build
            with self.subTest(distribution):
                self.assertEqual(suite, self.suite(distribution))


class IconTests(unittest.TestCase):
    """No theme of Mint 27 has these, but CaramOS's own: under another one a window would show a broken picture."""

    GONE = {"emblem-ok", "emblem-synchronizing", "emblem-documents", "applications-internet",
            "preferences-system-power"}

    def test_the_package_of_resolute_brings_the_icons_that_are_gone(self) -> None:
        folder = ROOT / "series/resolute/usr/share/icons/hicolor/scalable"
        drawn = {path.name.removesuffix("-symbolic.svg"): path for path in folder.glob("*/*.svg")}
        self.assertEqual(self.GONE, set(drawn))
        for path in drawn.values():
            with self.subTest(path.name):
                picture = ElementTree.parse(path).getroot()
                self.assertEqual(("16", "16"), (picture.get("width"), picture.get("height")))


if __name__ == "__main__":
    unittest.main()
