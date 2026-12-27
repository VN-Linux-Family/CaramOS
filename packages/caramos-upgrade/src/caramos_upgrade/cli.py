"""caramos-upgrade: takes a CaramOS 1.x computer to CaramOS 2.x.

    caramos-upgrade --check      whether this computer can go, what would come and go, and what is in the way
    caramos-upgrade --download   the same, and then have everything that the upgrade needs on the disk
    caramos-upgrade --rehearse   the same, and then try the whole upgrade out on a copy of this computer
    caramos-upgrade --report     what the last one of these three found, once more
    caramos-upgrade --upgrade    the same, then the question; and then a way back, and the upgrade at the next start
    caramos-upgrade --disarm     not at the next start after all: the computer stays what it is
    caramos-upgrade --go-on      an upgrade that stopped in the middle, after three starts: try again, with a restart
    caramos-upgrade --go-back    back to CaramOS 1.x, with a restart, while there is a way back (wayback.py)
    caramos-upgrade --way-back   the question of the way back in a window, for the Update Center
    caramos-upgrade --window     the same as --upgrade in a window, in caramos-upgrade.service (engine.py)
    caramos-upgrade --reminder   what the person has to know at the login (reminder.py)
        --yes                    no question; the restart is left to the person
        --even-metered           also download over a metered network
        --verbose                also print every command and what went wrong in it

The last six ask for an administrator's password when they need one, for they are behind buttons. The others want sudo.

Before the restart none of them changes the computer: their files are in /var/cache/caramos-upgrade. What was downloaded
stays there for the next time, and so does the last report.

Exit codes: 0 all is well, 3 this computer cannot go (or nothing was tried here yet), 4 the download did not come to its
end, 5 another program installs software, or this command runs already, 6 the rehearsal found something that stops the
upgrade, 130 the person stopped it.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import TextIO

from caramos_convert.checks import busy
from caramos_convert.texts import answer, language
from caramos_convert.view import ViewError, without_credentials

from . import arm, computer, endings, fetch, journal, only_one, rehearse, reminder, stages, wayback
from . import messages, pages
from . import report as written
from . import support, texts
from .view import WORK, File, UpgradeView

log = logging.getLogger("caramos_upgrade")

CAN, CANNOT, NOT_DOWNLOADED, RUNNING, FOUND, STOPPED = 0, 3, 4, 5, 6, 130
RUN = Path("run/caramos-upgrade")
PROGRAM, WAY_BACK = reminder.PROGRAM, "/usr/lib/caramos-upgrade/way-back"
# What a program that runs already is asked: to open its window once more (engine.py).
SHOW = RUN / "show"
# caramos_lab's state, readable by everybody (caramos_ota.upgrade_offer reads it too).
LAB = Path("var/lib/caramos-ota/lab/state.json")


def architecture() -> str:
    return subprocess.run(["dpkg", "--print-architecture"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          check=True).stdout.strip()


class Progress:
    """The stage in words, and then a line at every tenth: this can go into a file as well."""

    def __init__(self, lang: str, out: TextIO) -> None:
        self.lang, self.out, self.stage, self.tenth, self.told = lang, out, "", 0, set()

    def __call__(self, stage: str, done: int, whole: int, *, still: bool = False, again: bool = False, **_: object) -> None:
        for key, now in (("again", again), ("still", still)):
            if now and key not in self.told:
                print(pages.word(self.lang, key), file=self.out, flush=True)
            self.told = self.told | {key} if now else self.told - {key}
        if stage != self.stage:
            self.stage, self.tenth = stage, 0
            words = endings.WORDS[self.lang].get(f"stage-{stage}") or texts.word(self.lang, f"stage-{stage}")
            print(words, file=self.out, flush=True)
        tenth = 10 * done // whole if whole else 0
        if tenth > self.tenth:
            self.tenth = tenth
            print(f"  {10 * tenth}%", file=self.out, flush=True)


class Trouble(Exception):
    """Nothing can be looked at. The exit code; what is the matter was said."""


def _open(root: Path, lang: str, say: Callable[..., None], arch: str) -> tuple[UpgradeView, str]:
    """The view, and the edition of a computer that may go."""
    if busy(root):
        say(texts.word(lang, "busy"))
        raise Trouble(RUNNING)
    view = UpgradeView(root, root / WORK.relative_to("/"))
    # What a look has left that was killed. The caller holds the lock.
    _tidy(view)
    try:
        answer = support.ask(view, arch)
    except ViewError as error:
        # Without dpkg's database nobody knows what this computer is.
        say(*written.listed(lang, "problems", [("dpkg-broken", str(error) + "\n")]), "", texts.word(lang, "cannot"))
        raise Trouble(CANNOT) from None
    if answer.code:
        say(texts.REFUSALS[lang][answer.code])
        raise Trouble(CANNOT)
    return view, answer.edition


def go(root: Path, lang: str, out: TextIO, arch: str, until: str, metered: bool) -> int:
    """Look, and go on as far as was asked for, and say what was found."""
    say = _sayer(out)
    view, edition = _open(root, lang, say, arch)
    if until != stages.LOOK and edition in rehearse.UNTRIED:
        # Before some gigabytes come, and not with the rest at the end.
        say(texts.problem(lang, "untried", edition.capitalize())[0], "")
    try:
        report = stages.run(view, edition, until=until, metered=metered, say=Progress(lang, out))
        if until != stages.LOOK:
            stages.keep_report(view, report)
    except KeyboardInterrupt:
        say("", texts.word(lang, "stopped"))
        return STOPPED
    except TimeoutError:
        say("", texts.word(lang, "busy"))
        return RUNNING
    finally:
        _tidy(view)
    return _said(lang, say, report)


def _said(lang: str, say: Callable[..., None], report: stages.Report) -> int:
    say(*written.lines(lang, report))
    if not report.looked_well or (report.stage == stages.LOOK and report.untried):
        return CANNOT
    if report.end:
        return NOT_DOWNLOADED
    return FOUND if report.failed else CAN


def upgrade(root: Path, lang: str, out: TextIO, inp: TextIO, arch: str, yes: bool, metered: bool) -> int:
    """The look and the question, and then all that comes before the restart. A terminal that closes meanwhile takes
    nothing with it, for nothing has changed until then: this runs here, and in no unit."""
    say = _sayer(out)
    view, edition = _open(root, lang, say, arch)
    if not stages.is_open(root):
        # Not "not this computer's turn yet": a pupil's computer has none, it has to be put on the list.
        say(texts.word(lang, "pupil") if is_pupil(root) else endings.ENDS[lang]["closed"])
        return CANNOT
    try:
        before = None
        while True:
            looked = stages.run(view, edition, until=stages.LOOK, metered=metered, say=Progress(lang, out))
            if code := _said(lang, say, looked):
                return code
            if before and (new := pages.different(lang, looked.beyond(before), messages.known(root, looked))):
                say("", *new)
            if not yes and not _yes(lang, "start", out, inp):
                return CAN
            report = stages.upgrade(view, edition, metered=metered, say=Progress(lang, out), agreed=looked, told=told(root, looked))
            if report.end[:1] != ["other-offer"] or yes:
                break
            say("", endings.ENDS[lang]["other-offer"], "")
            before = looked
        if report.end and report.end[0] in endings.ENDS[lang]:
            why = [wayback.words(arm.wayback.choose(root), lang)] if report.end[0] == "no-way-back" else report.end[1].splitlines()
            say("", endings.ENDS[lang][report.end[0]], *(f"    {line}" for line in why))
            return RUNNING if report.end[0] == "busy" else CANNOT
        if report.stage != stages.ARM or report.end:
            return _said(lang, say, report)
        say("", endings.word(lang, "armed"))
        if yes:
            say("", endings.word(lang, "take-back"))
        elif _yes(lang, "restart", out, inp):
            subprocess.run(["systemctl", "--no-block", "reboot"], check=False)
        else:
            say("", endings.word(lang, "take-back"))
        return CAN
    except KeyboardInterrupt:
        arm.disarm(root)
        say("", texts.word(lang, "stopped"))
        return STOPPED
    except TimeoutError:
        # Only the look says it so, before anything has begun.
        say("", texts.word(lang, "busy"))
        return RUNNING
    finally:
        _tidy(view)


def told(root: Path, report: stages.Report) -> dict:
    """What the page after the upgrade needs to know of the computer as it is now: by then the old names are gone."""
    return {"replaced": messages.replaced(report, messages.known(root, report))}


def _yes(lang: str, question: str, out: TextIO, inp: TextIO) -> bool:
    """Only a clear yes is one."""
    while True:
        print("", endings.word(lang, question), sep="\n", end="", file=out, flush=True)
        line = inp.readline()
        if not line.strip():
            return False
        if (said := answer(line)) is not None:
            return said


def under_way(root: Path, lang: str, say: Callable[..., None], disarm: bool) -> int | None:
    """With a journal there is nothing to look at or to try any more, and a look would change the files that the next start
    needs. None when there is none."""
    made = journal.read(root)
    if disarm:
        done = arm.disarm(root)
        say(endings.word(lang, "disarmed" if done else "nothing-armed" if made is None else "too-late"))
        return CANNOT if made is not None and not done else CAN
    if made is None:
        return None
    if made.stage == journal.ARM:
        say(endings.word(lang, "armed"), "", endings.word(lang, "take-back"))
    else:
        say(endings.word(lang, "goes-on"))
    return RUNNING


def _sayer(out: TextIO) -> Callable[..., None]:
    return lambda *lines: print(*lines, sep="\n", file=out, flush=True)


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


def is_pupil(root: Path) -> bool:
    """A pupil's computer in a Computer Lab, set up by the lab program or by hand with Veyon's keys. caramos-ota never invites
    it, and lets it go only while the site takes volunteers and its administrator has put it on the list
    (upgrade_offer.is_open): a closed offer means something else there."""
    try:
        if json.loads((root / LAB).read_text(encoding="utf-8")).get("role") == "student":
            return True
    except (OSError, ValueError, AttributeError):
        pass
    return computer.lab(root) == "student"


def ask_for_root(root: Path, args: argparse.Namespace, argv: list[str], lang: str, env: Mapping[str, str], say: Callable[..., None]) -> int:
    """The same once more, with an administrator's password. Going back has a password of its own, each time: whoever typed
    one to begin the upgrade has not agreed to that."""
    command = ["pkexec", WAY_BACK, "--restart"] if args.go_back else ["pkexec", PROGRAM, *argv]
    try:
        return subprocess.run(command, check=False).returncode
    except OSError:
        say(texts.word(lang, "need-root"))
        return CANNOT


def tell_on_screen(lang: str, sentence: str, env: Mapping[str, str], say: Callable[..., None]) -> None:
    if env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"):
        from caramos_convert import window   # GTK only when there is something to show

        window.tell(texts.word(lang, "title"), sentence)
    else:
        say(sentence)


def go_back(root: Path, lang: str, say: Callable[..., None], yes: bool, out: TextIO, inp: TextIO, env: Mapping[str, str]) -> int:
    """In a terminal of root. A button goes to way-back, which has a password of its own."""
    way = arm.wayback.exists(root)
    if way is None or env.get("PKEXEC_UID"):
        say(endings.word(lang, "no-back"))
        return CANNOT
    if not yes:
        say(*wayback.OFFER[lang][:2])
        if not _yes(lang, "restart", out, inp):
            return CAN
    return wayback.main(["--restart"], root)


def _does_not_come(root: Path, made: journal.Journal) -> str:
    """The start has no network. What it still needs and what is gone from the disk has to come now. Why it does not:
    `fetch-offline`, or `lost-files` when the repository has other versions since and only the way back is left."""
    view, files = UpgradeView(root, root / WORK.relative_to("/")), {name: File(*words) for name, words in made.files.items()}
    try:
        lacks = view.still_to_come(files)
        missing, words = view.bring_again(files, lacks) if lacks else ([], "")
    except ViewError:
        log.exception("whether every file is here")
        return ""
    if not missing:
        return ""
    log.error("it cannot go on without these files: %s\n%s", " ".join(missing), without_credentials(words))
    return "lost-files" if fetch.GONE.search(words) and not fetch.NETWORK.search(words) else "fetch-offline"


def go_on(root: Path, lang: str, say: Callable[..., None], missing: Callable[[str], None] = lambda _code: None) -> int:
    """After three starts the upgrade does nothing by itself any more. This is the person's word that it may. `missing` gets
    the reason of NOT_DOWNLOADED."""
    made = journal.read(root)
    if made is None or made.stage == journal.ARM or not made.edition:
        say(endings.word(lang, "nothing-armed" if made is None else "armed" if made.stage == journal.ARM else "goes-on"))
        return CANNOT
    if made.stage != journal.FINISH and (why := _does_not_come(root, made)):
        if why == "lost-files":
            say(endings.word(lang, why if arm.wayback.exists(root) else f"{why}-no-way"))
        else:
            say(texts.end(lang, why))
        missing(why)
        return NOT_DOWNLOADED
    arm.wayback.stay(root)
    if made.stage == journal.BACK:
        made.stage = journal.OFFLINE
    made.starts = 0
    journal.write(root, made)
    subprocess.run(["systemctl", "--no-block", "reboot"], check=False)
    return CAN


def open_window(root: Path, env: Mapping[str, str]) -> int:
    """The engine works in a unit, for the person who asked: as root it opens the window on their screen. One that is at work
    already, behind a window that was closed, opens it once more."""
    who = next((env[name] for name in ("PKEXEC_UID", "SUDO_UID") if env.get(name, "0").isdigit() and int(env.get(name, "0"))), "")
    folder = root / RUN
    folder.mkdir(mode=0o755, parents=True, exist_ok=True)
    (folder / "asked-by").write_text(who, encoding="ascii")
    (root / SHOW).touch()
    return subprocess.run(["systemctl", "--no-block", "start", only_one.UNIT], check=False).returncode


def main(argv: list[str], *, root: Path = Path("/"), env: Mapping[str, str] | None = None, stdout: TextIO | None = None,
         stdin: TextIO | None = None, euid: int | None = None, arch: str | None = None) -> int:
    parser = argparse.ArgumentParser(prog="caramos-upgrade", description="Upgrade CaramOS 1.x to CaramOS 2.x.")
    what = parser.add_mutually_exclusive_group(required=True)
    for word, stage, text in (("check", stages.LOOK, "say whether this computer can be upgraded, and what is in the "
                                                     "way"),
                              ("download", stages.FETCH, "and download everything that the upgrade needs"),
                              ("rehearse", stages.REHEARSE, "and try the whole upgrade out on a copy of this computer")):
        what.add_argument(f"--{word}", dest="until", action="store_const", const=stage, help=f"{text}; change nothing")
    what.add_argument("--upgrade", action="store_true", help="and upgrade this computer at its next start")
    what.add_argument("--disarm", action="store_true", help="do not upgrade at the next start after all")
    what.add_argument("--go-on", action="store_true", help="continue an upgrade that stopped in the middle")
    what.add_argument("--go-back", action="store_true", help="go back to the release from before the upgrade")
    what.add_argument("--way-back", action="store_true", help="ask in a window whether to go back")
    what.add_argument("--window", action="store_true", help="--upgrade in a window")
    what.add_argument("--reminder", action="store_true", help="the entry at the login, as the person")
    what.add_argument("--report", action="store_true", help="show again what the last of these found")
    parser.add_argument("--yes", action="store_true", help="ask nothing; the restart is left to you")
    parser.add_argument("--even-metered", action="store_true", help="also download over a metered network")
    parser.add_argument("--verbose", action="store_true", help="also print every command and what went wrong in it")
    args = parser.parse_args(argv)
    env = os.environ if env is None else env
    lang, out = language(env), stdout or sys.stdout
    if args.way_back:
        return reminder.ask_back()
    if args.reminder:
        return reminder.run(root, Path(env.get("HOME") or os.path.expanduser("~")))
    if (os.geteuid() if euid is None else euid) != 0:
        if args.window or args.disarm or args.go_back or args.go_on:
            return ask_for_root(root, args, argv, lang, env, _sayer(out))
        print(texts.word(lang, "need-root"), file=out)
        return CANNOT
    if args.report:
        view = UpgradeView(root, root / WORK.relative_to("/"))
        report = stages.last_report(view)
        lines = written.headed(lang, report, stages.is_the_same(view)) if report else [texts.word(lang, "no-report")]
        print(*lines, sep="\n", file=out)
        return CAN if report else CANNOT
    if args.window:
        return open_window(root, env)
    if args.go_back:
        return go_back(root, lang, _sayer(out), args.yes, out, stdin or sys.stdin, env)
    # The names of a person's sources go to the screen, and into report.json and order.json, which only root reads. No
    # log keeps them.
    logging.basicConfig(level=logging.INFO if args.verbose else logging.CRITICAL, format="%(message)s")
    with only_one.opened(root) as lock:
        answers = args.disarm and arm.is_armed(root) or args.go_on and (root / journal.JOURNAL).exists()
        if not (only_one.taken_from_the_engine(lock) if answers else only_one.taken(lock)):
            print(texts.word(lang, "open-elsewhere"), file=out)
            return RUNNING
        if args.go_on:
            return go_on(root, lang, _sayer(out))
        if (code := under_way(root, lang, _sayer(out), args.disarm)) is not None:
            return code
        with _stoppable():
            try:
                if args.upgrade:
                    return upgrade(root, lang, out, stdin or sys.stdin, arch or architecture(), args.yes, args.even_metered)
                return go(root, lang, out, arch or architecture(), args.until, args.even_metered)
            except Trouble as trouble:
                return trouble.args[0]
