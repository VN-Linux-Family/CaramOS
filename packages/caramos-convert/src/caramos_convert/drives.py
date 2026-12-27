"""Homes that are not on a disk of this computer, such as those on a network drive.

Two things are different about them. The copy of the rehearsal does not have such a drive (trial.py), so the account cannot
be tried there. And the drive may never answer: with a "hard" NFS mount, whoever looks at it while the server is away waits
in the kernel, without an end. So this program never looks at one itself. Another process does, which is killed when nothing
has come from it for a while (ask).

Which drive a home is on is told without touching it: from the list of mounts, and from the links on the way there."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import resource
import select
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from . import trial
from .trial import Mount

log = logging.getLogger("caramos_convert")

# These answer. An overlay is the disk of the copy itself, seen from inside.
LOCAL = (*trial.DISKS, "overlay")
MAX_LINKS = 40
# So long after its last word the other process is killed. A server that sleeps, or a drive that is mounted when somebody
# looks (autofs), takes seconds.
SECONDS = 20
SRC = str(Path(__file__).resolve().parents[1])
PROGRAM = """\
import sys
sys.path.insert(0, sys.argv[1])
from caramos_convert import drives
drives.main(sys.argv[2])
"""


# -- told from the lists -----------------------------------------------------------------------------------------------
def mounted(root: Path) -> list[Mount]:
    """What is mounted now; nothing when the computer does not say."""
    try:
        return trial.mounts((root / "proc/self/mountinfo").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []


def resolve(root: Path, mounts: list[Mount], home: str) -> tuple[Path, bool]:
    """The real path of a home, and whether it is on a drive that may not answer. There the way ends: a link below it is
    not seen, and the rest of the path is as it is written."""
    here, todo, links = Path("/"), [part for part in home.split("/") if part], 0
    while todo:
        name = todo.pop(0)
        if name in (".", ".."):
            here = here.parent if name == ".." else here
            continue
        there = here / name
        drive = trial.holds(mounts, there)
        if drive is not None and drive.kind not in LOCAL:
            return Path(os.path.normpath(there.joinpath(*todo))), True
        try:
            target = os.readlink(root / there.relative_to("/")) if links < MAX_LINKS else ""
        except OSError:
            target = ""
        if target:
            links += 1
            here = Path("/") if target.startswith("/") else here
            todo = [*(part for part in target.split("/") if part), *todo]
        else:
            here = there
    return here, False


def tried(mounts: list[Mount], homes: Iterable[Path]) -> set[Path]:
    """Those of these homes, by their real paths, that the copy of the rehearsal will have (trial.build)."""
    homes = list(homes)
    if not mounts:
        return set(homes)
    chosen = trial.wanted(mounts, homes)

    def has(path: Path) -> bool:
        mount = trial.holds(mounts, path)
        return mount in chosen and (mount.place == Path("/") or has(mount.place.parent))

    return {home for home in homes if has(home)}


def waits(root: Path, mounts: list[Mount], home: Path) -> bool:
    """Whether a home that is not there is on a drive that /etc/fstab knows and that is not mounted now."""
    places = {mount.place for mount in mounts}
    return bool(places) and any(home.is_relative_to(place) and place not in places for place in map(Path, fstab(root)))


def fstab(root: Path) -> set[str]:
    """The places where /etc/fstab mounts something."""
    try:
        lines = (root / "etc/fstab").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return set()
    return {unescape(fields[1]).rstrip("/") for fields in map(str.split, lines)
            if len(fields) > 1 and not fields[0].startswith("#") and fields[1].startswith("/") and fields[1] != "/"}


def unescape(field: str) -> str:
    """The octal escapes of fstab and /proc/mounts (`\\040` for a space)."""
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), field)


# -- asked from afar ---------------------------------------------------------------------------------------------------
def ask(what: str, questions: Sequence[object]) -> dict[int, object]:
    """The answers of another process, each by the number of its question. A question without an answer got none in time."""
    if not questions:
        return {}
    found: dict[int, object] = {}
    process = subprocess.Popen([sys.executable or "/usr/bin/python3", "-IBc", PROGRAM, SRC, what], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE)
    try:
        with contextlib.suppress(BrokenPipeError):
            process.stdin.write(json.dumps(questions).encode())
            process.stdin.close()
        rest, last = b"", time.monotonic()
        while len(found) < len(questions):
            left = last + SECONDS - time.monotonic()
            if left <= 0 or not select.select([process.stdout], [], [], left)[0]:
                log.warning("%s of %s homes on other drives gave no answer", len(questions) - len(found), len(questions))
                break
            chunk = os.read(process.stdout.fileno(), 1 << 16)
            if not chunk:
                log.warning("the look at homes on other drives ended by itself, without %s of %s answers",
                            len(questions) - len(found), len(questions))
                break
            last = time.monotonic()
            *lines, rest = (rest + chunk).split(b"\n")
            found.update((number, answer) for number, answer in map(json.loads, lines))
    finally:
        process.kill()
        process.stdout.close()
        # A look that the kernel does not give up even then is not waited for.
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(1)
    return found


def main(what: str) -> None:
    """The other process. Each question has a thread of its own, so that one drive that does not answer keeps no other
    waiting."""
    from . import accounts, homes  # they need this module

    answers: dict[str, Callable[[object], object]] = {"there": accounts.is_there, "look": homes.answer}
    # Each look has some folders open.
    most = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
    resource.setrlimit(resource.RLIMIT_NOFILE, (most, most))
    lock = threading.Lock()

    def one(number: int, question: object) -> None:
        line = json.dumps([number, answers[what](question)])
        with lock:
            print(line, flush=True)

    for number, question in enumerate(json.load(sys.stdin)):
        threading.Thread(target=one, args=(number, question)).start()
