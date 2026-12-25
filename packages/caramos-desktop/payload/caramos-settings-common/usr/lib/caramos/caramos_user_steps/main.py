"""The runner (design 4.3), started by /etc/X11/Xsession.d/97caramos-user-steps before the desktop, as the person.

`user-steps <desktop>`: decides what this account needs (decide.py) and runs the steps of this desktop that are newer
than its stamp, in number order. It never keeps anybody from the desktop: every error ends in exit 0, the snippet
stops it after 60 seconds, a step's output goes nowhere, and a full or read-only home just leaves the stamp as it was.

Before a step starts, its number and try count go into the stamp, so a step that the time limit kills counts as a
try. A step that raises stops the run and is tried again at the next login; one that was started three times without
finishing is given up, with a log line, and the next one runs. The stamp moves after each finished step. No step
starts after START_STEPS_UNTIL seconds: it would be killed through no fault of its own; the next login carries on.
The conversion of a Mint account (convert.py) follows the same rules, and never runs in a home that cannot be locked.
So does the way back: an account that asked for Linux Mint's look with caramos-restore-mint-look gets it before anything
else is decided (restore.py). `user-steps restore-input-method`, started by 69caramos-restore-input-method in the same
login, does the part that cannot wait for this one.
The log, `user-steps.log` next to the stamp, is the person's own (0600) and keeps the last 200 lines.
"""

from __future__ import annotations

import fcntl
import os
import pwd
import stat
import sys
import time
from collections.abc import Mapping
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from .accounts import ACCOUNTS, Accounts, AccountsError, converting, read_accounts, reference_date, system_ready
from .decide import CONVERT, RUN, STAMP, WAIT, Account, decide
from .stamp import (
    LOCK_NAME,
    LOG_NAME,
    REQUEST,
    STAMP_NAME,
    Line,
    Stamp,
    read_regular,
    read_stamp,
    state_folder,
    write_file,
    write_stamp,
)
from .steps import Step, find_steps, latest, load

TYPE_CHECKING = False
if TYPE_CHECKING:
    # The first login of a new account waits for this run, which only writes its stamp. So session.py, input_method.py,
    # old_defaults.py and what they load of Python (and `typing` itself) are loaded where a step, a conversion or Linux
    # Mint's look needs them.
    from .session import Session

DESKTOPS = ("cinnamon", "xfce")
INPUT_METHOD_FIRST = "restore-input-method"
STEPS = Path("usr/share/caramos/user-steps")
MAX_TRIES = 3
LOG_LINES = 200
LOG_MAX_BYTES = 16 * 1024 * 1024
# A second login of the same account (another seat, a second session) waits this long for the first one's run.
LOCK_WAIT = 20.0
# The snippet stops the runner after 60 seconds, start-up and lock wait included; no step starts after this.
START_STEPS_UNTIL = 40.0
USAGE = "usage: user-steps cinnamon|xfce|restore-input-method\n"


def main(argv: list[str], *, root: Path = Path("/"), environ: Mapping[str, str] | None = None) -> int:
    """Exit 2 on wrong arguments, else always 0."""
    if len(argv) != 1 or argv[0] not in (*DESKTOPS, INPUT_METHOD_FIRST):
        sys.stderr.write(USAGE)
        return 2
    started = time.monotonic()
    environ = dict(os.environ if environ is None else environ)
    first = argv[0] == INPUT_METHOD_FIRST
    desktop = _desktop(environ) if first else argv[0]
    if not desktop:
        return 0
    with open(os.devnull, "w", encoding="utf-8") as quiet, redirect_stdout(quiet), redirect_stderr(quiet):
        try:
            _Run(desktop, Path(root), environ, started, input_method_first=first).go()
        except Exception:  # noqa: BLE001 - nothing may keep the person from the desktop
            pass
    return 0


def _desktop(environ: Mapping[str, str]) -> str:
    """The desktop of this session, as 97caramos-user-steps tells it; "" for one that the runner does not know."""
    names = f"{environ.get('XDG_CURRENT_DESKTOP', '')}:{environ.get('DESKTOP_SESSION', '')}".lower()
    return next((desktop for desktop in DESKTOPS if desktop in names), "")


def home_older(home: Path, root: Path, environ: Mapping[str, str]) -> bool:
    """Whether the home holds CaramOS state dated before the handover or the seeding (accounts.reference_date): dconf's
    user database or caramos-ota's queue of login actions, found where dconf (GLib) and caramos-ota look for them, or the
    folder of Cinnamon's applets. On a computer without a graphics driver caramos-ota's 96 hook has just written the
    database of an account from Linux Mint; that folder is made by Cinnamon itself, so no hook before it touches it."""
    reference = reference_date(root)
    if reference is None:
        return False
    config = environ.get("XDG_CONFIG_HOME") or str(home / ".config")
    state = environ.get("XDG_STATE_HOME") or str(home / ".local/state")
    for path in (Path(config, "dconf/user"), Path(state, "caramos/login-actions.json"), Path(config, "cinnamon/spices")):
        try:
            when = datetime.fromtimestamp(os.stat(path).st_mtime, timezone.utc)
        except (OSError, ValueError, OverflowError):
            continue
        if when < reference:
            return True
    return False


class _Run:
    def __init__(self, desktop: str, root: Path, environ: dict[str, str], started: float, *,
                 input_method_first: bool = False) -> None:
        self.desktop = desktop
        self.input_method_first = input_method_first
        self.root = root
        self.environ = environ
        self.started = started
        self.log_path: Path | None = None
        self.stamp_path: Path | None = None
        self.written = ""

    # --- log -----------------------------------------------------------------------------------------------------

    def log(self, message: str) -> None:
        if self.log_path is None:
            return
        line = " ".join(message.split()) + "\n"
        try:
            descriptor = os.open(
                self.log_path,
                os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                0o600,
            )
        except OSError:
            return
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode):
                return
            if opened.st_mode & 0o077:
                os.fchmod(descriptor, 0o600)
            os.write(descriptor, line.encode("utf-8", "replace"))
        except OSError:
            pass
        finally:
            os.close(descriptor)

    def _trim_log(self) -> None:
        if self.log_path is None:
            return
        try:
            lines = read_regular(self.log_path, LOG_MAX_BYTES, follow=False).splitlines(keepends=True)
            if len(lines) > LOG_LINES:
                write_file(self.log_path, b"".join(lines[-LOG_LINES:]))
        except OSError:
            pass

    # --- the run -------------------------------------------------------------------------------------------------

    def go(self) -> None:
        uid = os.getuid()
        if uid == 0:
            return
        home = self._home(uid)
        if home is None:
            return
        folder = state_folder(home, self.environ)
        try:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError:
            return
        self.log_path = folder / LOG_NAME
        self.stamp_path = folder / STAMP_NAME
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        part = ", the input method" if self.input_method_first else ""
        self.log(f"user-steps: login at {now}, {self.desktop}{part}")
        try:
            lock = self._lock(folder)
            if lock is False:
                self.log("user-steps: another login of this account is running the steps")
                return
            try:
                if os.path.lexists(home / REQUEST):
                    self._give_back_mints_look(uid, home, locked=lock is not None)
                if not self.input_method_first:
                    self._decide_and_act(uid, home, locked=lock is not None)
            finally:
                if isinstance(lock, int):
                    os.close(lock)
        except Exception as error:  # noqa: BLE001
            self.log(f"user-steps: stopped: {type(error).__name__}: {str(error)[:200]}")
        finally:
            self.log(f"user-steps: finished in {round((time.monotonic() - self.started) * 1000)} ms")
            self._trim_log()

    def _home(self, uid: int) -> Path | None:
        value = self.environ.get("HOME", "")
        if not value.startswith("/"):
            try:
                value = pwd.getpwuid(uid).pw_dir
            except KeyError:
                return None
        home = Path(value)
        if home == Path("/") or not home.is_dir():
            return None
        return home

    def _user(self, uid: int) -> str:
        try:
            return pwd.getpwuid(uid).pw_name
        except KeyError:
            return self.environ.get("USER") or self.environ.get("LOGNAME") or ""

    def _lock(self, folder: Path) -> int | bool | None:
        """A descriptor that holds the lock; False when another run holds it for longer than LOCK_WAIT; None when
        the home cannot lock (some network shares): the steps run without, a conversion does not."""
        try:
            descriptor = os.open(folder / LOCK_NAME, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except OSError:
            return None
        deadline = time.monotonic() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return descriptor
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    os.close(descriptor)
                    return False
                time.sleep(0.1)
            except OSError:
                os.close(descriptor)
                return None

    def _session(self, uid: int, home: Path) -> Session:
        from .old_defaults import PATH as OLD_DEFAULTS, OldDefaults
        from .session import Session

        return Session(
            desktop=self.desktop,
            home=home,
            user=self._user(uid),
            uid=uid,
            environ=self.environ,
            log=self.log,
            old_defaults=OldDefaults.load(self.root / OLD_DEFAULTS),
            root=self.root,
        )

    def _give_back_mints_look(self, uid: int, home: Path, *, locked: bool) -> None:
        """What caramos-restore-mint-look asked for (restore.py), with MAX_TRIES tries, counted in the request. Given
        up, what is not back yet stays as it is; the person can ask again. The first run of a login counts nothing."""
        session = self._session(uid, home)
        if converting(self.root):
            return
        from . import restore

        request = restore.read_request(session.home)
        if request is None or restore.saved_id(session.home) != request.copy:
            self.log("user-steps: a request for Linux Mint's look that fits no copy of the settings, it is removed")
            restore.remove_request(session.home)
            return
        saved = session.home / restore.SAVED
        tries = request.tries + 1
        if self.input_method_first:
            if locked and tries <= MAX_TRIES:
                deadline = self.started + restore.FIRST_UNTIL
                restore.input_method_first(session, saved, ident=request.ident, root=self.root, deadline=deadline)
            return
        if tries <= MAX_TRIES:
            if time.monotonic() - self.started >= START_STEPS_UNTIL:
                self.log("user-steps: no time left to give Linux Mint's look back, it comes at the next login")
                return
            try:
                # Written before it starts: a try that the time limit kills still counts.
                restore.write_request(session.home, replace(request, tries=tries))
                if not locked:
                    raise RuntimeError("this home folder cannot be locked")
                deadline = self.started + START_STEPS_UNTIL
                restore.restore(session, saved, ident=request.ident, again=tries > 1, root=self.root, deadline=deadline)
                # Before the request goes, or a login that is cut in between would convert the account again.
                self._end_unfinished_conversion(session, request.copy)
            except Exception as error:  # noqa: BLE001
                self.log(f"user-steps: Linux Mint's look is not back (try {tries} of {MAX_TRIES}): "
                         f"{type(error).__name__}: {str(error)[:200]}")
                if tries < MAX_TRIES:
                    return
            else:
                self.log("user-steps: this account has Linux Mint's look again")
                restore.remove_request(session.home)
                return
        self.log(f"user-steps: gave up giving Linux Mint's look back after {MAX_TRIES} tries, what is not back yet "
                 "stays as it is")
        restore.remove_request(session.home)

    def _end_unfinished_conversion(self, session: Session, ident: str) -> None:
        """The conversion that made the copy `ident` may have been cut after that. The account has Linux Mint's look
        again, so it is over, as one that was given up. One of another accounts.json is not."""
        assert self.stamp_path is not None
        try:
            accounts = read_accounts(self.root / ACCOUNTS)
        except AccountsError:
            return
        stamp = read_stamp(self.stamp_path)
        if accounts is None or accounts.id != ident or ident in stamp.accounts:
            return
        self.written = stamp.text()
        stamp.convert = None
        self._end_conversion(stamp, ident, at_latest=not self._shows_a_look(session))

    def _end_conversion(self, stamp: Stamp, ident: str, *, at_latest: bool, reset: bool = False) -> None:
        """The lines that keep the account from being converted for this id again. `at_latest`: no step of today is for
        it. Settings of an earlier CaramOS that stay need every step since."""
        for desktop in DESKTOPS:
            if reset or desktop not in stamp.desktops:
                stamp.desktops[desktop] = Line(latest(self.root / STEPS, desktop) if at_latest else 0)
        stamp.add_accounts(ident)
        stamp.look = ident if reset else None
        self._save(stamp)

    def _decide_and_act(self, uid: int, home: Path, *, locked: bool) -> None:
        assert self.stamp_path is not None
        user = self._user(uid)
        folder = self.root / STEPS
        steps = find_steps(folder, self.desktop)
        newest = max((step.number for step in steps), default=0)
        stamp = read_stamp(self.stamp_path)
        self.written = stamp.text()
        accounts: Accounts | AccountsError | None
        try:
            accounts = read_accounts(self.root / ACCOUNTS)
        except AccountsError as error:
            accounts = error
        decision = decide(
            stamp=stamp,
            latest=newest,
            account=Account(uid, user, self.desktop),
            home_older=home_older(home, self.root, self.environ),
            accounts=accounts,
            ready=system_ready(self.root),
            converting=converting(self.root),
        )
        self.log(f"user-steps: {decision.why}")
        if decision.action == WAIT:
            return
        valid = accounts if isinstance(accounts, Accounts) else None
        if decision.action == STAMP and stamp.look is None:
            self._stamp_new_account(stamp, valid, newest)
            return
        session = self._session(uid, home)
        if stamp.look is not None and decision.action != CONVERT:
            # An earlier login ended between the stamp of its conversion and the mark.
            self._first_look(session, stamp, late=True)
        if decision.action == CONVERT:
            assert valid is not None
            if os.path.lexists(home / REQUEST):
                self.log("user-steps: the conversion waits until Linux Mint's look is back or given up")
                self._keep_input_method(session)
                return
            self._convert(session, stamp, valid, locked=locked)
            return
        if valid is not None:
            stamp.add_accounts(valid.id)
        if decision.action == STAMP:
            self._stamp_new_account(stamp, valid, newest)
            return
        assert decision.action == RUN
        if self.desktop not in stamp.desktops:
            # Rule 4 or 5: from the baseline. The other desktop gets its line at its own baseline too: once this
            # desktop's steps rewrite dconf/user, rule 5 could no longer tell that the home is old.
            for desktop in DESKTOPS:
                if desktop != self.desktop and desktop not in stamp.desktops:
                    stamp.desktops[desktop] = Line(valid.baseline.get(desktop, 0) if valid is not None else 0)
        self._run_steps(session, stamp, decision.start, steps)

    def _stamp_new_account(self, stamp: Stamp, accounts: Accounts | None, newest: int) -> None:
        """Without waiting for the disk, which can take seconds when others keep it busy, and the desktop waits for
        this run: an account whose stamp a power cut took is a new account again at its next login."""
        if accounts is not None:
            stamp.add_accounts(accounts.id)
        stamp.desktops[self.desktop] = Line(newest)
        self._save(stamp, sync=False)
        self.log(f"user-steps: stamped at {newest}")

    def _save(self, stamp: Stamp, *, sync: bool = True) -> None:
        assert self.stamp_path is not None
        text = stamp.text()
        if text == self.written:
            return
        write_stamp(self.stamp_path, stamp, sync=sync)
        self.written = text

    def _run_steps(self, session: Session, stamp: Stamp, start: int, steps: list[Step]) -> None:
        line = stamp.desktops.get(self.desktop)
        failed, tries = (line.failed, line.tries) if line is not None else (None, 0)
        current = start
        stamp.desktops[self.desktop] = Line(current, failed, tries) if failed is not None else Line(current)
        for step in steps:
            if step.number <= current:
                continue
            before = tries if failed == step.number else 0
            if before >= MAX_TRIES:
                self.log(f"user-steps: gave up {step.label} after {before} tries")
                current, failed, tries = step.number, None, 0
                stamp.desktops[self.desktop] = Line(current)
                self._save(stamp)
                continue
            if time.monotonic() - self.started >= START_STEPS_UNTIL:
                self.log(f"user-steps: no time left for {step.label}, it runs at the next login")
                break
            failed, tries = step.number, before + 1
            stamp.desktops[self.desktop] = Line(current, failed, tries)
            # Written before the step starts: a step the time limit kills still counts as a try.
            self._save(stamp)
            try:
                run = getattr(load(step), "run")
                run(session)
            except (Exception, SystemExit) as error:  # noqa: BLE001
                self.log(
                    f"user-steps: {step.label} failed (try {tries} of {MAX_TRIES}): "
                    f"{type(error).__name__}: {str(error)[:200]}"
                )
                return
            current, failed, tries = step.number, None, 0
            stamp.desktops[self.desktop] = Line(current)
            self._save(stamp)
            self.log(f"user-steps: ran {step.label}")
        self._save(stamp)

    def _convert(self, session: Session, stamp: Stamp, accounts: Accounts, *, locked: bool) -> None:
        """The conversion mode (convert.py), then both desktops stamped at their latest step and the `accounts` line
        written. As a step it has MAX_TRIES tries, counted before it starts. After that it is given up: the account
        gets the same lines, so that no login waits for it again, and keeps the `convert` line, which says so. A new
        id in accounts.json tries it again. An account that shows a look of CaramOS Looks has the settings of an earlier
        CaramOS, which the conversion leaves alone: finished or given up, every step since runs for it.

        Two conversions at once would take each other's half copy for a finished one and reset what is in none. So a
        home that cannot be locked is not converted: the try counts, and the account stays as Mint made it. In every
        case without a conversion the account goes on typing as it did (input_method.not_converted). One that got
        CaramOS's new defaults is asked to pick a look, as a new account is (first_look.py)."""
        tries = stamp.convert[1] if stamp.convert is not None and stamp.convert[0] == accounts.id else 0
        given_up, reset = tries >= MAX_TRIES, False
        if given_up:
            self.log(f"user-steps: gave up the conversion after {tries} tries, what is not reset yet stays as it is")
            self._keep_input_method(session)
        elif time.monotonic() - self.started >= START_STEPS_UNTIL:
            self.log("user-steps: no time left for the conversion, it runs at the next login")
            self._keep_input_method(session)
            return
        else:
            stamp.convert = (accounts.id, tries + 1)
            # Written before it starts: a conversion the time limit kills still counts as a try.
            self._save(stamp)
            if not locked:
                self.log(
                    f"user-steps: this home folder cannot be locked, so the account is not converted and its settings "
                    f"stay as they are (try {tries + 1} of {MAX_TRIES})"
                )
                self._keep_input_method(session)
                return
            try:
                from .convert import convert

                reset = convert(session, accounts.id, root=self.root, deadline=self.started + START_STEPS_UNTIL)
            except Exception as error:  # noqa: BLE001
                self.log(
                    f"user-steps: conversion failed (try {tries + 1} of {MAX_TRIES}): "
                    f"{type(error).__name__}: {str(error)[:200]}"
                )
                self._keep_input_method(session)
                return
            stamp.convert = None
        at_latest = reset or (given_up and not self._shows_a_look(session))
        self._end_conversion(stamp, accounts.id, at_latest=at_latest, reset=reset)
        if not given_up:
            self.log("user-steps: converted")
        if reset:
            # After the stamp: a mark before it would put the look on at the next login, and a try after that would
            # reset it again. The stamp says that it is to come, for a login that ends in between.
            self._first_look(session, stamp)

    def _first_look(self, session: Session, stamp: Stamp, *, late: bool = False) -> None:
        from .first_look import invite

        invite(session, self.root, late=late)
        stamp.look = None
        self._save(stamp)

    def _shows_a_look(self, session: Session) -> bool:
        """Also when that cannot be told, for then ~/.config/caramos/look/active.json at least names a look."""
        from .convert import shows_a_look

        try:
            return shows_a_look(session)
        except Exception as error:  # noqa: BLE001 - the stamp must still say what the conversion did
            self.log(f"user-steps: the look: {type(error).__name__}: {str(error)[:200]}")
            return True

    def _keep_input_method(self, session: Session) -> None:
        from . import input_method

        try:
            input_method.not_converted(session)
        except Exception as error:  # noqa: BLE001 - the stamp must still say what the conversion did
            self.log(f"user-steps: the input method: {type(error).__name__}: {str(error)[:200]}")
