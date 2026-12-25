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
import urllib.error
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

from test_prepare_release import LIST, patch_release_paths, prepare_release, write_release_tree
from test_release_packages import ROOT, Tree, index, load_tool

tool = load_tool()
NOBLE, RESOLUTE = tool.series_table.ALL
SERIES_MK = "SERIES ?= $(or $(SERIES_DEFAULT),noble)\nSERIES_SUFFIX := $(if $(filter resolute,$(SERIES)),+26.04.1)\n"
MAKEFILE = """\
include {up}/series.mk
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)
print-version:
\t@echo {source} $(VERSION)
"""
# packages/fcitx5-lotus: no debian/, made for resolute alone, and its print-version is that of series.mk.
LOTUS = """\
SERIES_DEFAULT := resolute
include ../series.mk
ifeq ($(SERIES),noble)
$(error fcitx5-lotus is not built for noble)
endif
VERSION := 7.1.2-1$(SERIES_SUFFIX)
"""
PRINT_VERSION = "print-version:\n\t@echo $(PACKAGE) $(VERSION)\n"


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
        self.assertEqual("ppa-packages: left out packages/printer: it is built for noble only, not for resolute\n", said)

    def test_a_package_of_the_newer_series_only(self) -> None:
        """The changelog names resolute alone, perhaps by mistake: noble's list says that it lacks the package."""

        self.both("new", "new", "3.0", distribution="resolute")
        noble, said = self.list_of("1.7.1", ("other", "1.0"))
        self.assertNotIn("new", noble)
        self.assertEqual("ppa-packages: left out packages/new: it is built for resolute only, not for noble\n", said)
        resolute, said = self.list_of("2.0.0", ("other", "1.0"))
        self.assertEqual(("3.0", ""), (resolute["new"], said))

    def test_a_word_that_is_no_series_of_ours(self) -> None:
        self.repository.package("old", "old", "1.0", distribution="jammy")
        for release, name in (("1.7.1", "noble"), ("2.0.0", "resolute")):
            listed, said = self.list_of(release, ("other", "1.0"))
            self.assertEqual({"other": "1.0"}, listed)
            self.assertEqual(f"ppa-packages: left out packages/old: it is built for jammy only, not for {name}\n", said)

    def lotus(self) -> None:
        self.repository.write("packages/series.mk", SERIES_MK + PRINT_VERSION)
        self.repository.write("packages/fcitx5-lotus/Makefile", "PACKAGE := fcitx5-lotus\n" + LOTUS)

    def test_lotus_is_made_for_the_newer_series_alone(self) -> None:
        """No index names it before its first upload; the release then waits for it (upload.py, check 8)."""

        self.lotus()
        noble, said = self.list_of("1.7.1", ("other", "1.0"))
        self.assertEqual({"other": "1.0"}, noble)
        self.assertEqual("ppa-packages: left out packages/fcitx5-lotus: it is built for resolute only, not for noble\n",
                         said)
        resolute, said = self.list_of("2.0.0", ("other", "1.0"))
        self.assertEqual(({"other": "1.0", "fcitx5-lotus": "7.1.2-1+26.04.1"}, ""), (resolute, said))

    def test_what_another_folder_of_the_source_makes_is_not_left_out(self) -> None:
        self.both("veyon/4.11", "veyon", "4.11.7+repack1-0caramos1", "veyon-master")
        self.repository.made("veyon", "veyon", "4.7.5+repack1-1ubuntu5+caramos1")   # noble only, as ever
        self.assertEqual("", self.list_of("2.0.0", ("other", "1.0"))[1])

    def test_the_names_without_a_control_file(self) -> None:
        """Those of the index; those of the table while the index has none of that source."""

        self.repository.write("packages/fcitx5/Makefile", "PACKAGE := fcitx5\ninclude ../series.mk\n"
                              "VERSION := $(if $(SERIES_SUFFIX),5.1.19-1caramos1,5.1.7-1build3+caramos3)\n" + PRINT_VERSION)
        there = [("fcitx5", "5.1.7-1build3+caramos2"), ("fcitx5-new", "5.1.7-1build3+caramos2", "fcitx5")]
        self.assertEqual(dict.fromkeys(("fcitx5", "fcitx5-new"), "5.1.7-1build3+caramos3"),
                         self.list_of("1.7.1", *there)[0])
        self.assertEqual({"other": "1.0", **dict.fromkeys(tool.BINARIES["fcitx5"], "5.1.19-1caramos1")},
                         self.list_of("2.0.0", ("other", "1.0"))[0])

    def test_an_unreleased_change_stops_both(self) -> None:
        self.both("caramos-ky-so", "caramos-ky-so", "0.1.4", distribution="UNRELEASED")
        for release in ("1.7.1", "2.0.0"):
            with self.subTest(release), self.assertRaisesRegex(tool.Stop, "UNRELEASED"):
                self.list_of(release, ("caramos-ky-so", "0.1.3"))

    def test_the_first_release_of_a_series(self) -> None:
        """No package of it was ever sent: Launchpad has no index for it, and nothing there knows a source."""

        def nothing() -> bytes:
            raise tool.NoSuite("cannot read .../resolute/Packages.gz: HTTP Error 404")

        self.both("caramos-ky-so", "caramos-ky-so", "0.1.4")
        self.both("caramos-gtk-trim", "caramos-gtk-trim", "1.0.1", distribution="UNRELEASED")
        self.repository.package("printer", "printer", "1.0-1", distribution="UNRELEASED")   # of noble only
        with contextlib.redirect_stderr(io.StringIO()):
            empty = tool.read_index("2.0.0", nothing)
            with self.assertRaisesRegex(tool.Stop, "^packages/caramos-gtk-trim: its changelog entry is UNRELEASED, and the "
                                                   "first release for resolute needs it: [^\n]*$"):
                tool.build("2.0.0", empty, {}, self.top / "none.json", self.top)
            self.both("caramos-gtk-trim", "caramos-gtk-trim", "1.0.1")
            self.assertEqual({"caramos-ky-so": "0.1.4+26.04.1", "caramos-gtk-trim": "1.0.1+26.04.1"},
                             tool.build("2.0.0", empty, {}, self.top / "none.json", self.top)["packages"])
            with self.assertRaises(tool.NoSuite):   # noble's has been there for years: no answer, never an empty list
                tool.read_index("1.7.1", nothing)

    def test_no_index_is_not_the_same_as_no_answer(self) -> None:
        for code, kind in ((404, tool.NoSuite), (503, tool.ToolError)):
            error = urllib.error.HTTPError("https://x.invalid", code, "x", None, io.BytesIO())
            with self.subTest(code), self.assertRaises(tool.ToolError) as caught, \
                    mock.patch("urllib.request.OpenerDirector.open", side_effect=error):
                tool.fetch(tool.index_url("2.0.0"))
            self.assertIs(kind, type(caught.exception))

    def test_what_waits_for_the_owner_is_in_no_list(self) -> None:
        self.both("caramos-ky-so", "caramos-ky-so", "0.1.4")
        self.both("caramos-gtk-trim", "caramos-gtk-trim", "1.0.0")
        with mock.patch.dict(tool.WAITING, {"caramos-gtk-trim": "a licence"}, clear=True):
            for release, suffix in (("1.7.1", ""), ("2.0.0", "+26.04.1")):
                packages, said = self.list_of(release, ("caramos-ky-so", "0.1.3"))
                self.assertEqual({"caramos-ky-so": "0.1.4" + suffix}, packages)
                self.assertEqual("ppa-packages: left out packages/caramos-gtk-trim: a licence\n", said)

    def test_a_test_build_for_the_other_series_starts_an_empty_list(self) -> None:
        self.both("caramos-ky-so", "caramos-ky-so", "0.1.4")
        listed = {"caramos-ky-so": "0.1.3", "fcitx5": "5.1.7-1build3+caramos2"}
        self.assertEqual({"caramos-ky-so": "0.1.4", "fcitx5": "5.1.7-1build3+caramos2"},
                         tool.list_of_a_test_build("1.7.0", listed, self.top, NOBLE))
        self.assertEqual({"caramos-ky-so": "0.1.4+26.04.1"},
                         tool.list_of_a_test_build("1.7.0", listed, self.top, RESOLUTE))

    def test_a_test_build_for_the_other_series_has_the_packages_without_a_debian_folder(self) -> None:
        self.lotus()
        self.repository.write("packages/opensc/Makefile", "PACKAGE := opensc\ninclude ../series.mk\n"
                              "VERSION := $(if $(SERIES_SUFFIX),0.27.0-1caramos1,0.25.0-1+caramos2)\n" + PRINT_VERSION)
        listed = {"opensc": "0.25.0-1+caramos1", "opensc-pkcs11": "0.25.0-1+caramos1"}
        self.assertEqual(listed, tool.list_of_a_test_build("1.7.0", listed, self.top, NOBLE), "as it is in git")
        self.assertEqual({"opensc": "0.27.0-1caramos1", "opensc-pkcs11": "0.27.0-1caramos1",
                          "fcitx5-lotus": "7.1.2-1+26.04.1"},
                         tool.list_of_a_test_build("1.7.0", listed, self.top, RESOLUTE))
        # The other way round: a tree of 2.x built for noble. Its list in git is resolute's, and no list has noble's.
        resolute = {"opensc": "0.27.0-1caramos1", "opensc-pkcs11": "0.27.0-1caramos1"}
        self.assertEqual({"opensc": "0.25.0-1+caramos2", "opensc-pkcs11": "0.25.0-1+caramos2"},
                         tool.list_of_a_test_build("2.0.0", resolute, self.top, NOBLE))

    def test_whose_index_is_read(self) -> None:
        self.assertIn("/dists/noble/main/", tool.index_url("1.7.0.1"))
        self.assertIn("/dists/resolute/main/", tool.index_url("2.0.0"))
        with self.assertRaisesRegex(tool.ToolError, "3.0.0: no Ubuntu series"):
            tool.index_url("3.0.0")


class RepositoryTests(unittest.TestCase):
    """The table of names, and packages/ of this repository."""

    TOP = ROOT.parents[1]

    def test_the_names_are_those_that_the_ppa_has(self) -> None:
        """The list in git was written from the PPA's index: the packages of a source have one version."""

        listed = json.loads(tool.LIST_FILE.read_text(encoding="utf-8"))["packages"]
        for source, names in tool.BINARIES.items():
            if source in listed:
                with self.subTest(source):
                    self.assertEqual(set(names), {name for name, version in listed.items() if version == listed[source]})

    @unittest.skipUnless((TOP / "packages/fcitx5").is_dir(), "only caramos-ota's own folder is here")
    def test_every_package_without_a_debian_folder_has_its_names(self) -> None:
        folders = {folder.source for makefile in self.TOP.glob("packages/*/Makefile")
                   if not (makefile.parent / "debian").exists()
                   for folder in [tool._made_folder(self.TOP, makefile.parent)]}
        with_control = {folder.source for folder in tool.package_folders(self.TOP) if folder.binaries}
        self.assertEqual(folders - with_control, set(tool.BINARIES) & folders)

    @unittest.skipUnless((TOP / "packages/fcitx5-lotus").is_dir(), "a tree without packages/fcitx5-lotus")
    def test_a_release_for_resolute_needs_lotus(self) -> None:
        self.assertIn("fcitx5-lotus", tool.repository_versions(self.TOP, {}, RESOLUTE))
        self.assertNotIn("fcitx5-lotus", tool.repository_versions(self.TOP, {"x": "y"}, NOBLE))

    @unittest.skipUnless((TOP / "packages/series.mk").is_file(), "a tree without packages/series.mk")
    def test_the_makefiles_have_the_suffix_of_the_table(self) -> None:
        for row in tool.series_table.ALL:
            with self.subTest(row.ubuntu):
                said = subprocess.run(["make", "-s", "--no-print-directory", "-f", self.TOP / "packages/series.mk",
                                       "--eval", "show:;@echo '$(SERIES_SUFFIX)'", "show", f"SERIES={row.ubuntu}"],
                                      capture_output=True, text=True, check=True).stdout.strip()
                self.assertEqual(row.version_suffix, said)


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
    def variable(self, name: str, distribution: str, version: str = "1.0", trial: str = "") -> str:
        with tempfile.TemporaryDirectory(prefix="caramos-rules-") as folder:
            tree = Path(folder)
            (tree / "debian").mkdir()
            (tree / "usr").symlink_to(ROOT / "usr")
            shutil.copy(ROOT / "debian/rules", tree / "debian/rules")
            if trial:
                (tree / f"series/{trial}").mkdir(parents=True)
                (tree / f"series/{trial}/TRIAL").touch()
            (tree / "debian/changelog").write_text(
                f"caramos-ota ({version}) {distribution}; urgency=medium\n\n  * Entry.\n\n"
                " -- Someone <someone@example.invalid>  Sun, 20 Dec 2026 10:00:00 +0700\n", encoding="utf-8")
            return subprocess.run(["make", "-s", "--no-print-directory", "-f", "debian/rules", "--eval", f"show:;@echo '$({name})'", "show"],
                                  cwd=tree, capture_output=True, text=True, check=True).stdout.strip()

    def test_the_package_names_the_suite_of_its_series(self) -> None:
        for distribution, suite in (("noble", "noble"), ("resolute", "resolute"), ("UNRELEASED", "noble"),
                                    ("jammy", "")):   # an empty one stops the build
            with self.subTest(distribution):
                self.assertEqual(suite, self.variable("SUITE", distribution))

    def test_only_a_test_build_of_a_series_on_trial_is_a_trial_version(self) -> None:
        for version, distribution, trial, number in (
                ("2.0.0~test2-0caramos1", "resolute", "resolute", "2.0.0~test2"),
                ("2.0.0-0caramos1", "resolute", "resolute", ""),
                ("2.0.0~test2-0caramos1", "resolute", "", ""),
                ("1.7.1~test2-0caramos1", "noble", "resolute", "")):
            with self.subTest(version=version, trial=trial):
                self.assertEqual(number, self.variable("TRIAL", distribution, version, trial))

    def test_the_address_that_a_trial_version_changes(self) -> None:
        """debian/rules looks for this end of the line; the build stops when it is not there."""

        source = (ROOT / "etc/apt/sources.list.d/caramos-ppa.sources").read_text(encoding="utf-8")
        self.assertRegex(source, r"(?m)^URIs: https://\S+/caram-os/ubuntu$")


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
