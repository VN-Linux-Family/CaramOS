"""release.py: the whole chain in order, and the tag (docs/caramos-1.7-packages/plan-phase-4a-release.md, Task 6).

The world of test_upload.py, with a clock that only sleep() moves: what is "sent" appears on the fake Launchpad minutes
later, is built and offered minutes after that. No test reaches a server, signs, sends, or writes a tag that leaves its
temporary folder.
"""

from __future__ import annotations

import contextlib
import dataclasses
import gzip
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import ppa
import release
import upload

from tests import test_upload as base

TOP = base.TOP
setUpModule, tearDownModule = base.setUpModule, base.tearDownModule
THURSDAY = datetime(2026, 12, 24, 1, 30, tzinfo=timezone.utc)  # 08:30 in Vietnam
PLUGIN = "xfce4-caramos-plugin"
APP_CENTER = "packages/caramos-app-center"
APP_COMMIT = "c" * 40
RUNS = "actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"


class Launchpad(base.Launchpad):
    """Both PPAs, and what becomes of an upload as the clock goes on."""

    def __init__(self, binaries: dict[str, tuple[str, ...]], clock: list[datetime]):
        super().__init__(binaries)
        self.clock = clock
        self.later: list[tuple[datetime, object]] = []
        self.course: dict[str, str] = {}  # source -> what goes wrong with its next upload
        self.silent: tuple[datetime, datetime] | None = None

    def upload(self, archive: str, source: str, version: str, commit: str | None = None, series: str = "noble") -> None:
        course = self.course.get(source, "")
        if course == "never accepted":
            return
        entry = {"version": version, "status": "Pending", "build": "Needs building", "commit": commit, "offered": False,
                 "series": series}

        def appear() -> None:
            self.number += 1
            entry["number"] = self.number
            entry["date"] = self.clock[0].isoformat()
            self.entries.setdefault((archive, source), []).insert(0, entry)

        def built() -> None:
            entry["build"] = {"fails": "Failed to build", "no builder": "Needs building",
                              "dependency": "Dependency wait"}.get(course, "Successfully built")

        def offered() -> None:
            if entry["build"] == "Successfully built":
                for older in self.entries[(archive, source)][1:]:
                    if older["series"] == series:   # Launchpad keeps the newest of each series
                        older.update(status="Superseded", offered=False)
                entry.update(offered=True, lacks=self.binaries[source][-1] if course == "one binary late" else None)

        self.after(3, appear)
        self.after(5, lambda: entry.update(status="Published"))
        self.after(9, built)
        self.after(13, offered)
        if course == "one binary late":
            self.after(41, lambda: entry.update(lacks=None))

    def after(self, minutes: float, what: object) -> None:
        self.later.append((self.clock[0] + timedelta(minutes=minutes), what))

    def _index(self, archive: str, series: str) -> bytes:
        stanzas = [base.stanza(name, "1.0", name) for name in self.others]
        for (where, source), entries in self.entries.items():
            for entry in entries if where == archive else ():
                if entry["offered"] and entry["series"] == series:
                    stanzas += [base.stanza(name, entry["version"], source) for name in self.binaries[source]
                                if name != entry.get("lacks")]
        return gzip.compress("\n".join(stanzas).encode())

    def __call__(self, url: str) -> bytes:
        for item in [item for item in self.later if item[0] <= self.clock[0]]:
            self.later.remove(item)
            item[1]()
        if self.silent and self.silent[0] <= self.clock[0] < self.silent[1]:
            raise ppa.PpaError(f"{url}: no answer after 2 tries (HTTP 503)")
        answer = super().__call__(url)
        if "getPublishedSources" in url:
            dates = {str(entry["number"]): entry.get("date") for entries in self.entries.values() for entry in entries}
            page = json.loads(answer)
            for entry in page["entries"]:
                entry["date_published"] = dates[entry["self_link"].rsplit("/", 1)[1]]
            answer = json.dumps(page).encode()
        return answer


class Case(base.Case):
    """1.7.0 at its tag, everything tested on the test PPA, nothing of it on the main PPA, Thursday morning."""

    archive = ppa.MAIN
    n = None
    ota = "1.7.0-0caramos1"

    def setUp(self) -> None:
        self.clock = [THURSDAY]
        self.sent: list[tuple[str, str, str]] = []
        self.built: list[str] = []
        self.pushed: list[tuple[str, ...]] = []
        self.cut_at: str | None = None      # Ctrl-C in the first pause after this source was sent
        self.cut_in_dput: str | None = None  # Ctrl-C right after its dput
        self.landing = (200, "no-store", b'{"schema": 1, "release": "1.7.0", "percent": 100}')
        self.app_answers: dict[str, object] = {}
        super().setUp()
        self.answer = "1.7.0"

    def set_up_world(self) -> None:
        lp = Launchpad({**self.launchpad.binaries, PLUGIN: (PLUGIN,), "caramos-business": ("caramos-business",),
                        "caramos-gtk-trim": ("caramos-gtk-trim",)}, self.clock)
        lp.entries, lp.number = self.launchpad.entries, self.launchpad.number
        self.launchpad = lp
        self.world = dataclasses.replace(self.world, launchpad=lp, now=lambda: self.clock[0])
        self.fresh_world()

    def fresh_world(self) -> None:
        """Everything right for HEAD: its checks, its tag, its test builds."""

        self.fresh_github()
        for source, version in (("caramos-artwork", "0.1"), ("caramos-desktop", "1.7.0~test3-0caramos1"),
                                ("caramos-ota", "1.7.0~test3-0caramos1")):
            self.launchpad.entries[(ppa.TEST, source)] = []
            self.launchpad.put(ppa.TEST, source, version, commit=self.head)

    def fresh_github(self) -> None:
        self.head = base.git(self.repo, "rev-parse", "HEAD")
        gh = self.github
        self.set_check_runs([base.check_run(name, number=index + 1) for index, name in enumerate(self.required())])
        gh.answers[RUNS] = {"total_count": 1, "workflow_runs": [{
            "id": 7, "conclusion": "success", "html_url": "https://github.com/x/7",
            "run_started_at": "2026-12-24T01:00:00Z"}]}
        gh.answers["issues?state=open&per_page=100&page=1"] = []
        gh.answers["git/ref/heads/main"] = {"object": {"type": "commit", "sha": self.head}}
        gh.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": self.head}}
        gh.answers["git/ref/tags/ota-1.7.0"] = None
        gh.answers[f"compare/caramos-1.7-packages...{self.head}"] = {"status": "identical"}
        gh.answers[f"compare/caramos-2.0...{self.head}"] = {"status": "diverged"}

    # ---- the fakes ----

    def _git(self, *args: str) -> str:
        if args[0] == "push":
            self.pushed.append(args)
            return ""
        return super()._git(*args)

    def _build(self, job: upload.Job, world: upload.World, work: Path) -> Path:
        self.assertEqual(list(work.iterdir()), [], "a folder of its own")
        self.built.append(job.folder)
        changes = work / f"{job.source}_source.changes"
        changes.write_text(job.version)
        self.work = work
        return changes

    def _send(self, job: upload.Job, changes: Path, world: upload.World) -> None:
        self.assertEqual(changes.read_text(), job.version)
        self.sent.append((job.ppa, job.source, job.version))
        self.launchpad.upload(job.ppa, job.source, job.version, job.commit, job.series.ubuntu)
        if job.source == self.cut_in_dput:
            self.cut_in_dput = None
            raise KeyboardInterrupt

    def _sleep(self, seconds: float) -> None:
        if self.cut_at and self.sent and self.sent[-1][1] == self.cut_at:
            self.cut_at = None
            raise KeyboardInterrupt
        self.clock[0] += timedelta(seconds=seconds)
        self.assertLess(self.clock[0], THURSDAY + timedelta(days=9), "it waits for ever")

    def _app_center(self, path: str) -> object:
        return self.app_answers.get(path)

    def run_release(self, *args: str) -> tuple[int, str]:
        """One run of the program: what it asked before is forgotten."""

        outside = release.Outside(
            world=dataclasses.replace(self.world, answers={}), app_center=self._app_center,
            landing=lambda url: self.landing, build=self._build, send=self._send, sleep=self._sleep,
            cache=self.tmp / "cache")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = release.main(list(args), outside=outside, top=self.repo)
        leftovers = [path.name for path in (self.tmp / "cache").glob("*") if path.name not in ("sent", "lock")]
        self.assertEqual(leftovers, [], "the build folders are removed, whatever happened")
        return code, out.getvalue()

    def upload(self, *args: str) -> tuple[int, str]:
        return self.run_release("upload", "--ppa", "main", "--version", "1.7.0", *args)

    def upload_test(self, *args: str, n: str = "4") -> tuple[int, str]:
        return self.run_release("upload", "--ppa", "test", "--n", n, *args)

    def sources(self) -> list[str]:
        return [source for _, source, _ in self.sent]

    def add_plugin(self, distribution: str = "noble") -> None:
        base.change(self.repo, {
            f"packages/{PLUGIN}/debian/changelog": base.changelog(PLUGIN, "2.21.0", distribution),
            f"packages/{PLUGIN}/debian/control": base.control(PLUGIN, PLUGIN)})
        self.fresh_world()
        self.launchpad.put(ppa.MAIN, PLUGIN, "2.0.0")
        self.launchpad.put(ppa.TEST, PLUGIN, "2.21.0", commit=self.head)

    def rebuild_desktop(self) -> None:
        """1.7.0 is out but for a caramos-desktop that Launchpad could not build; -0caramos2 on a later commit."""

        released = self.head
        path = "packages/caramos-desktop/debian/changelog"
        base.git(self.repo, "tag", "v1.7.0")
        base.change(self.repo, {path: base.changelog("caramos-desktop", "1.7.0-0caramos2")
                                + (self.repo / path).read_text()})
        self.fresh_world()
        self.github.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": released}}
        self.launchpad.put(ppa.MAIN, "caramos-artwork", "0.1")
        self.launchpad.put(ppa.MAIN, "caramos-ota", "1.7.0-0caramos1")
        self.launchpad.put(ppa.MAIN, "caramos-desktop", "1.7.0-0caramos1", build="Failed to build")


class Order(Case):
    def groups(self) -> list[list[str]]:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            groups = release.chain(self.repo, release.OnPpa(ppa.MAIN, self.launchpad, ppa.OLDEST))
        self.printed = out.getvalue()
        return groups

    def test_the_order(self):
        base.change(self.repo, {
            "packages/caramos-business/debian/changelog": base.changelog("caramos-business", "0.4.3"),
            "packages/caramos-business/debian/control": base.control("caramos-business", "caramos-business"),
            "packages/caramos-gtk-trim/debian/changelog": base.changelog("caramos-gtk-trim", "1.0.0", "UNRELEASED"),
            "packages/caramos-gtk-trim/debian/control": base.control("caramos-gtk-trim", "caramos-gtk-trim")})
        self.add_plugin()
        self.assertEqual(self.groups(), [["caramos-business", PLUGIN], ["caramos-artwork"], ["caramos-desktop"],
                                         ["caramos-ota"]])
        self.assertIn("caramos-gtk-trim", self.printed)
        self.assertIn("UNRELEASED", self.printed)
        self.launchpad.put(ppa.MAIN, "caramos-artwork", "0.1")  # there already: left out
        self.assertEqual(self.groups()[1:], [["caramos-desktop"], ["caramos-ota"]])
        self.launchpad.put(ppa.MAIN, "caramos-business", "0.4.3")
        self.launchpad.put(ppa.MAIN, PLUGIN, "2.21.0")
        self.launchpad.entries[(ppa.MAIN, PLUGIN)].pop()  # the superseded 2.0.0
        self.assertEqual(self.groups(), [["caramos-desktop"], ["caramos-ota"]])

    def test_two_folders_of_one_source(self):
        # packages/veyon is older than packages/veyon/4.11, which the PPA has: neither is sent, and "Superseded"
        # of the old one stops nothing.
        self.launchpad.put(ppa.MAIN, "veyon", "4.7.5+repack1-1ubuntu5+caramos1", status="Superseded")
        self.assertEqual(self.groups()[0], ["caramos-artwork"])
        base.change(self.repo, {"packages/veyon/4.11/debian/changelog":
                                base.changelog("veyon", "4.11.8+repack1-0caramos1")})
        self.assertEqual(self.groups()[0], ["veyon/4.11"])

    def test_the_whole_release_goes_out_in_order(self):
        self.add_plugin()
        code, out = self.upload()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.sent, [(ppa.MAIN, PLUGIN, "2.21.0"), (ppa.MAIN, "caramos-artwork", "0.1"),
                                     (ppa.MAIN, "caramos-desktop", "1.7.0-0caramos1"),
                                     (ppa.MAIN, "caramos-ota", "1.7.0-0caramos1")])
        self.assertEqual(self.built, self.sources(), "all built and signed at the start")
        self.assertEqual(len(self.questions), 2)
        table = out[out.rindex("On ppa:"):]
        for name in (PLUGIN, "caramos-artwork", "caramos-desktop", "caramos-ota"):
            self.assertRegex(table, rf"{name} +\S+ +PUBLISHED")
        self.assertEqual(self.upload()[0], 0)
        self.assertEqual((len(self.sent), len(self.questions)), (4, 2), "a run when all is done does nothing")

    def test_the_test_ppa(self):
        self.add_plugin()
        self.launchpad.entries[(ppa.TEST, PLUGIN)] = []
        self.launchpad.entries[(ppa.TEST, "caramos-artwork")] = []
        code, out = self.upload_test()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.sent, [(ppa.TEST, PLUGIN, "2.21.0"), (ppa.TEST, "caramos-artwork", "0.1"),
                                     (ppa.TEST, "caramos-desktop", "1.7.0~test4-0caramos1"),
                                     (ppa.TEST, "caramos-ota", "1.7.0~test4-0caramos1")])
        self.assertEqual(self.questions, [], "the test PPA asks nothing, at any hour")

    def test_together_on_the_test_ppa(self):
        """All at once, in the same order, then one wait: only machines of ours install from there."""

        self.add_plugin()
        self.launchpad.entries[(ppa.TEST, PLUGIN)] = []
        self.launchpad.entries[(ppa.TEST, "caramos-artwork")] = []
        at: list[datetime] = []
        send = self._send

        def noted(job, changes, world):
            at.append(self.clock[0])
            send(job, changes, world)
        self._send = noted
        code, out = self.upload_test("--together", "--check-only")
        self.assertEqual((code, self.sent), (0, []), out)
        start = self.clock[0]
        code, out = self.upload_test("--together")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.sent, [(ppa.TEST, PLUGIN, "2.21.0"), (ppa.TEST, "caramos-artwork", "0.1"),
                                     (ppa.TEST, "caramos-desktop", "1.7.0~test4-0caramos1"),
                                     (ppa.TEST, "caramos-ota", "1.7.0~test4-0caramos1")])
        self.assertEqual(at, [start] * 4, "nobody waited between them")
        self.assertLess(self.clock[0] - start, timedelta(minutes=20))
        table = out[out.rindex("On ppa:"):]
        for name in (PLUGIN, "caramos-artwork", "caramos-desktop", "caramos-ota"):
            self.assertRegex(table, rf"{name} +\S+ +PUBLISHED")
        self.assertEqual((self.upload_test("--together")[0], self.upload_test()[0], len(self.sent)), (0, 0, 4))

    def test_together_goes_on_after_a_stop(self):
        for again in (("--together",), ()):
            with self.subTest(again):
                self.setUp()
                self.cut_at = "caramos-ota"
                code, out = self.upload_test("--together")
                self.assertEqual((code, self.sources()), (130, ["caramos-desktop", "caramos-ota"]), out)
                code, out = self.upload_test(*again)
                self.assertEqual((code, len(self.sent)), (0, 2), out)
        self.setUp()
        self.launchpad.course["caramos-desktop"] = "fails"
        code, out = self.upload_test("--together")
        self.assertEqual((code, self.sources()), (1, ["caramos-desktop", "caramos-ota"]), out)
        self.assertIn("N=5", out)

    def test_together_leaves_out_no_check_but_the_order(self):
        # Green at the start, red when the packages are built and the first one is about to be sent.
        build = self._build

        def built(job, world, work):
            self.set_check_runs([base.check_run("tools/qa tests", "failure", 900)])
            return build(job, world, work)
        self._build = built
        code, out = self.upload_test("--together")
        self.assertEqual((code, self.built, self.sent), (1, ["caramos-desktop", "caramos-ota"], []), out)
        self.assertIn("check 4", out)
        self.assertNotIn("check 7", out)

    def test_together_never_on_the_main_ppa(self):
        for more in ((), ("--check-only",), ("--any-hour",)):
            code, out = self.upload("--together", *more)
            self.assertEqual((code, self.built, self.sent, self.launchpad.asked), (1, [], [], []), out)
            self.assertIn("--together", out)

    def test_the_arguments(self):
        for args in (("--ppa", "test"), ("--ppa", "test", "--n", "0"), ("--ppa", "test", "--n", "01"),
                     ("--ppa", "test", "--n", "x"), ("--ppa", "test", "--n", ""), ("--ppa", "main"),
                     ("--ppa", "main", "--version", ""), ("--ppa", "main", "--version", "1.7.0~test1"),
                     ("--ppa", "main", "--version", "1.7.0", "--n", "3"),
                     ("--ppa", "test", "--n", "3", "--version", "1.7.0")):
            with self.subTest(args):
                code, out = self.run_release("upload", *args)
                self.assertEqual(code, 1, out)
                self.assertEqual(self.launchpad.asked, [])
        code, out = self.run_release("upload", "--ppa", "main", "--version", "1.7.1")
        self.assertEqual((code, self.built, self.questions), (1, [], []))
        for folder in ("caramos-ota", "caramos-desktop"):
            self.assertIn(f"packages/{folder}/debian/changelog is at release 1.7.0, not 1.7.1", out)

    def test_outside_variables_do_not_reach_a_package_build(self):
        # `make upload-release VERSION=1.7.0` puts VERSION into MAKEFLAGS and the environment: `make source` of fcitx5
        # would build its own source as 1.7.0.
        environment = {"MAKEFLAGS": "-- VERSION=1.7.0", "MAKELEVEL": "1", "VERSION": "1.7.0", "N": "4", "ISO": "1",
                       "TOGETHER": "1", "PPA": "ppa:somebody/else", "PATH": "/bin", "GPG_TTY": "/dev/pts/1"}
        with mock.patch.dict(os.environ, environment, clear=True):
            release.clean_environment()
            self.assertEqual(dict(os.environ), {"PATH": "/bin", "GPG_TTY": "/dev/pts/1"})


class Stops(Case):
    def test_nothing_is_sent_when_one_member_is_refused(self):
        self.launchpad.entries[(ppa.TEST, "caramos-ota")] = []  # the last one was never tested
        code, out = self.upload()
        self.assertEqual((code, self.built, self.sent, self.questions), (1, [], [], []), out)
        self.assertIn("check 9", out)
        self.assertIn("never on ppa:vietnamlinuxfamily/caram-os-test", out)
        self.assertNotIn("check 7", out, "what this chain sends itself is no reason")
        self.assertNotIn("check 8", out)

    def test_check_only_sends_nothing(self):
        code, out = self.upload("--check-only")
        self.assertEqual((code, self.built, self.sent, self.questions), (0, [], [], []), out)
        self.launchpad.entries[(ppa.TEST, "caramos-desktop")] = []
        self.assertEqual(self.upload("--check-only")[0], 1)

    def test_a_reason_that_comes_up_on_the_way(self):
        # Green at the start, red when caramos-desktop is about to be sent.
        def sleep(seconds, real=self._sleep):
            self.set_check_runs([base.check_run("tools/qa tests", "failure", 900)])
            real(seconds)
        self._sleep = sleep
        code, out = self.upload()
        self.assertEqual((code, self.sources()), (1, ["caramos-artwork"]), out)
        self.assertIn("check 4", out)

    def test_waits_until_a_machine_could_install_it(self):
        self.launchpad.course["caramos-desktop"] = "one binary late"
        at: dict[str, datetime] = {}
        send = self._send

        def noted(job, changes, world):
            at[job.source] = self.clock[0]
            send(job, changes, world)
        self._send = noted
        code, out = self.upload()
        self.assertEqual(code, 0, out)
        waited = at["caramos-ota"] - at["caramos-desktop"]
        # 41 minutes until the last binary is in the index, and the minutes that apt's own copy of it may be behind.
        self.assertGreaterEqual(waited, timedelta(minutes=41) + timedelta(seconds=270))
        self.assertLess(waited, timedelta(minutes=55))
        self.assertIn("does not offer caramos-settings-xfce yet", out)

    def test_a_failed_build_stops(self):
        self.launchpad.course["caramos-desktop"] = "fails"
        code, out = self.upload()
        self.assertEqual((code, self.sources()), (1, ["caramos-artwork", "caramos-desktop"]), out)
        self.assertRegex(out, r"https://launchpad\.net/\S+/\+build/\d+")
        self.assertIn("make -C packages/caramos-ota prepare-rebuild PACKAGE=caramos-desktop", out)
        # And at the start of the next run, before a question.
        asked = len(self.questions)
        code, out = self.upload()
        self.assertEqual((code, len(self.sent), len(self.questions)), (1, 2, asked), out)
        self.assertIn("prepare-rebuild PACKAGE=caramos-desktop", out)
        self.assertEqual(self.upload("--check-only")[0], 1, "it stands in the way")
        self.assertNotIn("tables", out)
        self.setUp()
        self.launchpad.course["caramos-ota"] = "fails"
        code, out = self.upload()
        self.assertEqual((code, len(self.sent)), (1, 3), out)
        self.assertIn("prepare-rebuild PACKAGE=caramos-ota", out)
        self.assertIn("the same for caramos-desktop when the adoption tables", out)

    def test_a_failed_build_of_a_single_package_or_a_test(self):
        self.add_plugin()
        self.launchpad.course[PLUGIN] = "fails"
        code, out = self.upload()
        self.assertEqual((code, self.sources()), (1, [PLUGIN]), out)
        self.assertIn("a new number", out)
        self.assertNotIn("prepare-rebuild", out)
        self.sent.clear()
        self.launchpad.course = {"caramos-desktop": "fails"}
        code, out = self.upload_test()
        self.assertEqual((code, self.sources()), (1, ["caramos-desktop"]), out)
        self.assertIn("N=5", out)

    def test_the_next_try_counts_the_trials_of_this_release_only(self):
        """Every release begins at ~test1: what another one used says nothing about the next number."""

        for version in ("1.6.0~test16-0caramos1", "0.1.7.0~test9-0caramos1"):
            for source in ("caramos-desktop", "caramos-ota"):
                self.launchpad.entries[(ppa.TEST, source)].append(
                    {**self.launchpad.entries[(ppa.TEST, source)][0], "version": version, "status": "Superseded",
                     "offered": False, "number": 900 + len(version)})
        self.launchpad.course = {"caramos-desktop": "fails"}
        code, out = self.upload_test()
        self.assertEqual((code, self.sources()), (1, ["caramos-desktop"]), out)
        self.assertIn("make upload-test N=5\n", out + "\n")

    def test_never_accepted(self):
        self.launchpad.course["caramos-artwork"] = "never accepted"
        start = self.clock[0]
        code, out = self.upload()
        self.assertEqual((code, self.sources()), (1, ["caramos-artwork"]), out)
        self.assertIn("Launchpad did not take it; it wrote an e-mail", out)
        self.assertEqual(round((self.clock[0] - start) / timedelta(minutes=1)), 60)

    def test_a_wait_that_does_not_end(self):
        """A build that never starts, one that waits for a dependency, a binary that nobody built."""

        for course, hours, words in (("no builder", 24, "no builder has taken it"),
                                     ("dependency", 1, "waits for a package that this PPA does not have"),
                                     ("one binary for ever", 8, "caramos-settings-xfce")):
            with self.subTest(course):
                self.setUp()
                self.launchpad.course["caramos-desktop"] = course
                if course == "one binary for ever":
                    self.launchpad.course["caramos-desktop"] = "one binary late"
                    self.launchpad.after = lambda minutes, what, real=self.launchpad.after: (
                        None if minutes == 41 else real(minutes, what))
                start = self.clock[0]
                code, out = self.upload()
                self.assertEqual((code, self.sources()), (1, ["caramos-artwork", "caramos-desktop"]), out)
                last = out[out.rindex("release.py:"):]
                self.assertIn(words, last)
                self.assertIn("the same command", last)
                self.assertIn("/+build/" if course != "one binary for ever" else "debian/control", last)
                self.assertLess(abs((self.clock[0] - start) - timedelta(hours=hours)), timedelta(minutes=50))

    def test_a_slow_publisher(self):
        """23 December 2026: more than two hours from the build to the index."""

        real = self.launchpad.after
        self.launchpad.after = lambda minutes, what: real(minutes + 180 if minutes > 9 else minutes, what)
        code, out = self.upload_test()
        self.assertEqual((code, self.sources()), (0, ["caramos-desktop", "caramos-ota"]), out)

    def test_launchpad_answers_with_an_older_state_now_and_then(self):
        """Its servers are not all as new as each other: Pending, a build, Pending again, for hours."""

        self.launchpad.course["caramos-desktop"] = "no builder"
        seen = 0
        launchpad = self.launchpad

        def flicker(url: str) -> bytes:
            nonlocal seen
            for entry in launchpad.entries[(ppa.TEST, "caramos-desktop")][:1]:
                seen += 1
                if entry["version"].startswith("1.7.0~test4") and entry["status"] in ("Published", "Pending"):
                    entry["status"] = "Pending" if seen // 7 % 2 else "Published"
            return launchpad(url)
        self.world = dataclasses.replace(self.world, launchpad=flicker)
        start = self.clock[0]
        code, out = self.upload_test()
        self.assertEqual(code, 1, out)
        self.assertIn("no builder has taken it", out[out.rindex("release.py:"):])
        self.assertGreater(self.clock[0] - start, timedelta(hours=23))
        self.assertLess(out.count("not Published yet"), 3, "one line for one state")

    def test_a_server_that_does_not_know_the_upload_yet(self):
        """24 December 2026: seen once, then not there again, because the next answer came from a server that is behind."""

        for upload_it, archive in ((self.upload_test, ppa.TEST), (self.upload, ppa.MAIN)):
            with self.subTest(archive):
                self.setUp()
                self.launchpad.course["caramos-desktop"] = "no builder"
                launchpad, asked = self.launchpad, [0]

                def behind(url: str) -> bytes:
                    if f"/{archive}?" in url and "getPublishedSources" in url and "source_name=caramos-desktop" in url:
                        asked[0] += 1
                        if asked[0] > 9 and asked[0] % 5 == 0:
                            return json.dumps({"entries": [], "total_size": 0}).encode()
                    return launchpad(url)
                self.world = dataclasses.replace(self.world, launchpad=behind)
                start = self.clock[0]
                code, out = upload_it()
                self.assertEqual(code, 1, out)
                self.assertNotIn("did not take it", out)
                self.assertGreater(self.clock[0] - start, timedelta(hours=23))

    def test_no_answer_while_waiting(self):
        self.launchpad.silent = (THURSDAY + timedelta(minutes=2), THURSDAY + timedelta(minutes=25))
        code, out = self.upload()
        self.assertEqual(code, 0, out)
        self.setUp()
        self.launchpad.silent = (THURSDAY + timedelta(minutes=2), THURSDAY + timedelta(hours=5))
        code, out = self.upload()
        self.assertEqual((code, self.sources()), (2, ["caramos-artwork"]), out)
        self.assertIn("no answer", out)
        self.assertLess(self.clock[0] - THURSDAY, timedelta(minutes=36))

        self.assertEqual(out.count("the same command"), 1, out)

    def test_no_answer_at_the_start(self):
        self.launchpad.silent = (THURSDAY, THURSDAY + timedelta(hours=5))
        code, out = self.upload()
        self.assertEqual((code, self.built, self.sent), (2, [], []), out)
        self.assertIn("the same command", out)

    def test_dput_that_fails_is_not_noted_as_sent(self):
        send, failures = self._send, [upload.Refused("dput: 550 no space")]

        def failing(job, changes, world):
            if failures:
                raise failures.pop()
            send(job, changes, world)
        self._send = failing
        code, out = self.upload()
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("no space", out)
        self.assertEqual(self.upload()[0], 0)
        self.assertEqual(len(self.sent), 3)

    def test_a_package_of_which_nobody_knows_the_binaries(self):
        # Made from Ubuntu's source, and never on the main PPA: a wait for it could not say when it has arrived.
        base.change(self.repo, {"packages/newone/Makefile": base.VEYON_MAKEFILE.replace("veyon", "newone")})
        self.fresh_world()
        code, out = self.upload()
        self.assertEqual((code, self.built, self.sent), (1, [], []), out)
        self.assertIn("packages/newone", out)

    def test_head_moves_while_the_chain_starts(self):
        before = self.head
        base.change(self.repo, {"docs/x.md": "x\n"})
        self.fresh_world()
        real = self._git
        self.world = dataclasses.replace(
            self.world, git=lambda *args: before + "\n" if args[0] == "rev-parse" else real(*args))
        code, out = self.upload()
        self.assertEqual((code, self.built, self.questions), (1, [], []), out)
        self.assertIn(before, out)

    def test_what_is_not_committed_is_left_out_and_said(self):
        self.assertNotIn("left out", self.upload("--check-only")[1])
        (self.repo / "packages/caramos-desktop/payload/file").write_text("forgotten\n")
        (self.repo / "packages/caramos-desktop/payload/new").write_text("forgotten too\n")
        code, out = self.upload("--check-only")
        self.assertEqual(code, 0, out)
        line = next(line for line in out.splitlines() if "left out" in line)
        self.assertIn(self.head, line)
        for name in ("payload/file", "payload/new"):
            self.assertIn(f"packages/caramos-desktop/{name}", line)

    def test_one_run_at_a_time(self):
        cache = self.tmp / "cache"
        cache.mkdir()
        with release.only_one_run(cache):
            code, out = self.upload()
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("another", out)
        self.assertEqual(self.upload()[0], 0)

    def test_without_task_15(self):
        with mock.patch.object(upload, "build", None, create=True):
            with self.assertRaisesRegex(upload.Refused, "Task 15"):
                release.real_outside(self.repo, key=None).build(None, None, None)
        with mock.patch.object(upload, "build", create=True) as build:
            release.real_outside(self.repo, key="ABC").build(1, 2, 3)
        build.assert_called_once_with(1, 2, 3, key="ABC")

    def test_the_patch_issue_is_typed_once(self):
        title = upload.PATCH_ISSUE_TITLE
        issue = {"number": 42, "title": title, "state": "open", "html_url": "https://github.com/x/42"}
        self.github.answers["issues?state=open&per_page=100&page=1"] = [issue]
        self.github.answers["issues/42"] = issue
        self.github.answers[RUNS]["workflow_runs"][0]["conclusion"] = "failure"
        self.assertEqual(self.upload()[0], 1)
        self.assertEqual(self.questions, [])
        self._ask = lambda question: (self.questions.append(question), "42" if "42" in question else "1.7.0")[1]
        self.world = dataclasses.replace(self.world, ask=lambda question: self._ask(question))
        code, out = self.upload("--known-patch-issue", "42")
        self.assertEqual(code, 0, out)
        self.assertEqual(len([question for question in self.questions if "42" in question]), 1)


class Again(Case):
    def test_a_second_run_goes_on(self):
        for how in ("cut_at", "cut_in_dput"):
            for source in (PLUGIN, "caramos-artwork", "caramos-desktop", "caramos-ota"):
                with self.subTest(how=how, source=source):
                    self.setUp()
                    self.add_plugin()
                    setattr(self, how, source)
                    code, out = self.upload()
                    self.assertEqual(code, 130, out)
                    self.assertEqual(self.sources()[-1], source)
                    self.assertIn("the same command", out)
                    self.clock[0] += timedelta(minutes=1)  # Launchpad still shows nothing: ABSENT
                    code, out = self.upload()
                    self.assertEqual(code, 0, out)
                    self.assertEqual(self.sources(), [PLUGIN, "caramos-artwork", "caramos-desktop", "caramos-ota"],
                                     "nothing twice, nothing left out")

    def test_sent_long_ago_and_never_there_is_sent_again(self):
        self.cut_in_dput = "caramos-artwork"
        self.launchpad.course["caramos-artwork"] = "never accepted"
        self.assertEqual(self.upload()[0], 130)
        self.launchpad.course.clear()
        self.clock[0] += timedelta(minutes=16)
        self.assertEqual(self.upload()[0], 0)
        self.assertEqual(self.sources(), ["caramos-artwork"] * 2 + ["caramos-desktop", "caramos-ota"])

    def test_the_file_of_what_was_sent(self):
        self.assertEqual(self.upload()[0], 0)
        file = self.tmp / "cache/sent"
        self.assertEqual(file.read_text().splitlines()[0],
                         "ppa:vietnamlinuxfamily/caram-os caramos-artwork 0.1 2026-12-24T01:30:00+00:00")
        file.write_text("half a li\n\nppa:x y z not-a-date\n" + file.read_text())
        self.assertEqual(self.upload()[0], 0)

    def test_a_rebuild_sends_one_package(self):
        self.rebuild_desktop()
        self.github.answers["git/ref/tags/ota-1.7.0-2"] = {"object": {"type": "commit", "sha": self.head}}
        code, out = self.upload()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.sent, [(ppa.MAIN, "caramos-desktop", "1.7.0-0caramos2")])
        self.assertEqual(len(self.questions), 1, "caramos-ota is not sent, so no last question")
        self.assertIn("computers with 1.7.0 take it", out)

    def test_a_test_build_of_another_commit(self):
        """N is used up: caramos-desktop ~test3 is there from another content than HEAD's."""

        base.change(self.repo, {"packages/caramos-desktop/payload/file": "another\n"})
        tested = self.head
        self.fresh_world()
        for entry in self.launchpad.entries[(ppa.TEST, "caramos-desktop")]:
            entry["commit"] = tested
        self.launchpad.entries[(ppa.TEST, "caramos-ota")] = []
        code, out = self.upload_test(n="3")
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("payload/file", out)
        self.assertIn("N=4", out)

    def test_another_commit_while_launchpad_shows_nothing_yet(self):
        """Cut right after the dput of caramos-desktop; a commit that changes it; the same N again."""

        self.cut_in_dput = "caramos-desktop"
        self.assertEqual(self.upload_test()[0], 130)
        base.change(self.repo, {"packages/caramos-desktop/payload/file": "another\n"})
        self.fresh_github()
        start = self.clock[0]
        code, out = self.upload_test()
        self.assertEqual((code, self.sources()), (1, ["caramos-desktop"]), out)
        self.assertIn("payload/file", out)
        self.assertIn("N=5", out)
        self.assertLess(self.clock[0] - start, timedelta(minutes=9), "it does not wait for the build")

    def test_another_commit_that_changes_nothing_of_it(self):
        self.cut_in_dput = "caramos-desktop"
        self.assertEqual(self.upload_test()[0], 130)
        base.change(self.repo, {"docs/x.md": "x\n"})
        self.fresh_github()
        code, out = self.upload_test()
        self.assertEqual((code, self.sources()), (0, ["caramos-desktop", "caramos-ota"]), out)

    def test_what_a_trial_leaves_out_is_said(self):
        """A package that changed under a number that is there already: the trial goes on with the old one."""

        self.add_plugin()
        self.launchpad.put(ppa.MAIN, PLUGIN, "2.21.0", commit=self.head)
        base.git(self.repo, "tag", "v1.6.0")
        code, out = self.upload_test("--check-only")
        self.assertEqual((code, out.count("warning:")), (0, 0), out)
        tested = self.head
        base.change(self.repo, {f"packages/{PLUGIN}/panel.c": "int x;\n",
                                "packages/caramos-artwork/vendor/picture": "another\n"})
        self.fresh_world()
        for entry in self.launchpad.entries[(ppa.TEST, "caramos-artwork")]:
            entry["commit"] = tested
        code, out = self.upload_test()
        self.assertEqual((code, self.sources()), (0, ["caramos-desktop", "caramos-ota"]), out)
        warnings = [line for line in out.splitlines() if line.startswith("warning:")]
        self.assertEqual(len(warnings), 2, out)
        self.assertIn("panel.c", warnings[0])
        self.assertIn("vendor/picture", warnings[1])

    def test_a_single_package_on_the_test_ppa_from_other_content(self):
        self.add_plugin()
        tested = self.head
        base.change(self.repo, {f"packages/{PLUGIN}/panel.c": "int x;\n"})
        self.fresh_world()
        self.launchpad.entries[(ppa.TEST, PLUGIN)] = []
        self.launchpad.put(ppa.TEST, PLUGIN, "2.21.0", commit=tested)
        code, out = self.upload_test()
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("check 10", out)


class Questions(Case):
    def test_main_asks_at_the_start(self):
        for answer in (None, "1.7", "yes", ""):
            with self.subTest(answer):
                self.answer = answer
                code, out = self.upload()
                self.assertEqual((code, self.built, self.sent), (1, [], []), out)
        self.assertIn("no computer gets", out)

    def test_wrong_version_typed(self):
        self.answer = "1.7.0.1"
        code, out = self.upload()
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("'1.7.0.1' is not 1.7.0", out)

    def test_the_last_question(self):
        for second in ("1.7.0.1", None):
            with self.subTest(second):
                self.setUp()
                answers = ["1.7.0", second, "1.7.0"]
                self.world = dataclasses.replace(
                    self.world, ask=lambda question: (self.questions.append(question), answers.pop(0))[1])
                code, out = self.upload()
                self.assertEqual((code, self.sources()), (1, ["caramos-artwork", "caramos-desktop"]), out)
                self.assertIn("caramos-ota 1.7.0-0caramos1 goes to every computer now", out)
                self.assertRegex(out, r"caramos-desktop +1\.7\.0-0caramos1 +since Thu 24/12/2026 0[89]:\d\d")
                self.assertIn("the same command", out)
                self.built.clear()
                code, out = self.upload()
                self.assertEqual((code, self.sources()[-1], len(self.questions)), (0, "caramos-ota", 3), out)
                self.assertEqual(self.built, ["caramos-ota"])
                self.assertIn("caramos-ky-so", out, "the single packages that are out are named too")

    def only_ota_is_left(self) -> None:
        self.launchpad.put(ppa.MAIN, "caramos-artwork", "0.1")
        self.launchpad.put(ppa.MAIN, "caramos-desktop", "1.7.0-0caramos1")

    def test_the_hours(self):
        vietnam = timezone(timedelta(hours=7))
        for when, goes, words in (
                (datetime(2026, 12, 24, 11, 59, tzinfo=vietnam), True, ""),
                (datetime(2026, 12, 25, 9, 0, tzinfo=vietnam), True, ""),        # Friday, Saturday, Sunday
                (datetime(2026, 12, 26, 9, 0, tzinfo=vietnam), True, ""),
                (datetime(2026, 12, 27, 9, 0, tzinfo=vietnam), True, ""),
                (datetime(2026, 12, 23, 7, 59, tzinfo=vietnam), False, "Wednesday 23/12/2026 08:00"),
                (datetime(2026, 12, 25, 12, 0, tzinfo=vietnam), False, "Saturday 26/12/2026 08:00"),
                (datetime(2026, 12, 31, 13, 0, tzinfo=vietnam), False, "Friday 01/01/2027 08:00"),
                (datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc), True, ""),   # 08:00 in Vietnam
                (datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc), False, "Friday 25/12/2026 08:00")):
            with self.subTest(when):
                self.setUp()
                self.only_ota_is_left()
                self.clock[0] = when
                code, out = self.upload()
                self.assertEqual((code, self.sources()), (0, ["caramos-ota"]) if goes else (1, []), out)
                self.assertIn(words, out)
                if not goes:
                    self.assertEqual((self.built, self.questions), ([], []))
                    code, out = self.upload("--any-hour")
                    self.assertEqual((code, self.sources(), len(self.questions)), (0, ["caramos-ota"], 1), out)

    def test_the_hours_are_the_same_on_every_day(self):
        vietnam = timezone(timedelta(hours=7))
        for day in range(21, 28):  # Monday to Sunday
            with self.subTest(day):
                at = datetime(2026, 12, day, tzinfo=vietnam)
                today, tomorrow = at.replace(hour=8), at.replace(hour=8) + timedelta(days=1)
                self.assertEqual(release.next_opening(at.replace(hour=7, minute=59)), today)
                self.assertIsNone(release.next_opening(today))
                self.assertIsNone(release.next_opening(at.replace(hour=11, minute=59)))
                self.assertEqual(release.next_opening(at.replace(hour=12)), tomorrow)

    def test_the_last_question_waits_for_what_comes_before(self):
        """caramos-ota is all that is left to send, and a computer cannot install caramos-desktop yet."""

        self.launchpad.put(ppa.MAIN, "caramos-artwork", "0.1")
        self.launchpad.upload(ppa.MAIN, "caramos-desktop", "1.7.0-0caramos1")
        self.clock[0] += timedelta(minutes=4)  # Pending
        asked: list[timedelta] = []

        def ask(question):
            self.assertEqual(self.built, [], "nothing is built before the question")
            asked.append(self.clock[0] - THURSDAY)
            return "1.7.0"
        self.world = dataclasses.replace(self.world, ask=ask)
        code, out = self.upload()
        self.assertEqual((code, self.sources(), len(asked)), (0, ["caramos-ota"], 1), out)
        self.assertGreaterEqual(asked[0], timedelta(minutes=13) + release.SETTLE)

    def test_an_answer_that_comes_after_the_hours(self):
        self.only_ota_is_left()

        def late(question):
            self.clock[0] += timedelta(hours=9)
            return "1.7.0"
        self.world = dataclasses.replace(self.world, ask=late)
        code, out = self.upload()
        self.assertEqual((code, self.sent), (1, []), out)

    def test_a_build_that_ends_after_the_hours(self):
        """Nobody typed the passphrase until the evening."""

        self.only_ota_is_left()

        def late(job, world, work, real=self._build):
            self.clock[0] += timedelta(hours=9)
            return real(job, world, work)
        self._build = late
        code, out = self.upload()
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("Friday 25/12/2026 08:00", out)
        code, out = self.upload("--any-hour")
        self.assertEqual((code, self.sources()), (0, ["caramos-ota"]), out)

    def test_any_hour_without_a_terminal(self):
        self.only_ota_is_left()
        self.answer = None
        code, out = self.upload("--any-hour")
        self.assertEqual((code, self.sent, len(self.questions)), (1, [], 1), out)


class Tag(Case):
    """`main` is ready for 1.7.0; the last release is v1.6.0, one commit before."""

    def setUp(self) -> None:
        super().setUp()
        repo = self.repo
        base.git(repo, "remote", "add", "origin", "git@github.com:VN-Linux-Family/CaramOS.git")
        base.git(repo, "config", "user.name", "Test")  # for the program's own `git tag -a`
        base.git(repo, "config", "user.email", "test@example.invalid")
        self.prepare("1.7.0")

    def prepare(self, number: str, files: dict[str, str] | None = None) -> None:
        """HEAD is v1.6.0's commit; one more commit stamps `number` (a revision may follow: 1.7.0-0caramos2)."""

        if not base.git(self.repo, "tag"):
            base.change(self.repo, {
                "packages/caramos-ota/debian/changelog": base.changelog("caramos-ota", "1.6.0-0caramos1"),
                ".gitmodules": f'[submodule "{APP_CENTER}"]\n\tpath = {APP_CENTER}\n\turl = https://github.com/x/y.git\n'})
            base.git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{APP_COMMIT},{APP_CENTER}")
            base.git(self.repo, "commit", "-q", "-m", "the App Center")
            base.git(self.repo, "tag", "v1.6.0")
        version = f"{number}-0caramos1"
        listed = {**json.loads((self.repo / base.LIST).read_text(encoding="utf-8")), "release": number}
        self.commit_index({
            base.LIST: json.dumps(listed, indent=2) + "\n",
            "packages/caramos-ota/debian/changelog": base.changelog("caramos-ota", version),
            "packages/caramos-desktop/debian/changelog": base.changelog("caramos-desktop", version), **(files or {})})
        self.number = number
        self.fresh_tag_world()

    def commit_index(self, files: dict[str, str]) -> None:
        """base.change stages the whole working tree, which has no submodule: only these files here."""

        for name, text in files.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(text, encoding="utf-8")
            base.git(self.repo, "add", "--", name)
        base.git(self.repo, "commit", "-q", "--allow-empty", "-m", "stamp")

    def fresh_tag_world(self) -> None:
        self.fresh_world()
        number, gh = self.number, self.github.answers
        for tag in (f"v{number}", f"ota-{number}"):
            gh[f"git/ref/tags/{tag}"] = None
        for source in ("caramos-desktop", "caramos-ota"):
            self.launchpad.put(ppa.TEST, source, f"{number}~test3-0caramos1", commit=self.head)
        self.landing = (200, "no-store", json.dumps({"schema": 1, "release": number, "percent": 100}).encode())
        self.answer = number
        self.app_answers = {"tags?per_page=100&page=1": [{"name": "v1.4.3", "commit": {"sha": APP_COMMIT}},
                                                         {"name": "v1.4.2", "commit": {"sha": "d" * 40}}],
                            "releases/tags/v1.4.3": {"draft": False, "prerelease": False, "tag_name": "v1.4.3"}}

    def tag(self, *args: str, version: str | None = None) -> tuple[int, str]:
        return self.run_release("tag", version or self.number, *args)

    def assert_refused(self, *words: str) -> str:
        code, out = self.tag()
        self.assertEqual((code, self.pushed, self.questions), (1, [], []), out)
        for word in words:
            self.assertIn(word, out)
        self.assertEqual(out.count("\n- "), 1, out)  # this reason, and no other
        return out

    def test_tag_kinds(self):
        for number, args, tag in (("1.7.0", (), "v1.7.0"), ("1.7.0.1", (), "ota-1.7.0.1"),
                                  ("1.7.0.1", ("--iso", "1"), "v1.7.0.1"), ("1.7.0", ("--iso", "1"), "v1.7.0")):
            with self.subTest(number=number, args=args):
                self.setUp()
                if number != self.number:
                    self.prepare(number)
                code, out = self.tag(*args)
                self.assertEqual(code, 0, out)
                self.assertEqual(self.pushed, [("push", "origin", f"refs/tags/{tag}")])
                self.assertEqual(base.git(self.repo, "cat-file", "-t", tag), "tag", "an annotated one")
                self.assertEqual(base.git(self.repo, "rev-parse", f"{tag}^{{commit}}"), self.head)
                self.assertEqual("two ISOs go public" in out, tag.startswith("v"), out)

    def ready_rebuild(self, files: dict[str, str] | None = None, folders: tuple[str, ...] = ("caramos-desktop",),
                      failed: str = "caramos-desktop") -> None:
        """v1.7.0 is tagged and `failed` could not be built; `folders` at -0caramos2, with `files`, on a later commit."""

        released = self.head
        base.git(self.repo, "tag", "v1.7.0")
        paths = {folder: f"packages/{folder}/debian/changelog" for folder in folders}
        self.commit_index({**{path: base.changelog(folder, "1.7.0-0caramos2") + (self.repo / path).read_text()
                              for folder, path in paths.items()}, **(files or {})})
        self.fresh_tag_world()
        self.github.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": released}}
        self.github.answers["git/ref/tags/ota-1.7.0-2"] = None
        self.launchpad.put(ppa.MAIN, "caramos-artwork", "0.1")
        self.launchpad.put(ppa.MAIN, "caramos-desktop", "1.7.0-0caramos1",
                           build="Failed to build" if failed == "caramos-desktop" else "Successfully built")
        if failed == "caramos-ota":
            self.launchpad.put(ppa.MAIN, "caramos-ota", "1.7.0-0caramos1", build="Failed to build")

    def test_the_tag_of_a_rebuild(self):
        self.ready_rebuild()
        code, out = self.tag("--iso", "1")
        self.assertEqual((code, self.pushed), (1, []), out)
        self.assertIn("ISO", out)
        code, out = self.tag()
        self.assertEqual((code, self.pushed), (0, [("push", "origin", "refs/tags/ota-1.7.0-2")]), out)

    def test_a_rebuild_with_a_change_is_refused(self):
        self.ready_rebuild({"packages/caramos-desktop/payload/file": "another\n"})
        self.assert_refused("payload/file", "1.7.0.1")

    TABLES = {f"packages/caramos-desktop/data/{name}": "{}\n"
              for name in ("adoption-inputs.json", "known-checksums.tsv", "old-defaults.json")}

    def test_a_rebuild_after_the_tables(self):
        """The tables of 1.7.0 are in main since the hour after v1.7.0."""

        self.ready_rebuild(self.TABLES)
        code, out = self.tag()
        self.assertEqual((code, self.pushed), (0, [("push", "origin", "refs/tags/ota-1.7.0-2")]), out)

    def test_a_rebuild_of_caramos_ota_after_the_tables(self):
        # They are a change of caramos-desktop: alone, caramos-ota is refused, with the command that is missing.
        self.ready_rebuild(self.TABLES, folders=("caramos-ota",), failed="caramos-ota")
        out = self.assert_refused("main PPA has had caramos-desktop 1.7.0-0caramos1", "data/known-checksums.tsv",
                                  "make -C packages/caramos-ota prepare-rebuild PACKAGE=caramos-desktop")
        self.assertNotIn("new number", out)
        self.setUp()
        self.ready_rebuild(self.TABLES, folders=("caramos-ota", "caramos-desktop"), failed="caramos-ota")
        code, out = self.tag()
        self.assertEqual((code, self.pushed), (0, [("push", "origin", "refs/tags/ota-1.7.0-2")]), out)
        self.github.answers["git/ref/tags/ota-1.7.0-2"] = {"object": {"type": "commit", "sha": self.head}}
        code, out = self.upload()
        self.assertEqual((code, self.sent), (0, [(ppa.MAIN, "caramos-desktop", "1.7.0-0caramos2"),
                                                 (ppa.MAIN, "caramos-ota", "1.7.0-0caramos2")]), out)

    def test_a_rebuild_of_caramos_ota_with_another_file_of_the_data(self):
        self.ready_rebuild({**self.TABLES, "packages/caramos-desktop/data/own-files.tsv": "x\n"},
                           folders=("caramos-ota",), failed="caramos-ota")
        self.assertNotIn("prepare-rebuild", self.assert_refused("data/own-files.tsv", "new number"))

    def test_a_package_changed_under_the_number_of_the_last_tag(self):
        """v1.7.0 is tagged and its ISOs are public; caramos-desktop failed, so the main PPA has neither caramos-ota nor
        the new fcitx5 yet. What is in main by now may not go out under the numbers that the ISOs have."""

        made = "packages/fcitx5/Makefile"
        plugin = f"packages/{PLUGIN}/debian/"
        for name, before, after, words in (
                ("caramos-ota", {}, {"packages/caramos-ota/payload/step.sh": "echo later\n"},
                 ("v1.7.0 has caramos-ota 1.7.0-0caramos1 already", "payload/step.sh", "new number")),
                ("made from Ubuntu's source", {made: base.FCITX5_MAKEFILE.replace("caramos2", "caramos3")},
                 {"packages/fcitx5/caramos-tray-icon-without-focus.patch": "patch 2\n"},
                 ("v1.7.0 has fcitx5 5.1.7-1build3+caramos3 already", "tray-icon")),
                ("a single package", {plugin + "changelog": base.changelog(PLUGIN, "2.21.0"),
                                      plugin + "control": base.control(PLUGIN, PLUGIN)},
                 {f"packages/{PLUGIN}/panel.c": "int y;\n"}, (f"v1.7.0 has {PLUGIN} 2.21.0 already", "panel.c"))):
            with self.subTest(name):
                self.setUp()
                self.commit_index(before)
                self.fresh_tag_world()
                self.ready_rebuild(after)
                self.launchpad.put(ppa.TEST, "fcitx5", "5.1.7-1build3+caramos3", commit=self.head)
                self.launchpad.put(ppa.TEST, PLUGIN, "2.21.0", commit=self.head)
                self.assert_refused(*words)
        # Its entry was UNRELEASED at the tag, so nobody has that number.
        self.setUp()
        self.commit_index({plugin + "changelog": base.changelog(PLUGIN, "2.21.0", "UNRELEASED"),
                           plugin + "control": base.control(PLUGIN, PLUGIN)})
        self.fresh_tag_world()
        self.ready_rebuild({plugin + "changelog": base.changelog(PLUGIN, "2.21.0"),
                            f"packages/{PLUGIN}/panel.c": "int y;\n"})
        self.launchpad.put(ppa.TEST, PLUGIN, "2.21.0", commit=self.head)
        self.assertEqual(self.tag()[0], 0)

    def test_a_rebuild_whose_release_has_no_tag_or_is_not_before_it(self):
        self.ready_rebuild()
        self.github.answers["git/ref/tags/v1.7.0"] = None
        code, out = self.tag()
        self.assertEqual((code, self.pushed), (1, []), out)
        self.github.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": self.head}}
        self.assert_refused("later commit")

    def test_tag_refuses(self):
        def behind():
            self.github.answers["git/ref/heads/main"] = {"object": {"type": "commit", "sha": "e" * 40}}

        def iso_running():
            runs = [base.check_run(name, number=index + 1) for index, name in enumerate(self.required())
                    if name != "Build ISO xfce (dev)"]
            self.set_check_runs(runs + [base.check_run("Build ISO xfce (dev)", None, 99, "in_progress")])

        def only_a_pull_request():
            self.set_check_runs([base.check_run(name, number=index + 1, suite=base.PULL_REQUEST if name == "tools/qa tests"
                                                else base.PUSH) for index, name in enumerate(self.required())])

        def list_of_another_release():
            listed = {**json.loads((self.repo / base.LIST).read_text(encoding="utf-8")), "release": "1.6.0"}
            self.commit_index({base.LIST: json.dumps(listed)})
            self.fresh_tag_world()

        def check_release():
            self.exits["check-release"] = 1

        def tag_there():
            self.github.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": "e" * 40}}

        def tag_here():
            base.git(self.repo, "tag", "v1.7.0")

        def other_kind():
            self.github.answers["git/ref/tags/ota-1.7.0"] = {"object": {"type": "commit", "sha": "e" * 40}}

        def html():
            self.landing = (404, "", b"<!doctype html><html></html>")

        def app_between():
            self.app_answers["tags?per_page=100&page=1"][0]["commit"]["sha"] = "f" * 40

        def app_not_released():
            del self.app_answers["releases/tags/v1.4.3"]

        def app_draft():
            self.app_answers["releases/tags/v1.4.3"]["draft"] = True

        def fork():
            base.git(self.repo, "remote", "set-url", "origin", "git@github.com:somebody/CaramOS.git")

        def pushed_to_a_fork():
            base.git(self.repo, "remote", "set-url", "--push", "origin", "git@github.com:somebody/CaramOS.git")

        def pushed_to_both():
            for address in ("git@github.com:VN-Linux-Family/CaramOS.git", "https://token@github.com/somebody/CaramOS"):
                base.git(self.repo, "remote", "set-url", "--add", "--push", "origin", address)

        for change, words in ((behind, ("e" * 40, "main")), (iso_running, ("Build ISO xfce (dev)", "in_progress")),
                              (only_a_pull_request, ("tools/qa tests", "only checked as part of a pull request")),
                              (list_of_another_release, ("check 8", "is the list of release 1.6.0", "1.7.0")),
                              (check_release, ("check-release",)), (tag_there, ("v1.7.0", "GitHub")),
                              (tag_here, ("v1.7.0", "this clone")), (other_kind, ("ota-1.7.0",)),
                              (html, ("landing", "404")), (app_between, (APP_COMMIT, "App Center")),
                              (app_not_released, ("v1.4.3",)), (app_draft, ("v1.4.3",)), (fork, ("origin",)),
                              (pushed_to_a_fork, ("origin",)), (pushed_to_both, ("origin",))):
            with self.subTest(change.__name__):
                self.setUp()
                change()
                self.assertNotIn("somebody", self.assert_refused(*words), "an address may hold a token")

    def test_the_checks_of_head_when_nothing_is_left_to_send(self):
        for source, version in (("caramos-artwork", "0.1"), ("caramos-desktop", "1.7.0-0caramos1"),
                                ("caramos-ota", "1.7.0-0caramos1")):
            self.launchpad.put(ppa.MAIN, source, version)
        self.assertNotIn("check 4", self.tag()[1])
        self.set_check_runs([base.check_run(name, "failure" if name == "Build ISO xfce (dev)" else "success", index + 1)
                             for index, name in enumerate(self.required())])
        code, out = self.tag()
        self.assertEqual((code, self.pushed, out.count("check 4")), (1, [], 1), out)
        self.assertIn("Build ISO xfce (dev)", out)

    def test_a_package_changed_without_a_number(self):
        plugin = {f"packages/{PLUGIN}/debian/control": base.control(PLUGIN, PLUGIN)}
        for name, files, words in (
                ("the plugin", {**plugin, f"packages/{PLUGIN}/debian/changelog": base.changelog(PLUGIN, "2.0.0"),
                                f"packages/{PLUGIN}/panel.c": "int y;\n"}, (PLUGIN, "2.0.0", "panel.c")),
                ("the plugin, UNRELEASED", {**plugin, f"packages/{PLUGIN}/debian/changelog":
                                            base.changelog(PLUGIN, "2.21.0", "UNRELEASED")}, (PLUGIN, "UNRELEASED")),
                ("a patch of fcitx5", {"packages/fcitx5/caramos-tray-icon-without-focus.patch": "patch 2\n"},
                 ("fcitx5", "5.1.7-1build3+caramos2", "tray-icon"))):
            with self.subTest(name):
                self.setUp()
                self.launchpad.put(ppa.MAIN, PLUGIN, "2.0.0")
                self.commit_index(files)
                self.fresh_tag_world()
                self.assert_refused(*words)

    def test_what_the_landing_must_say(self):
        good = {"schema": 1, "release": "1.7.0", "percent": 5}
        text = json.dumps
        for answer, right in (((200, "private, No-Store", text(good).encode()), True),
                              ((200, "no-store", text({**good, "more": [1]}).encode()), True),
                              ((200, "max-age=60", text(good).encode()), False),
                              ((302, "no-store", text(good).encode()), False),
                              ((200, "no-store", b"<html>"), False), ((200, "no-store", b"[]"), False),
                              ((200, "no-store", text({**good, "percent": True}).encode()), False),
                              ((200, "no-store", text({**good, "percent": 101}).encode()), False),
                              ((200, "no-store", text({**good, "schema": True}).encode()), False),
                              ((200, "no-store", text({**good, "release": "1.7.0.1"}).encode()), False),
                              ((200, "no-store", (text(good) + " " * 4096).encode()), False)):
            with self.subTest(answer):
                problem, percent = release.landing_says(lambda url: answer, "1.7.0")
                self.assertEqual((problem is None, percent), (right, 5 if right else None), problem)

        def silent(url):
            raise OSError("no route to host")
        self.assertIn("no route", release.landing_says(silent, "1.7.0")[0])

    def test_all_reasons_at_once(self):
        self.landing = (500, "", b"")
        self.exits["check-release"] = 1
        self.github.answers["git/ref/heads/main"] = {"object": {"type": "commit", "sha": "e" * 40}}
        code, out = self.tag()
        self.assertEqual((code, out.count("\n- ")), (1, 3), out)

    def test_tag_needs_the_number_typed(self):
        for answer in (None, "v1.7.0", "1.7"):
            with self.subTest(answer):
                self.answer = answer
                code, out = self.tag()
                self.assertEqual((code, self.pushed, base.git(self.repo, "tag")), (1, [], "v1.6.0"), out)

    def test_the_number_is_not_the_changelogs(self):
        for version in ("1.7.0.1", "1.7", "v1.7.0", "1.7.0~test1", ""):
            with self.subTest(version):
                for tag in (f"v{version}", f"ota-{version}"):
                    self.github.answers[f"git/ref/tags/{tag}"] = None
                code, out = self.run_release("tag", version)
                self.assertEqual((code, self.pushed, self.questions), (1, [], []), out)

    def test_main_moves_while_the_number_is_typed(self):
        def ask(question):
            self.github.answers["git/ref/heads/main"] = {"object": {"type": "commit", "sha": "e" * 40}}
            return "1.7.0"
        self.world = dataclasses.replace(self.world, ask=ask)
        code, out = self.tag()
        self.assertEqual((code, self.pushed, base.git(self.repo, "tag")), (1, [], "v1.6.0"), out)

    def test_a_push_that_fails_leaves_no_tag_here(self):
        real = self._git

        def git(*args):
            if args[0] == "push":
                raise upload.GitFailed("git push: connection closed")
            return real(*args)
        self.world = dataclasses.replace(self.world, git=git)
        code, out = self.tag()
        self.assertEqual((code, base.git(self.repo, "tag")), (2, "v1.6.0"), out)
        self.assertIn("connection closed", out)


class NumberAt(unittest.TestCase):
    """The number of a package at the last tag, read in an export of that commit (I-2 of rebuilds-review.md)."""

    def test_a_makefile_that_includes_the_shared_files(self):
        with tempfile.TemporaryDirectory(prefix="caramos-release-test-") as folder:
            repo = base.make_repo(Path(folder), "1.6.0-0caramos1")
            commit = base.change(repo, {
                "packages/series.mk": "print-version:\n\t@printf '%s %s\\n' '$(PACKAGE)' '$(VERSION)'\n",
                "packages/ubuntu-source.mk": "source:\n\techo $(VERSION)\n",
                "packages/fcitx5/Makefile": "PACKAGE := fcitx5\nVERSION := 5.1.7-1build3+caramos2\n"
                                            "TOP := $(abspath $(CURDIR)/../..)\ninclude $(TOP)/packages/series.mk\n"
                                            "print-version:\ninclude $(TOP)/packages/ubuntu-source.mk\n"})
            base.change(repo, {"packages/fcitx5/Makefile": base.FCITX5_MAKEFILE})
            world = upload.World(launchpad=None, github=None, git=upload._git_in(repo), run=None, now=None, ask=None)
            run = mock.Mock(top=repo, world=world, series=ppa.OLDEST)
            self.assertEqual(release._number_at(run, "fcitx5", commit), "5.1.7-1build3+caramos2")
            self.assertEqual(release._number_at(run, "caramos-ky-so", commit), "0.1.1")


class Makefile(unittest.TestCase):
    def run_make(self, *args: str) -> list[str]:
        result = subprocess.run(["make", "--no-print-directory", "-n", "-C", str(TOP), *args], capture_output=True,
                                text=True, env={"PATH": os.environ["PATH"], "HOME": "/nonexistent"})
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_the_three_commands(self):
        tool = "python3 -I tools/release/release.py"
        key = subprocess.run(["sed", "-n", "s/^GPG_KEY ?= *//p", str(TOP / "packages/caramos-ota/Makefile")],
                             capture_output=True, text=True, check=True).stdout.strip()
        self.assertTrue(key)
        for args, command in (
                (("upload-test", "N=4"), f"{tool} upload --ppa test --n '4' --key '{key}'"),
                (("upload-test",), f"{tool} upload --ppa test --n '' --key '{key}'"),
                (("upload-release", "VERSION=1.7.0"), f"{tool} upload --ppa main --version '1.7.0' --key '{key}'"),
                (("upload-release", "VERSION=1.7.0", "ANY_HOUR=1", "KNOWN_PATCH_ISSUE=42", "GPG_KEY=k"),
                 f"{tool} upload --ppa main --version '1.7.0' --key 'k' --any-hour --known-patch-issue '42'"),
                (("tag-release", "VERSION=1.7.0"), f"{tool} tag '1.7.0'"),
                (("tag-release", "VERSION=1.7.0.1", "ISO=1"), f"{tool} tag '1.7.0.1' --iso '1'")):
            with self.subTest(args):
                self.assertEqual([" ".join(line.split()) for line in self.run_make(*args)], [command])
        text = (TOP / "Makefile").read_text(encoding="utf-8")
        for target in ("upload-test", "tag-release", "upload-release"):
            self.assertRegex(text, rf"(?m)^\.PHONY:.* {target}\b")
            self.assertRegex(text, rf"  make {target}\b", "in make help")


# ---- this repository ---------------------------------------------------------------------------------------------

FIRST = "1.7.0"  # the first release that is made with these commands
# What the main PPA had on 23/12/2026: source -> (version, binaries). Later releases come from the last tag's tree.
RECORDED = {
    "caram-os-demo": ("1.0.1", ("caram-os-demo",)), "caramos-business": ("0.4.2", ("caramos-business",)),
    "caramos-ky-so": ("0.1.1", ("caramos-ky-so",)), "fastfetch": ("2.71.0-0caramos1", ("fastfetch",)),
    "fcitx5": ("5.1.7-1build3+caramos2", (
        "fcitx5", "fcitx5-data", "fcitx5-frontend-all", "fcitx5-modules", "fcitx5-modules-dev", "libfcitx5config-dev",
        "libfcitx5config6", "libfcitx5core-dev", "libfcitx5core7", "libfcitx5utils-dev", "libfcitx5utils2")),
    "opensc": ("0.25.0~rc1-1ubuntu0.2+caramos1", ("opensc", "opensc-pkcs11")),
    "printer-driver-captdriver": ("0.2.1~git20260813.f2d2da8-0caramos1", ("printer-driver-captdriver",)),
    "veyon": ("4.11.7+repack1-0caramos1", (
        "libveyon-core", "veyon-configurator", "veyon-master", "veyon-plugins", "veyon-service")),
    PLUGIN: ("2.0.0", (PLUGIN,)), "xfce4-docklike-plugin": ("0.4.2-0caramos2", ("xfce4-docklike-plugin",)),
    "xfdesktop4": ("4.18.1-1build3+caramos1", ("xfdesktop4", "xfdesktop4-data")),
}

# What 1.7.0 still lacks in this repository, (check, folder) -> why. The pull request that settles one takes it out.
OPEN: dict[tuple[str, str], str] = {}


def verdict(number: str, tagged: bool, found: set[tuple[str, str]], open_: set[tuple[str, str]]) -> str | None:
    """What is wrong, or None. Below 1.7.0 what is found has to be OPEN, exactly. From 1.7.0 on a number without a tag
    is a release being made: nothing may be found. Once it is tagged, main keeps it until the next one, and a change of
    a package is a finding by nature: `tag` refuses the same at the next release."""

    if tuple(map(int, number.split("."))) < tuple(map(int, FIRST.split("."))):
        lines = [f"not in OPEN: {pair}" for pair in sorted(found - open_)]
        lines += [f"in OPEN and no longer true: {pair}" for pair in sorted(open_ - found)]
        return "\n".join(lines) or None
    if tagged:
        return None
    lines = [f"{number} is being made, and it lacks: {pair}" for pair in sorted(found)]
    lines += [f"OPEN has to be empty for {number}: {pair}" for pair in sorted(open_)]
    return "\n".join(lines) or None


class ThisRepository(unittest.TestCase):
    def test_open_by_state(self):
        plugin, ota, picture = ("unreleased", PLUGIN), ("changed", "caramos-ota"), ("5", "caramos-desktop")
        self.assertIsNone(verdict("1.6.0", True, {plugin, picture}, {plugin, picture}))
        self.assertIn("not in OPEN", verdict("1.6.0.1", False, {plugin, picture}, {picture}))
        self.assertIn("no longer true", verdict("1.6.0", True, {picture}, {plugin, picture}))
        self.assertIsNone(verdict("1.7.0", False, set(), set()))
        self.assertIn("1.7.0 is being made", verdict("1.7.0", False, {picture}, set()))
        self.assertIn("has to be empty", verdict("1.7.0", False, set(), {picture}))
        self.assertIn("1.7.0 is being made", verdict("1.7.0", False, {picture}, {picture}))
        self.assertIsNone(verdict("1.7.0", True, {plugin, ota}, set()))
        self.assertIn("1.7.0.1 is being made", verdict("1.7.0.1", False, {ota}, set()))

    def number(self) -> str:
        ota = upload._git_in(TOP)("show", f"HEAD:{upload.OTA_CHANGELOG}")
        return re.match(r"caramos-ota \((.+?)-0caramos\d+\)", ota)[1]

    def findings(self, top: Path, target: str) -> list[release.Finding]:
        """What `tag` says of that clone's HEAD. The tag itself is another matter, and so are the
        clone's origin and the ISOs that were built on our own machine."""

        git = upload._git_in(top)
        with tempfile.TemporaryDirectory(prefix="caramos-release-test-") as folder:
            outside = self.recorded(top, git, git("rev-parse", "HEAD").strip(), target, Path(folder))
            found = release.tag_findings(top, target, False, outside)[0]
        print()
        for finding in found:
            print(f"  [{finding.check}] {finding.folder}: {finding.text.splitlines()[0][:200]}")
        return [finding for finding in found if finding.check not in ("tag", "origin", "iso")]

    def test_what_this_repository_still_lacks(self):
        number = self.number()
        tagged = bool(upload._git_in(TOP)("tag", "--list", f"v{number}", f"ota-{number}").split())
        target = max(number, FIRST, key=lambda text: tuple(map(int, text.split("."))))
        # While the file TRIAL is there, the number is out as a trial version only: `tag` refuses it, as it should, and
        # the release commit deletes the file (docs of the trial version). Every other lack still counts.
        trial = any((TOP / "packages/caramos-ota/series" / series / "TRIAL").exists() for series in ("noble", "resolute"))
        found = {(finding.check, finding.folder) for finding in self.findings(TOP, target)
                 if not (trial and "/TRIAL is still there" in finding.text)}
        problem = verdict(number, tagged, found, set(OPEN))
        self.assertIsNone(problem, problem)

    def test_what_is_left_once_the_number_is_there(self):
        """Task 11, Step 4, in a clone of its own: the packages get their numbers, prepare-release writes the rest. Then
        nothing of OPEN is left, or the pull request of 1.7.0 would be red for no reason."""

        if tuple(map(int, self.number().split("."))) >= tuple(map(int, FIRST.split("."))):
            self.skipTest("the number is there: test_what_this_repository_still_lacks asks for all of it")
        with tempfile.TemporaryDirectory(prefix="caramos-release-stamped-") as folder:
            clone, index = Path(folder) / "clone", Path(folder) / "Packages.gz"

            def run(*command: str) -> None:
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            run("git", "clone", "-q", "--shared", "--no-checkout", str(TOP), str(clone))
            run("git", "-C", str(clone), "checkout", "-q", "--detach", upload._git_in(TOP)("rev-parse", "HEAD").strip())
            (Path(folder) / "recorded").mkdir()
            git = upload._git_in(clone)
            launchpad = self.recorded(clone, git, git("rev-parse", "HEAD").strip(), FIRST,
                                      Path(folder) / "recorded").world.launchpad
            index.write_bytes(launchpad(ppa.index_url(ppa.MAIN)))
            sources = {name: source for name, (_, source) in ppa.index(ppa.MAIN, launchpad).items()}
            known = {*RECORDED, *upload.STAMPED, *(entry.source for entry in ppa._list_tool.package_folders(clone))}
            self.assertEqual(set(sources.values()) - known, set(), "recorded, but not on the real PPA: no list of "
                             "packages would ever be right with it")
            for package in ppa._list_tool.unreleased(clone, sources):
                changelog = clone / package / "debian/changelog"
                changelog.write_text(changelog.read_text(encoding="utf-8").replace(") UNRELEASED;", ") noble;", 1),
                                     encoding="utf-8")
            tool = str(clone / "packages/caramos-ota/tools/prepare-release.py")
            run("python3", "-I", tool, FIRST, "--packages-file", str(index))
            run("python3", "-I", tool, "--check", FIRST)
            run("git", "-C", str(clone), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-q",
                "-a", "-m", "stamp")
            found = self.findings(clone, FIRST)
        self.assertEqual([f"[{finding.check}] {finding.folder}: {finding.text}" for finding in found], [])

    def recorded(self, top: Path, git, head: str, target: str, folder: Path) -> release.Outside:
        """Every answer from outside is right: the PPA has what the last release had, the test PPA has HEAD's."""

        last = release.last_release_tag(git)
        packages = ppa._list_tool.package_folders
        (folder / "last").mkdir()
        (folder / "head").mkdir()
        upload._export(top, last, ["packages", ".gitmodules"], folder / "last")
        upload._export(top, head, ["packages", ".gitmodules"], folder / "head")
        main = dict(RECORDED)
        for entry in packages(folder / "last"):
            if entry.released and entry.binaries and (entry.source not in main or ppa.compare_versions(
                    entry.version, main[entry.source][0]) > 0):
                main[entry.source] = (entry.version, entry.binaries)
        binaries = {source: names for source, (_, names) in main.items()}
        series = ppa._list_tool.release_series(target)
        for entry in packages(folder / "head", series=series):
            if names := entry.binaries or (binaries.get(entry.source) or ppa._list_tool.BINARIES.get(entry.source)):
                binaries[entry.source] = names
        for name in upload.STAMPED:
            control = git("show", f"HEAD:packages/{name}/debian/control")
            binaries[name] = tuple(re.findall(r"^Package:\s*(\S+)", control, re.MULTILINE))
        launchpad = base.Launchpad(binaries, others=())
        for source, (version, _) in main.items():
            launchpad.put(ppa.MAIN, source, version)
        for name in upload.STAMPED:
            launchpad.put(ppa.TEST, name, f"{target}~test1-0caramos1", series=series.ubuntu, commit=head)
            shown = upload._git_show(top, last, f"packages/{name}/debian/changelog")
            if shown is not None:
                launchpad.put(ppa.MAIN, name, upload._first_entry(shown, name)["version"])
        for entry in packages(folder / "head", series=series):
            launchpad.put(ppa.TEST, entry.source, entry.version, series=series.ubuntu, commit=head)
        committed = datetime.fromisoformat(git("show", "-s", "--format=%cI", head).strip())
        now = committed + timedelta(hours=1)  # the run of the patches began after HEAD, and before now
        names = [*upload.PR_CHECKS, *upload.ISO_BUILDS, *upload.PATH_FILTERED.values(),
                 *(name for names in upload.NEWER_CHECKS.values() for name in names)]

        def github(path: str) -> object:
            if path == f"git/ref/heads/{series.branch}":
                return {"object": {"type": "commit", "sha": head}}
            if path.startswith("git/ref/tags/"):
                tag = path.removeprefix("git/ref/tags/")
                commit = git("rev-list", "-n1", tag).strip() if git("tag", "--list", tag).strip() else None
                return {"object": {"type": "commit", "sha": commit}} if commit else None
            if path.startswith(f"commits/{head}/check-runs"):
                return {"total_count": len(names), "check_runs": [
                    base.check_run(name, number=index + 1) for index, name in enumerate(names)]}
            if path.startswith(f"actions/runs?head_sha={head}&"):
                return {"total_count": 1, "workflow_runs": [{"id": 1, "check_suite_id": base.PUSH, "event": "push"}]}
            if path == RUNS:
                return {"total_count": 1, "workflow_runs": [{
                    "id": 1, "conclusion": "success", "html_url": "", "head_branch": series.branch,
                    "run_started_at": (committed + timedelta(minutes=1)).isoformat()}]}
            if path.startswith("issues?state=open"):
                return []
            raise AssertionError(f"no recorded answer for {path}")

        app = git("ls-tree", "HEAD", APP_CENTER).split()[2]

        def app_center(path: str) -> object:
            return [{"name": "v9", "commit": {"sha": app}}] if path.startswith("tags?") else {"draft": False}

        def never(*args):
            raise AssertionError("nothing is built, sent or asked")
        return release.Outside(
            world=upload.World(launchpad=launchpad, github=github, git=git, run=upload._run_command,
                               now=lambda: now, ask=never,
                               main_takes="" if ppa.is_first(series) else series.ubuntu),
            app_center=app_center, build=never, send=never, sleep=never, cache=folder / "cache",
            landing=lambda url: (200, "no-store", json.dumps(
                {"schema": 1, "release": target, "percent": 100}).encode()))


if __name__ == "__main__":
    unittest.main()
