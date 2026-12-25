"""One of the programs of caramos-upgrade works at a time: the terminal, the engine behind the window, the way back. The lock
is gone with whoever holds it."""

from __future__ import annotations

import contextlib
import fcntl
import os
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

LOCK = Path("run/caramos-upgrade.lock")
UNIT = "caramos-upgrade.service"
# How long the engine may take to stop.
SECONDS = 20


@contextlib.contextmanager
def opened(root: Path) -> Iterator[TextIO]:
    path = root / LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600), "w") as lock:
        yield lock


def taken(lock: TextIO) -> bool:
    """Whether it is ours now."""
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def taken_from_the_engine(lock: TextIO) -> bool:
    """With a journal there is nothing left to do for the engine but to wait at its window for an answer. A command that
    gives this answer ends it. A start that works on the packages holds no lock, and nobody is logged in then."""
    if taken(lock):
        return True
    subprocess.run(["systemctl", "stop", UNIT], stdin=subprocess.DEVNULL, check=False)
    end = time.monotonic() + SECONDS
    while not taken(lock):
        if time.monotonic() > end:
            return False
        time.sleep(0.2)
    return True
