"""The stages of the upgrade that come before anything on the computer changes, one after the other: look, download,
rehearse. Each of them can end the way; what it has found is in the Report.

When all is well there is an order (Order) in the folder of the view: what was looked at, downloaded and rehearsed. The
next stage, which makes the way back and arms the real upgrade, belongs behind run(). It has to ask rehearsed() first: an
order counts only for the computer as it was then.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from caramos_convert import rehearse as shared
from caramos_convert.journal import sync_folder
from caramos_convert.timeshift import READY
from caramos_convert.view import ViewError

from . import checks, cuts, fetch, finish, rehearse
from .view import UpgradeView

log = logging.getLogger("caramos_upgrade")

LOOK, FETCH, REHEARSE = STAGES = ("look", "fetch", "rehearse")
ORDER, REPORT = "order.json", "report.json"
# How often all of it is begun anew, because a source or the computer has changed meanwhile.
ROUNDS = 3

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
    def failed(self) -> list[str]:
        return rehearse.Result(self.lines).stops


@dataclass(frozen=True)
class Order:
    edition: str
    names: list[str]
    off: list[str]
    # The packages, accounts and sources of the computer, as rehearse.state() has them.
    state: str
    before: dict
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
    _forget(view, ORDER)
    say(LOOK, 0, 1)
    found = checks.examine(view, edition)
    plan = found.simulation
    report = Report(edition=edition, time=round(time.time()), installs=len(plan.installs), upgrades=len(plan.upgrades),
                    removals=list(plan.removals), download=plan.download_bytes, growth=plan.disk_bytes,
                    timeshift=found.timeshift == READY, problems=[list(dataclasses.astuple(one)) for one in found.problems])
    # Asked for once more below, with the network that is there then.
    if metered:
        report.problems = [one for one in report.problems if one[0] != "metered"]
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
    order = Order(edition, names, list(found.off), state, before.words())
    if until == FETCH:
        return report
    report.stage = REHEARSE
    result = rehearse.run(view, rehearse.Task(order.names, order.off, before), say=lambda done, whole: say(REHEARSE, done, whole))
    # With another computer below it, neither a good end nor a bad one says anything.
    if _state(view) != state:
        report.lines = ["changed"]
        return report
    report.lines, report.numbers = result.lines, result.numbers
    if not result.stops:
        _keep(view, ORDER, dataclasses.asdict(dataclasses.replace(order, rehearsed=True)))
    return report


def rehearsed(view: UpgradeView) -> Order | None:
    """The order that was rehearsed, when the computer is still the one that it was made for."""
    try:
        order = Order(**json.loads((view.work / ORDER).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None
    return order if order.rehearsed and order.state == _state(view) else None


def _state(view: UpgradeView) -> str:
    return json.dumps(shared.state(view.root), sort_keys=True)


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


