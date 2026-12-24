"""The stamp (S8): how far this account is, per desktop, and which accounts.json files it has been through.

`${XDG_STATE_HOME:-$HOME/.local/state}/caramos/user-steps`, one line per desktop, `<desktop> <number>[ <failed step>
<tries>]`, one line `accounts <id>` for each accounts.json, the oldest first, and, for a conversion that has been
started and not finished, `convert <id> <tries>`. `look <id>`: that conversion is finished, and the mark that asks the
account for a look (first_look.py) may not be there yet. An id stays: two systems that share a /home each find their own.
The login snippet reads the file with the shell's `read`, so the format stays this simple; it passes over `convert`. The
stamp is written to a temporary file, synced and renamed, and the folder synced: an empty stamp after a power cut would
make a converted account look unconverted.
"""

from __future__ import annotations

import errno
import fcntl
import os
import re
import shutil
import stat
import struct
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

STATE_FOLDER = "caramos"
STAMP_NAME = "user-steps"
LOG_NAME = "user-steps.log"
LOCK_NAME = "user-steps.lock"
# The request for Linux Mint's look (restore.py). Always in ~/.local/state, where the login snippets look for it.
REQUEST = Path(".local/state") / STATE_FOLDER / "restore-mint-look"
WORD_RE = re.compile(r"^[a-z][a-z0-9]*$")
NUMBER_RE = re.compile(r"^[0-9]{1,9}$")
ID_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z-]{0,63}$")
# The temporary file of write_file: .<name>.caramos-new-<process>.
TEMPORARY_RE = re.compile(r"^\..+\.caramos-new-[0-9]+$")
MAX_BYTES = 64 * 1024
# ioctl_iflags(2): what `chattr +i` and `chattr +a` set. Such a file cannot be deleted, whatever its folder allows.
FS_IOC_GETFLAGS = 0x80086601
LOCKED_FLAGS = 0x10 | 0x20


@dataclass(frozen=True)
class Line:
    """`<desktop> <number>[ <failed step> <tries>]`: steps up to `number` are done; `failed` has been started `tries`
    times without finishing."""

    number: int
    failed: int | None = None
    tries: int = 0

    def text(self, desktop: str) -> str:
        if self.failed is None:
            return f"{desktop} {self.number}"
        return f"{desktop} {self.number} {self.failed} {self.tries}"


@dataclass
class Stamp:
    desktops: dict[str, Line] = field(default_factory=dict)
    accounts: list[str] = field(default_factory=list)
    # The conversion for this accounts.json id has been started that many times without finishing.
    convert: tuple[str, int] | None = None
    # The conversion for this id is finished, the mark of the first look is still to be written.
    look: str | None = None

    def text(self) -> str:
        lines = [self.desktops[desktop].text(desktop) for desktop in sorted(self.desktops)]
        lines += [f"accounts {ident}" for ident in self.accounts]
        if self.convert is not None:
            lines.append(f"convert {self.convert[0]} {self.convert[1]}")
        if self.look is not None:
            lines.append(f"look {self.look}")
        return "".join(line + "\n" for line in lines)

    def add_accounts(self, ident: str) -> None:
        if ident not in self.accounts:
            self.accounts.append(ident)


def state_folder(home: Path, environ: Mapping[str, str]) -> Path:
    """`${XDG_STATE_HOME:-$HOME/.local/state}/caramos`; a relative XDG_STATE_HOME does not count (XDG base directory
    specification), as in the snippet."""
    state = environ.get("XDG_STATE_HOME", "")
    base = Path(state) if state.startswith("/") else home / ".local" / "state"
    return base / STATE_FOLDER


def parse_stamp(text: str) -> Stamp:
    """Lines that do not fit S8 are left out: they come from nothing that writes this file."""
    stamp = Stamp()
    for raw in text.splitlines():
        words = raw.split()
        if len(words) == 2 and words[0] == "accounts":
            if ID_RE.match(words[1]):
                stamp.add_accounts(words[1])
            continue
        if len(words) == 2 and words[0] == "look":
            if ID_RE.match(words[1]):
                stamp.look = words[1]
            continue
        if len(words) == 3 and words[0] == "convert":
            if ID_RE.match(words[1]) and NUMBER_RE.match(words[2]):
                stamp.convert = (words[1], int(words[2]))
            continue
        if len(words) not in (2, 4) or not WORD_RE.match(words[0]):
            continue
        if not all(NUMBER_RE.match(word) for word in words[1:]):
            continue
        numbers = [int(word) for word in words[1:]]
        if len(numbers) == 1:
            stamp.desktops[words[0]] = Line(numbers[0])
        else:
            stamp.desktops[words[0]] = Line(numbers[0], numbers[1], numbers[2])
    return stamp


def read_regular(path: Path, limit: int, *, follow: bool = True) -> bytes:
    """At most `limit` bytes of the regular file at `path`. A FIFO, a device or a folder there raises OSError at
    once instead of blocking or being read; with `follow=False` so does a link."""
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | (0 if follow else os.O_NOFOLLOW)
    descriptor = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(f"not a regular file: {path}")
        chunks = []
        size = 0
        while size < limit and (chunk := os.read(descriptor, min(1 << 16, limit - size))):
            chunks.append(chunk)
            size += len(chunk)
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def read_stamp(path: Path) -> Stamp:
    """The stamp at `path`; an empty one when there is none or it cannot be read."""
    try:
        raw = read_regular(path, MAX_BYTES)
    except OSError:
        return Stamp()
    return parse_stamp(raw.decode("utf-8", "replace"))


def sync_folder(folder: Path) -> None:
    descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    except OSError as error:
        # EINVAL: this file system has no sync for a folder (fsync(2)), and no later login would get another answer. The
        # names in it are then as safe as the file system makes them; the files themselves are synced all the same.
        if error.errno != errno.EINVAL:
            raise
    finally:
        os.close(descriptor)


def sync_tree(path: Path, check_time: Callable[[], None] = lambda: None) -> None:
    """A new file, or a folder with all it holds, before it gets its name. A link has nothing to sync."""
    mode = os.lstat(path).st_mode
    if stat.S_ISDIR(mode):
        for name in sorted(os.listdir(path)):
            sync_tree(path / name, check_time)
        sync_folder(path)
    elif stat.S_ISREG(mode):
        check_time()
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def locked(path: Path) -> bool:
    """Whether `chattr +i` or `+a` keeps this file or folder. A link has no such flags, nor has every file system."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return False  # a link or a socket; what cannot be read stops the save
    try:
        # The kernel writes an int, though the number of the call says long.
        flags = fcntl.ioctl(descriptor, FS_IOC_GETFLAGS, bytes(8))
        return bool(struct.unpack_from("i", flags)[0] & LOCKED_FLAGS)
    except OSError:
        return False
    finally:
        os.close(descriptor)


def write_new(path: Path, data: bytes, mode: int = 0o600, *, sync: bool = True) -> None:
    """`data` in a new file at `path`, synced (its folder is not), made with `mode` and never wider than 0600 while it is
    written. On an error nothing is left of it. With `sync=False` the caller syncs it before anything relies on it."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(descriptor, view):]
            if mode != 0o600:
                os.fchmod(descriptor, mode)
            if sync:
                os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except BaseException:
        _unlink(path)
        raise


def _unlink(path: Path | str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def write_file(path: Path, data: bytes, mode: int = 0o600, *, sync: bool = True) -> None:
    """`data` at `path`: a temporary file next to it (write_new), renamed, and the folder synced. An OSError leaves the
    old file as it was. A temporary file that an earlier run left behind (killed before its rename) goes first. With
    `sync=False` nothing waits for the disk: only for a file whose loss in a power cut changes nothing."""
    prefix = f".{path.name}.caramos-new-"
    try:
        with os.scandir(path.parent) as entries:
            leftovers = [entry.path for entry in entries
                         if entry.name.startswith(prefix) and entry.name[len(prefix):].isdigit()]
    except OSError:
        leftovers = []
    for leftover in leftovers:
        _unlink(leftover)
    temporary = path.with_name(f"{prefix}{os.getpid()}")
    write_new(temporary, data, mode, sync=sync)
    try:
        os.replace(temporary, path)
    except BaseException:
        _unlink(temporary)
        raise
    if sync:
        sync_folder(path.parent)


def make_folder(folder: Path) -> None:
    if not folder.is_dir():
        make_folder(folder.parent)
        os.mkdir(folder, 0o700)
        sync_folder(folder.parent)


def remove(path: Path) -> None:
    """A folder with all it holds, a file, or a link itself; nothing when there is nothing."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def swap(source: Path, target: Path, copy: Callable[[Path, Path], None]) -> None:
    """What is at `source` (a file, a link or a folder) is at `target` instead of what was there: copied next to it,
    synced, then renamed. Without a source nothing is at `target`."""
    if not os.path.lexists(source):
        if os.path.lexists(target):
            remove(target)
            sync_folder(target.parent)
        return
    new = target.with_name(f".{target.name}.caramos-new-0")
    remove(new)
    make_folder(target.parent)
    try:
        copy(source, new)
        sync_tree(new)
        if os.path.isdir(target) or os.path.isdir(new):
            remove(target)
        os.rename(new, target)
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        _unlink(new)
        raise
    sync_folder(target.parent)


def write_stamp(path: Path, stamp: Stamp, *, sync: bool = True) -> None:
    write_file(path, stamp.text().encode("ascii"), sync=sync)
