"""One repository, two Ubuntu series: which version goes to whose computers (tools/release/two_series.py), and what
upload.py does with --series. dpkg itself is asked about the examples of README.md, "Two series"."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import home_pair
import ppa
import two_series
import upload
from tests.test_upload import (LIST, check_run, OTA_LIB, STAMP_FILES, TOP, Case, Sending, change, changelog,  # noqa: F401
                               setUpModule, tearDownModule, with_the_stamp)

README = Path(__file__).resolve().parents[1] / "README.md"
RESOLUTE = ppa.BY_UBUNTU["resolute"]
KY_SO = "packages/caramos-ky-so/"
MAKEFILE = """\
PACKAGE := caramos-ky-so
include ../series.mk
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)
"""
SERIES_MK = """\
SERIES ?= noble
SERIES_SUFFIX := $(if $(filter resolute,$(SERIES)),+26.04.1)
.PHONY: print-version
print-version:
\t@printf '%s %s\\n' '$(PACKAGE)' '$(VERSION)'
"""
LOTUS_MAKEFILE = """\
PACKAGE := fcitx5-lotus
SERIES ?= resolute
include ../series.mk
ifeq ($(SERIES),noble)
$(error fcitx5-lotus is not built for noble)
endif
VERSION := 7.1.2-1$(SERIES_SUFFIX)
"""
FCITX5_FOR_BOTH = "PACKAGE := fcitx5\ninclude ../series.mk\nVERSION := 5.1.7-1build3+caramos2$(SERIES_SUFFIX)\n"
OWN_ENTRY = "series/resolute/changelog-entry.txt"   # of a package that is made of another source for resolute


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


class OnMainForResolute:
    """What GitHub says of a release for resolute: green on both Ubuntus, no ISO build of its own, and a tag that names the
    two ISOs built on our own machine."""

    def required(self) -> list[str]:
        return [*(name for name in super().required() if name not in upload.ISO_BUILDS),
                *(name for names in upload.NEWER_CHECKS.values() for name in names)]

    def names_a_pair(self, version: str, message: str | None = None, tag: str = "") -> None:
        if message is None:
            message = f"CaramOS {version}\n\n" + home_pair.lines(version, {"cinnamon": "a" * 64, "xfce": "b" * 64}) + "\n"
        self.github.answers[f"git/ref/tags/{tag or 'v' + version}"] = {"object": {"type": "tag", "sha": "e" * 40}}
        runs = self.github.answers["actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"]
        runs["workflow_runs"][0]["head_branch"] = "caramos-2.0"
        self.github.answers[f"git/tags/{'e' * 40}"] = {"object": {"type": "commit", "sha": self.head}, "message": message}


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
            folder = Path(command[command.index("-C") + 1])
            path = folder / "debian/changelog"
            path.write_text(path.read_text().replace("(0.1.2) noble;", "(0.1.2+26.04.1) resolute;", 1))
            if (folder / OWN_ENTRY).exists():
                path.write_text(f"caramos-ky-so (0.1.2+26.04.1) resolute; urgency=medium\n\n"
                                f"{(folder / OWN_ENTRY).read_text()}\n -- A <a@example.invalid>  now\n")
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

    def test_a_source_of_its_own_for_resolute(self) -> None:
        """Its .changes is made of the entry in series/resolute, so the tested commit has to stand there."""

        self.head = change(self.repo, {KY_SO + OWN_ENTRY: "  * Another source.\n"})
        self.set_up_world()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = upload.main([self.folder, "--ppa", "test", "--series", "resolute", "--key", "x@example.invalid"],
                               world=self.world, top=self.repo, cache=self.cache)
        self.assertEqual(0, code, out.getvalue())
        self.assertEqual([self.head], ppa.COMMIT_LINE.findall(self.sent[0]))

    def warnings(self) -> list[str]:
        self.assert_good()
        return [line for line in self.printed.splitlines() if line.startswith("warning: ")]

    def test_noble_has_a_higher_one(self) -> None:
        """apt compares the numbers only: a computer that goes from noble to resolute would keep noble's build."""

        self.assertEqual([], self.warnings())
        self.launchpad.put(self.archive, "caramos-ky-so", "0.1.5")
        found = self.warnings()
        self.assertEqual(1, len(found), found)
        self.assertIn("caramos-ky-so 0.1.5 for noble is higher than 0.1.2+26.04.1 for resolute", found[0])
        self.launchpad.entries[self.archive, "caramos-ky-so"][0]["status"] = "Deleted"
        self.assertEqual([], self.warnings())

    def test_a_package_of_noble_only(self) -> None:
        change(self.repo, {KY_SO + "Makefile": MAKEFILE.replace("include ../series.mk\n", "")})
        with self.assertRaisesRegex(upload.Refused, "does not read packages/series.mk"):
            self.job()


class TheBranchOfTwo(SingleForResolute):
    """HEAD is on caramos-2.0 only: what is made there goes to the computers of resolute, never to noble's."""

    def set_up_world(self) -> None:
        super().set_up_world()
        for branch, status in (("caramos-2.0", "identical"), ("caramos-1.7-packages", "ahead"), ("main", "ahead")):
            self.github.answers[f"compare/{branch}...{self.head}"] = {"status": status}

    def test_noble_s_package_is_refused_from_there(self) -> None:
        job = upload.read_job(self.repo, self.folder, self.archive, None, launchpad=self.launchpad)
        checks = upload._Checks(job, self.world, contextlib.ExitStack(), None)
        checks.check_on_github()
        self.assertEqual([3], [refusal.check for refusal in checks.refusals])
        self.assertIn("is on neither caramos-1.7-packages nor main on GitHub", checks.refusals[0].text)

    def test_the_patches_of_that_branch(self) -> None:
        """main's run tried main's patches, against Mint 22's Cinnamon alone."""

        def reasons(branch: str, **run: str) -> list[str]:
            answer = self.github.answers["actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"]
            answer["workflow_runs"][0].update(run)
            job = self.job()._replace(folder="caramos-desktop", source="caramos-desktop")
            checks = upload._Checks(job, self.world, contextlib.ExitStack(), None)
            checks.branch = branch
            checks.check_patches()
            self.world.answers.clear()
            return [refusal.text for refusal in checks.refusals]
        found = reasons("caramos-2.0", head_branch="main")
        self.assertEqual(1, len(found), found)
        self.assertIn("cinnamon-patches.yml has no finished run on caramos-2.0. Start a run: gh workflow run "
                      "cinnamon-patches.yml -R VN-Linux-Family/CaramOS --ref caramos-2.0", found[0])
        self.assertEqual([], reasons("main", head_branch="main"))
        self.assertEqual([], reasons("caramos-2.0", head_branch="caramos-2.0"))
        self.assertIn("--ref main", reasons("main", head_branch="caramos-2.0")[0])

    def test_make_in_the_folder_of_the_package(self) -> None:
        """`make -C packages/caramos-ky-so upload-test SERIES=resolute`: its Makefile does not hand the series on."""

        command = [self.folder, "--ppa", "test", "--key", "x@example.invalid"]
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                mock.patch.dict(os.environ, {"MAKEFLAGS": " -- N= SERIES=resolute"}):
            self.assertEqual(0, upload.main(command, world=self.world, top=self.repo, cache=self.cache), out.getvalue())
        self.assertIn("Distribution: resolute\n", self.sent[0])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said, \
                mock.patch.dict(os.environ, {"MAKEFLAGS": " -- SERIES=resolut"}):
            self.assertEqual(1, upload.main(command, world=self.world, top=self.repo, cache=self.cache))
        self.assertIn("SERIES=resolut: CaramOS is built for noble and resolute", said.getvalue())


class SingleForResoluteOnMain(OnMainForResolute, SingleForResolute):
    archive, ota = ppa.MAIN, "1.7.0-0caramos1"

    def set_up_world(self) -> None:
        super().set_up_world()
        self.world.main_takes = "resolute"
        self.names_a_pair("1.7.0")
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

    def test_not_without_a_word_of_its_own(self) -> None:
        self.world.main_takes = ""
        self.assert_one(1, "the main PPA takes nothing for resolute (CaramOS 2.x) without a word of its own")

    def test_nothing_is_built_or_sent_without_the_word(self) -> None:
        """The person types the version, as always, and never says that 2.x is to go out."""

        command = [self.folder, "--ppa", "main", "--series", "resolute", "--key", "x@example.invalid"]
        with contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(said):
            code = upload.main(command, world=self.world, top=self.repo, cache=self.cache)
        self.assertEqual((1, []), (code, self.sent), said.getvalue())
        self.assertIn("MAIN_TAKES=resolute", said.getvalue())

    def test_the_last_step_refuses_too(self) -> None:
        """Whatever the checks said, and whoever calls it."""

        self.world.main_takes, done = "", []
        self.world.do = lambda *step: done.append(step) or 0
        with self.assertRaisesRegex(upload.Refused, "takes nothing for resolute"):
            upload.send(self.job(), self.repo / "x.changes", self.world)
        self.assertEqual([], done)

    test_a_source_of_its_own_for_resolute = None
    test_it_is_built_and_sent_for_resolute = None
    test_a_makefile_that_builds_for_noble_all_the_same = None


class SingleForNoble(Case):
    """A new number for noble while resolute's build of the package has the one before."""

    folder, n = "caramos-ky-so", None

    def test_resolute_stays_below(self) -> None:
        change(self.repo, {KY_SO + "debian/changelog": changelog("caramos-ky-so", "0.1.5")})
        self.set_up_world()
        self.assert_good()
        self.assertNotIn("warning: ", self.printed)   # there is no resolute yet
        self.launchpad.put(self.archive, "caramos-ky-so", "0.1.4+26.04.1", series="resolute")
        self.assert_good()
        self.assertIn("warning: check 2: caramos-ky-so 0.1.5 for noble is higher than 0.1.4+26.04.1 for resolute",
                      self.printed)
        self.launchpad.put(self.archive, "caramos-ky-so", "0.1.5+26.04.1", series="resolute")
        self.assert_good()
        self.assertNotIn("warning: ", self.printed)


class LotusAlone(Case):
    """fcitx5-lotus is made for resolute only, and has no debian/ in git: its Makefile says the series."""

    folder, n = "fcitx5-lotus", None

    def setUp(self) -> None:
        super().setUp()
        self.launchpad.binaries["fcitx5-lotus"] = ("fcitx5-lotus",)
        change(self.repo, {"packages/series.mk": SERIES_MK, "packages/fcitx5-lotus/Makefile": LOTUS_MAKEFILE,
                           "packages/fcitx5-lotus/changelog-entry.txt": "  * For resolute.\n",
                           "packages/fcitx5/Makefile": FCITX5_FOR_BOTH})
        self.set_up_world()

    def test_it_needs_no_word_about_the_series(self) -> None:
        for series in (None, "resolute"):
            job = upload.read_job(self.repo, self.folder, self.archive, None, series=series, launchpad=self.launchpad)
            self.assertEqual(("7.1.2-1+26.04.1", RESOLUTE, True, frozenset({"fcitx5-lotus"})),
                             (job.version, job.series, job.own, job.binaries))
        self.assert_good()

    def test_never_for_noble(self) -> None:
        with self.assertRaisesRegex(upload.Refused, "packages/fcitx5-lotus is made for resolute, not for noble"):
            upload.read_job(self.repo, self.folder, self.archive, None, series="noble", launchpad=self.launchpad)

    def test_the_names_before_the_first_upload_for_resolute(self) -> None:
        """Without them nobody could say when it has arrived. What an index has is asked first."""

        def names() -> frozenset[str]:
            return upload.read_job(self.repo, "fcitx5", self.archive, None, series="resolute",
                                   launchpad=self.launchpad).binaries
        self.assertEqual(frozenset(ppa._list_tool.BINARIES["fcitx5"]), names())
        self.launchpad.put(ppa.TEST, "fcitx5", "5.1.7-1build3+caramos2+26.04.1", series="resolute")
        self.assertEqual(frozenset(self.launchpad.binaries["fcitx5"]), names())


STAMP = (TOP / STAMP_FILES[0]).read_text(encoding="utf-8")


@unittest.skipUnless('"--series"' in STAMP, "tools/build/stamp_test_build.py has no --series in this tree")
class TheRealStamp(Sending, Case):
    """The stamp writes the version, the series and the list of a test build; upload.py says them before, by itself.
    Sending runs the real stamp, and the .changes says what it wrote."""

    folder = "caramos-desktop"

    def tree(self, release: str) -> None:
        series = ppa._list_tool.series_table.of_release(release)
        listing = json.loads(with_the_stamp(self.repo)[LIST])
        listing.update(release=release, packages={"caramos-ky-so": "0.1.1" + series.version_suffix})
        change(self.repo, {
            **with_the_stamp(self.repo), "packages/series.mk": SERIES_MK,
            **{f"packages/{name}/debian/changelog": changelog(name, f"{release}-0caramos1", series.ubuntu)
               for name in ("caramos-ota", "caramos-desktop")},
            **{f"packages/{name}/Makefile": MAKEFILE.replace("caramos-ky-so", name)
               for name in ("caramos-ky-so", "caramos-artwork")},
            KY_SO + "debian/changelog": changelog("caramos-ky-so", "0.1.2"),
            "packages/fcitx5/Makefile": FCITX5_FOR_BOTH, LIST: json.dumps(listing)})
        self.set_up_world()
        self.launchpad.binaries["fcitx5"] = ppa._list_tool.BINARIES["fcitx5"]
        for name, version in (("caramos-ky-so", "0.1.2"), ("caramos-artwork", "0.1"),
                              ("fcitx5", "5.1.7-1build3+caramos2")):
            for row in ppa.BY_UBUNTU.values():
                self.launchpad.put(ppa.TEST, name, version + row.version_suffix, series=row.ubuntu, commit=self.head)

    def check(self, release: str, *args: str) -> tuple[str, str]:
        """(version, series) of what is sent."""

        self.tree(release)
        job = upload.read_job(self.repo, self.folder, self.archive, self.n, series=args[-1] if args else None,
                              launchpad=self.launchpad)
        self.send_it(*args)
        found = dict(re.findall(r"^(Version|Distribution): (.+)$", self.sent[0], re.MULTILINE))
        self.assertEqual((job.version, job.series.ubuntu), (found["Version"], found["Distribution"]))
        checks = upload._Checks(job, self.world, contextlib.ExitStack(), None)
        checks._tree = self.repo
        self.assertEqual(checks.listed(), json.loads(self.copy["list"])["packages"])
        return job.version, job.series.ubuntu

    def test_today_s_tree(self) -> None:
        self.assertEqual(("1.7.0~test3-0caramos1", "noble"), self.check("1.7.0"))

    def test_today_s_tree_for_resolute(self) -> None:
        self.assertEqual(("1.7.0~test3-0caramos1+26.04.1", "resolute"), self.check("1.7.0", "--series", "resolute"))

    def test_a_tree_of_two(self) -> None:
        self.assertEqual(("2.0.0~test3-0caramos1", "resolute"), self.check("2.0.0"))


class ReleaseTwo(OnMainForResolute, Case):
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
        self.world.main_takes = "resolute"
        self.names_a_pair("2.0.0")
        self.github.answers["git/ref/tags/ota-2.0.0"] = None
        for source, version in (("caramos-ky-so", "0.1.2+26.04.1"), ("caramos-desktop", "2.0.0-0caramos1")):
            self.launchpad.put(ppa.MAIN, source, version, series="resolute")
        self.launchpad.put(ppa.TEST, "caramos-ota", "2.0.0~test1-0caramos1", series="resolute", commit=self.head)

    def test_the_changelog_says_the_series(self) -> None:
        job = self.job()
        self.assertEqual(("2.0.0-0caramos1", RESOLUTE, True), (job.version, job.series, job.own))
        self.assert_good()

    def test_a_tag_that_names_no_pair(self) -> None:
        """GitHub builds no ISO of 2.x: without the pair nothing shows that this commit makes one."""

        for message in ("CaramOS 2.0.0\n", "CaramOS 2.0.0\n\nCaramOS-2.0.0-cinnamon-amd64.iso\n",
                        "CaramOS 2.0.0\n\n" + home_pair.lines("1.7.0", {"cinnamon": "a" * 64, "xfce": "b" * 64}),
                        "CaramOS 2.0.0\n\n" + home_pair.lines("2.0.0", {"cinnamon": "a" * 64, "xfce": "b" * 63})):
            with self.subTest(message=message):
                self.world.answers.clear()
                self.names_a_pair("2.0.0", message)
                self.assert_one(4, "GitHub builds no ISO of CaramOS 2.x")
        self.world.answers.clear()
        self.github.answers["git/ref/tags/v2.0.0"] = {"object": {"type": "commit", "sha": self.head}}
        self.assert_one(4, "the tag v2.0.0 names no ISOs")

    def test_the_checks_on_the_other_ubuntu(self) -> None:
        """All of 1.x's, less the ISO builds of GitHub, and those on Ubuntu 26.04 besides."""

        for name, file in (("resolute, tools", "resolute.yml"), ("xfce4-panel for resolute, built like Launchpad + lintian",
                                                                 "resolute-builds.yml"),
                           ("caramos-ota tests + .deb (as root, like the ISO build)", "pr-checks.yml"),
                           ("tables", "adoption-tables.yml")):
            with self.subTest(name=name):
                self.world.answers.clear()
                self.set_check_runs([check_run(other, number=index + 1) for index, other in enumerate(self.required())
                                     if other != name])
                self.assert_one(4, f"{name}: no run on this commit", f"gh workflow run {file} ", "--ref caramos-2.0")

    def test_a_trial_version_ends_first(self) -> None:
        change(self.repo, {"packages/caramos-ota/series/resolute/TRIAL": "On trial.\n"})
        checks = upload._Checks(self.job(), self.world, contextlib.ExitStack(), None)
        checks.check_version()
        self.assertEqual(1, len(checks.refusals))
        self.assertIn("would stay on the test PPA", checks.refusals[0].text)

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
    def test_the_checks_of_a_newer_series_are_in_the_workflows(self) -> None:
        """Both files run on a push of the branch that 2.x is made on: a run of a pull request does not count."""

        folder = TOP / ".github/workflows"
        suites = (folder / "resolute.yml").read_text(encoding="utf-8")
        self.assertIn("    name: resolute, ${{ matrix.suite }}\n", suites)
        names = [f"resolute, {name}" for name in re.findall(r"^          - suite: (.+)$", suites, re.MULTILINE)]
        names += [name for name in re.findall(r"^    name: (.+)$", suites, re.MULTILINE) if "${{" not in name]
        self.assertEqual(sorted(names), sorted(upload.NEWER_CHECKS["resolute.yml"]))
        builds = (folder / "resolute-builds.yml").read_text(encoding="utf-8")
        self.assertIn("    name: ${{ matrix.package }} for resolute, built like Launchpad + lintian\n", builds)
        packages = re.search(r"^        package: \[(.*?)\]$", builds, re.MULTILINE | re.DOTALL)[1]
        self.assertEqual(sorted(f"{name.strip().strip(chr(34))} for resolute, built like Launchpad + lintian"
                                for name in packages.split(",")), sorted(upload.NEWER_CHECKS["resolute-builds.yml"]))
        for text in (suites, builds):
            push = re.search(r"^  push:\n((?:    .*\n)+)", text, re.MULTILINE)[1]
            self.assertRegex(push, rf"""branches: \[.*['"]{re.escape(RESOLUTE.branch)}\*['"]""")
            self.assertRegex(text, r"(?m)^  workflow_dispatch:$")
        self.assertIn('- "packages/caramos-ota/debian/changelog"\n', builds, "every release changes it")

    def test_every_workflow_of_a_release_runs_on_the_branch(self) -> None:
        for file in ("pr-checks.yml", *upload.PATH_FILTERED):
            text = (TOP / ".github/workflows" / file).read_text(encoding="utf-8")
            push = re.search(r"^  push:\n((?:    .*\n)+)", text, re.MULTILINE)[1]
            for row in ppa.BY_UBUNTU.values():
                self.assertRegex(push, rf"""['"]?{re.escape(row.branch)}\*?['"]?[,\]\n]""", file)

    def test_the_branch_is_named_in_one_table(self) -> None:
        for path in [*(TOP / "tools/release").glob("*.py"), TOP / ".github/workflows/build.yml", TOP / "scripts/config.sh"]:
            code = "\n".join(line.partition("#")[0] for line in path.read_text(encoding="utf-8").splitlines())
            self.assertNotRegex(code, r"""["']caramos-2\.0["']""", path.name)

    def test_the_makefile_hands_the_isos_on(self) -> None:
        def tag(*words: str) -> str:
            done = subprocess.run(["make", "-n", "--no-print-directory", "-C", str(TOP), "tag-release", "VERSION=2.0.0", *words],
                                  capture_output=True, text=True, check=True)
            return " ".join(done.stdout.split())
        self.assertTrue(tag("HOME_ISO=/iso/2").endswith("tag '2.0.0' --home-iso '/iso/2' --home-changes '0'"))
        self.assertTrue(tag("HOME_ISO=/iso/2", "HOME_CHANGES=1").endswith("--home-iso '/iso/2' --home-changes '1'"))
        self.assertTrue(tag().endswith("tag '2.0.0'"))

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
