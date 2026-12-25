"""In the place of wayback.py, with the interface that the three jobs of the upgrade have agreed on: the copy is a tree of
the computer in a folder, and what the restore does at the next start is one call here."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from caramos_convert import locks


class WayBackFailed(RuntimeError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class Way:
    kind: str
    needs_bytes: int = 0
    why: str = ""
    root: Path = Path("/")
    free_bytes: int = 0
    made: int = 0
    armed: bool = False


# What choose() says, and what make() ends with; the tests change them.
kind, fails = "copy", ""
FOLDER, WANTED = "var/lib/caramos-upgrade/before-2.0", "var/lib/caramos-upgrade/restore"
calls: list[str] = []


def choose(computer: object) -> Way:
    return Way(kind, 9_000_000_000, "no-room" if kind == "none" else "no-timeshift", free_bytes=4_000_000_000)


def make(way: Way, tell: object) -> None:
    calls.append("make")
    if fails:
        raise WayBackFailed("copy", fails)
    tell(50, 100)
    # It keeps the others away by itself: whoever calls it must not hold these.
    with locks.ota(root, 1), locks.frontend(root, 1):
        (root / FOLDER).mkdir(parents=True, exist_ok=True)
    tell(100, 100)


def exists(where: Path) -> Way | None:
    return Way("copy", made=1_800_000_000) if (where / FOLDER).is_dir() else None


def restore_at_next_start(where: Path) -> None:
    calls.append("restore")
    (where / WANTED).touch()


def stay(where: Path) -> None:
    calls.append("stay")
    (where / WANTED).unlink(missing_ok=True)


def forget(where: Path) -> None:
    calls.append("forget")
    shutil.rmtree(where / FOLDER, ignore_errors=True)


root = Path("/nonexistent")
