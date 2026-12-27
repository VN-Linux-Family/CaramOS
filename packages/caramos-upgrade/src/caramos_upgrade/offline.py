"""The upgrade itself, at a start of the computer and before anybody can log in. /usr/lib/caramos-upgrade/at-start runs it
from two units:

    caramos-upgrade-offline.service   in system-update.target, when /system-update is there: no network, no login screen
    caramos-upgrade-resume.service    at every other start with a journal, before the login screen

A start goes into system-update.target once: at-start takes the link away before anything else. What does not come to its
end there is gone on with by the second unit, and that one begins with a repair, for dpkg can have been cut.

STARTS starts work on the packages. After that nothing goes on by itself any more: the person is asked whether to go on or
to go back (decision D4), and without an answer the login comes, with a word about it on the text consoles. So a computer
never starts over and over, whatever is wrong with it.

The exit status is what at-start does next: RESTART, or LOGIN to let the start of the computer go on.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import select
import subprocess
import sys
import termios
import time
import tty
from collections.abc import Iterator
from pathlib import Path

from caramos_convert import checks as convert_checks
from caramos_convert import locks, stopping
from caramos_convert.boot_guard import BootGuard
from caramos_convert.engine import GRUB_ENVIRONMENT, READING_SECONDS, _boot_screen, _language, _quietly, inhibitor
from caramos_convert.view import Simulation, ViewError

from . import after, arm, aside, cuts, endings, finish, journal, room, stages, steps
from .finding import Finding
from .journal import ARM, BACK, FINISH, OFFLINE, Journal
from .steps import Outcome
from .view import WORK, File, UpgradeView

log = logging.getLogger("caramos_upgrade")

LOGIN, RESTART = 0, 10
STARTS = 3
OFFLINE_UNIT, RESUME_UNIT = "caramos-upgrade-offline.service", "caramos-upgrade-resume.service"
LOG = Path("var/log/caramos-upgrade.log")
# With less, and no power, a laptop would go off in the middle.
LEAST_CHARGE = 20
# At a start nobody else installs anything for long.
LOCK_SECONDS = 60
# How far the screen has come, below the folder of the view. After a cut the number goes on from there; without the file, or with
# nothing in it, it is worked out from the packages. Above MOST a try would have no room to show that it moves: one that failed at
# its last look was at 99, and the whole next one stood there.
SHOWN = "shown"
MOST = 90
# So long a question waits on the screen.
ANSWER_SECONDS = 120
# Under a program of ours every service of a package would start in the middle of the change, and some of them wait for a
# target that does not come here. After the restart they all start as they should.
SERVICES = Path("usr/sbin/policy-rc.d")
NO_SERVICE = "#!/bin/sh\n# caramos-upgrade: no service starts while the packages change\nexit 101\n"
# Also on the text consoles, and gone with the next start.
ISSUE = Path("run/issue.d/caramos-upgrade.issue")
# With one of these from finish.look() the computer is not whole, and the packages are worked on again. The others are said.
STOPS = ("package", "dpkg", "depends", "missing", "caramos", "login", "initrd")


def serious(found: list[str]) -> list[str]:
    return [line for line in found if Finding.read(line).code in STOPS]


# What systemd-fsckd leaves on the screen when a disk was checked at this start. In English, and there is nothing to cancel.
CHECK = "Press Ctrl+C to cancel all filesystem checks in progress"


class Screen:
    """The one line under the start-up animation, or on the console where there is none."""

    def __init__(self, root: Path) -> None:
        self.root, self.lang, self.text = root, _language(root), ""

    def show(self, key: str, **values: object) -> None:
        text = endings.BOOT[self.lang][key].format(**values)
        if text == self.text:
            return
        # Plymouth keeps the messages of before, and some of its themes write the new one over the old one.
        if self.text:
            _quietly("plymouth", "hide-message", f"--text={self.text}")
        else:
            for text_before in (CHECK, f"fsckd-cancel-msg:{CHECK}"):
                _quietly("plymouth", "hide-message", f"--text={text_before}")
        self.text = text
        _boot_screen(self.root, text)

    def percent(self, percent: int) -> None:
        self.show("working", percent=percent)

    def key(self, keys: str) -> str:
        """The key that the person presses, or nothing when nobody does for ANSWER_SECONDS."""
        if _quietly("plymouth", "--ping"):
            try:
                done = subprocess.run(["plymouth", "watch-keystroke", f"--keys={keys}"], stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=ANSWER_SECONDS, check=False)
                return next((key for key in done.stdout if key in keys), "")
            except (OSError, subprocess.SubprocessError):
                _quietly("plymouth", "ignore-keystroke", f"--keys={keys}")
                return ""
        return self._console(keys)

    def _console(self, keys: str) -> str:
        try:
            console = os.open(self.root / "dev/console", os.O_RDWR | os.O_NOCTTY)
        except OSError:
            return ""
        try:
            before = termios.tcgetattr(console)
            tty.setcbreak(console)
            try:
                end = time.monotonic() + ANSWER_SECONDS
                while select.select([console], [], [], max(0, end - time.monotonic()))[0]:
                    pressed = os.read(console, 1).decode("ascii", "ignore")
                    if not pressed or pressed in keys:
                        return pressed
            finally:
                termios.tcsetattr(console, termios.TCSADRAIN, before)
        except (OSError, termios.error):
            log.exception("nobody can be asked on the console")
        finally:
            os.close(console)
        return ""


class Start:
    """One start of the computer. `offline`: it is the one of system-update.target."""

    def __init__(self, root: Path, *, offline: bool) -> None:
        self.root, self.offline = root, offline
        self.screen = Screen(root)
        self.view = UpgradeView(root, root / WORK.relative_to("/"))
        # What the text consoles say when it is not finished (endings.BOOT).
        self.issue = "issue"
        self.last = -1

    def run(self) -> int:
        made = journal.read(self.root)
        if made is None or made.stage == ARM and not self.offline and arm.is_armed(self.root):
            # The other unit does it, at a start that systemd takes to system-update.target.
            return LOGIN
        if made.stage != ARM:
            return self._go_on(made, repair=True)
        if not self.offline:
            self._do_not_begin("interrupted")
            return LOGIN
        self.screen.show("looking")
        if why := self._speaks_against(made):
            self._do_not_begin(*why)
            self._restart("unchanged")
            return RESTART
        try:
            aside.keep(self.root, made.saved)
        except OSError as error:
            log.exception("the person's files cannot be put aside")
            # /var can be a small file system of its own, which the look above asks nothing of any more.
            full = error.errno in (errno.ENOSPC, errno.EDQUOT)
            self._do_not_begin(*(("room", "") if full else ("internal", str(error))))
            self._restart("unchanged")
            return RESTART
        with contextlib.suppress(OSError):   # of an upgrade before this one
            (self.view.work / SHOWN).unlink(missing_ok=True)
        made.stage = OFFLINE
        return self._go_on(made, repair=False)

    def _speaks_against(self, made: Journal) -> tuple[str, str] | None:
        """The last look before the first package. Between the question and this start can lie days."""
        charge = convert_checks._battery(self.root)
        if charge is not None and charge < LEAST_CHARGE:
            return "weak", str(charge)
        if stages._state(self.view) != made.state:
            return "changed", ""
        if wrong := self.view.not_here({name: File(*words) for name, words in made.files.items()}):
            return "damaged", " ".join(wrong)
        # The person can have filled the disk since. The files are here, and so is the way back: only the packages come.
        if full := room.too_full(self.root, Simulation(disk_bytes=made.growth), 0, 0):
            return "room", "\n".join(f"{folder} {needed} {free}" for folder, needed, free in full)
        return None

    def _do_not_begin(self, code: str, detail: str = "") -> None:
        log.error("the upgrade does not begin: %s %s", code, detail)
        # The result first: after a cut in between, the next start would say `interrupted` in its place.
        endings.keep(self.root, endings.result(code, detail))
        arm.disarm(self.root)

    def _go_on(self, made: Journal, *, repair: bool) -> int:
        if made.stage == FINISH:
            found = after.look(self.view, made)
            if not (bad := serious(found)):
                after.accept(self.view, made, found)
                return LOGIN
            log.error("the first start of CaramOS 2 is not well: %s", "; ".join(bad))
        while True:
            if made.stage == BACK or made.starts >= STARTS or not made.edition:
                if (answer := self._ask(made)) is not None:
                    return answer
                made.starts, repair = 0, True
            made.stage, made.starts = OFFLINE, made.starts + 1
            try:
                journal.write(self.root, made)
            except OSError:
                # A try that cannot be counted would be made at every start.
                log.exception("the journal cannot be written")
                return self._leave()
            outcome = self._guarded(made, repair)
            if not outcome.code:
                made.stage = FINISH
                journal.write(self.root, made)
                self._restart("done")
                return RESTART
            log.error("the upgrade did not come to its end: %s\n%s", outcome.code, outcome.detail)
            self._tell(f"{outcome.code}\n{outcome.detail}".strip(), by_itself=made.starts < STARTS, blocked=self._in_the_way(made, outcome))
            if made.starts < STARTS:
                self._restart("again")
                return RESTART

    def _guarded(self, made: Journal, repair: bool) -> Outcome:
        """An error of this program is one more try that failed."""
        try:
            return self._upgrade(made, repair)
        except Exception as error:
            log.exception("the upgrade stopped")
            return Outcome("internal", str(error))

    def _upgrade(self, made: Journal, repair: bool) -> Outcome:
        before = finish.Before(**made.before)
        first = max(self._done(made), self._shown()) if repair else 0
        self._show(first)
        guard = BootGuard(log.warning, own_unit=OFFLINE_UNIT if self.offline else RESUME_UNIT)
        guard.watch()
        try:
            with no_service(self.root), locks.ota(self.root, LOCK_SECONDS), \
                    inhibitor(endings.BOOT[self.screen.lang]["working"].format(percent=first)):
                outcome = steps.run(self.view, made.names, made.off, before.removals,
                                    lambda percent: self._show(min(first + percent * (100 - first) // 100, 99)), repair=repair, moved=made.moved, added=before.added)
                if not outcome.code:
                    self._show(99)
                    if bad := serious(finish.look(self.view, before)):
                        outcome = Outcome("look", "\n".join(bad))
        finally:
            guard.stop()
            os.sync()
        return outcome

    def _done(self, made: Journal) -> int:
        """How much of the packages a try before this one has brought, in percent: from 0 again it would look as if all were lost."""
        try:
            return min(MOST, 100 - 100 * len(self.view.not_there(made.files)) // len(made.files)) if made.files else 0
        except ViewError:
            log.exception("how far it was")
            return 0

    def _shown(self) -> int:
        try:
            return min(MOST, max(0, int((self.view.work / SHOWN).read_text(encoding="ascii"))))
        except (OSError, ValueError):
            return 0

    def _show(self, percent: int) -> None:
        self.screen.percent(percent)
        if percent == self.last:
            return
        self.last = percent
        # It is only for the screen: no sync for it, and no harm without it.
        new = self.view.work / f"{SHOWN}.new"
        with contextlib.suppress(OSError):
            new.write_text(str(percent), encoding="ascii")
            new.replace(self.view.work / SHOWN)

    # -- the end of a start
    def _ask(self, made: Journal) -> int | None:
        """What to do after too many starts. None: go on once more."""
        way = arm.wayback.exists(self.root)
        keys = ("1" if made.edition and self._has_the_files(made) else "") + ("2" if way else "")
        if keys:
            self.screen.show({"12": "ask", "1": "ask-again", "2": "ask-back"}[keys])
            answer = self.screen.key(keys)
            log.info("asked what to do; the answer: %s", answer or "none")
            if answer == "1":
                return None
            if answer == "2":
                if made.edition:
                    made.stage = BACK
                    journal.write(self.root, made)
                cuts.point("way-back", self.root)
                arm.wayback.restore_at_next_start(self.root)
                self._restart("back")
                return RESTART
        return self._leave()

    def _has_the_files(self, made: Journal) -> bool:
        """There is no network yet at this point of the start. Without a file that is still needed no try can end well, and the
        question would come back for ever. After the login the window can have it brought (cli.go_on)."""
        self.screen.show("looking")
        try:
            lacks = self.view.still_to_come({name: File(*words) for name, words in made.files.items()})
        except ViewError:
            log.exception("whether every file is here")
            return True
        if lacks:
            log.error("it cannot go on without these files: %s", " ".join(lacks))
            self.issue = "issue-files"
        return not lacks

    def _leave(self) -> int:
        """The login comes, whatever state it is in, and the text consoles say what is the matter."""
        self._tell(None, by_itself=False)
        with contextlib.suppress(OSError):
            (self.root / ISSUE).parent.mkdir(parents=True, exist_ok=True)
            (self.root / ISSUE).write_text(f"\n{endings.BOOT[self.screen.lang][self.issue]}\n\n", encoding="utf-8")
        print(endings.BOOT[self.screen.lang][self.issue], flush=True)
        return LOGIN

    @staticmethod
    def _in_the_way(made: Journal, outcome: Outcome) -> list[str]:
        """The programs that somebody installed after a cut, when nothing but them holds the rest up: the person can take them
        away again. Never a package that was there before or that the upgrade brings."""
        line = outcome.detail.strip()
        names = line.removeprefix(steps.TAKES).split(", ") if line.startswith(steps.TAKES) else []
        before = finish.Before(**made.before)
        return [] if {*before.packages, *before.added} & set(names) else names

    def _tell(self, detail: str | None, *, by_itself: bool, blocked: list[str] | None = None) -> None:
        """For the next login: it is not finished. With None the words of the last try stay. `by_itself`: a restart goes on."""
        try:
            if detail is None:
                told = endings.last(self.root)
                detail, blocked = (str(told.get("detail", "")), endings.blocked(self.root)) if told.get("code") == "half" else ("", [])
            endings.keep(self.root, endings.result("half", detail, by_itself=by_itself, blocked=blocked or [],
                                                   way=endings.way(arm.wayback.exists(self.root))))
        except OSError:
            log.exception("the result")

    def _restart(self, key: str) -> None:
        self.screen.show(key)
        _quietly("sleep", str(READING_SECONDS))
        # caramos-ota tells GRUB of a good start once there is a desktop. This start has none, and GRUB would wait 30 seconds.
        grub = self.root / GRUB_ENVIRONMENT[1:]
        if grub.exists():
            _quietly("grub-editenv", str(grub), "unset", "recordfail")
        cuts.point("restart", self.root)


@contextlib.contextmanager
def no_service(root: Path) -> Iterator[None]:
    """A policy of the person's own stays, and counts."""
    path = root / SERVICES
    ours = not path.exists() or _is_ours(path)
    if ours:
        cuts.point("services", root)
        path.write_text(NO_SERVICE, encoding="utf-8")
        path.chmod(0o755)
    try:
        yield
    finally:
        if ours:
            path.unlink(missing_ok=True)


def allow_services(root: Path) -> None:
    """What a cut has left. Until then no service of a later update would start."""
    if _is_ours(root / SERVICES):
        (root / SERVICES).unlink()


def _is_ours(path: Path) -> bool:
    try:
        return path.read_text(encoding="utf-8", errors="replace") == NO_SERVICE
    except OSError:
        return False


def start_log(root: Path) -> None:
    """Into the journal of the system and a file of our own: what caramos-convert's modules say as well."""
    logging.raiseExceptions = False
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        (root / LOG).parent.mkdir(parents=True, exist_ok=True)
        # apt names the sources of the person: not for every account.
        os.close(os.open(root / LOG, os.O_WRONLY | os.O_CREAT, 0o640))
        handlers.append(logging.FileHandler(root / LOG, encoding="utf-8"))
    except OSError as error:
        print(f"{LOG}: {error}", file=sys.stderr)
    for name in ("caramos_upgrade", "caramos_convert"):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        for handler in handlers:
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            logger.addHandler(handler)


def main(argv: list[str], *, root: Path = Path("/")) -> int:
    start_log(root)
    stopping.listen()
    try:
        allow_services(root)
        return Start(root, offline="offline" in argv).run()
    except stopping.Stopped:
        log.warning("the computer shuts down; the next start goes on")
    except Exception:
        log.exception("the start stopped")
    return LOGIN
