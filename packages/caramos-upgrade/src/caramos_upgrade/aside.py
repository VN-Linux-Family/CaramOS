"""Files of the system that belong to no package, that somebody may have made or changed, and that the upgrade writes anew or
takes away. The trial run finds and names them (rehearse.py, `saved`). Before the first package each of them goes into FOLDER,
under the path that it has, and the first login says which ones and where.

They are no reason to refuse the upgrade: what they said is still there afterwards, and nobody has to move a file as root. The
folder is the person's from then on, and nothing here ever deletes it, but for a new upgrade. Whoever goes back to CaramOS 1.x
has the files at their own places again, and the way back takes the folder away with the rest of CaramOS 2."""

from __future__ import annotations

import logging
import os
import shutil
import stat
from collections.abc import Collection, Iterable
from pathlib import Path

from caramos_convert import texts
from caramos_convert.journal import sync_folder

from . import cuts

log = logging.getLogger("caramos_upgrade")

FOLDER = Path("var/backups/caramos-1.7")
# What packages write is here. A file that would go elsewhere, such as in /srv, is somebody's work, and stops the upgrade.
PLACES = tuple(map(Path, ("/boot", "/etc", "/opt", "/root", "/usr", "/var")))
# So much is settings, and is copied in a minute on an old disk. The number is no judgement about whose files they are: the
# script of Mono writes 230 certificates anew, and with a limit of 20 every computer that had it was refused for ever.
MOST_BYTES, MOST_FILES = 100 << 20, 1000


def can_keep(root: Path, paths: Collection[Path]) -> bool:
    """Whether all of them can be put aside: files or links, few and small, with names that one line can hold."""
    if len(paths) > MOST_FILES or not all(any(path.is_relative_to(place) for place in PLACES) and texts.printable(str(path)) == str(path)
                                          for path in paths):
        return False
    size = 0
    for path in paths:
        try:
            state = _at(root, path).lstat()
        except FileNotFoundError:   # gone from the computer meanwhile: nobody loses it by the upgrade
            continue
        if not (stat.S_ISREG(state.st_mode) or stat.S_ISLNK(state.st_mode)):
            return False
        size += state.st_size
    return size <= MOST_BYTES


def keep(root: Path, paths: Iterable[str]) -> None:
    """OSError when one cannot be copied: then nothing may begin, and no half copy stays, for /var may be full of it. Can be done
    again after a cut."""
    try:
        _keep(root, paths)
    except OSError:
        shutil.rmtree(root / FOLDER, ignore_errors=True)
        raise


def _keep(root: Path, paths: Iterable[str]) -> None:
    folder = root / FOLDER
    shutil.rmtree(folder, ignore_errors=True)
    for name in paths:
        path = Path(name)
        cuts.point("aside", root)
        try:
            state = _at(root, path).lstat()
        except FileNotFoundError:
            continue
        copy = folder / path.relative_to("/")
        _folders(root, folder, copy.parent)
        if stat.S_ISLNK(state.st_mode):
            copy.symlink_to(os.readlink(_at(root, path)))
            os.chown(copy, state.st_uid, state.st_gid, follow_symlinks=False)
            continue
        with open(_at(root, path), "rb") as old, open(os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as new:
            shutil.copyfileobj(old, new)
            os.fchown(new.fileno(), state.st_uid, state.st_gid)
            # It is a copy to read, and never a program with the rights of root.
            os.fchmod(new.fileno(), state.st_mode & 0o777)
            os.utime(new.fileno(), ns=(state.st_atime_ns, state.st_mtime_ns))
            new.flush()
            os.fsync(new.fileno())
        sync_folder(copy.parent)
        log.info("kept for the person: %s", copy)


def _folders(root: Path, folder: Path, wanted: Path) -> None:
    """With the owners and the rights of the ones on the computer: a secret stays one."""
    folder.mkdir(mode=0o755, parents=True, exist_ok=True)
    here = folder
    for part in wanted.relative_to(folder).parts:
        here /= part
        if not here.exists():
            state = (root / here.relative_to(folder)).stat()
            here.mkdir(mode=0o700)
            os.chown(here, state.st_uid, state.st_gid)
            here.chmod(state.st_mode & 0o777)


def different(root: Path, paths: Iterable[str]) -> list[str]:
    """Of those that were put aside, the ones that are gone or say something else now."""
    return [name for name in paths if _says(root / FOLDER / name.lstrip("/")) not in (None, _says(root / name.lstrip("/")))]


def _says(path: Path) -> str | bytes | None:
    try:
        return os.readlink(path) if path.is_symlink() else path.read_bytes()
    except OSError:
        return None


def _at(root: Path, path: Path) -> Path:
    return root / path.relative_to("/")
