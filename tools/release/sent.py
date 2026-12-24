"""One upload at a time on a computer, and what it has sent: for upload.py and release.py alike.

Launchpad shows an upload some minutes after dput. Until then the file `sent` is the only one who knows of it, the lock
keeps a second run away, and a closed terminal ends the first one as Ctrl-C does. Standard library only.
"""

from __future__ import annotations

import contextlib
import fcntl
import signal
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

import ppa

JUST_SENT = timedelta(minutes=15)  # Launchpad shows an upload some minutes later: ABSENT says nothing yet


class Upload(Protocol):
    ppa: str
    source: str
    version: str


class Refused(Exception):
    """The job cannot be read, or a step of building, signing or sending failed: exit 1."""


class SentFile:
    """`<ppa> <source> <version> <time>`, one line for each dput. Launchpad shows an upload some minutes later."""

    def __init__(self, path: Path):
        self.path = path

    def _lines(self) -> list[str]:
        try:
            return self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        except FileNotFoundError:
            return []

    def _key(self, job: Upload) -> list[str]:
        return [ppa.TARGET[job.ppa], job.source, job.version]

    def when(self, job: Upload) -> datetime | None:
        """The last dput of this version; a line that is not one of ours is passed over."""

        for line in reversed(self._lines()):
            words = line.split()
            if len(words) == 4 and words[:3] == self._key(job):
                with contextlib.suppress(ValueError):
                    when = datetime.fromisoformat(words[3])
                    if when.tzinfo:
                        return when
        return None

    def add(self, job: Upload, now: datetime) -> None:
        line = " ".join([*self._key(job), now.astimezone(timezone.utc).isoformat(timespec="seconds")])
        self._write([*self._lines(), line])

    def remove(self, job: Upload) -> None:
        self._write([line for line in self._lines() if line.split()[:3] != self._key(job)])

    def _write(self, lines: list[str]) -> None:
        temporary = self.path.with_name(self.path.name + ".new")
        temporary.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        temporary.replace(self.path)


@contextlib.contextmanager
def only_one_run(cache: Path) -> Iterator[None]:
    """For upload.py and release.py alike: two at once would each send what Launchpad does not show yet."""

    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(cache / "lock", "w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused(f"another upload is running on this computer ({cache / 'lock'} is held): wait for it") \
                from None
        yield


@contextlib.contextmanager
def like_ctrl_c() -> Iterator[None]:
    """A closed terminal (SIGHUP) or `kill` (SIGTERM) ends Python without `finally`, and a signed package would stay
    behind, which a dput by hand could send past every check. The first of them ends the run as Ctrl-C does; the next
    ones, from the shell and from make, do not disturb the cleaning up. An ignored one (nohup) stays ignored."""

    ours = [number for number in (signal.SIGHUP, signal.SIGTERM) if signal.getsignal(number) is signal.SIG_DFL]

    def stop(_number: int, _frame: object) -> None:
        for number in ours:
            signal.signal(number, signal.SIG_IGN)
        raise KeyboardInterrupt
    try:
        for number in ours:
            signal.signal(number, stop)
        yield
    finally:
        for number in ours:
            signal.signal(number, signal.SIG_DFL)
