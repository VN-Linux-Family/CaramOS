"""caramos-upgrade: takes a CaramOS 1.x computer to CaramOS 2.x.

    caramos-upgrade --check      whether this computer can go, what would come and go, and what is in the way
    caramos-upgrade --download   the same, and then have everything that the upgrade needs on the disk
    caramos-upgrade --rehearse   the same, and then try the whole upgrade out on a copy of this computer
    caramos-upgrade --report     what the last one of these three found, once more
        --even-metered           download also over a network that costs by the megabyte
        --verbose                also print every command and what went wrong in it

None of them changes the computer: their files are in /var/cache/caramos-upgrade. What was downloaded stays there for the
next time, and so does the last report.

Exit codes: 0 all is well, 3 this computer cannot go (or nothing was tried here yet), 4 the download did not come to its
end, 5 another program installs software, or this command runs already, 6 the rehearsal found something that stops the
upgrade, 130 the person stopped it.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import logging
import os
import signal
import subprocess
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import TextIO

from caramos_convert.checks import busy
from caramos_convert.texts import language
from caramos_convert.view import ViewError

from . import report as written
from . import rehearse, stages, support, texts
from .view import WORK, UpgradeView

CAN, CANNOT, NOT_DOWNLOADED, RUNNING, FOUND, STOPPED = 0, 3, 4, 5, 6, 130
LOCK = Path("run/caramos-upgrade.lock")


def architecture() -> str:
    return subprocess.run(["dpkg", "--print-architecture"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          check=True).stdout.strip()


class Progress:
    """The stage in words, and then a line at every tenth: this can go into a file as well."""

    def __init__(self, lang: str, out: TextIO) -> None:
        self.lang, self.out, self.stage, self.tenth = lang, out, "", 0

    def __call__(self, stage: str, done: int, whole: int) -> None:
        if stage != self.stage:
            self.stage, self.tenth = stage, 0
            print(texts.word(self.lang, f"stage-{stage}"), file=self.out, flush=True)
        tenth = 10 * done // whole if whole else 0
        if tenth > self.tenth:
            self.tenth = tenth
            print(f"  {10 * tenth}%", file=self.out, flush=True)


def go(root: Path, lang: str, out: TextIO, arch: str, until: str, metered: bool) -> int:
    """Look, and go on as far as was asked for, and say what was found."""
    def say(*lines: str) -> None:
        print(*lines, sep="\n", file=out, flush=True)

    if busy(root):
        say(texts.word(lang, "busy"))
        return RUNNING
    view = UpgradeView(root, root / WORK.relative_to("/"))
    # What a look has left that was killed. The caller holds the lock.
    _tidy(view)
    try:
        answer = support.ask(view, arch)
    except ViewError as error:
        # Without dpkg's database nobody knows what this computer is.
        say(*written.listed(lang, "problems", [("dpkg-broken", str(error) + "\n")]), "", texts.word(lang, "cannot"))
        return CANNOT
    if answer.code:
        say(texts.REFUSALS[lang][answer.code])
        return CANNOT
    if until != stages.LOOK and answer.edition in rehearse.UNTRIED:
        # Before some gigabytes come, and not with the rest at the end.
        say(texts.problem(lang, "untried", answer.edition.capitalize())[0], "")
    try:
        report = stages.run(view, answer.edition, until=until, metered=metered, say=Progress(lang, out))
        if until != stages.LOOK:
            stages.keep_report(view, report)
    except KeyboardInterrupt:
        say("", texts.word(lang, "stopped"))
        return STOPPED
    finally:
        _tidy(view)
    say(*written.lines(lang, report))
    if not report.looked_well or (report.stage == stages.LOOK and report.untried):
        return CANNOT
    if report.end:
        return NOT_DOWNLOADED
    return FOUND if report.failed else CAN


def _tidy(view: UpgradeView) -> None:
    """A look leaves nothing, but it takes nothing away either that a download or a rehearsal has left."""
    if not (stages.has_download(view) or stages.last_report(view)):
        view.forget()


@contextlib.contextmanager
def _stoppable() -> Iterator[None]:
    """A shutdown, or somebody who ends this program, stops it as Ctrl+C does: the copy is cleaned up then."""
    def stop(*_: object) -> None:
        raise KeyboardInterrupt

    before = {number: signal.signal(number, stop) for number in (signal.SIGTERM, signal.SIGHUP)}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def main(argv: list[str], *, root: Path = Path("/"), env: Mapping[str, str] | None = None, stdout: TextIO | None = None,
         euid: int | None = None, arch: str | None = None) -> int:
    parser = argparse.ArgumentParser(prog="caramos-upgrade", description="Take CaramOS 1.x to CaramOS 2.x.")
    what = parser.add_mutually_exclusive_group(required=True)
    for word, stage, text in (("check", stages.LOOK, "say whether this computer can go, and what is in the way"),
                              ("download", stages.FETCH, "and download everything that the upgrade needs"),
                              ("rehearse", stages.REHEARSE, "and try the whole upgrade out on a copy of this computer")):
        what.add_argument(f"--{word}", dest="until", action="store_const", const=stage, help=f"{text}; change nothing")
    what.add_argument("--report", action="store_true", help="say once more what the last one of these found")
    parser.add_argument("--even-metered", action="store_true", help="download also over a network that costs by the megabyte")
    parser.add_argument("--verbose", action="store_true", help="also print every command and what went wrong in it")
    args = parser.parse_args(argv)
    lang, out = language(os.environ if env is None else env), stdout or sys.stdout
    if (os.geteuid() if euid is None else euid) != 0:
        print(texts.word(lang, "need-root"), file=out)
        return CANNOT
    if args.report:
        view = UpgradeView(root, root / WORK.relative_to("/"))
        report = stages.last_report(view)
        lines = written.headed(lang, report, stages.is_the_same(view)) if report else [texts.word(lang, "no-report")]
        print(*lines, sep="\n", file=out)
        return CAN if report else CANNOT
    # The names of a person's sources go to the screen, and into report.json and order.json, which only root reads. No
    # log keeps them.
    logging.basicConfig(level=logging.INFO if args.verbose else logging.CRITICAL, format="%(message)s")
    (root / LOCK).parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(root / LOCK, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(texts.word(lang, "open-elsewhere"), file=out)
            return RUNNING
        with _stoppable():
            return go(root, lang, out, arch or architecture(), args.until, args.even_metered)
