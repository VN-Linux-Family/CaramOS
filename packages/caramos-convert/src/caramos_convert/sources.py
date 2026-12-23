"""The files that move aside before CaramOS's packages come, into /var/lib/caramos/before-caramos/ (design 4.6).

Two sources for one repository with two keys break `apt update`; dpkg asks about a configuration file that is there
already, or leaves it as it is; and a release file or a ledger of a removed caramos-ota keeps the new one from getting
its own. The journal has the whole list before the first file moves, and never a new one: after a cut the files at the
same paths can be those that the packages brought.
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import stat
from pathlib import Path

from . import cut
from .journal import STATE as FOLDER
from .journal import Journal, Move, make_folder, sync_folder
from .view import CARAMOS, OWN

log = logging.getLogger("caramos_convert")

# Two more kinds beside those of view.py. MINT: Mint's own lists of its older release, which nobody may ever put back on a
# 22.3 (apt would find no updates there, and report no error). STATE: the release file and the ledger of caramos-ota.
MINT, STATE = "mint", "state"
ASIDE = "before-caramos"
# Everybody can go through ASIDE to the text about the way back; the files may hold a password.
FOLDERS = {OWN: "apt", MINT: "apt-mint", CARAMOS: "caramos", STATE: "caramos"}
# A copy to another file system has this name until it is whole: there in ASIDE, and on its way back, in a folder that is
# not ours.
PART, PART_BACK = ".part", ".caramos-part"


def plan(root: Path, items: list[tuple[Path, str]]) -> list[Move]:
    """Where each file goes, by its path on the computer and its kind: a name that is free in the folder of the kind."""
    moves: list[Move] = []
    for path, kind in items:
        name, number = path.name, 1
        while _taken(root, f"{ASIDE}/{FOLDERS[kind]}/{name}", moves):
            number += 1
            name = f"{path.name}.{number}"
        moves.append(Move(str(path), f"{ASIDE}/{FOLDERS[kind]}/{name}", kind))
    return moves


def _taken(root: Path, to: str, moves: list[Move]) -> bool:
    path = root / FOLDER / to
    return any(move.to == to for move in moves) or os.path.lexists(path) or os.path.lexists(f"{path}{PART}")


def place(root: Path, move: Move) -> Path:
    """Where the file is when it has moved."""
    return root / FOLDER / move.to


def move(root: Path, journal: Journal, kinds: set[str]) -> None:
    """Move the files of these kinds that the journal lists. One that is at its new place already stays there, whatever is
    at the old one by now."""
    for item in journal.moves:
        if item.kind in kinds:
            _carry(root, _old(root, item), place(root, item), "source-moved")


def older_mint(root: Path) -> str:
    """The text of the first list of an older Mint that is aside: the stage `mint` was begun here. Empty without one."""
    for path in sorted((root / FOLDER / ASIDE / FOLDERS[MINT]).glob("official-package-repositories.list*")):
        return path.read_text(encoding="utf-8", errors="replace")
    return ""


def put_back(root: Path, journal: Journal, kinds: set[str]) -> None:
    """Move back what is at its new place. A file that somebody made at the old one meanwhile stays, and ours too."""
    for item in journal.moves:
        if item.kind in kinds:
            _carry(root, place(root, item), _old(root, item), "put-back")
    cut.point("put-back", root)
    aside = root / FOLDER / ASIDE
    for folder in (*(aside / name for name in dict.fromkeys(FOLDERS.values())), aside):
        if folder.is_dir() and not os.listdir(folder):
            folder.rmdir()
            sync_folder(folder.parent)


def _old(root: Path, item: Move) -> Path:
    return root / item.source.lstrip("/")


def _carry(root: Path, old: Path, new: Path, point: str) -> None:
    """Move a file, so that after a cut at any moment the next call, in this direction or the other, goes on with it.

    To another file system it is a copy with a name of its own, which gets its real one when the old file is gone: a file
    at `new` means that it is done, and a copy without an old file that it is whole."""
    copy, copy_back = _part(root, new), _part(root, old)
    if os.path.lexists(new):
        if point == "put-back" and os.path.lexists(old):
            log.warning("%s: there is another file by now, ours stays at %s", new, old)
        if os.path.lexists(copy_back):
            # The other direction was cut before it deleted this file.
            cut.point(point, root)
            copy_back.unlink()
        return
    if not os.path.lexists(old) and not os.path.lexists(copy) and os.path.lexists(copy_back):
        # The other direction was cut after that.
        cut.point(point, root)
        os.rename(copy_back, old)
    if os.path.lexists(old):
        cut.point(point, root)
        _folder_for(root, new)
        try:
            os.rename(old, new)
        except OSError as error:
            if error.errno != errno.EXDEV:
                raise
            _copy(old, copy)
            cut.point(point, root)
            _sync(copy)
            cut.point(point, root)
            old.unlink()
            sync_folder(old.parent)
            cut.point(point, root)
            os.rename(copy, new)
    elif os.path.lexists(copy):
        cut.point(point, root)
        os.rename(copy, new)
    else:
        if point == "source-moved":
            log.warning("%s went away before it could move", old)
        return
    sync_folder(new.parent)
    if old.parent.is_dir():
        sync_folder(old.parent)


def _part(root: Path, path: Path) -> Path:
    return path.with_name(path.name + (PART if path.is_relative_to(root / FOLDER / ASIDE) else PART_BACK))


def _folder_for(root: Path, path: Path) -> None:
    aside = root / FOLDER / ASIDE
    if path.is_relative_to(aside):
        make_folder(root / FOLDER, 0o755)
        make_folder(aside, 0o711)
        make_folder(path.parent, 0o700)
    else:
        path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)


def _copy(old: Path, new: Path) -> None:
    """With owner, mode, times and attributes, and never open to more people than the old one."""
    new.unlink(missing_ok=True)
    state = old.lstat()
    if stat.S_ISLNK(state.st_mode):
        new.symlink_to(os.readlink(old))
    else:
        with open(old, "rb") as source, open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as target:
            shutil.copyfileobj(source, target)
    os.chown(new, state.st_uid, state.st_gid, follow_symlinks=False)
    shutil.copystat(old, new, follow_symlinks=False)


def _sync(path: Path) -> None:
    if not path.is_symlink():
        with open(path, "rb") as file:
            os.fsync(file.fileno())
    sync_folder(path.parent)
