"""The stages of the upgrade that come before anything on the computer changes, one after the other: look, download,
rehearse. Each of them can end the way; what it has found is in the Report.

When all is well there is an order (Order) in the folder of the view: what was looked at, downloaded and rehearsed. The
next stage, which makes the way back and arms the real upgrade, belongs behind run(). It has to run the whole look again
and stop at everything that stops there, for an order says nothing about what came up since: /boot/efi that is read only,
a disk that is full. And it has to ask rehearsed(): an order counts only for the computer as it was then. It cannot ask it to go on after a cut, for with the first new package
the computer is another one: what it needs then, its order and its journal, belongs outside of /var/cache.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from caramos_convert import rehearse as convert_rehearse
from caramos_convert.journal import sync_folder
from caramos_convert.timeshift import READY
from caramos_convert.view import ViewError

from . import checks, cuts, fetch, finish, rehearse
from .view import EXTRA, File, UpgradeView

log = logging.getLogger("caramos_upgrade")

LOOK, FETCH, REHEARSE = STAGES = ("look", "fetch", "rehearse")
ORDER, REPORT = "order.json", "report.json"
# How often all of it is begun anew, because a source or the computer has changed meanwhile.
ROUNDS = 3
# What decides beside the packages and the sources which version apt takes.
APT = ("etc/apt/preferences", "etc/apt/preferences.d/*", "etc/apt/apt.conf", "etc/apt/apt.conf.d/*", f"{EXTRA}/*")

Say = Callable[[str, int, int], None]


@dataclass
class Report:
    """What there is to tell a person, and what report.json keeps. `stage` is the last one that was begun. `end` is a code
    of fetch.py when the download did not come to its end. `lines` and `numbers` are those of rehearse.py."""

    stage: str = LOOK
    edition: str = ""
    time: int = 0
    installs: int = 0
    upgrades: int = 0
    removals: list[str] = field(default_factory=list)
    download: int = 0
    growth: int = 0
    timeshift: bool = False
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


def run(view: UpgradeView, edition: str, *, until: str = REHEARSE, metered: bool = False, say: Say = lambda *_: None) -> Report:
    """`metered`: the person has said that this network may be used even when it costs. `say` gets the stage, how much is
    done and of how much; an exception from it ends all of it, and what has come stays for the next time."""
    # What an earlier one has left takes room, and the look would tell the person that there is too little.
    if not rehearse.clean(view.root):
        return Report(stage=REHEARSE, edition=edition, time=round(time.time()), lines=["copy an earlier one still stands"])
    report = Report()
    for number in range(ROUNDS):
        if number:
            log.warning("something has changed meanwhile: once more from the look")
        report = _round(view, edition, until, metered, say)
        if report.end[:1] != ["fetch-renewed"] and report.lines != ["changed"]:
            break
    return report


def _round(view: UpgradeView, edition: str, until: str, metered: bool, say: Say) -> Report:
    # A look alone says nothing about a rehearsal. All that goes further makes a report of its own (keep_report), and the
    # order has to be the one of that report.
    if until != LOOK or not is_the_same(view):
        _forget(view, ORDER)
    say(LOOK, 0, 1)
    found = checks.examine(view, edition)
    plan = found.simulation
    report = Report(edition=edition, time=round(time.time()), installs=len(plan.installs), upgrades=len(plan.upgrades),
                    removals=list(plan.removals), download=plan.download_bytes, growth=plan.disk_bytes,
                    timeshift=found.timeshift == READY, problems=[list(dataclasses.astuple(one)) for one in found.problems])
    # Asked for once more below, with the network that is there then.
    if metered:
        report.problems = [one for one in report.problems if one[0] not in ("metered", "metered-unknown")]
    if found.stops or until == LOOK:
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
    end = fetch.run(view, names, files, metered=metered, say=lambda done, whole: say(FETCH, done, whole))
    if end.code:
        report.end = [end.code, end.detail]
        return report
    order = Order(edition, names, list(found.off), state, before.words(),
                  {name: list(dataclasses.astuple(file)) for name, file in files.items()})
    if until == FETCH:
        return report
    report.stage = REHEARSE

    def go_on(done: int, whole: int) -> None:
        """With another computer below it, neither a good end nor a bad one says anything, and a rehearsal is long."""
        if _state(view) != state:
            raise _Changed
        say(REHEARSE, done, whole)

    try:
        go_on(0, 100)
        result = rehearse.run(view, rehearse.Task(order.names, order.off, before), say=go_on)
        go_on(100, 100)
    except _Changed:
        report.lines = ["changed"]
        return report
    report.lines, report.numbers = result.lines, result.numbers
    if not result.stops:
        _keep(view, ORDER, dataclasses.asdict(dataclasses.replace(order, rehearsed=True)))
    return report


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
    return json.dumps([convert_rehearse.state(view.root), settings], sort_keys=True)


# -- the files ---------------------------------------------------------------------------------------------------------
def keep_report(view: UpgradeView, report: Report) -> None:
    _keep(view, REPORT, dataclasses.asdict(report))


def last_report(view: UpgradeView) -> Report | None:
    try:
        return Report(**json.loads((view.work / REPORT).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def _keep(view: UpgradeView, name: str, data: dict) -> None:
    """The whole file or none. Only root reads it: it has names of accounts, and what they use."""
    cuts.point(name.partition(".")[0], view.root)
    view.work.mkdir(parents=True, exist_ok=True)
    new = view.work / f"{name}.new"
    new.unlink(missing_ok=True)
    with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=True)
        file.flush()
        os.fsync(file.fileno())
    cuts.point(name.partition(".")[0], view.root)
    os.replace(new, view.work / name)
    sync_folder(view.work)


def _forget(view: UpgradeView, name: str) -> None:
    with contextlib.suppress(FileNotFoundError):
        (view.work / name).unlink()


def has_download(view: UpgradeView) -> bool:
    """Whether something of a download is here, whole or in part: a mere look leaves it for the next stage."""
    return any(view.archives.rglob("*.deb*"))
