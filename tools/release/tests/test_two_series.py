"""One repository, two Ubuntu series: which version goes to whose computers (tools/release/two_series.py), and what
upload.py does with --series. dpkg itself is asked about the examples of README.md, "Two series"."""

from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import unittest
from pathlib import Path

import ppa
import two_series
import upload
from tests.test_upload import LIST, TOP, Case, Sending, change, changelog, setUpModule, tearDownModule  # noqa: F401

README = Path(__file__).resolve().parents[1] / "README.md"
RESOLUTE = ppa.BY_UBUNTU["resolute"]
KY_SO = "packages/caramos-ky-so/"
MAKEFILE = """\
PACKAGE := caramos-ky-so
include ../series.mk
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)

print-version:
\t@printf '%s %s\\n' '$(PACKAGE)' '$(VERSION)'
"""
SERIES_MK = "SERIES ?= noble\nSERIES_SUFFIX := $(if $(filter resolute,$(SERIES)),+26.04.1)\n"


def higher(left: str, right: str) -> bool:
    """dpkg's own answer; ours (ppa.compare_versions) has to be the same."""

    theirs = subprocess.run(["dpkg", "--compare-versions", left, "gt", right], check=False).returncode == 0
    assert theirs == (ppa.compare_versions(left, right) > 0), (left, right)
    return theirs


class VersionRule(unittest.TestCase):
    def test_the_examples_of_the_readme(self) -> None:
        """Each line `a < b < c` of the section, from the lowest to the highest."""

        section = README.read_text(encoding="utf-8").split("## Two series", 1)[1].split("\n## ", 1)[0]
        lines = [re.findall(r"`([^`]+)`", line) for line in section.splitlines() if line.count("` < `")]
        self.assertGreaterEqual(len(lines), 5)
        for versions in lines:
            for low, high in zip(versions, versions[1:]):
                with self.subTest(f"{low} < {high}"):
                    self.assertTrue(higher(high, low))

    def test_the_suffix_sorts_between_its_number_and_the_next(self) -> None:
        suffix = RESOLUTE.version_suffix
        for number, after in (("0.1.4", "0.1.5"), ("0.1.4", "0.1.4.1"), ("1.7.0-0caramos1", "1.7.0-0caramos2"),
                              ("1.7.0-0caramos1", "1.7.0.1-0caramos1"),
                              ("4.11.7+repack1-0caramos1", "4.11.7+repack1-0caramos2"),
                              ("1.7.0~test3-0caramos1", "1.7.0~test4-0caramos1"),
                              ("1.7.0~test3-0caramos1", "1.7.0-0caramos1")):
            with self.subTest(number):
                self.assertTrue(higher(number + suffix, number))
                self.assertTrue(higher(after, number + suffix))
                self.assertTrue(ppa.valid_version(number + suffix))

    def test_whose_release_it_is(self) -> None:
        for version, ubuntu in (("1.7.0-0caramos1", "noble"), ("1.7.0.2-0caramos3", "noble"),
                                ("2.0.0-0caramos1", "resolute"), ("2.1.0.1-0caramos1", "resolute")):
            for series in ppa.BY_UBUNTU.values():
                with self.subTest(version=version, series=series.ubuntu):
                    self.assertEqual(series.ubuntu == ubuntu, two_series.wrong_release(version, series) is None)
        self.assertIn("not for resolute", two_series.wrong_release("10.0.0-0caramos1", RESOLUTE))

    def test_the_series_of_a_changelog(self) -> None:
        for name, series in (("noble", ppa.OLDEST), ("resolute", RESOLUTE), ("UNRELEASED", ppa.OLDEST),
                             ("jammy", ppa.OLDEST)):
            self.assertEqual(series, two_series.of_changelog(changelog("caramos-ota", "1.0", name)))
        self.assertEqual(ppa.OLDEST, two_series.of_changelog(None))
        with self.assertRaisesRegex(ValueError, "only for noble, resolute"):
            two_series.named("jammy")


class SingleForResolute(Sending, Case):
    """caramos-ky-so 0.1.2, noble's in git, for the computers of resolute."""

    folder, n = "caramos-ky-so", None

    def setUp(self) -> None:
        super().setUp()
        change(self.repo, {KY_SO + "debian/changelog": changelog("caramos-ky-so", "0.1.2"),
                           KY_SO + "Makefile": MAKEFILE, "packages/series.mk": SERIES_MK})
        self.set_up_world()

    def job(self) -> upload.Job:
        return upload.read_job(self.repo, self.folder, self.archive, self.n, series="resolute",
                               launchpad=self.launchpad)

    def _do(self, command: list[str], cwd: Path, environment: dict[str, str]) -> int:
        if command[0] == "make" and "SERIES=resolute" in command:   # what packages/series.mk does in its copy
            path = Path(command[command.index("-C") + 1]) / "debian/changelog"
            path.write_text(path.read_text().replace("(0.1.2) noble;", "(0.1.2+26.04.1) resolute;", 1))
        return super()._do(command, cwd, environment)

    def test_it_has_its_own_version(self) -> None:
        job = self.job()
        self.assertEqual(("0.1.2+26.04.1", RESOLUTE, False), (job.version, job.series, job.own))
        self.assert_good()

    def test_noble_has_the_number_already(self) -> None:
        """Also a higher one: noble's versions say nothing of resolute's."""

        for version in ("0.1.2", "0.1.3"):
            self.launchpad.put(ppa.TEST, "caramos-ky-so", version)
        self.assert_good()

    def test_resolute_had_a_higher_one(self) -> None:
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.3+26.04.1", series="resolute")
        self.assert_one(2, "0.1.3+26.04.1 (Published)")

    def test_the_same_number_went_to_noble(self) -> None:
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2+26.04.1", commit=self.head)
        found = self.refusals()
        self.assertEqual([10], [refusal.check for refusal in found])
        self.assertIn("a PPA takes a number once, whatever its series", found[0].text)

    def test_it_is_built_and_sent_for_resolute(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = upload.main([self.folder, "--ppa", "test", "--series", "resolute", "--key", "x@example.invalid"],
                               world=self.world, top=self.repo, cache=self.cache)
        self.assertEqual(0, code, out.getvalue())
        self.assertIn("Version: 0.1.2+26.04.1\nDistribution: resolute\n", self.sent[0])
        self.assertIn("ppa.py test caramos-ky-so 0.1.2+26.04.1 resolute", out.getvalue())

    def test_a_makefile_that_builds_for_noble_all_the_same(self) -> None:
        self.fields = {"Version": "0.1.2+26.04.1", "Distribution": "noble"}
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
            code = upload.main([self.folder, "--ppa", "test", "--series", "resolute", "--key", "x@example.invalid"],
                               world=self.world, top=self.repo, cache=self.cache)
        self.assertEqual((1, []), (code, self.sent))
        self.assertIn("0.1.2+26.04.1 noble, not caramos-ky-so 0.1.2+26.04.1 resolute: not signed", said.getvalue())

    def test_a_package_of_noble_only(self) -> None:
        change(self.repo, {KY_SO + "Makefile": MAKEFILE.replace("include ../series.mk\n", "")})
        with self.assertRaisesRegex(upload.Refused, "does not read packages/series.mk"):
            self.job()


class SingleForResoluteOnMain(SingleForResolute):
    archive, ota = ppa.MAIN, "1.7.0-0caramos1"

    def set_up_world(self) -> None:
        super().set_up_world()
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2+26.04.1", series="resolute", commit=self.head)

    def test_the_same_number_went_to_noble(self) -> None:
        self.launchpad.put(ppa.MAIN, "caramos-ky-so", "0.1.2+26.04.1")
        self.assert_one(2, "0.1.2+26.04.1 (Published)")

    def test_resolute_had_a_higher_one(self) -> None:
        self.launchpad.put(ppa.MAIN, "caramos-ky-so", "0.1.3+26.04.1", series="resolute")
        self.assert_one(2, "0.1.3+26.04.1 (Published)")

    def test_only_noble_s_was_tested(self) -> None:
        self.launchpad.entries[(ppa.TEST, "caramos-ky-so")] = []
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit=self.head)
        self.assert_one(9, "0.1.2+26.04.1 is not PUBLISHED")

    test_it_is_built_and_sent_for_resolute = None
    test_a_makefile_that_builds_for_noble_all_the_same = None


class ReleaseTwo(Case):
    """caramos-ota 2.0.0: the changelogs in git say resolute, its list is of resolute's suite."""

    folder, archive, n = "caramos-ota", ppa.MAIN, None

    def setUp(self) -> None:
        super().setUp()
        listing = json.loads((self.repo / LIST).read_text())
        listing.update(release="2.0.0", packages={"caramos-ky-so": "0.1.2+26.04.1"})
        change(self.repo, {
            "packages/caramos-ota/debian/changelog": changelog("caramos-ota", "2.0.0-0caramos1", "resolute"),
            "packages/caramos-desktop/debian/changelog": changelog("caramos-desktop", "2.0.0-0caramos1", "resolute"),
            LIST: json.dumps(listing)})
        self.set_up_world()
        self.github.answers["git/ref/tags/v2.0.0"] = {"object": {"type": "commit", "sha": self.head}}
        self.github.answers["git/ref/tags/ota-2.0.0"] = None
        for source, version in (("caramos-ky-so", "0.1.2+26.04.1"), ("caramos-desktop", "2.0.0-0caramos1")):
            self.launchpad.put(ppa.MAIN, source, version, series="resolute")
        self.launchpad.put(ppa.TEST, "caramos-ota", "2.0.0~test1-0caramos1", series="resolute", commit=self.head)

    def test_the_changelog_says_the_series(self) -> None:
        job = self.job()
        self.assertEqual(("2.0.0-0caramos1", RESOLUTE, True), (job.version, job.series, job.own))
        self.assert_good()

    def test_the_number_and_the_series_disagree(self) -> None:
        change(self.repo, {"packages/caramos-ota/debian/changelog":
                           changelog("caramos-ota", "2.0.0-0caramos1", "noble")})
        checks = upload._Checks(self.job(), self.world, contextlib.ExitStack(), None)
        checks.check_version()
        self.assertEqual(["2.0.0-0caramos1 is not for noble: CaramOS 1.x is, and 2.x is for resolute"],
                         [refusal.text for refusal in checks.refusals])

    def test_the_desktop_is_there_for_noble_only(self) -> None:
        self.launchpad.entries[(ppa.MAIN, "caramos-desktop")] = []
        self.launchpad.put(ppa.MAIN, "caramos-desktop", "2.0.0-0caramos1")
        self.assert_one(7, "was sent for noble, not for resolute")


class ReleaseOneAfterTwo(Case):
    folder, archive, n, ota = "caramos-ota", ppa.MAIN, None, "1.7.0-0caramos1"

    def test_a_lower_number_for_noble(self) -> None:
        """A 1.x release while 2.0.0 is out: it goes to computers that are never offered 2.0.0."""

        self.launchpad.put(ppa.MAIN, "caramos-ota", "2.0.0-0caramos1", series="resolute")
        self.assert_good()


class NewSuite(unittest.TestCase):
    def test_a_suite_that_has_nothing_yet(self) -> None:
        def get(url: str) -> bytes:
            raise ppa.NotFound(f"{url}: HTTP 404")

        self.assertEqual({}, ppa.index(ppa.MAIN, get, RESOLUTE))
        with self.assertRaises(ppa.PpaError):   # noble's has been there for years: no answer
            ppa.index(ppa.MAIN, get)


class ThisRepository(unittest.TestCase):
    def test_the_makefile_hands_the_series_on(self) -> None:
        done = subprocess.run(["make", "-n", "--no-print-directory", "-C", str(TOP), "upload-test", "N=1",
                               "SERIES=resolute"], capture_output=True, text=True, check=True)
        self.assertIn("--n '1' ", done.stdout)
        self.assertIn("--series 'resolute'", done.stdout)
        done = subprocess.run(["make", "-n", "--no-print-directory", "-C", str(TOP), "upload-test", "N=1"],
                              capture_output=True, text=True, check=True)
        self.assertNotIn("--series", done.stdout)


if __name__ == "__main__":
    unittest.main()
