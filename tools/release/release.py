#!/usr/bin/env python3
"""One command uploads a release in order, one makes its tag (docs/caramos-1.7-packages/plan-phase-4a-release.md, Task 6).

    release.py upload --ppa test --n N [--series S] [--together] [--key KEY] [--check-only]
                                                                                           make upload-test N=<n>
    release.py upload --ppa main --version X [--any-hour] [--main-takes S] [--key KEY] [--check-only]
                                                                                           make upload-release VERSION=x
    release.py tag X [--iso 1] [--main-takes S] [--home-iso FOLDER [--home-changes N]]     make tag-release VERSION=x

upload sends the whole chain, one group after the other, and waits until a computer could install a group before it
sends the next: the single packages whose number is not on the main PPA yet, caramos-artwork when its number is not on
this PPA, caramos-desktop, caramos-ota. Every check of upload.py is made for every package before the first one is
built, and again before each is sent. On the main PPA it asks to type the number twice: at the start, and before
caramos-ota, which reaches every computer and goes only within HOURS. Before each dput there, the 5% row of a handover
release is on the site (rollout_row.py). On the test PPA --together (TOGETHER=1) sends every group at once, in the same
order, and waits once for all. Launchpad is the state: the same command run again goes on where the last one stopped,
and sends nothing twice. Both commands work on the commit HEAD.

The number of the release says for which Ubuntu series the whole chain is: 1.x noble, 2.x resolute (two_series.py). On
the test PPA --series resolute (SERIES=resolute) tries a tree on the other one before its number is that of a release.
The main PPA takes a release for resolute only with --main-takes resolute (MAIN_TAKES=resolute): upload.py, check 1.

tag makes the checks that can be made before the tag is there, asks to type the number, then tags HEAD and pushes the
tag: v1.7.0; ota-1.7.0.1, or v1.7.0.1 with --iso 1; ota-1.7.0-2 for a package built again (upload.py, check 3). HEAD is the
newest commit of the branch that the release's series is made on: main, or caramos-2.0 (caramos_ota/series.py). Where GitHub
builds no ISO of that series, every tag needs --home-iso (HOME_ISO=): the folder of the two ISOs that were built from HEAD on
our own machine. home_iso.py looks into them, and the tag names them. --home-changes (HOME_CHANGES=): how many files of the
clone that built them were not those of the commit.

Exit 0: done (with --check-only: nothing stands in the way); 1: refused or stopped, with the reasons, also when the site
does not confirm that row or does not answer; 2: no answer from Launchpad or GitHub, or the program broke; 130: Ctrl-C.
Run with python3 -I; standard library only. The tests replace Outside: tests/test_release.py.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import functools
import gzip
import http.client
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves this folder out

import home_iso  # noqa: E402
import home_pair  # noqa: E402
import ppa  # noqa: E402
import rollout_row  # noqa: E402
import two_series  # noqa: E402
import upload  # noqa: E402
from ppa import State  # noqa: E402
from sent import JUST_SENT, SentFile, only_one_run  # noqa: E402

TOP = Path(__file__).resolve().parents[2]
CACHE = Path.home() / ".cache/caramos-release"
ARTWORK, DESKTOP, OTA = "caramos-artwork", "caramos-desktop", "caramos-ota"
RELEASE_RE = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){2,3}")

APP_CENTER = "packages/caramos-app-center"
APP_CENTER_GITHUB = "https://api.github.com/repos/VN-Linux-Family/CaramOS-app-center/"
ORIGIN_RE = re.compile(r"(git@github\.com:|(ssh://git@|https://)github\.com/)" + re.escape(upload.REPOSITORY)
                       + r"(\.git)?/?")
LANDING = rollout_row.LANDING + rollout_row.ROLLOUT
LANDING_TIMEOUT, LANDING_BYTES = 10, 4096  # as caramos-ota reads it

# caramos-ota goes to the main PPA on any day of the week, 8:00 to 12:00 in Vietnam. Computers take it 10 to 20 minutes
# after they start and a build can take half a day: a fault then shows while people are awake to see it.
VIETNAM = timezone(timedelta(hours=7))
HOURS = (8, 12)  # from, until

LOOK = timedelta(minutes=2)       # between two looks at Launchpad
# The index is read by its plain address; apt goes by InRelease and by-hash, and Launchpad's servers keep a copy of
# those for up to 270 seconds. A computer may see a package that much later than ppa.look.
SETTLE = timedelta(minutes=5)
NOT_ACCEPTED = timedelta(minutes=60)
SILENCE = timedelta(minutes=30)    # no answer from Launchpad for this long ends the wait

AGAIN = "To go on, run the same command again"


class Stopped(Exception):
    """The chain stops here, with words for the person: exit 1."""


class Finding(NamedTuple):
    check: str   # the number of a check of upload.py, or a word for one of this file
    folder: str  # below packages/, or "" for the whole release
    text: str


class Member(NamedTuple):
    job: upload.Job
    state: State
    text: str
    sent: datetime | None  # by this computer, less than JUST_SENT ago, and Launchpad does not show it yet

    @property
    def to_send(self) -> bool:
        return self.state is State.ABSENT and self.sent is None


@dataclass
class Outside:
    """Everything that is not this program and the repository's files; every function is replaced in the tests."""

    world: upload.World
    app_center: Callable[[str], object]                # as World.github, for the App Center's repository
    landing: Callable[[str], tuple[int, str, bytes]]   # GET: (status, Cache-Control, the first LANDING_BYTES + 1)
    # Task 15: the signed .changes of job.commit, made in an empty folder and left there: it is sent hours later
    build: Callable[[upload.Job, upload.World, Path], Path]
    send: Callable[[upload.Job, Path, upload.World], None]   # Task 15: dput; an exception when it failed
    sleep: Callable[[float], None]
    cache: Path
    iso_folder: Path | None = None   # tag: the folder of the ISOs that were built on our own machine
    iso_changes: int = 0


def _landing_get(url: str) -> tuple[int, str, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": "caramos-ota", "Accept": "application/json"})
    try:
        response = urllib.request.build_opener(ppa._NoRedirect).open(request, timeout=LANDING_TIMEOUT)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, response.headers.get("Cache-Control") or "", response.read(LANDING_BYTES + 1)


def real_outside(top: Path, key: str | None) -> Outside:
    def task_15(name: str, *args: object, **options: object) -> object:
        function = getattr(upload, name, None)
        if function is None:
            raise upload.Refused(f"upload.py has no {name}() yet: plan-phase-4a-release.md, Task 15")
        return function(*args, **options)

    return Outside(world=upload.real_world(top),
                   app_center=lambda path: upload._github_get(path, base=APP_CENTER_GITHUB), landing=_landing_get,
                   build=functools.partial(task_15, "build", key=key), send=functools.partial(task_15, "send"),
                   sleep=time.sleep, cache=CACHE)


def clean_environment() -> None:
    """`make upload-release VERSION=1.7.0` hands VERSION on to every make below it (MAKEFLAGS, the environment), where
    it would win over the VERSION of fcitx5's own Makefile."""

    for name in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL", "VERSION", "N", "ISO", "PPA", "ANY_HOUR",
                 "TOGETHER", "KNOWN_PATCH_ISSUE", "GPG_KEY", "MAIN_TAKES", "SERIES", "HOME_ISO", "HOME_CHANGES"):
        os.environ.pop(name, None)


# ---- The chain ---------------------------------------------------------------------------------------------------

class OnPpa:
    """What Launchpad says now, for the PPA of this chain (`archive`) and the main one; each address is asked once."""

    def __init__(self, archive: str, launchpad: ppa.Fetch, series: ppa.Series):
        self.archive, self.series = archive, series
        self.get = functools.cache(launchpad)

    def look(self, archive: str, source: str, version: str, binaries: frozenset[str]) -> tuple[State, str]:
        return ppa.look(archive, source, version, binaries, self.get, self.series)

    def sources(self) -> dict[str, str]:
        """binary -> source, in the main PPA's index; for a newer series in this PPA's too, where they come first"""
        archives = {ppa.MAIN, ppa.TEST} if ppa.may_have_nothing_yet(self.series) else {ppa.MAIN}
        return {name: source for archive in sorted(archives)
                for name, (_, source) in ppa.index(archive, self.get, self.series).items()}


def _artwork(tree: Path, series: ppa.Series) -> ppa._list_tool.Folder:
    entry = ppa._list_tool._debian_folder(tree, tree / "packages" / ARTWORK)
    if (there := ppa._list_tool.in_series(tree, entry, series)) is None:
        raise upload.Refused(f"packages/{ARTWORK} is not built for {series.ubuntu}")
    return there


def _single_packages(tree: Path, sources: dict[str, str],
                     series: ppa.Series = ppa.OLDEST) -> list[tuple[str, str, str, frozenset[str]]]:
    """(folder, source, version, binaries) of every released package that has a number of its own, without
    caramos-artwork: the numbers of `repository_versions`. Two folders of one source (veyon, veyon/4.11): the higher."""

    newest: dict[str, tuple[str, str, str, frozenset[str]]] = {}
    for entry in ppa._list_tool.package_folders(tree, series=series):
        folder = entry.path.removeprefix("packages/")
        if entry.source == ARTWORK:
            continue
        if not entry.released:
            print(f"left out: {folder} {entry.version} is UNRELEASED")
            continue
        if entry.source not in newest or ppa.compare_versions(entry.version, newest[entry.source][2]) > 0:
            names = ppa._list_tool.binaries_of(entry, sources)
            newest[entry.source] = (folder, entry.source, entry.version, frozenset(names))
    return sorted(newest.values())


def chain(tree: Path, on_ppa: OnPpa) -> list[list[str]]:
    """The folders below packages/ in the order in which they go to that PPA, in groups that go together."""

    for path, built_for in ppa._list_tool.not_built_for(tree, on_ppa.series):
        print(f"left out: {path.removeprefix('packages/')} is built for {built_for} only, not for "
              f"{on_ppa.series.ubuntu}")
    for path, why in ppa._list_tool.waiting(tree, on_ppa.series):
        print(f"left out: {path.removeprefix('packages/')}: {why}")
    singles = [folder for folder, *package in _single_packages(tree, on_ppa.sources(), on_ppa.series)
               if on_ppa.look(ppa.MAIN, *package)[0] is not State.PUBLISHED]
    artwork = _artwork(tree, on_ppa.series)
    there = on_ppa.look(on_ppa.archive, ARTWORK, artwork.version, frozenset(artwork.binaries))[0] is State.PUBLISHED
    return [group for group in (singles, [] if there else [ARTWORK], [DESKTOP], [OTA]) if group]


class _Checks(upload._Checks):
    """The checks of upload.py for one package of a chain, in one exported tree for all of them. `coming` (binary ->
    version): what this chain sends itself, no reason in check 8; `skip`: 3 and 7 where they cannot hold yet."""

    def __init__(self, job: upload.Job, world: upload.World, tree: Path, *, known_patch_issue: str | None = None,
                 coming: dict[str, str] | None = None, skip: frozenset[int] = frozenset()):
        super().__init__(job, world, contextlib.ExitStack(), known_patch_issue)
        self._tree = tree
        self.coming, self.skip = coming or {}, skip

    def check_on_github(self) -> None:
        if 3 not in self.skip:
            super().check_on_github()

    def check_order(self) -> None:
        if 7 not in self.skip:
            super().check_order()

    def listed(self) -> dict[str, str]:
        def comes(name: str, version: str) -> bool:
            if name not in self.coming:
                return False
            order = ppa.compare_versions(self.coming[name], version)
            return order == 0 or (order > 0 and not self.main)
        return {name: version for name, version in super().listed().items() if not comes(name, version)}


def _once(function: Callable) -> Callable:
    """The same question or command gets the same answer for the whole run."""

    answers: dict = {}

    def asked(*args: object) -> object:
        key = tuple(tuple(arg) if isinstance(arg, list) else arg for arg in args)
        if key not in answers:
            answers[key] = function(*args)
        return answers[key]
    return asked


def _print_findings(findings: list[Finding]) -> None:
    """One paragraph for a reason, with every package it holds for."""

    folders: dict[tuple[str, str], list[str]] = {}
    for finding in findings:
        folders.setdefault((finding.check, finding.text), []).append(finding.folder)
    for (check, text), names in folders.items():
        about = ", ".join(name for name in names if name)
        label = f"check {check}: " if check.isdigit() else ""
        print(f"\n- {about + ': ' if about else ''}{label}{text}")


def _revision(version: str) -> int:
    match = upload.REVISION_RE.match(version)
    return int(match["k"]) if match else 1


def _local(when: datetime) -> str:
    return when.astimezone(VIETNAM).strftime("%a %d/%m/%Y %H:%M")


def next_opening(now: datetime) -> datetime | None:
    """None within HOURS; else when they begin again."""

    start, end = HOURS
    here = now.astimezone(VIETNAM)
    if start <= here.hour < end:
        return None
    opening = here.replace(hour=start, minute=0, second=0, microsecond=0)
    return opening if here < opening else opening + timedelta(days=1)


class Chain:
    """One run: the packages of the chain at HEAD, their states, the checks."""

    def __init__(self, top: Path, head: str, tree: Path, archive: str, n: str | None, outside: Outside,
                 known_patch_issue: str | None = None, series: str | None = None):
        self.series = two_series.named(series) if series else two_series.of_changelog(
            (tree / upload.OTA_CHANGELOG).read_text(encoding="utf-8"))
        self.top, self.head, self.tree, self.archive, self.n = top, head, tree, archive, n
        self.outside, self.world = outside, outside.world
        self.main = archive == ppa.MAIN
        self.where = ppa.TARGET[archive]
        self.known_patch_issue = known_patch_issue
        self.checks_world = dataclasses.replace(self.world, run=_once(self.world.run), ask=_once(self.world.ask))
        self.sent = SentFile(outside.cache / "sent")
        self.warned: set[str] = set()
        now = self.on_ppa(archive)
        self.groups = [[self.member(folder, now) for folder in group] for group in chain(tree, now)]

    def on_ppa(self, archive: str) -> OnPpa:
        return OnPpa(archive, self.world.launchpad, self.series)

    def member(self, folder: str, now: OnPpa) -> Member:
        n = self.n if folder in upload.STAMPED else None
        job = upload.read_job(self.top, folder, self.archive, n, series=self.series.ubuntu, launchpad=now.get)
        if job.commit != self.head:
            raise Stopped(f"HEAD was {self.head} and is {job.commit} now: leave this clone alone while the chain starts")
        if not job.binaries:
            raise upload.Refused(f"packages/{folder}: the main PPA has no binary of {job.source}, and the folder names "
                                 "none: nobody can say when it has arrived")
        return self.look(job, now)

    def look(self, job: upload.Job, now: OnPpa) -> Member:
        state, text = now.look(job.ppa, job.source, job.version, job.binaries)
        sent = self.sent.when(job) if state is State.ABSENT else None
        if sent and self.world.now() - sent >= JUST_SENT:
            sent = None
        return Member(job, state, text, sent)

    @property
    def members(self) -> list[Member]:
        return [member for group in self.groups for member in group]

    def checks(self, job: upload.Job, *, coming: dict[str, str] | None = None,
               skip: frozenset[int] = frozenset()) -> list[Finding]:
        checks = _Checks(job, self.checks_world, self.tree, known_patch_issue=self.known_patch_issue, coming=coming,
                         skip=skip)
        checks.run()
        for warning in checks.warnings:
            if warning not in self.warned:
                self.warned.add(warning)
                print(f"warning: {warning}")
        return [Finding(str(refusal.check), job.folder, refusal.text) for refusal in checks.refusals]

    def coming(self) -> dict[str, str]:
        """The packages of this chain and their versions: on this PPA in the end, if not now."""

        return {name: member.job.version for member in self.members for name in member.job.binaries}

    def findings(self, skip: frozenset[int] = frozenset({7})) -> list[Finding]:
        """Every reason, before anything is built, not to send what is still to be sent."""

        coming = self.coming()
        found = []
        for member in self.members:
            job = member.job
            if member.state is State.FAILED:
                found.append(Finding("failed", job.folder, self.failed(job, member.text)))
            elif member.to_send:
                found += self.checks(job, coming=coming, skip=skip)
            elif not self.main and member.state is not State.ABSENT:
                found += self.other_content(job)
        return found

    def other_content(self, job: upload.Job) -> list[Finding]:
        """What is on the test PPA under this number already has to be what HEAD has."""

        checks = _Checks(job, self.checks_world, self.tree)
        if job.folder not in upload.STAMPED:
            text = checks.already()[1]
            return [Finding("10", job.folder, text)] if text else []
        reason = checks.differs(ppa.tested_commit(job.ppa, job.source, job.version, checks.get), check_folder_only=True)
        return [Finding("10", job.folder, f"{job.source} {job.version} is on {self.where} already, from other content: "
                                          f"{reason}. Take the next number, N={self.next_n(job)}")] if reason else []

    def warn_of_left_out(self) -> None:
        """The test PPA: a package that this chain leaves out because its number is there already, although its content
        has changed. `tag` refuses it; until then the trial is made with the old one."""

        found = []
        if ARTWORK not in {member.job.folder for member in self.members}:
            found += self.other_content(upload.read_job(self.top, ARTWORK, self.archive, None, series=self.series.ubuntu,
                                                        launchpad=upload._launchpad(self.world)))
        try:
            found = [finding for finding in _changed_without_a_number(self)
                     if finding.folder not in (*upload.STAMPED, ARTWORK)] + found
        except upload.GitFailed as error:
            print(f"warning: nobody compared the single packages with the last release: {error}")
        for finding in found:
            print(f"warning: this trial is made without what is new in {finding.folder}: {finding.text}")

    def next_n(self, job: upload.Job) -> int:
        """The first N that this release has not used: each release counts its trials from 1."""

        release = re.escape(job.version.partition("~test")[0])
        used = [int(match[1]) for entry in ppa.sources(job.ppa, job.source, self.world.launchpad)
                if (match := re.match(rf"{release}~test([1-9][0-9]*)-", entry.version))]
        return max([*used, int(self.n or 0)]) + 1

    def failed(self, job: upload.Job, text: str) -> str:
        if job.folder not in upload.STAMPED:
            todo = f"This number of {job.source} is used up: it needs a new number, on a new commit"
        elif self.main:
            also = (" (and the same for caramos-desktop when the adoption tables of this release are in main already)"
                    if job.folder == OTA else "")
            todo = ("Read the log on that page. When nothing changes on computers, one more build of this release: "
                    f"make -C packages/caramos-ota prepare-rebuild PACKAGE={job.source} REASON='why, one line'{also}, "
                    "then the test PPA, the pull request, make tag-release and make upload-release again. A change is "
                    "a release of its own")
        else:
            todo = f"Read the log on that page; the next try is make upload-test N={self.next_n(job)}"
        return f"{text}\n{todo}"

    def print_table(self, title: str) -> None:
        print(title)
        for member in self.members:
            state = "just sent" if member.sent else member.state.name
            print(f"  {member.job.source:<28} {member.job.version:<40} {state}")


# ---- upload --------------------------------------------------------------------------------------------------------

class _Upload:
    def __init__(self, run: Chain, release: str, any_hour: bool, together: bool, work: Path):
        self.chain, self.release, self.any_hour, self.work = run, release, any_hour, work
        # The order keeps computers in use from a package that comes before what it needs. Only machines of ours install
        # from the test PPA, apt holds such a package back there too, and Launchpad may take two hours for each group.
        self.together = together and not run.main
        self.outside, self.world, self.main = run.outside, run.world, run.main
        self.changes: dict[str, Path] = {}
        # What Launchpad does not show yet, sent by this run, by one a few minutes ago or from another computer.
        self.unseen = {member.job.folder for member in run.members if member.state is State.ABSENT}

    def go(self) -> None:
        to_send = [member.job for member in self.chain.members if member.to_send]
        if self.main and any(job.folder != OTA for job in to_send):
            upload.confirm(self.world, self.facts(to_send), self.release)
        # caramos-ota alone: its own question comes first, then its build.
        if not self.main or any(job.folder != OTA for job in to_send):
            for job in to_send:
                self.build(job)
        groups = [self.chain.members] if self.together else self.chain.groups
        for number, group in enumerate(groups):
            sending = [member.job for member in group if member.to_send]
            if self.main and any(job.folder == OTA for job in sending):
                self.last_question(sending[0])
            self.world.answers.clear()  # everything is asked again before a group goes
            for job in sending:
                self.build(job)
                self.send(job)
            waited = self.wait([member.job for member in group])
            if waited and number + 1 < len(groups):
                print(f"{SETTLE // timedelta(minutes=1)} more minutes, until every server of the PPA has it")
                self.outside.sleep(SETTLE.total_seconds())
        now = self.chain.on_ppa(self.chain.archive)
        self.chain.groups = [[self.chain.look(member.job, now) for member in group] for group in self.chain.groups]
        self.chain.print_table(f"On {self.chain.where}:")

    def facts(self, jobs: list[upload.Job]) -> str:
        lines = [f"\nCaramOS {self.release} goes to {self.chain.where}, from commit {jobs[0].commit}:"]
        for job in jobs:
            if job.folder == OTA:
                what = "every computer takes it; the last question comes before it is sent"
            elif job.folder == DESKTOP and _revision(job.version) > 1:
                what = f"computers with {self.release} take it at their next daily check"
            elif job.folder in (DESKTOP, ARTWORK):
                what = "no computer gets it before caramos-ota asks for it"
            else:
                what = "computers that have this package take it within a day"
            lines.append(f"  {job.source} {job.version}: {what}")
        return "\n".join(lines)

    def last_question(self, job: upload.Job) -> None:
        """Everything before caramos-ota is harmless or small. This one reaches every computer."""

        self.within_hours()
        now = self.chain.on_ppa(ppa.MAIN)
        lines = [f"\nOn {ppa.TARGET[ppa.MAIN]} (time in Vietnam):"]
        packages = [package[1:3] for package in _single_packages(self.chain.tree, now.sources(), self.chain.series)]
        for entry in (_artwork(self.chain.tree, self.chain.series), ppa._list_tool._debian_folder(
                self.chain.tree, self.chain.tree / "packages" / DESKTOP)):
            packages.append((entry.source, entry.version))
        for source, version in packages:
            date = ppa.published_at(ppa.MAIN, source, version, now.get)
            lines.append(f"  {source:<28} {version:<40} since {_local(date) if date else '? (Launchpad gives no date)'}")
        lines.append(f"\n{job.source} {job.version} goes to every computer now. Computers take it 10 to 20 minutes after "
                     "they start. This is the last point at which stopping costs nothing.")
        upload.confirm(self.world, "\n".join(lines), self.release)
        self.within_hours()  # the question may have stood there overnight

    def within_hours(self) -> None:
        opening = None if self.any_hour else next_opening(self.world.now())
        if opening:
            raise Stopped(f"caramos-ota goes to the main PPA only from {HOURS[0]:02}:00 to {HOURS[1]}:00 in Vietnam, "
                          "on any day, so that a fault shows while people are awake to see it. It may go on "
                          f"{opening.strftime('%A %d/%m/%Y %H:%M')}. A fix that must not wait: ANY_HOUR=1 (--any-hour)")

    def build(self, job: upload.Job) -> None:
        if job.folder not in self.changes:
            print(f"building {job.source} {job.version}")
            work = Path(tempfile.mkdtemp(prefix=job.source + "-", dir=self.work))
            self.changes[job.folder] = self.outside.build(job, self.world, work)

    def send(self, job: upload.Job) -> None:
        self.ask_launchpad_again()
        found = (self.chain.checks(job, coming=self.chain.coming(), skip=frozenset({7})) if self.together
                 else self.chain.checks(job))
        if found:
            _print_findings(found)
            raise Stopped(f"{job.source} {job.version} is refused now; nothing after it was sent")
        if self.main and job.folder == OTA:
            self.within_hours()  # its build may have waited until the evening for the passphrase
        upload.row_before_dput(job, self.chain.tree, self.world)  # a handover release: its 5% row before every dput
        # The line comes first: when the power goes in the middle of a dput, nobody knows whether it arrived.
        self.chain.sent.add(job, self.world.now())
        try:
            self.outside.send(job, self.changes[job.folder], self.world)
        except Exception:
            self.chain.sent.remove(job)
            raise
        print(f"{_local(self.world.now())} sent {job.source} {job.version}")

    def ask_launchpad_again(self) -> None:
        for key in [key for key in self.world.answers if key[0] == "launchpad"]:
            del self.world.answers[key]

    # ---- waiting ----

    def wait(self, jobs: list[upload.Job]) -> bool:
        """Look every LOOK until a computer can install all of them; False when that was so at the first look."""

        start = self.world.now()
        said: set[tuple[str, str]] = set()
        since: dict[tuple[str, str], datetime] = {}
        silent: datetime | None = None
        waited = False
        seen: set[str] = set()
        while True:
            now = self.world.now()
            try:
                on_ppa = self.chain.on_ppa(self.chain.archive)
                looks = {job: on_ppa.look(job.ppa, job.source, job.version, job.binaries) for job in jobs}
                for job, (state, _) in looks.items():
                    if state in (State.WAITING, State.PUBLISHED):
                        self.first_seen(job)
                        seen.add(job.folder)
            except ppa.PpaError as error:
                silent = silent or now
                if now - silent >= SILENCE:
                    raise ppa.PpaError(f"Launchpad has not answered for {SILENCE // timedelta(minutes=1)} minutes: "
                                       f"{error}") from error
                print(f"{_local(now)} no answer from Launchpad, tried again: {error}")
            else:
                silent = None
                for job, (state, text) in looks.items():
                    if (job.folder, text) not in said:  # a cache of Launchpad's may say an older one again
                        said.add((job.folder, text))
                        print(f"{_local(now)} {state.name}: {text}")
                    if state is State.FAILED:
                        raise Stopped(self.chain.failed(job, text))
                    if state is State.ABSENT and job.folder not in seen:
                        self.still_absent(job, now - (self.chain.sent.when(job) or start))
                    elif state is State.WAITING:
                        kind = _kind(text)
                        if kind == "publisher" and any((job.folder, later) in since for later in ("build", "index")):
                            continue  # an old answer: Launchpad went on with it long ago
                        self.still_waiting(job, kind, text, now - since.setdefault((job.folder, kind), now))
                if all(state is State.PUBLISHED for state, _ in looks.values()):
                    return waited
            waited = True
            self.outside.sleep(LOOK.total_seconds())

    def first_seen(self, job: upload.Job) -> None:
        """On the test PPA the same N can be sent from two commits: what appears has to be what HEAD has. (The tag keeps
        the main PPA to one commit.)"""

        if self.main or job.folder not in self.unseen:
            return
        self.ask_launchpad_again()
        found = self.chain.other_content(job)
        self.unseen.remove(job.folder)
        if found:
            _print_findings(found)
            raise Stopped(f"{job.source} {job.version} is not what HEAD has; nothing more was sent")

    def still_absent(self, job: upload.Job, passed: timedelta) -> None:
        if passed >= NOT_ACCEPTED:
            raise Stopped(f"{job.source} {job.version} is not on {self.chain.where} an hour after it was sent. "
                          "Launchpad did not take it; it wrote an e-mail to the owner of the key that says why. "
                          f"{AGAIN}: it is sent once more")

    def still_waiting(self, job: upload.Job, kind: str, text: str, passed: timedelta) -> None:
        limit, words = WAITS[kind]
        if passed >= limit:
            raise Stopped(f"{text}, for {passed // timedelta(hours=1)} hours. "
                          f"{words.format(source=job.source, folder=job.folder)}. {AGAIN}: nothing is sent twice")


# What a package can wait for (the texts of ppa.look), how long that is waited for, and what to do then. In December 2026
# builds began up to 20 hours after the upload, and Launchpad needed more than two hours to publish what was there.
WAITS = {
    "dependency": (timedelta(hours=1), "The build waits for a package that this PPA does not have, and that does not end "
                                       "by itself: the page names it. Send that package first, or change Build-Depends"),
    "build": (timedelta(hours=24), "Either no builder has taken it yet, and then nothing is wrong with the package: "
                                   "Launchpad's queue is long (https://launchpad.net/builders); or its build hangs, and "
                                   "the page has a button that cancels it"),
    "index": (timedelta(hours=8), "It is built, but the PPA does not offer every binary: compare the packages on the "
                                  "build's page with packages/{folder}/debian/control. One that was not built, or that "
                                  "was taken off, does not come by itself"),
    "publisher": (timedelta(hours=8), "Launchpad has the source and does nothing with it: look at "
                                      "https://launchpad.net/~vietnamlinuxfamily and its status page"),
}


def _kind(text: str) -> str:
    """Which of WAITS a text of ppa.look is about."""

    if "Dependency wait" in text:
        return "dependency"
    if text.startswith("the index of "):
        return "index"
    return "build" if "/+build/" in text else "publisher"


@contextlib.contextmanager
def _exported(top: Path, world: upload.World) -> Iterator[tuple[str, Path]]:
    """(the commit HEAD, its tree in a folder of its own)"""

    head = world.git("rev-parse", "--verify", "HEAD^{commit}").strip()
    if changes := world.git("status", "--porcelain").splitlines():
        more = f" and {len(changes) - 5} more" if len(changes) > 5 else ""
        print(f"warning: left out, because commit {head} does not have it: "
              f"{', '.join(line[3:] for line in changes[:5])}{more}")
    with tempfile.TemporaryDirectory(prefix="caramos-release-tree-") as folder:
        upload._export(top, head, [], Path(folder))
        yield head, Path(folder)


def _release_of(tree: Path) -> tuple[str | None, str | None]:
    """The release number in the changelogs of caramos-ota and of caramos-desktop."""

    numbers = []
    for folder in (OTA, DESKTOP):
        version = ppa._list_tool._debian_folder(tree, tree / "packages" / folder).version
        match = upload.REVISION_RE.match(version)
        numbers.append(match["release"] if match else None)
    return numbers[0], numbers[1]


def _number_findings(tree: Path, version: str) -> list[Finding]:
    return [Finding("number", folder, f"packages/{folder}/debian/changelog is at release {number}, not {version}")
            for folder, number in zip((OTA, DESKTOP), _release_of(tree)) if number != version]


def upload_chain(top: Path, archive: str, n: str | None, version: str | None, outside: Outside, *, any_hour: bool,
                 together: bool, check_only: bool, known_patch_issue: str | None, series: str | None = None) -> int:
    if archive == ppa.TEST and (version is not None or not upload.N_RE.fullmatch(n or "")):
        raise upload.Refused(f"the test PPA takes --n N (make upload-test N=<n>), a whole number from 1 up: {n!r}")
    if archive == ppa.MAIN and (n is not None or not RELEASE_RE.fullmatch(version or "")):
        raise upload.Refused(f"the main PPA takes --version x.y.z or x.y.z.n (make upload-release VERSION=x): {version!r}")
    if archive == ppa.MAIN and together:
        raise upload.Refused("--together is for the test PPA only: on the main PPA the order protects computers in use")
    if archive == ppa.MAIN and series is not None:
        raise upload.Refused("--series is for the test PPA only: on the main PPA the release's number says it")
    upload.program_as_committed(outside.world, sends=not check_only)  # before the first question
    with only_one_run(outside.cache), _exported(top, outside.world) as (head, tree):
        run = Chain(top, head, tree, archive, n, outside, known_patch_issue, series)
        run.print_table(f"To {run.where}, in this order (HEAD {head}):")
        if archive == ppa.TEST:
            run.warn_of_left_out()
        found = run.findings()
        if archive == ppa.MAIN:
            found = _number_findings(tree, version) + found
        if found:
            _print_findings(found)
            print("\nNothing was sent.")
            return 1
        if check_only:
            print("Nothing stands in the way of what is still to be sent. Nothing was sent (--check-only).")
            return 0
        with tempfile.TemporaryDirectory(prefix="chain-", dir=outside.cache) as work:
            _Upload(run, version or "", any_hour, together, Path(work)).go()
    return 0


# ---- tag -----------------------------------------------------------------------------------------------------------

def last_release_tag(git: Callable[..., str], series: ppa.Series = ppa.OLDEST) -> str | None:
    """The release tag nearest to HEAD in its history. A newer series counts its own releases only, and before its first
    one there is none: the tags of 1.x in its history are of packages that its computers never get."""

    if ppa.is_first(series):
        return git("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", "--match", "ota-[0-9]*", "HEAD").strip()
    own = [f"{kind}{series.caramos}.[0-9]*" for kind in ("v", "ota-")]
    if not git("tag", "--merged", "HEAD", "--list", *own).strip():
        return None
    return git("describe", "--tags", "--abbrev=0", "--match", own[0], "--match", own[1], "HEAD").strip()


def landing_says(get: Callable[[str], tuple[int, str, bytes]], release: str) -> tuple[str | None, int | None]:
    """(what is wrong with the site's answer about this release or None, its percentage): the "HTTP contract with the
    landing" of plan-phase-4a-engine.md. A computer with this release asks the same."""

    url = f"{LANDING}?release={urllib.parse.quote(release, safe='')}"
    wrong = f"the landing does not answer {url} as its contract says, and computers with {release} ask it: "
    try:
        status, caching, body = get(url)
    except (OSError, http.client.HTTPException) as error:
        return f"{wrong}{type(error).__name__}: {error}", None
    if status != 200:
        return f"{wrong}status {status}, not 200", None
    if "no-store" not in caching.lower():
        return f"{wrong}no Cache-Control: no-store", None
    if len(body) > LANDING_BYTES:
        return f"{wrong}more than {LANDING_BYTES} bytes", None
    try:
        said = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        return f"{wrong}not JSON", None
    percent = said.get("percent") if isinstance(said, dict) else None
    if (not isinstance(said, dict) or type(said.get("schema")) is not int or said["schema"] != 1
            or said.get("release") != release or type(percent) is not int or not 0 <= percent <= 100):
        return f"{wrong}{json.dumps(said)[:200]}", None
    return None, percent


def _number_at(run: Chain, folder: str, commit: str) -> str | None:
    """The version that packages/<folder> had at that commit; None when it was not there, or not released."""

    path = f"packages/{folder}"
    if not run.world.git("ls-tree", "--name-only", commit, "--", path).strip():
        return None
    with tempfile.TemporaryDirectory(prefix="caramos-release-last-") as name:
        tree = Path(name)
        upload._export(run.top, commit, [path, *two_series.shared_makefiles(run.top, commit, upload._git_process)],
                       tree)
        entries = ([ppa._list_tool._debian_folder(tree, tree / path)] if folder in upload.STAMPED
                   else ppa._list_tool.package_folders(tree, series=run.series))
    return next((entry.version for entry in entries if entry.path == path and entry.released), None)


def _changed_without_a_number(run: Chain) -> list[Finding]:
    """A change under a number that is used. When the main PPA has had it, the change reaches nobody: Launchpad never
    takes a number twice. When the last release's tag has it, two contents get one number: the ISOs of v1.7.0 are out
    hours before the PPA has its packages, and a rebuild goes out from a later commit."""

    last = last_release_tag(run.world.git, run.series)
    if last is None:   # the first release of a series: no content of its own has any number yet (upload.py, checks 2 and 9)
        return []
    folders = [entry.path.removeprefix("packages/")
               for entry in ppa._list_tool.package_folders(run.tree, series=run.series)]
    get = upload._launchpad(run.world)
    found = []
    for folder in [*folders, DESKTOP, OTA]:
        names = upload.source_changed(run.world, folder, last, run.head, series=run.series.ubuntu)
        if not names:
            continue
        job = upload.read_job(run.top, folder, ppa.MAIN, None, series=run.series.ubuntu, launchpad=get)
        needed = upload.number_needed(run.world, folder, run.head)
        if needed and ppa.compare_versions(job.version, needed[0]) < 0:
            refactor = needed[1]
            found.append(Finding("changed", folder, (
                f"its source for {refactor.series} changed in {refactor.start[:12]}..{refactor.end[:12]} under "
                f"{job.source} {job.version}, a number that is out already: it needs {needed[0]} or higher "
                "(upload.REFACTORS)")))
            continue
        if any(entry.version == job.version for entry in ppa.sources(ppa.MAIN, job.source, get)):
            who = "the main PPA has had"
        elif _number_at(run, folder, last) == job.version:
            who = f"{last} has"
        else:
            continue
        todo = "it needs a new number"
        if upload.TABLES.issuperset(names):
            todo = ("these are the adoption tables of the release, so it is built again together with caramos-ota "
                    f"(make -C packages/caramos-ota prepare-rebuild PACKAGE={job.source} REASON='why, one line')")
        shown = ", ".join(names[:10]) + (f" and {len(names) - 10} more" if len(names) > 10 else "")
        found.append(Finding("changed", folder, f"changed since {last}, but {who} {job.source} {job.version} already: "
                                                f"{todo}. {shown}"))
    return found


def _release_tool(run: Chain, version: str) -> list[Finding]:
    """`make check-release` and its last part, the list, by itself (make stops at the first fault); both with the index
    that the other checks have seen."""

    with tempfile.TemporaryDirectory(prefix="caramos-release-index-") as folder:
        index = Path(folder) / "Packages.gz"
        try:
            index.write_bytes(upload._launchpad(run.world)(ppa.index_url(ppa.MAIN, run.series)))
        except ppa.NotFound:
            if not ppa.may_have_nothing_yet(run.series):
                raise
            index.write_bytes(gzip.compress(b""))   # before the first release of a series
        found = []
        for name, command in (
                ("check-release", ["make", "--no-print-directory", "-C", "packages/caramos-ota", "check-release",
                                   f"VERSION={version}", f"PACKAGES_FILE={index}", f"REPOSITORY={run.top}"]),
                ("list", ["python3", "-I", "packages/caramos-ota/tools/ppa-packages.py", "--check", "--release", version,
                          "--packages-file", str(index)])):
            code, output = run.world.run(command, run.tree)
            if code != 0:
                what = "make check-release" if name == "check-release" else "the release's list of packages"
                found.append(Finding(name, OTA, f"{what} (VERSION={version}) exits {code}\n{upload._tail(output, 15)}"))
    return found


def _app_center(run: Chain) -> list[Finding]:
    """The ISO builds the App Center from the submodule: it has to be a released one."""

    commit = run.world.git("ls-tree", run.head, "--", APP_CENTER).split()
    if len(commit) != 4 or commit[1] != "commit":
        return [Finding("app-center", "caramos-app-center", f"{APP_CENTER} is no submodule at HEAD")]
    world = dataclasses.replace(run.world, github=run.outside.app_center, answers={})
    tags = [str(tag.get("name")) for tag in upload._pages(world, "tags") or ()
            if str(tag.get("name")).startswith("v") and isinstance(tag.get("commit"), dict)
            and tag["commit"].get("sha") == commit[2]]
    if not tags:
        return [Finding("app-center", "caramos-app-center",
                        f"the App Center's commit {commit[2]} has no tag v* in its repository: release it first")]
    for tag in tags:
        answer = upload._github(world, f"releases/tags/{urllib.parse.quote(tag, safe='')}")
        if isinstance(answer, dict) and answer.get("draft") is False:
            return []
    return [Finding("app-center", "caramos-app-center",
                    f"the App Center has the tag {', '.join(tags)}, but no release on GitHub for it yet")]


def _branch_of(version: str) -> str:
    """The branch on which releases with this number are made."""

    return (ppa._list_tool.series_table.of_release(version) or ppa.OLDEST).branch


def _branch_is_head(world: upload.World, head: str, branch: str) -> list[Finding]:
    answer = world.github(f"git/ref/heads/{branch}")  # never from the answers kept: "right now"
    target = answer.get("object") if isinstance(answer, dict) else None
    commit = target.get("sha") if isinstance(target, dict) else None
    if commit == head:
        return []
    return [Finding(branch, "", f"HEAD {head} is not {branch} on GitHub, which is {commit} now: the tag goes on {branch}'s "
                                f"newest commit (git fetch origin, git switch --detach origin/{branch})")]


def _home_isos(run: Chain, version: str) -> tuple[list[Finding], str]:
    """(what is wrong with the ISOs that were built on our own machine, the lines about them for the tag)"""

    outside, series = run.outside, run.series
    if outside.iso_folder is None:
        if series.iso_on_github:
            return [], ""
        run.checks_world.home_pair = True   # said here, once
        return [Finding("iso", "", (
            f"GitHub builds no ISO of CaramOS {series.caramos}.x: build the two from HEAD on our own machine (make release with "
            f"MINT_VERSION={series.mint_version}) and add HOME_ISO=<their folder>, also for a release that gives no ISO to "
            "people"))], ""
    try:
        found, sums = home_iso.check_pair(outside.iso_folder, version, run.head, run.tree, outside.iso_changes)
    except home_iso.Refused as error:
        found, sums = [str(error)], {}
    run.checks_world.home_pair = True
    return [Finding("iso", "", text) for text in found], home_pair.lines(version, sums) if sums else ""


def _tag_name(checks: upload._Checks, version: str, iso: bool) -> tuple[str, list[Finding]]:
    """The tag of this release and what stands in its way."""

    git = checks.world.git
    names = checks.release_and_tags()[1]
    rebuild = len(names) == 1
    if rebuild and iso:
        raise upload.Refused(f"{names[0]} is a package built again: it makes no ISO, leave ISO out")
    name = names[0] if rebuild else f"v{version}" if iso or version.count(".") == 2 else f"ota-{version}"
    found = []
    for tag in names if rebuild else (f"v{version}", f"ota-{version}"):
        where = [place for place, there in (("on GitHub", checks.tag_commit(tag)), ("in this clone", git("tag", "--list", tag)))
                 if there]
        if where:
            more = " Another build needs a higher revision: prepare-rebuild once more." if rebuild else ""
            found.append(Finding("tag", "", f"the tag {tag} exists already, {' and '.join(where)}.{more}"))
    if rebuild:
        for tag in (f"v{version}", f"ota-{version}"):
            commit = checks.tag_commit(tag)
            if commit and checks.in_clone(commit) and (commit == checks.job.commit or git(
                    "merge-base", commit, checks.job.commit).strip() != commit):
                found.append(Finding("tag", "", f"{name} has to be on a later commit than {tag}, which is {commit}"))
    return name, found


def tag_findings(top: Path, version: str, iso: bool, outside: Outside,
                 isos: list[str] | None = None) -> tuple[list[Finding], str, int | None, str]:
    """(every reason not to tag HEAD as this release, the tag's name, the site's percentage, HEAD). `isos` gets the lines of
    the tag about ISOs built on our own machine."""

    if not RELEASE_RE.fullmatch(version):
        raise upload.Refused(f"{version!r} is not a release number x.y.z or x.y.z.n")
    with _exported(top, outside.world) as (head, tree):
        run = Chain(top, head, tree, ppa.MAIN, None, outside)
        job = next(member.job for member in run.members if member.job.folder == OTA)
        checks = _Checks(job, run.checks_world, tree)
        name, found = _tag_name(checks, version, iso)
        found = _branch_is_head(run.world, head, _branch_of(version)) + _number_findings(tree, version) + found
        wrong, words = _home_isos(run, version)
        found += wrong
        if isos is not None and words:
            isos.append(words)
        # Where a push goes: `pushurl` when there is one, and to each address when there are several.
        addresses = run.world.git("remote", "get-url", "--push", "--all", "origin").splitlines()
        if not all(ORIGIN_RE.fullmatch(address.strip()) for address in addresses):
            found.append(Finding("origin", "", f"the tag is pushed to origin, which is not {upload.REPOSITORY} here"))
        found += _release_tool(run, version)
        sources = OnPpa(ppa.MAIN, upload._launchpad(run.world), run.series).sources()
        found += [Finding("unreleased", path.removeprefix("packages/"),
                          "its first changelog entry is UNRELEASED: the change would stay behind on every computer")
                  for path in ppa._list_tool.unreleased(tree, sources, run.series)]
        found += _changed_without_a_number(run)
        found += run.findings(skip=frozenset({3, 7}))
        checks.check_runs()  # of HEAD, also when no package is left to send; printed once
        found += [Finding(str(refusal.check), "", refusal.text) for refusal in checks.refusals]
        found += _app_center(run)
        problem, percent = landing_says(outside.landing, version)
        if problem:
            found.append(Finding("landing", "", problem))
        return found, name, percent, head


def make_tag(top: Path, version: str, iso: bool, outside: Outside) -> int:
    upload.program_as_committed(outside.world, sends=True)  # its checks decide the tag
    isos: list[str] = []
    found, name, percent, head = tag_findings(top, version, iso, outside, isos)
    branch = _branch_of(version)
    if found:
        print(f"HEAD {head} does not become {name}:")
        _print_findings(found)
        return 1
    if name.startswith("v") and isos:
        starts = ("The two ISOs above are this release from then on: the tag names them, and the workflow takes no others. "
                  "They go public with home_iso.py r2 and not before. The number is used up then")
    elif name.startswith("v"):
        starts = ("It starts the release build: two ISOs go public (GitHub Release, R2, SourceForge). The number is used "
                  "up then")
    else:
        starts = "It starts no build and nothing goes public by itself; make upload-release sends the packages"
    facts = (f"\n{name} goes on commit {head}, {branch}'s newest. {starts}.\n"
             f"The site gives {version} to {percent}% of the computers.")
    upload.confirm(outside.world, facts, version)
    git = outside.world.git
    if moved := _branch_is_head(outside.world, head, branch):
        raise Stopped(moved[0].text)
    title = f"CaramOS {version}" + (f", {name}" if name.startswith("ota-") else "")
    git("tag", "-a", "-m", "\n\n".join([title, *isos]), name, head)
    try:
        git("push", "origin", f"refs/tags/{name}")
    except BaseException:
        git("tag", "-d", name)
        print(f"The tag was not pushed, and {name} is taken off this clone again. When GitHub got it all the same, the "
              "same command says so.")
        raise
    word = f" MAIN_TAKES={outside.world.main_takes}" if outside.world.main_takes else ""
    if name.startswith("v") and isos:
        print(f"{name} is on GitHub, and its run of build.yml is red until R2 has the two ISOs:\n"
              f"  python3 -I tools/release/home_iso.py r2 {outside.iso_folder} {version}")
    print(f"{name} is on GitHub. Next: make upload-release VERSION={version}{word}, on this commit.")
    return 0


# ---- The command line ------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None, *, outside: Outside | None = None, top: Path = TOP) -> int:
    parser = argparse.ArgumentParser(prog="release.py", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("upload", help="send the whole chain to a PPA")
    sub.add_argument("--ppa", required=True, choices=sorted(ppa.ON_COMMAND_LINE))
    sub.add_argument("--n", help="the test number of this run (test PPA)")
    sub.add_argument("--series", choices=sorted(ppa.BY_UBUNTU), help="test PPA: the computers of another Ubuntu series")
    sub.add_argument("--version", help="the release (main PPA)")
    sub.add_argument("--key", help="the signing key")
    sub.add_argument("--any-hour", action="store_true", help="caramos-ota also outside the hours, for a fix")
    sub.add_argument("--together", action="store_true", help="test PPA: send every group at once, then wait for all")
    sub.add_argument("--check-only", action="store_true", help="the chain and the checks; nothing is built or sent")
    sub.add_argument("--known-patch-issue", metavar="NUMBER", help="as in upload.py")
    sub = commands.add_parser("tag", help="check HEAD, tag it and push the tag")
    sub.add_argument("version")
    sub.add_argument("--iso", help="1: a hotfix x.y.z.n with ISOs of its own")
    sub.add_argument("--home-iso", type=Path, metavar="FOLDER", help="the two ISOs that were built on our own machine")
    sub.add_argument("--home-changes", default="0", metavar="N", help="the files of that clone that were not the commit's")
    for command in commands.choices.values():
        command.add_argument("--main-takes", default="", help="as in upload.py: a release for this newer series goes out",
                             choices=[name for name, row in ppa.BY_UBUNTU.items() if not ppa.is_first(row)])
    args = parser.parse_args(argv)
    if outside is None:
        clean_environment()
        outside = real_outside(top, getattr(args, "key", None))
    try:
        outside.world.main_takes = args.main_takes
        if args.command == "tag":
            if args.iso not in (None, "1"):
                raise upload.Refused(f"ISO={args.iso}: only ISO=1")
            if not re.fullmatch(r"[0-9]{1,4}", args.home_changes):
                raise upload.Refused(f"HOME_CHANGES={args.home_changes}: a whole number")
            outside.iso_folder, outside.iso_changes = args.home_iso, int(args.home_changes)
            return make_tag(top, args.version, args.iso == "1", outside)
        return upload_chain(top, ppa.ON_COMMAND_LINE[args.ppa], args.n, args.version, outside, any_hour=args.any_hour,
                            together=args.together, check_only=args.check_only, known_patch_issue=args.known_patch_issue,
                            series=args.series)
    except (upload.Refused, Stopped) as error:
        print(f"release.py: stopped: {error}", file=sys.stderr)
        return 1
    except upload.NotConfirmed as error:
        print(f"release.py: not confirmed: {error}. Nothing more was sent. {AGAIN}", file=sys.stderr)
        return 1
    except (ppa.PpaError, upload.NoAnswer) as error:
        print(f"release.py: no answer: {error}. {AGAIN}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(f"release.py: stopped by Ctrl-C. {AGAIN}", file=sys.stderr)
        return 130
    except Exception as error:  # a broken program never says "go on"
        print(f"release.py: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
