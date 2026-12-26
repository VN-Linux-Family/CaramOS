"""Files in an account's home, written by a migration that runs as root.

Every folder below the home is opened one at a time from the one above it, and the file is made, given its owner and put
in its place through the open folder. So what is written lands in the folder that was looked at, also when a program of
the account moves things at the same moment, and files and new folders belong to the account.

A folder of the home may be a link to another one in the same home (dotfiles). When a link leads out of the home the
home is not written in: NotUsable, with the reason; a migration logs it and goes on with the next account.
"""

from __future__ import annotations

import os
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
MAX_LINKS = 20
Owner = tuple[int, int]


class NotUsable(Exception):
    """This home cannot be written in: a link leads out of it, or something else has a folder's name."""


def _give(fd: int, owner: Owner | None) -> None:
    if owner is not None and os.geteuid() == 0:
        os.fchown(fd, *owner)


def _target(home: Path, base: str, shown: Path, target: str) -> tuple[bool, list[str]]:
    """Where a link leads: (from the home's top, the names from there). NotUsable when that is not in the home."""

    if not target.startswith("/"):
        return False, target.split("/")
    for top in (base, str(home)):
        if target == top or target.startswith(top.rstrip("/") + "/"):
            return True, target[len(top):].split("/")
    raise NotUsable(f"{shown} is a link that leads out of {home}")


class File:
    """A name in an open folder. path is for messages only."""

    def __init__(self, folder: int, name: str, path: Path) -> None:
        self.folder, self.name, self.path = folder, name, path

    def info(self) -> os.stat_result | None:
        """What has the name, a link itself included; None when nothing has."""

        try:
            return os.lstat(self.name, dir_fd=self.folder)
        except FileNotFoundError:
            return None

    def read(self) -> bytes | None:
        """The content of a regular file; None for anything else."""

        try:
            fd = os.open(self.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=self.folder)
        except OSError:
            return None
        with os.fdopen(fd, "rb") as handle:
            return handle.read() if stat.S_ISREG(os.fstat(fd).st_mode) else None

    def write(self, content: str | bytes, mode: int, owner: Owner | None, times: tuple[int, int] | None = None) -> None:
        """A new file with its owner and mode, renamed over the name."""

        data = content.encode("utf-8") if isinstance(content, str) else content
        staging = f".{self.name}.{secrets.token_hex(4)}"
        fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600,
                     dir_fd=self.folder)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                _give(fd, owner)
                os.fchmod(fd, mode)
                if times is not None:
                    os.utime(fd, ns=times)
            os.rename(staging, self.name, src_dir_fd=self.folder, dst_dir_fd=self.folder)
        except BaseException:
            try:
                os.unlink(staging, dir_fd=self.folder)
            except FileNotFoundError:
                pass
            raise

    def remove(self) -> None:
        os.unlink(self.name, dir_fd=self.folder)


@contextmanager
def file_in(home: Path, relative: str | Path, *, make: Owner | bool = False, folder_mode: int = 0o755) -> Iterator[File]:
    """The file home/relative, for the time its folder is open. make: missing folders are made, for this owner (True:
    for whoever runs this); without it a missing folder is a FileNotFoundError."""

    base = os.path.realpath(home)
    owner = make if isinstance(make, tuple) else None
    todo = [part for part in str(relative).split("/") if part not in ("", ".")]
    if not todo:
        raise NotUsable(f"no file is named in {home}")
    done: list[str] = []
    links = 0
    fds = [os.open(base, FOLDER)]     # of the home and of each folder in done
    try:
        while True:
            name = todo.pop(0)
            shown = Path(home, *done, name)
            if name == "..":
                if not done:
                    raise NotUsable(f"{Path(home, relative)} leads out of {home}")
                done.pop()
                os.close(fds.pop())
                if not todo:
                    raise NotUsable(f"{Path(home, relative)} is a folder")
                continue
            try:
                info = os.lstat(name, dir_fd=fds[-1])
            except FileNotFoundError:
                info = None
            if info is not None and stat.S_ISLNK(info.st_mode):
                links += 1
                if links > MAX_LINKS:
                    raise NotUsable(f"{shown}: too many links")
                from_top, names = _target(home, base, shown, os.readlink(name, dir_fd=fds[-1]))
                if from_top:
                    done.clear()
                    while len(fds) > 1:
                        os.close(fds.pop())
                todo[:0] = [part for part in names if part not in ("", ".")]
                if not todo:
                    raise NotUsable(f"{shown} is a link to a folder")
                continue
            if not todo:
                yield File(fds[-1], name, shown)
                return
            if info is None:
                if not make:
                    raise FileNotFoundError(f"no folder {shown}")
                try:
                    os.mkdir(name, folder_mode, dir_fd=fds[-1])
                except FileExistsError:    # made meanwhile, by a program of the account
                    info = os.lstat(name, dir_fd=fds[-1])
            try:
                fds.append(os.open(name, FOLDER, dir_fd=fds[-1]))
            except OSError as error:
                raise NotUsable(f"{shown} is not a folder") from error
            done.append(name)
            if info is None:
                _give(fds[-1], owner)
    finally:
        for fd in fds:
            os.close(fd)


def write(home: Path, relative: str | Path, content: str | bytes, mode: int, owner: Owner | None, *,
          make: bool = False, folder_mode: int = 0o755) -> None:
    """home/relative with this content, mode and owner, in a folder of the same owner."""

    with file_in(home, relative, make=(owner or True) if make else False, folder_mode=folder_mode) as file:
        if owner is not None and os.fstat(file.folder).st_uid != owner[0]:
            raise NotUsable(f"{file.path.parent} belongs to another account")
        file.write(content, mode, owner)


def own_tree(home: Path, relative: str | Path, owner: Owner) -> None:
    """The folder home/relative and all it holds belong to owner. Links are changed themselves, not what they lead to;
    a file of another account that has a second name somewhere else stays as it is."""

    with file_in(home, Path(relative) / "x") as inside:
        if os.geteuid() != 0:
            return
        os.fchown(inside.folder, *owner)
        for _path, folders, files, fd in os.fwalk(".", dir_fd=inside.folder):
            for name in (*folders, *files):
                try:
                    info = os.lstat(name, dir_fd=fd)
                    if (info.st_uid, info.st_gid) == owner:
                        continue
                    if not stat.S_ISDIR(info.st_mode) and info.st_nlink > 1 and info.st_uid != owner[0]:
                        continue
                    os.chown(name, *owner, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:    # gone meanwhile
                    continue
