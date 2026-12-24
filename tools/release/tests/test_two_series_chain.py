"""release.py: the whole chain for the computers of resolute, a tree of 1.x on the test PPA and a release 2.0.0 on the
main one. The packages of noble are on both PPAs all the time and are no reason for anything."""

from __future__ import annotations

import json
import unittest

import ppa

from tests.test_release import PLUGIN, Case, setUpModule, tearDownModule  # noqa: F401
from tests.test_two_series import SERIES_MK
from tests.test_upload import LIST, change, changelog, control

SOURCES = ("caramos-ky-so", "caramos-artwork")
MAKEFILE = """\
include ../series.mk
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)
print-version:
\t@echo {source} $(VERSION)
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

    def test_never_on_the_main_ppa(self) -> None:
        code, out = self.upload("--series", "resolute")
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("--series is for the test PPA only", out)


class ReleaseTwo(Resolute):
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
        self.github.answers["git/ref/tags/v2.0.0"] = {"object": {"type": "commit", "sha": self.head}}
        self.github.answers["git/ref/tags/ota-2.0.0"] = None
        for source, version in (("caramos-ky-so", "0.1.1+26.04.1"), ("caramos-artwork", "0.1+26.04.1"),
                                ("caramos-desktop", "2.0.0~test3-0caramos1"), ("caramos-ota", "2.0.0~test3-0caramos1")):
            self.launchpad.put(ppa.TEST, source, version, series="resolute", commit=self.head)

    def test_the_number_says_the_series(self) -> None:
        code, out = self.run_release("upload", "--ppa", "main", "--version", "2.0.0")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.sent, [(ppa.MAIN, "caramos-ky-so", "0.1.1+26.04.1"),
                                     (ppa.MAIN, "caramos-artwork", "0.1+26.04.1"),
                                     (ppa.MAIN, "caramos-desktop", "2.0.0-0caramos1"),
                                     (ppa.MAIN, "caramos-ota", "2.0.0-0caramos1")])


if __name__ == "__main__":
    unittest.main()
