"""release.py: the whole chain for the computers of resolute, a tree of 1.x on the test PPA and a release 2.0.0 on the
main one. The packages of noble are on both PPAs all the time and are no reason for anything."""

from __future__ import annotations

import json
import unittest
from unittest import mock

import ppa
import release
import upload

from tests.test_release import PLUGIN, Case, setUpModule, tearDownModule  # noqa: F401
from tests.test_two_series import FCITX5_FOR_BOTH, LOTUS_MAKEFILE, RESOLUTE, SERIES_MK, OnMainForResolute
from tests.test_upload import LIST, change, changelog, control, git

SOURCES = ("caramos-ky-so", "caramos-artwork")
MAKEFILE = """\
PACKAGE := {source}
include ../series.mk
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)
"""


class Resolute(Case):
    def two_series(self, files: dict[str, str]) -> None:
        """The small packages build for both series, the Xfce plugin only for noble."""

        change(self.repo, {
            "packages/series.mk": SERIES_MK,
            **{f"packages/{source}/Makefile": MAKEFILE.format(source=source) for source in SOURCES},
            f"packages/{PLUGIN}/debian/changelog": changelog(PLUGIN, "2.21.0"),
            f"packages/{PLUGIN}/debian/control": control(PLUGIN, PLUGIN), **files})
        self.set_up_world()


class OnTheTestPpa(Resolute):
    def test_the_chain_for_the_other_series(self) -> None:
        self.two_series({})
        code, out = self.upload_test("--series", "resolute")
        self.assertEqual(code, 0, out)
        self.assertEqual([(source, version) for _, source, version in self.sent],
                         [("caramos-ky-so", "0.1.1+26.04.1"), ("caramos-artwork", "0.1+26.04.1"),
                          ("caramos-desktop", "1.7.0~test4-0caramos1+26.04.1"),
                          ("caramos-ota", "1.7.0~test4-0caramos1+26.04.1")])
        self.assertIn(f"left out: {PLUGIN} is built for noble only, not for resolute", out)
        self.assertEqual({"resolute"}, {self.launchpad.entries[ppa.TEST, source][0]["series"]
                                        for _, source, _ in self.sent})
        self.assertEqual(self.upload_test("--series", "resolute")[0], 0)
        self.assertEqual(len(self.sent), 4, "a second run has nothing left to send")

    def test_the_packages_without_a_debian_folder(self) -> None:
        """No index of resolute has their names before the first chain. Lotus is made for resolute alone."""

        self.launchpad.binaries.update({"fcitx5": ppa._list_tool.BINARIES["fcitx5"],
                                        "fcitx5-lotus": ("fcitx5-lotus",)})
        self.two_series({"packages/fcitx5/Makefile": FCITX5_FOR_BOTH,
                         "packages/fcitx5-lotus/Makefile": LOTUS_MAKEFILE})
        code, out = self.upload_test("--series", "resolute")
        self.assertEqual(code, 0, out)
        self.assertEqual([("caramos-ky-so", "0.1.1+26.04.1"), ("fcitx5", "5.1.7-1build3+caramos2+26.04.1"),
                          ("fcitx5-lotus", "7.1.2-1+26.04.1"), ("caramos-artwork", "0.1+26.04.1")],
                         [(source, version) for _, source, version in self.sent][:4])
        self.sent.clear()
        code, out = self.upload_test(n="5")
        self.assertEqual(code, 0, out)
        self.assertNotIn("fcitx5-lotus", self.sources())
        self.assertIn("left out: fcitx5-lotus is built for resolute only, not for noble", out)

    def test_without_a_package_that_waits_for_the_owner(self) -> None:
        """Broadcom's licence: the evening goes on without that package, and nobody can send it alone."""

        self.two_series({})
        with mock.patch.dict(ppa._list_tool.WAITING, {"caramos-ky-so": "its licence is not agreed to"}):
            code, out = self.upload_test("--series", "resolute")
            self.assertEqual(code, 0, out)
            self.assertEqual(["caramos-artwork", "caramos-desktop", "caramos-ota"], self.sources())
            self.assertIn("left out: caramos-ky-so: its licence is not agreed to", out)
            for archive in (ppa.MAIN, ppa.TEST):
                with self.assertRaisesRegex(upload.Refused, "caramos-ky-so goes to no PPA yet: its licence"):
                    upload.read_job(self.repo, "caramos-ky-so", archive, None, launchpad=self.launchpad)

    def test_the_names_come_from_its_own_index(self) -> None:
        now = release.OnPpa(ppa.TEST, self.launchpad, RESOLUTE)
        self.assertEqual({"unrelated": "unrelated"}, now.sources())   # noble's has had packages for years
        for archive, source in ((ppa.MAIN, "fcitx5"), (ppa.TEST, "caramos-ky-so")):
            self.launchpad.put(archive, source, "1+26.04.1", series="resolute")
        self.assertEqual({"unrelated", "caramos-ky-so", *self.launchpad.binaries["fcitx5"]},
                         set(release.OnPpa(ppa.TEST, self.launchpad, RESOLUTE).sources()))

    def test_never_on_the_main_ppa(self) -> None:
        code, out = self.upload("--series", "resolute")
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("--series is for the test PPA only", out)


class ReleaseTwo(OnMainForResolute, Resolute):
    def setUp(self) -> None:
        super().setUp()
        self.answer = "2.0.0"
        self.landing = (200, "no-store", b'{"schema": 1, "release": "2.0.0", "percent": 100}')
        listing = json.loads((self.repo / LIST).read_text())
        listing.update(release="2.0.0", packages={"caramos-ky-so": "0.1.1+26.04.1"})
        self.two_series({
            **{f"packages/{name}/debian/changelog": changelog(name, "2.0.0-0caramos1", "resolute")
               for name in ("caramos-ota", "caramos-desktop")},
            LIST: json.dumps(listing)})

    def fresh_world(self) -> None:
        super().fresh_world()
        self.github.answers["git/ref/heads/caramos-2.0"] = {"object": {"type": "commit", "sha": self.head}}
        self.names_a_pair("2.0.0")
        self.github.answers["git/ref/tags/ota-2.0.0"] = None
        for source, version in (("caramos-ky-so", "0.1.1+26.04.1"), ("caramos-artwork", "0.1+26.04.1"),
                                ("caramos-desktop", "2.0.0~test3-0caramos1"), ("caramos-ota", "2.0.0~test3-0caramos1")):
            self.launchpad.put(ppa.TEST, source, version, series="resolute", commit=self.head)

    def test_the_number_says_the_series(self) -> None:
        code, out = self.run_release("upload", "--ppa", "main", "--version", "2.0.0", "--main-takes", "resolute")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.sent, [(ppa.MAIN, "caramos-ky-so", "0.1.1+26.04.1"),
                                     (ppa.MAIN, "caramos-artwork", "0.1+26.04.1"),
                                     (ppa.MAIN, "caramos-desktop", "2.0.0-0caramos1"),
                                     (ppa.MAIN, "caramos-ota", "2.0.0-0caramos1")])

    def test_the_tag_needs_the_word_too(self) -> None:
        git(self.repo, "remote", "add", "origin", "git@github.com:VN-Linux-Family/CaramOS.git")
        git(self.repo, "tag", "v1.6.0")
        for words, said in (((), True), (("--main-takes", "resolute"), False)):
            code, out = self.run_release("tag", "2.0.0", *words)
            self.assertEqual(1, code, out)   # this repository of the tests lacks a lot for a tag
            self.assertEqual(said, "the main PPA takes nothing for resolute" in out, out)

    def test_not_without_a_word_of_its_own(self) -> None:
        code, out = self.run_release("upload", "--ppa", "main", "--version", "2.0.0")
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("the main PPA takes nothing for resolute (CaramOS 2.x) without a word of its own", out)


if __name__ == "__main__":
    unittest.main()
