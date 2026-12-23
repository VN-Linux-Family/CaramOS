"""For the tests of the stage `caramos`: a call in a process of its own, which can be killed at a point of
caramos_convert.cut as a power cut would, and what is on the disk afterwards."""

from __future__ import annotations

import logging
import os
import signal
import stat
import traceback
from collections.abc import Callable
from pathlib import Path

from caramos_convert import cut


def quiet(cleanup: Callable[..., object]) -> None:
    """What the code logs does not go to the terminal, where logging puts it for a logger without a handler. `cleanup` is
    addCleanup of the test, or addClassCleanup."""
    log, handler = logging.getLogger("caramos_convert"), logging.NullHandler()
    log.addHandler(handler)
    cleanup(log.removeHandler, handler)


def killed(where: str, function: Callable[..., object], *args: object) -> bool:
    """Call the function in a child of this process, with `where` (`journal`, `journal:2`) as the point of the cut. True
    when it came there, False when it returned without; an exception fails the test."""
    child = os.fork()
    if child == 0:
        status = 1
        try:
            os.environ[cut.VARIABLE] = where
            cut.start_counting()
            function(*args)
            status = 0
        except BaseException:
            traceback.print_exc()
        finally:
            os._exit(status)
    status = os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])
    if status not in (0, -signal.SIGKILL):
        raise AssertionError(f"{function} with a cut at {where or 'no point'} ended with {status}, see above")
    return status != 0


def tree(root: Path, *leave_out: str) -> dict[str, tuple[str, int, bytes | str]]:
    """Every path below root, apart from those that begin with one of `leave_out`: what it is with its mode, the time of
    a file, its content. A link is not followed."""
    found: dict[str, tuple[str, int, bytes | str]] = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if name.startswith(leave_out):
            continue
        state = path.lstat()
        content = os.readlink(path) if path.is_symlink() else path.read_bytes() if path.is_file() else ""
        found[name] = (stat.filemode(state.st_mode), state.st_mtime_ns if path.is_file() else 0, content)
    return found
