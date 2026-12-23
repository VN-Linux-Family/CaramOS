"""Every account that the conversion converts, looked at before the person says yes (design 4.6; plan-phase-3.md, Task
15): whether its conversion can work, so that nobody downloads a gigabyte to learn something that is known at once.

The accounts are those of accounts._people, as the conversion takes them. The places are the runner's own:
`caramos_user_steps` of caramos-settings-common, which this package ships as `caramos_convert.runner` (a link in the
checkout, a copy in the package). Its rule, as convert._check_places, convert._check_removable and input_method.check
ask it of an account at its login, is asked here of every home at once, by root:

- the home belongs to the account, and is a folder on a file system that can be written;
- no link on the way to a place leads out of the home;
- the account can write in the folder of each place, and in each folder below a place that is removed and holds
  something; nothing there is locked with `chattr +i` or `+a`;
- the folders of the saved copy are real folders, and the file system has room for the copy, also within the quota of
  the account where it has one.

A home that nobody can read now (ecryptfs or fscrypt of somebody who is logged out, a home that is mounted only at the
login) is `unseen`: that does not stop the conversion; the runner asks the same at the first login after it, and an
account where something is in the way keeps its settings (row 68).

Root reads the homes of other people here, so it only reads: every folder and file is opened below the home's own
descriptor (`dir_fd`), never through a link (`O_NOFOLLOW`), with `O_NOATIME`; a link is read, and followed by hand only
while it stays inside the home. Nothing is written or locked, no content but the few files of the input method is read,
and no name of a file outside the table goes into a finding or the log.
"""

from __future__ import annotations

import ctypes
import errno
import fcntl
import logging
import os
import re
import stat
import struct
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import accounts
from .runner import convert as runner
from .runner import input_method, session, stamp

log = logging.getLogger("caramos_convert")

# The codes of a finding. `unseen` does not stop; every other one does (checks.py: `home`, `home-unseen`).
FOREIGN_OWNER, NOT_A_FOLDER, READ_ONLY = "foreign-owner", "not-a-folder", "read-only"
LINK_OUT, LOCKED, NOT_WRITABLE, NOT_A_REAL_FOLDER = "link-out", "locked", "not-writable", "not-a-real-folder"
NO_ROOM, QUOTA, UNREADABLE, UNSEEN = "no-room", "quota", "unreadable", "unseen"
CODES = (FOREIGN_OWNER, NOT_A_FOLDER, READ_ONLY, LINK_OUT, LOCKED, NOT_WRITABLE, NOT_A_REAL_FOLDER, NO_ROOM, QUOTA,
         UNREADABLE, UNSEEN)

CONFIG = PurePosixPath(".config")
# The table, from the runner (relative to the home). TREES are removed with all they hold. WRITTEN are written at every
# conversion (input_method.take_over), so their folder has to be writable also when they are not there yet. FILES are
# replaced or removed when they are there. SAVED_IN is made for the copy. The xfconf channels and the input method's
# login entries follow below.
TREES = tuple(CONFIG / place for place in runner.REMOVED)
WRITTEN = (
    PurePosixPath(input_method.WORD),
    PurePosixPath(input_method.XINPUTRC),
    CONFIG / input_method.FCITX5 / input_method.PROFILE,
)
FILES = (
    PurePosixPath(runner.MINT_LOOK),
    CONFIG / input_method.ENVIRONMENT,
    *(CONFIG / input_method.AUTOSTART / name for name in input_method.FCITX5_ENTRIES),
)
CHANNELS = CONFIG / session.XFCONF_FOLDER
AUTOSTART = CONFIG / input_method.AUTOSTART
SAVED_IN = PurePosixPath(*runner.SAVED_IN)
# What the copy holds besides these files: folders, info.json, the dump of dconf.
SPARE = 1024 * 1024
BLOCK = 4096
# A login entry is a few hundred bytes; one that is larger is not read.
MAX_ENTRY = 64 * 1024
MAX_LINKS = 40

OPEN = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
NOATIME = getattr(os, "O_NOATIME", 0o1000000)
# fscrypt: _IOW('f', 19, struct fscrypt_policy_v1), 12 bytes.
FS_IOC_GET_ENCRYPTION_POLICY = 0x400C6615
ECRYPTFS_MARKS = (".ecryptfs", "Access-Your-Private-Data.desktop")
PAM_MOUNT = Path("etc/security/pam_mount.conf.xml")
# Errors that say: this home cannot be read by anybody now but its owner, logged in.
UNSEEN_ERRORS = (errno.EACCES, errno.EPERM, errno.ENOKEY)


@dataclass(frozen=True)
class Finding:
    """`path`: where it is, as the account's home is written in /etc/passwd; a folder ends with `/`. None for the home
    as a whole."""

    user: str
    code: str
    path: str | None


def look(root: Path, edition: str = "") -> list[Finding]:
    """What speaks against the conversion of each account; nothing when all is well. `edition`: on `cinnamon` the
    conversion leaves Xfce's channel files alone."""
    try:
        people = accounts.people_at_home(root)
    except FileNotFoundError:
        return []
    groups = _groups(root)
    mounts = _mounts(root)
    found: list[Finding] = []
    needs: dict[int, list[tuple[str, int, int, int]]] = {}
    for uid, (user, home, gid) in sorted(people.items()):
        account = _Account(root, uid, user, home, {gid, *groups.get(user, ())} - {None}, mounts,
                           channels=edition != "cinnamon")
        try:
            mine = account.look()
        finally:
            account.close()
        if account.room is not None and not mine:
            needs.setdefault(account.room[0], []).append((user, *account.room[1:]))
        found += mine
        log.info("homes: %s: %s", user, "; ".join(f"{item.code} {item.path or ''}".strip() for item in mine) or "well")
    for device, wanted in needs.items():
        free = wanted[0][3]
        if sum(need for _, need, _, _ in wanted) > free:
            for user, _, _, _ in wanted:
                found.append(Finding(user, NO_ROOM, None))
                log.info("homes: %s: %s", user, NO_ROOM)
    for user, need, quota, _ in (item for wanted in needs.values() for item in wanted):
        if quota is not None and need > quota:
            found.append(Finding(user, QUOTA, None))
            log.info("homes: %s: %s", user, QUOTA)
    return found


class _Out(Exception):
    """A link leads out of the home. `where`: the link, relative to the home."""

    def __init__(self, where: PurePosixPath) -> None:
        super().__init__(str(where))
        self.where = where


class _Unseen(Exception):
    pass


@dataclass
class _Place:
    """The end of a walk: the folder that holds `name` (an open descriptor), and what is there."""

    folder: int
    folder_stat: os.stat_result
    name: str
    entry: os.stat_result | None
    # How much of the path was missing: the folders that the runner makes.
    missing: int


class _Account:
    def __init__(self, root: Path, uid: int, user: str, home: str, groups: set[int], mounts: dict[str, str], *,
                 channels: bool) -> None:
        self.root, self.uid, self.user, self.home = root, uid, user, home
        self.groups, self.mounts, self.channels = groups, mounts, channels
        self.fd = -1
        self.real = ""
        self.found: list[Finding] = []
        # (file system, bytes the copy needs, bytes the quota leaves or None, bytes free) when the home could be read.
        self.room: tuple[int, int, int | None, int] | None = None
        self.size = 0

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def add(self, code: str, relative: PurePosixPath | None = None, *, folder: bool = False) -> None:
        path = None
        if relative is not None:
            path = self.home.rstrip("/") + ("/" + str(relative) if str(relative) != "." else "")
            path += "/" if folder and not path.endswith("/") else ""
        finding = Finding(self.user, code, path)
        if finding not in self.found:
            self.found.append(finding)

    # --- the home as a whole -----------------------------------------------------------------------------------------

    def look(self) -> list[Finding]:
        try:
            self._look()
        except _Unseen:
            self.found, self.room = [Finding(self.user, UNSEEN, None)], None
        return self.found

    def _look(self) -> None:
        path = self.root / self.home.lstrip("/")
        if self._expects_a_mount():
            raise _Unseen
        try:
            self.real = os.path.realpath(path)
            self.fd = _open(self.real, directory=True, follow=True)
        except NotADirectoryError:
            self.add(NOT_A_FOLDER, PurePosixPath("."), folder=True)
            return
        except OSError as error:
            if error.errno in UNSEEN_ERRORS:
                raise _Unseen from None
            self.add(UNREADABLE, PurePosixPath("."), folder=True)
            return
        if self._ecryptfs_locked() or _fscrypt_locked(self.fd):
            raise _Unseen
        home = os.fstat(self.fd)
        if home.st_uid != self.uid:
            self.add(FOREIGN_OWNER, PurePosixPath("."), folder=True)
            return
        if os.fstatvfs(self.fd).f_flag & os.ST_RDONLY:
            self.add(READ_ONLY, PurePosixPath("."), folder=True)
            return
        try:
            self._places()
        except OSError as error:
            if error.errno in UNSEEN_ERRORS:
                raise _Unseen from None
            # Only the number: the error's own words would name the file.
            log.info("homes: %s: %s", self.user, errno.errorcode.get(error.errno or 0, "error"))
            self.add(UNREADABLE, PurePosixPath("."), folder=True)
            return
        if not self.found:
            need = self.size + SPARE
            self.room = (home.st_dev, need, _quota_left(self.root, self.fd, self.uid), _free(self.fd))

    def _expects_a_mount(self) -> bool:
        """A home that something mounts at the login (fstab with noauto, pam_mount, systemd-homed) and that is not
        mounted now."""
        if self.home.rstrip("/") in self.mounts:
            return False
        name = os.path.basename(self.home.rstrip("/"))
        base = self.root / os.path.dirname(self.home.rstrip("/")).lstrip("/")
        if any(os.path.lexists(base / f"{name}{suffix}") for suffix in (".home", ".homedir")):
            return True
        if self.home.rstrip("/") in _fstab(self.root):
            return True
        return _pam_mounts(self.root, self.user, self.home)

    def _ecryptfs_locked(self) -> bool:
        """ecryptfs: the folder under the mount holds a link `.ecryptfs` and the help to mount it by hand. Once the
        owner is logged in, the mount covers both."""
        if self.mounts.get(self.home.rstrip("/")) == "ecryptfs":
            return False
        return any(_lstat(self.fd, name) is not None for name in ECRYPTFS_MARKS)

    # --- the places ----------------------------------------------------------------------------------------------------

    def _places(self) -> None:
        for relative in TREES:
            self._removed(relative, tree=True)
        for relative in WRITTEN:
            self._removed(relative, tree=False, always=True)
        for relative in self._files():
            self._removed(relative, tree=False)
        self._saved_in()
        if not self.found:
            self._sizes()

    def _files(self) -> list[PurePosixPath]:
        files = list(FILES)
        if self.channels:
            files += [CHANNELS / name for name in self._names(CHANNELS) if name.endswith(".xml")]
        files += [AUTOSTART / name for name in self._names(AUTOSTART)
                  if name.endswith(".desktop") and self._starts_another(AUTOSTART / name)]
        return files

    def _removed(self, relative: PurePosixPath, *, tree: bool, always: bool = False) -> None:
        """A place that the runner removes or replaces: its folder can be written in, and nothing of it is locked.
        `always`: written also when it is not there yet."""
        try:
            place = self._walk(relative)
        except _Out as out:
            self.add(LINK_OUT, out.where)
            return
        if place is None:
            return
        try:
            if place.entry is None:
                if always:
                    self._check_folder(place, relative.parent)
                return
            self._check_folder(place, relative.parent)
            if _locked(place.folder, place.name, place.entry):
                self.add(LOCKED, relative, folder=stat.S_ISDIR(place.entry.st_mode))
                return
            if tree and stat.S_ISDIR(place.entry.st_mode):
                self._check_tree(place, relative)
        finally:
            os.close(place.folder)

    def _check_folder(self, place: _Place, relative: PurePosixPath) -> None:
        """The folder of a place, or the first one of its path that is there, when the runner has to make the rest."""
        for _ in range(place.missing):
            relative = relative.parent
        if not self._writable(place.folder_stat):
            self.add(NOT_WRITABLE, relative, folder=True)
        elif _locked_fd(place.folder, place.folder_stat):
            self.add(LOCKED, relative, folder=True)

    def _check_tree(self, place: _Place, relative: PurePosixPath) -> None:
        """Everything below a folder that is removed: each folder that holds something can be written in, nothing is
        locked. A finding names the place of the table, never what is in it."""
        try:
            top = _open_at(place.folder, place.name, directory=True)
        except OSError as error:
            if error.errno == errno.ELOOP:
                return  # replaced by a link meanwhile: removed as a link
            raise
        stack = [top]
        try:
            while stack:
                folder = stack.pop()
                try:
                    inside = os.fstat(folder)
                    entries = list(_entries(folder))
                    if entries and not self._writable(inside):
                        self.add(NOT_WRITABLE, relative, folder=True)
                        return
                    for name, entry in entries:
                        if _locked(folder, name, entry):
                            self.add(LOCKED, relative, folder=True)
                            return
                        if stat.S_ISDIR(entry.st_mode):
                            stack.append(_open_at(folder, name, directory=True))
                finally:
                    os.close(folder)
        finally:
            for folder in stack:
                os.close(folder)

    def _saved_in(self) -> None:
        """The folders of the copy: each one that is there a real folder of the account (convert._own_folder)."""
        try:
            place = self._walk(SAVED_IN, follow_last=False, real_folders=True)
        except _Out as out:
            self.add(NOT_A_REAL_FOLDER, out.where)
            return
        if place is None:
            return
        try:
            if place.entry is not None and not stat.S_ISDIR(place.entry.st_mode):
                self.add(NOT_A_REAL_FOLDER, SAVED_IN)
                return
            self._check_folder(place, SAVED_IN.parent)
            if place.entry is None:
                return
            inside = _open_at(place.folder, place.name, directory=True)
            try:
                own = os.fstat(inside)
                if not self._writable(own):
                    self.add(NOT_WRITABLE, SAVED_IN, folder=True)
                elif _locked_fd(inside, own):
                    self.add(LOCKED, SAVED_IN, folder=True)
            finally:
                os.close(inside)
        finally:
            os.close(place.folder)

    def _sizes(self) -> None:
        """What the copy takes: the trees, dconf's database twice (the dump and the file), every channel file, the
        files of the input method with Fcitx 5's folder."""
        places = (*TREES, TREES[0], CHANNELS, *WRITTEN[1:2], CONFIG / input_method.FCITX5,
                  *(AUTOSTART / name for name in self._names(AUTOSTART) if self._starts_another(AUTOSTART / name)))
        for relative in places:
            try:
                place = self._walk(relative)
            except _Out:
                continue
            if place is None:
                continue
            try:
                if place.entry is None:
                    continue
                if stat.S_ISREG(place.entry.st_mode):
                    self.size += _blocks(place.entry.st_size)
                elif stat.S_ISDIR(place.entry.st_mode):
                    self.size += self._tree_size(_open_at(place.folder, place.name, directory=True))
            finally:
                os.close(place.folder)

    def _tree_size(self, top: int) -> int:
        """The bytes of the files below an open folder, in blocks; the descriptor is closed."""
        size, stack = BLOCK, [top]
        try:
            while stack:
                folder = stack.pop()
                try:
                    for name, entry in _entries(folder):
                        if stat.S_ISREG(entry.st_mode):
                            size += _blocks(entry.st_size)
                        elif stat.S_ISDIR(entry.st_mode):
                            size += BLOCK
                            stack.append(_open_at(folder, name, directory=True))
                finally:
                    os.close(folder)
        finally:
            for folder in stack:
                os.close(folder)
        return size

    # --- reading ---------------------------------------------------------------------------------------------------

    def _walk(self, relative: PurePosixPath, *, follow_last: bool = True, real_folders: bool = False) -> _Place | None:
        """Go from the home to `relative`, one name at a time. A link is followed while it stays inside the home: the
        runner allows ~/.config to be a link to another folder of the home. `real_folders`: a link on the way is a
        finding of its own (_Out). None when a name on the way is not a folder: the runner fails there in its own way,
        which is not ours to judge."""
        todo = list(relative.parts)
        names: list[str] = []
        fds = [os.dup(self.fd)]
        links = 0
        # The link whose target is being followed: a `..` of it that leaves the home names the link.
        via: PurePosixPath | None = None
        try:
            while todo:
                name = todo.pop(0)
                if name in ("", "."):
                    continue
                if name == "..":
                    if not names:
                        raise _Out(via or PurePosixPath(name))
                    names.pop()
                    os.close(fds.pop())
                    continue
                entry = _lstat(fds[-1], name)
                if entry is None:
                    folder, folder_stat = fds[-1], os.fstat(fds[-1])
                    fds.pop()
                    return _Place(folder, folder_stat, name, None, len(todo))
                if stat.S_ISLNK(entry.st_mode) and (todo or follow_last):
                    where = via = PurePosixPath(*names, name)
                    if real_folders:
                        raise _Out(where)
                    links += 1
                    target = os.readlink(name, dir_fd=fds[-1])
                    if links > MAX_LINKS:
                        raise _Out(where)
                    if target.startswith("/"):
                        inside = self._inside(target)
                        if inside is None:
                            raise _Out(where)
                        for fd in fds[1:]:
                            os.close(fd)
                        del fds[1:]
                        names = []
                        todo = [*inside.parts, *todo]
                    else:
                        todo = [*PurePosixPath(target).parts, *todo]
                    continue
                if not todo:
                    folder, folder_stat = fds[-1], os.fstat(fds[-1])
                    fds.pop()
                    return _Place(folder, folder_stat, name, entry, 0)
                if not stat.S_ISDIR(entry.st_mode):
                    return None
                fds.append(_open_at(fds[-1], name, directory=True))
                names.append(name)
            return None
        finally:
            for fd in fds:
                os.close(fd)

    def _inside(self, target: str) -> PurePosixPath | None:
        """The part of an absolute link target below the home, or None when it leads out of it."""
        target = os.path.normpath(target)
        for home in {self.home.rstrip("/"), "/" + os.path.relpath(self.real, self.root)}:
            if target == home:
                return PurePosixPath(".")
            if target.startswith(home + "/"):
                return PurePosixPath(target[len(home) + 1:])
        return None

    def _names(self, relative: PurePosixPath) -> list[str]:
        """The names in a folder of the table, sorted; none when it is not there or leads out (the place itself is
        judged on its own)."""
        try:
            place = self._walk(relative)
        except _Out:
            return []
        if place is None:
            return []
        try:
            if place.entry is None or not stat.S_ISDIR(place.entry.st_mode):
                return []
            folder = _open_at(place.folder, place.name, directory=True)
        except OSError as error:
            if error.errno == errno.ELOOP:
                return []
            raise
        finally:
            os.close(place.folder)
        try:
            return sorted(name for name, _ in _entries(folder))
        finally:
            os.close(folder)

    def _starts_another(self, relative: PurePosixPath) -> bool:
        """input_method._starts_another on the lines of a login entry."""
        try:
            place = self._walk(relative, follow_last=False)
        except _Out:
            return False
        if place is None:
            return False
        try:
            if place.entry is None or not stat.S_ISREG(place.entry.st_mode) or place.entry.st_size > MAX_ENTRY:
                return False
            fd = _open_at(place.folder, place.name)
        finally:
            os.close(place.folder)
        try:
            data = os.read(fd, MAX_ENTRY)
        finally:
            os.close(fd)
        text = data.decode("utf-8", "surrogateescape")
        return input_method._starts_another([line for line in text.splitlines() if not line.lstrip().startswith("#")])

    def _writable(self, info: os.stat_result) -> bool:
        """Whether the account may make and remove names in this folder: os.access as the account would answer it,
        without ACLs."""
        if info.st_uid == self.uid:
            bits = stat.S_IWUSR | stat.S_IXUSR
        elif info.st_gid in self.groups:
            bits = stat.S_IWGRP | stat.S_IXGRP
        else:
            bits = stat.S_IWOTH | stat.S_IXOTH
        return info.st_mode & bits == bits


# --- the file system --------------------------------------------------------------------------------------------------


def _open(path: str, *, directory: bool = False, follow: bool = False) -> int:
    flags = OPEN | (os.O_DIRECTORY if directory else 0)
    if follow:
        flags &= ~os.O_NOFOLLOW
    try:
        return os.open(path, flags | NOATIME)
    except PermissionError:
        # O_NOATIME is for the owner and for root only; in the tests, a file of somebody else.
        return os.open(path, flags)


def _open_at(folder: int, name: str, *, directory: bool = False) -> int:
    flags = OPEN | (os.O_DIRECTORY if directory else 0)
    try:
        return os.open(name, flags | NOATIME, dir_fd=folder)
    except PermissionError:
        return os.open(name, flags, dir_fd=folder)


def _lstat(folder: int, name: str) -> os.stat_result | None:
    try:
        return os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _entries(folder: int) -> Iterator[tuple[str, os.stat_result]]:
    """The names in an open folder with what each one is; the folder is read through its own descriptor (O_NOATIME)."""
    with os.scandir(folder) as found:
        for entry in found:
            yield entry.name, entry.stat(follow_symlinks=False)


def _flags(fd: int) -> int:
    """The file's attributes (chattr); 0 where the file system has none."""
    try:
        return struct.unpack_from("i", fcntl.ioctl(fd, stamp.FS_IOC_GETFLAGS, bytes(8)))[0]
    except OSError:
        return 0


def _locked_fd(fd: int, info: os.stat_result) -> bool:
    return bool(_flags(fd) & stamp.LOCKED_FLAGS)


def _locked(folder: int, name: str, info: os.stat_result) -> bool:
    """stamp.locked, below a descriptor. Only a file or a folder has the flags, and only those are opened."""
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        return False
    try:
        fd = _open_at(folder, name, directory=stat.S_ISDIR(info.st_mode))
    except OSError:
        return False
    try:
        return _locked_fd(fd, info)
    finally:
        os.close(fd)


def _fscrypt_locked(fd: int) -> bool:
    """A home with fscrypt whose key is not given: its files cannot be opened (ENOKEY)."""
    try:
        fcntl.ioctl(fd, FS_IOC_GET_ENCRYPTION_POLICY, bytes(12))
    except OSError:
        return False
    for name, info in _entries(fd):
        if stat.S_ISREG(info.st_mode):
            try:
                os.close(_open_at(fd, name))
            except OSError as error:
                return error.errno == errno.ENOKEY
            return False
    return True


def _blocks(size: int) -> int:
    return -(-size // BLOCK) * BLOCK


def _free(fd: int) -> int:
    """Bytes free for the account (not those kept for root)."""
    state = os.fstatvfs(fd)
    return state.f_bavail * state.f_frsize


class _Dqblk(ctypes.Structure):
    _fields_ = [("bhardlimit", ctypes.c_uint64), ("bsoftlimit", ctypes.c_uint64), ("curspace", ctypes.c_uint64),
                ("ihardlimit", ctypes.c_uint64), ("isoftlimit", ctypes.c_uint64), ("curinodes", ctypes.c_uint64),
                ("btime", ctypes.c_uint64), ("itime", ctypes.c_uint64), ("valid", ctypes.c_uint32)]


Q_GETQUOTA, USRQUOTA = 0x800007, 0


def _quota_left(root: Path, fd: int, uid: int) -> int | None:
    """The bytes that the account may still write on the file system of its home; None without a quota there."""
    device = _device(root, os.fstat(fd).st_dev)
    if device is None:
        return None
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        block = _Dqblk()
        if libc.quotactl(ctypes.c_int((Q_GETQUOTA << 8) | USRQUOTA), device.encode(), ctypes.c_int(uid),
                         ctypes.byref(block)) != 0:
            return None
    except (AttributeError, OSError):
        return None
    limits = [limit for limit in (block.bsoftlimit, block.bhardlimit) if limit]
    if not limits:
        return None
    return max(0, min(limits) * 1024 - block.curspace)


def _device(root: Path, number: int) -> str | None:
    """The device that a file system is mounted from, by its number (mountinfo)."""
    wanted = f"{os.major(number)}:{os.minor(number)}"
    try:
        lines = (root / "proc/self/mountinfo").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if len(fields) > 2 and fields[2] == wanted and " - " in line:
            source = line.split(" - ", 1)[1].split()
            if len(source) > 1 and source[1].startswith("/dev/"):
                return source[1]
    return None


# --- what the computer says about the homes --------------------------------------------------------------------------


def _unescape(field: str) -> str:
    """The octal escapes of fstab and /proc/mounts (`\\040` for a space)."""
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), field)


def _mounts(root: Path) -> dict[str, str]:
    """Mount point -> type of file system, of what is mounted now."""
    try:
        lines = (root / "proc/self/mounts").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    return {_unescape(fields[1]).rstrip("/") or "/": fields[2] for fields in map(str.split, lines) if len(fields) > 2}


def _fstab(root: Path) -> set[str]:
    try:
        lines = (root / "etc/fstab").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return set()
    return {_unescape(fields[1]).rstrip("/") for fields in map(str.split, lines)
            if len(fields) > 1 and not fields[0].startswith("#")}


def _pam_mounts(root: Path, user: str, home: str) -> bool:
    """Whether pam_mount mounts this home at the login."""
    try:
        text = (root / PAM_MOUNT).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for volume in re.findall(r"<volume\b[^>]*>", text):
        values = dict(re.findall(r'(\w+)="([^"]*)"', volume))
        if values.get("user") in (user, "*") and values.get("mountpoint", "").rstrip("/") in (
                "~", home.rstrip("/"), "/home/%(USER)"):
            return True
    return False


def _groups(root: Path) -> dict[str, set[int]]:
    """user -> the groups it is a member of besides its own (/etc/group)."""
    found: dict[str, set[int]] = {}
    try:
        lines = (root / "etc/group").read_bytes().decode("utf-8", "surrogateescape").split("\n")
    except OSError:
        return found
    for line in lines:
        fields = line.split(":")
        if len(fields) < 4 or not fields[2].isdigit():
            continue
        for member in filter(None, fields[3].split(",")):
            found.setdefault(member, set()).add(int(fields[2]))
    return found
