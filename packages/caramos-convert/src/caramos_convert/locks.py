"""Who may install packages while a conversion is at work (design 4.6), and how dpkg and apt are called with nobody there
to answer.

caramos-ota's lock keeps its checks and updates away: the package starts its timers when it is configured, and on a
computer that has been on for a while they fire at once, between two of our steps. dpkg's lock is another one, which apt
and Update Manager take too. apt waits for it by itself (DPkg::Lock::Timeout), so it is never held around an apt that
installs; dpkg gives up at once, so dpkg() waits for it.
"""

from __future__ import annotations

import contextlib
import fcntl
import logging
import os
import re
import shlex
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from . import stopping
from .journal import sync_folder
from .view import package_environment, without_credentials

log = logging.getLogger("caramos_convert")

OTA_LOCK = Path("var/lib/caramos-ota/lock")
DPKG_LOCK = Path("var/lib/dpkg/lock-frontend")
# In a lock file that we made. caramos-ota empties it when it takes the lock.
MADE = b"caramos-convert\n"
# dpkg's own exit status for trouble such as a lock that somebody holds.
DPKG_TROUBLE = 2
# What apt says when it has waited for dpkg's lock in vain, and what dpkg() below says then.
OURS = "another program holds /"
HELD = re.compile(rf"is another process using it\?|{OURS}")
# As caramos-ota does it (system_update.COMMAND_ENV): no question of debconf, ucf or apt-listchanges, no restart of a
# service by needrestart. The words are English, for the log.
UNATTENDED = {
    "DEBIAN_FRONTEND": "noninteractive",
    "DEBCONF_NONINTERACTIVE_SEEN": "true",
    "APT_LISTCHANGES_FRONTEND": "none",
    "UCF_FORCE_CONFFOLD": "1",
    "NEEDRESTART_SUSPEND": "1",
    "LC_ALL": "C.UTF-8",
}


@contextlib.contextmanager
def ota(root: Path, timeout: float = 600) -> Iterator[None]:
    """Hold caramos-ota's lock. TimeoutError when an update has it for longer than `timeout` seconds."""
    path = root / OTA_LOCK
    if not path.parent.is_dir():
        path.parent.mkdir(parents=True)
        path.parent.chmod(0o755)
    try:
        descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o644)
        os.fchmod(descriptor, 0o644)
        os.write(descriptor, MADE)
        os.fsync(descriptor)
    except FileExistsError:
        # caramos-ota's own question about this lock does not follow a link, so one held through it would keep nobody away.
        descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    try:
        _wait(lambda: fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB), f"/{OTA_LOCK}", timeout)
        yield
    finally:
        os.close(descriptor)


def remove_ota(root: Path) -> None:
    """The lock file that ota() made, and its folder when nothing else is in it. Whoever holds the lock keeps it. The
    caller has the point for a cut."""
    path = root / OTA_LOCK
    try:
        if path.read_bytes() != MADE:
            return
        path.unlink()
    except FileNotFoundError:
        return
    if not os.listdir(path.parent):
        path.parent.rmdir()
        sync_folder(path.parent.parent)


def dpkg(root: Path, args: list[str], timeout: float = 600, *, bar: Callable[[int], None] | None = None, packages: int = 0
         ) -> subprocess.CompletedProcess[str]:
    """Run dpkg with a person's own configuration files left as they are, when no other program installs something. When
    one still does after `timeout` seconds, the result is an error of dpkg's kind. `bar` gets the percent of the `packages`
    that wait for it."""
    where = [] if root == Path("/") else [f"--root={root}"]
    command = ["dpkg", *where, "--force-confdef", "--force-confold", *args]
    try:
        with frontend(root, timeout):
            return run(command, {**package_environment(root), **UNATTENDED, "DPKG_FRONTEND_LOCKED": "1"},
                       bar if packages else None, packages=packages)
    except TimeoutError as error:
        log.error("%s: %s", " ".join(command), error)
        return subprocess.CompletedProcess(command, DPKG_TROUBLE, "", f"dpkg: error: {error}\n")


def wait_for_dpkg(root: Path, timeout: float = 600) -> None:
    """Until no other program installs something. TimeoutError when one does so for longer than `timeout` seconds."""
    with frontend(root, timeout):
        pass


@contextlib.contextmanager
def frontend(root: Path, timeout: float) -> Iterator[None]:
    """Hold dpkg's lock. TimeoutError when another program has it for longer than `timeout` seconds. Nothing in this
    process may open and close the file meanwhile, as checks.busy() does: the lock would be gone."""
    descriptor = os.open(root / DPKG_LOCK, os.O_RDWR | os.O_CREAT, 0o640)
    try:
        _wait(lambda: fcntl.lockf(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB), f"/{DPKG_LOCK}", timeout)
        yield
    finally:
        os.close(descriptor)


def _wait(take: Callable[[], None], name: str, timeout: float) -> None:
    end = time.monotonic() + timeout
    while True:
        stopping.check()
        try:
            return take()
        except (BlockingIOError, PermissionError):
            if time.monotonic() >= end:
                raise TimeoutError(f"another program holds {name} for longer than {timeout:.0f} seconds") from None
        time.sleep(0.2)


def run(command: list[str], environment: dict[str, str], bar: Callable[[int], None] | None = None, *, together: bool = False,
        packages: int = 0) -> subprocess.CompletedProcess[str]:
    """Run a command of dpkg or apt to its end, and log it with everything it said. `bar` gets the percent that apt has
    done of an install, or of dpkg the percent of so many `packages`. Stopped, before it begins, when this program has been
    asked to end.

    The output goes into files: a pipe would stay open for as long as a server runs that a package has started. They are in
    the memory: on a full disk nobody would hear that it is full. `together`: all of it is in `stdout`, in the order in which
    it was said."""
    stopping.check()
    form = {"mode": "w+", "encoding": "utf-8", "errors": "replace"}
    with open(os.memfd_create("out"), **form) as out, open(os.memfd_create("err"), **form) as err:
        reader, writer = os.pipe()
        if bar is not None:
            command = [command[0], f"--status-fd={writer}", *command[1:]] if packages else [*command, "-o", f"APT::Status-Fd={writer}"]
        with open(reader, encoding="utf-8", errors="replace") as status:
            try:
                process = subprocess.Popen(command, env=environment, stdin=subprocess.DEVNULL, stdout=out, stderr=out if together else err,
                                           pass_fds=() if bar is None else (writer,))
            finally:
                os.close(writer)
            done: set[str] = set()
            for line in status:
                bar = _show(bar, _of_dpkg(line, done, packages) if packages else line)
            code = process.wait()
        if code == 0:
            # apt's own last number is less.
            _show(bar, "pmstatus::100")
        out.seek(0)
        err.seek(0)
        result = subprocess.CompletedProcess(command, code, out.read(), err.read())
    text = "\n".join([f"{shlex.join(command)}: {code}", *(result.stdout + result.stderr).splitlines()])
    log.log(logging.ERROR if code else logging.INFO, "%s", without_credentials(text))
    return result


def _of_dpkg(line: str, done: set[str], packages: int) -> str:
    """`status: <package>: installed` in apt's words. A package can come more than once, and so can one that was there before."""
    name, _, state = line.strip().rpartition(": ")
    if state == "installed":
        done.add(name)
    return f"pmstatus::{min(100, len(done) * 100 // packages)}"


def _show(bar: Callable[[int], None] | None, line: str) -> Callable[[int], None] | None:
    """Tell the bar what `pmstatus:<package>:<percent>:<text>` says. A bar that fails is left out from then on: without a
    reader at the pipe apt would end in the middle of the install."""
    kind, _, percent, *_ = [*line.split(":"), "", "", ""]
    if bar is not None and kind == "pmstatus":
        try:
            bar(int(float(percent)))
        except Exception:
            log.exception("the bar does not go on")
            return None
    return bar
