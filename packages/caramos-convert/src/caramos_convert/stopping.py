"""SIGTERM: the computer shuts down, or somebody stops the unit. The units have KillMode=mixed, so only the engine gets it
and not the apt and dpkg below it.

While the engine asks, downloads or waits, it ends at once: at_once(). While it installs, the command that runs goes to its
end and no other begins, because a dpkg that is killed breaks every later install; the journal stays, and the next start
goes on. Once the journal is gone nobody would ever remove the package any more, so the end is not cut short: to_the_end().
"""

from __future__ import annotations

import contextlib
import signal
from collections.abc import Iterator


class Stopped(BaseException):
    """No Exception: what catches those for a repair or an undo must not begin one now."""


asked = False
_at_once = 0
_to_the_end = 0


def listen() -> None:
    """From here on SIGTERM means what is said above."""
    signal.signal(signal.SIGTERM, _stop)


def _stop(*_: object) -> None:
    global asked
    asked = True
    if _at_once:
        raise Stopped


def check() -> None:
    """Before the next command, and between two looks at a lock."""
    if asked and not _to_the_end:
        raise Stopped


@contextlib.contextmanager
def at_once() -> Iterator[None]:
    """In here Stopped comes the moment the signal does, whatever runs."""
    global _at_once
    _at_once += 1
    try:
        check()
        yield
    finally:
        _at_once -= 1


@contextlib.contextmanager
def to_the_end() -> Iterator[None]:
    """In here a signal is only remembered."""
    global _to_the_end
    _to_the_end += 1
    try:
        yield
    finally:
        _to_the_end -= 1
