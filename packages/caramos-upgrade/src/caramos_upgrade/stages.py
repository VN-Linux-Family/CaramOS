"""The stages of the upgrade that come before anything on the computer changes, one after the other: look, download,
rehearse (run), and then the way back and the link for the next start (upgrade). Each of them can end the way; what it has
found is in the Report. The next start of the computer goes on in offline.py.

When all is well there is an order (Order) in the folder of the view: what was looked at, downloaded and rehearsed. The
stage `arm` runs the whole look again and stops at everything that stops there, for an order says nothing about what came
up since: /boot/efi that is read only, a disk that is full. And an order counts only for the computer as it was then. With
the first new package it is another one, so what the upgrade needs from there on is in its journal, outside of /var/cache.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import hashlib
import json
import logging
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from caramos_convert import checks as convert_checks
from caramos_convert import locks
from caramos_convert import rehearse as convert_rehearse
from caramos_convert.timeshift import READY
from caramos_convert.view import ViewError

from . import arm, checks, fetch, finish, journal, rehearse, room
from .finding import Finding
from .view import EXTRA, File, UpgradeView

log = logging.getLogger("caramos_upgrade")

# Beside the stages: another program installs something.
WAIT = "wait"
LOOK, FETCH, REHEARSE, SNAPSHOT, ARM = STAGES = ("look", "fetch", "rehearse", "snapshot", "arm")
# For another program that installs something right now.
LOCK_SECONDS = 60
# The daily updates of the system can begin at any time of a preparation, and may take this long.
WAIT_SECONDS, PAUSE = 7200, 2
ORDER, REPORT = "order.json", "report.json"
# How often all of it is begun anew, because a source or the computer has changed meanwhile.
ROUNDS = 3
# caramos-ota from 1.7.0.3 on; an older one does not know the question, and that is a no as well.
OFFER, OFFER_SECONDS = ("caramos-ota", "--upgrade-offer", "ask"), 60
# What decides beside the packages and the sources which version apt takes.
APT = ("etc/apt/preferences", "etc/apt/preferences.d/*", "etc/apt/apt.conf", "etc/apt/apt.conf.d/*", f"{EXTRA}/*")

# The stage, how much is done and of how much. The trial run has `packages` besides: unpacked, set up, and of how many. The download
# has `still` while nothing comes, and everything has `again` when it is begun anew because something has changed meanwhile.
Say = Callable[..., None]


@dataclass
class Report:
    """What there is to tell a person, and what report.json keeps. `stage` is the last one that was begun. `end` is a code
    of fetch.py when the download did not come to its end, and one of endings.py from the stage `snapshot` on. `lines` and
    `numbers` are those of rehearse.py."""

    stage: str = LOOK
    edition: str = ""
    time: int = 0
    installs: int = 0
    upgrades: int = 0
    removals: list[str] = field(default_factory=list)
    # The sources that are switched off.
    off: list[str] = field(default_factory=list)
    download: int = 0
    growth: int = 0
    timeshift: bool = False
    # Old address -> new one (sources.MOVED), and the way back that wayback.choose() has found (way_words).
    moved: dict[str, str] = field(default_factory=dict)
    way: dict = field(default_factory=dict)
    problems: list[list] = field(default_factory=list)
    end: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    numbers: dict[str, int] = field(default_factory=dict)

    @property
    def looked_well(self) -> bool:
        return not any(stops for _, _, stops in self.problems)

    @property
    def untried(self) -> str:
        """The name of the edition when nobody may upgrade it yet, whatever else was found."""
        return next((detail for code, detail, _ in self.problems if code == "untried"), "")

    def beyond(self, agreed: Report) -> dict:
        """What this look has that a yes to `agreed` was no yes to; empty when that yes still holds. It holds when less goes, as after
        the computer's own `apt-get autoremove`: somebody who has agreed to more need not be asked again."""
        more = {"removals": sorted(set(self.removals) - set(agreed.removals)), "off": sorted(set(self.off) - set(agreed.off)),
                "moved": sorted(address for address, new in self.moved.items() if agreed.moved.get(address) != new and address not in agreed.off),
                "way": self.way.get("kind", "") if self.way.get("kind", "") != agreed.way.get("kind", "") else ""}
        return {name: what for name, what in more.items() if what}

    @property
    def saved(self) -> list[str]:
        """The person's files that the upgrade would overwrite, as the trial run has found."""
        return [one.words for one in map(Finding.read, self.lines) if one.code == "saved"]

    @property
    def failed(self) -> list[str]:
        return rehearse.Result(self.lines).stops


@dataclass(frozen=True)
class Order:
    edition: str
    names: list[str]
    off: list[str]
    # The packages, accounts, sources and settings of apt of the computer (_state).
    state: str
    before: dict
    # What was downloaded: name -> size, kind of sum, sum.
    files: dict[str, list]
    rehearsed: bool = False
    moved: dict[str, str] = field(default_factory=dict)


def run(view: UpgradeView, edition: str, *, until: str = REHEARSE, metered: bool = False, say: Say = lambda *_, **__: None,
        agreed: Report | None = None) -> Report:
    """`metered`: the person has said that this network may be used even when it costs. `say` gets the stage, how much is
    done and of how much; an exception from it ends all of it, and what has come stays for the next time. `agreed`: the look
    that the person has said yes to. When there is more to agree to now, it ends right after the look (`other-offer`)."""
    # What an earlier one has left takes room, and the look would tell the person that there is too little.
    if not rehearse.clean(view.root):
        return Report(stage=REHEARSE, edition=edition, time=round(time.time()), lines=["copy an earlier one still stands"])
    report = Report()
    for number in range(ROUNDS):
        if number:
            log.warning("something has changed meanwhile: once more from the look")
            say = _again(say)
        report = _round(view, edition, until, metered, say, agreed)
        if report.end[:1] != ["fetch-renewed"] and report.lines != ["changed"]:
            break
    return report


def _again(say: Say) -> Say:
    return functools.partial(say, again=True)


def _round(view: UpgradeView, edition: str, until: str, metered: bool, say: Say, agreed: Report | None) -> Report:
    # A look alone says nothing about a rehearsal. All that goes further makes a report of its own (keep_report), and the
    # order has to be the one of that report.
    if until != LOOK or not is_the_same(view):
        _forget(view, ORDER)
    found = _examined(view, edition, LOOK, say)
    plan = found.simulation
    report = Report(edition=edition, time=round(time.time()), installs=len(plan.installs), upgrades=len(plan.upgrades),
                    removals=list(plan.removals), off=list(found.off), moved=dict(found.moved), download=plan.download_bytes, growth=plan.disk_bytes,
                    timeshift=found.timeshift == READY, problems=[list(dataclasses.astuple(one)) for one in found.problems])
    # Asked for once more below, with the network that is there then.
    if metered:
        report.problems = [one for one in report.problems if one[0] not in ("metered", "metered-unknown")]
    if found.stops:
        return report
    way = arm.wayback.choose(view)
    report.way = way_words(way)
    if way.kind == "none":
        report.problems.append(["no-way", f"{way.why or '-'} {way.needs_bytes} {way.free_bytes}", True])
        return report
    if agreed is not None and report.beyond(agreed):
        # Not after the download and the trial run: the person would come back after an hour, to a question.
        report.end = ["other-offer", ""]
    if until == LOOK or report.end:
        return report
    state = _state(view)
    names, _ = view.wanted(edition)
    before = finish.Before.of(view, edition, plan)
    report.stage = FETCH
    try:
        files = view.files(names)
    except ViewError as error:
        report.end = ["fetch-failed", str(error)]
        return report
    end = fetch.run(view, names, files, metered=metered, say=lambda done, whole, **more: say(FETCH, done, whole, **more))
    if end.code:
        report.end = [end.code, end.detail]
        return report
    order = Order(edition, names, list(found.off), state, before.words(),
                  {name: list(dataclasses.astuple(file)) for name, file in files.items()}, moved=dict(found.moved))
    if until == FETCH:
        return report
    report.stage = REHEARSE

    # While the copy stands, no package may come at all, not even the same one once more: its files lie below the copy.
    below = convert_rehearse.state(view.root)

    def go_on(done: int, whole: int, **more: object) -> None:
        """With another computer below it, neither a good end nor a bad one says anything, and a rehearsal is long."""
        if convert_rehearse.state(view.root) != below or _state(view) != state:
            raise _Changed
        say(REHEARSE, done, whole, **more)

    try:
        go_on(0, 100)
        result = rehearse.run(view, rehearse.Task(order.names, order.off, before, order.moved), say=go_on)
        go_on(100, 100)
    except _Changed:
        report.lines = ["changed"]
        return report
    report.lines, report.numbers = result.lines, result.numbers
    if not result.stops:
        _keep(view, ORDER, dataclasses.asdict(dataclasses.replace(order, rehearsed=True)))
    return report


def _examined(view: UpgradeView, edition: str, stage: str, say: Say) -> checks.Found:
    """The look, at a time when no other program installs anything: a package that is half there meanwhile is no fault, and the
    person must not be told to repair it. TimeoutError when that program does not end."""
    end = time.monotonic() + WAIT_SECONDS
    while True:
        while convert_checks.busy(view.root):
            if time.monotonic() >= end:
                raise TimeoutError("another program installs software all the time")
            say(WAIT, 0, 1)
            time.sleep(PAUSE)
        say(stage, 0, 1)
        try:
            before = convert_rehearse.state(view.root)
        except OSError:
            before = None
        found = checks.examine(view, edition)
        if before is None or time.monotonic() >= end or (not convert_checks.busy(view.root) and convert_rehearse.state(view.root) == before):
            return found


def upgrade(view: UpgradeView, edition: str, *, metered: bool = False, say: Say = lambda *_, **__: None,
            agreed: Report | None = None, told: dict | None = None) -> Report:
    """All that comes before the restart. When the stage of the report is `arm` and it has no end, the next start of the
    computer goes into the upgrade; else nothing has changed. `agreed` is the look that the person has read before they said yes.
    `told` is for the result after the upgrade, such as names that nobody could look up any more by then.
    What was rehearsed already, on a computer that is still the same, is not rehearsed again."""
    report = Report()
    for number in range(ROUNDS):
        if number:
            say = _again(say)
        order, report = rehearsed(view), last_report(view) or Report()
        if order is None or report.stage != REHEARSE or report.end or report.failed:
            try:
                report = run(view, edition, metered=metered, say=say, agreed=agreed)
            except TimeoutError as error:
                return Report(edition=edition, end=["busy", str(error)])
            if report.end[:1] == ["other-offer"]:
                return report
            keep_report(view, report)
            if not report.looked_well or report.end or report.failed:
                return report
            order = rehearsed(view)
        if order is None:
            report.end = ["changed", ""]
            continue
        if agreed is not None and report.beyond(agreed):
            # A trial run of an earlier day, and the sources have changed since: the next one is that of the new look.
            report.end = ["other-offer", ""]
            _forget(view, ORDER)
            continue
        try:
            report.end = _arm(view, order, report, told or {}, say)
        except TimeoutError as error:
            report.end = ["busy", str(error)]
        if report.end[:1] != ["changed"]:
            break
        _forget(view, ORDER)
    return report


def is_open(root: Path) -> bool:
    """Whether the CaramOS site lets this computer go now (caramos_ota.upgrade_offer). The offer can be closed at any time, also
    for one that has downloaded everything already. No answer is a no."""
    try:
        said = subprocess.run(OFFER, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=OFFER_SECONDS,
                              check=False)
    except (OSError, subprocess.SubprocessError) as error:
        log.warning("the offer: %s", error)
        return False
    if said.returncode:
        log.warning("the offer is closed: %s", (said.stdout + said.stderr).strip()[-300:])
    return said.returncode == 0


def _arm(view: UpgradeView, order: Order, report: Report, told: dict, say: Say) -> list[str]:
    """The stages `snapshot` and `arm`, with the look around them: how they ended, empty when the computer is armed.
    caramos-ota's lock is held for each look and not in between: wayback.make() takes it itself, and would wait for us."""
    root = view.root
    report.stage = ARM
    if link := arm.others_link(root):
        return ["other-update", link]
    if not is_open(root):
        return ["closed", ""]
    with locks.ota(root, LOCK_SECONDS):
        # The sources are read once more. An order says nothing about what came up since it was made.
        found = _examined(view, order.edition, ARM, say)
        if problems := [list(dataclasses.astuple(one)) for one in found.problems if one.stops]:
            report.problems = problems
            return ["problems", ""]
        if not _is_the_plan(view, order, found):
            return ["changed", ""]
    way = arm.wayback.choose(view)
    before, report.way = report.way, way_words(way)
    if way.kind == "none":
        return ["no-way-back", way.why]
    if before and way.kind != before["kind"]:
        # The person has read about another one.
        return ["other-offer", ""]
    report.stage = SNAPSHOT
    say(SNAPSHOT, 0, 100)
    try:
        arm.wayback.make(way, lambda done, whole: say(SNAPSHOT, done, whole))
    except arm.wayback.WayBackFailed as error:
        return ["busy" if error.code == "busy" else "snapshot-failed", str(error)]
    report.stage = ARM
    try:
        say(ARM, 0, 1)
        # Once more: the copy can have taken an hour.
        still_open = is_open(root)
        with locks.ota(root, LOCK_SECONDS):
            if not still_open:
                end = ["closed", ""]
            elif too_full := room.too_full(root, found.simulation, 0, 0):
                report.problems = [["disk", f"{folder} {needed} {free}", True] for folder, needed, free in too_full]
                end = ["problems", ""]
            else:
                end = _last_look(view, order, told, found.simulation.disk_bytes, report.saved)
    except BaseException:
        # Stopped, or an error: the computer is as it was.
        if not arm.disarm(root):
            arm.wayback.forget(root)
        raise
    if end:
        arm.wayback.forget(root)
    return end


def way_words(way: object) -> dict:
    """An answer of wayback.choose() or exists() for the report and for the window."""
    return {"kind": way.kind, "why": way.why, "needs": way.needs_bytes, "free": way.free_bytes}


def _is_the_plan(view: UpgradeView, order: Order, found: checks.Found) -> bool:
    """Whether the sources would still do what was rehearsed, with the same files."""
    return (sorted(found.off) == sorted(order.off) and found.moved == order.moved and sorted(found.simulation.removals) == order.before["removals"]
            and view.wanted(order.edition)[0] == order.names
            and {name: list(dataclasses.astuple(file)) for name, file in view.files(order.names).items()} == order.files)


def _last_look(view: UpgradeView, order: Order, told: dict, growth: int, saved: list[str]) -> list[str]:
    """The way back can have taken an hour. The computer and the files are still those of the rehearsal, and stay so until
    the journal is there."""
    with locks.frontend(view.root, LOCK_SECONDS):
        if not is_the_same(view) or view.not_here({name: File(*words) for name, words in order.files.items()}):
            return ["changed", ""]
        arm.arm(view.root, journal.Journal(journal.ARM, order.edition, order.names, order.off, order.before, order.state,
                                           order.files, arm.sessions(view.root), told, growth, moved=order.moved, saved=saved))
    return []


class _Changed(Exception):
    """The computer is not the one of the look any more."""


def rehearsed(view: UpgradeView) -> Order | None:
    """The order that was rehearsed, when the computer is still the one that it was made for and every file of the download
    is here and whole. That reads all of them, some gigabytes. This alone is no leave for the real upgrade, which runs the
    whole look again first."""
    order = _order(view)
    return order if order and not view.not_here({name: File(*words) for name, words in order.files.items()}) else None


def is_the_same(view: UpgradeView) -> bool:
    """Whether there is an order, and the computer is still the one that it was made for."""
    return _order(view) is not None


def _order(view: UpgradeView) -> Order | None:
    try:
        order = Order(**json.loads((view.work / ORDER).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None
    return order if order.rehearsed and order.state == _state(view) else None


def _state(view: UpgradeView) -> str:
    settings = {}
    for path in sorted(path for name in APT for path in view.root.glob(name)):
        with contextlib.suppress(OSError):
            settings[str(path.relative_to(view.root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    # Not when dpkg wrote its list: it does so also when it had nothing to do (`dpkg --configure -a`, which `caramos-ota
    # --repair` calls), and a computer that is ready for the upgrade would have to go through the trial run again.
    *_, texts = convert_rehearse.state(view.root)
    status = view.root / "var/lib/dpkg/status"
    found = status.stat()
    return json.dumps([_packages(status, found.st_mtime_ns, found.st_ino, found.st_size), texts, settings], sort_keys=True)


@functools.lru_cache(maxsize=8)
def _packages(status: Path, *_: int) -> str:
    """What dpkg says of the packages, in whatever order. The trial run asks twice a second, and the file has megabytes: it is
    read again only when it is another one."""
    return hashlib.sha256(b"\n\n".join(sorted(one.strip(b"\n") for one in status.read_bytes().split(b"\n\n")))).hexdigest()


# -- the files ---------------------------------------------------------------------------------------------------------
def keep_report(view: UpgradeView, report: Report) -> None:
    _keep(view, REPORT, dataclasses.asdict(report))


def last_report(view: UpgradeView) -> Report | None:
    try:
        return Report(**json.loads((view.work / REPORT).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def _keep(view: UpgradeView, name: str, data: dict) -> None:
    journal.keep(view.work / name, data, view.root, name.partition(".")[0])


def _forget(view: UpgradeView, name: str) -> None:
    with contextlib.suppress(FileNotFoundError):
        (view.work / name).unlink()


def has_download(view: UpgradeView) -> bool:
    """Whether something of a download is here, whole or in part: a mere look leaves it for the next stage."""
    return any(view.archives.rglob("*.deb*"))
