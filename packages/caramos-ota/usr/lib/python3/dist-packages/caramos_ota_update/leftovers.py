"""The old files of CaramOS 1.x go at the handover, by the reviewed list and its conditions (design 4.5, step 4;
docs/caramos-1.7-packages/plan-phase-4b.md, Task 6).

caramos-settings-common ships two tables in /usr/share/caramos/adoption: leftovers.txt, the lists of
packages/caramos-desktop/data/leftovers/ joined, and known-checksums.tsv, every content that CaramOS 1.x is known to
have written. A path goes only when
- it is in leftovers.txt, and the condition of its block holds: a line "# when: <word>" holds for every path after it
  until the next one (WORDS). The files of a second desktop stay as long as its own settings package is not there;
- its content is in known-checksums.tsv: a file by the sha256 of what it holds, read from an open file descriptor that
  does not follow a link, a link by the sha256 of its target text. Being in the table is not enough: /etc/default/grub
  is there and must stay. One that was written to or replaced after it was read stays too;
- no package owns it, and no diversion leads to it. All owners are asked in one dpkg-query call before the first
  deletion; when dpkg cannot answer for every path, nothing is deleted (LeftoversError).

Links go first, then files, then the programs of "unnamed" (only when no file under /etc/xdg or /etc/systemd/system,
and no login entry of an account, names them any more), then folders, the deepest first and only when empty. Every
step is safe to repeat: after a cut the next run ends where an uncut one would have. A path that is kept is logged
with the reason; nothing of one path raises.

The module writes nothing in a home folder. It reads ~/.config/autostart of the accounts, without following a link.
"""

from __future__ import annotations

import errno
import hashlib
import os
import posixpath
import re
import stat
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

ADOPTION = "usr/share/caramos/adoption"
LIST_FILE = f"{ADOPTION}/leftovers.txt"
TABLE_FILE = f"{ADOPTION}/known-checksums.tsv"

COMMON = "caramos-settings-common"
BRANDING = "caramos-branding"
SETTINGS_CINNAMON = "caramos-settings-cinnamon"
SETTINGS_XFCE = "caramos-settings-xfce"
# The desktops, as dpkg knows them.
CINNAMON = "cinnamon"
XFCE = "xfce4-session"
PACKAGES = (COMMON, BRANDING, SETTINGS_CINNAMON, SETTINGS_XFCE, CINNAMON, XFCE)
# dpkg's ${db:Status-Status} of a package whose files are gone; any other state may still have them.
GONE = ("not-installed", "config-files")

# The words of "# when:", the same as in caramos-desktop's tools/maintscripts.py (CONDITIONS) and the README of its
# data/leftovers/. Every word also needs caramos-settings-common and caramos-branding configured: nothing takes the
# place of an old file before that.
ALWAYS, ON_CINNAMON, NO_CINNAMON, ON_XFCE, UNNAMED = "always", "cinnamon", "no-cinnamon", "xfce", "unnamed"
WORDS = (ALWAYS, ON_CINNAMON, NO_CINNAMON, ON_XFCE, UNNAMED)
BOOT_LIST = "20-boot"

# Where a program of "unnamed" may still be named: files under these folders (links followed, these are the system's),
# and every account's ~/.config/autostart (links not followed).
NAMING_FOLDERS = ("/etc/xdg", "/etc/systemd/system", "/etc/skel/.config/autostart")
# An encrypted home whose owner is not logged in shows these instead of its files (ecryptfs).
ENCRYPTED_MARKS = (".ecryptfs", ".Private")
UID_RANGE = (1000, 60000)

# Why a path stays. Some are written in full here, the others name a package or a file.
UNKNOWN_CONTENT = "its content is not one that CaramOS wrote (known-checksums.tsv)"
DIVERTED_HERE = "a diversion leads here: it holds a file of another package"
NOT_A_FILE = "listed as a file, and is not a file or a link"
NOT_A_FOLDER = "listed as a folder, and is not one"
NOT_EMPTY = "the folder is not empty"
OUTSIDE = "a folder on its way is a link or cannot be opened"
ACCOUNT_UNREADABLE = "the login entries of an account cannot be read without following a link"
CHANGED = "it changed while the old files were being removed"

PATH_RE = re.compile(r"(?:/[A-Za-z0-9@%+=:,._~-]+)+/?")
ENTRY_RE = re.compile(r"(?P<path>/\S*)  # *(?P<reason>\S.*)")
OWNER_RE = re.compile(r"(?P<owners>[^:\s][^\n]*?): (?P<path>/.*)")
DIVERSION_RE = re.compile(r"(?:diversion by \S+|local diversion) (?P<side>from|to): (?P<path>/.*)")
NOT_FOUND = "dpkg-query: no path found matching pattern "
NO_PACKAGE = "dpkg-query: no packages found matching "
LOST_FILE_LIST_RE = re.compile(r"files list file for package '(?P<package>[^']+)' missing")
DPKG_SECONDS = 300
OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


class LeftoversError(Exception):
    """dpkg cannot say who owns the files, or the shipped list cannot be read: nothing was deleted."""


@dataclass
class Result:
    removed: list[str] = field(default_factory=list)
    kept: list[tuple[str, str]] = field(default_factory=list)  # (path, why)
    # The lists (<NN>-<area>) of which a path went: after() rebuilds the initrd for 20-boot.
    lists: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class Entry:
    path: str  # without a slash at its end
    asked: str  # as listed: a folder ends with a slash
    word: str
    area: str

    @property
    def folder(self) -> bool:
        return self.asked.endswith("/")


class _Outside(Exception):
    """A folder on the way to a path is a link, or cannot be opened."""


# --- the shipped tables ------------------------------------------------------------------------------------------

def read_list(text: str) -> list[Entry]:
    """The entries of leftovers.txt, in their order. LeftoversError for anything but the shipped form."""

    entries: list[Entry] = []
    area = word = ""
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        if line.startswith("# list: "):
            area, word = line.removeprefix("# list: ").strip(), ""
            if re.fullmatch(r"[0-9]{2}-[a-z0-9-]+", area) is None:
                raise LeftoversError(f"leftovers.txt:{number}: {line!r} names no list")
            continue
        if line.startswith("# when: "):
            word = line.removeprefix("# when: ")
            if word not in WORDS:
                raise LeftoversError(f"leftovers.txt:{number}: {word!r} is no condition")
            continue
        if line.startswith("#"):
            continue
        match = ENTRY_RE.fullmatch(line)
        if match is None or PATH_RE.fullmatch(match["path"]) is None:
            raise LeftoversError(f"leftovers.txt:{number}: {line!r} is no path with a reason")
        asked = match["path"]
        path = asked.rstrip("/") or "/"
        if path == "/" or posixpath.normpath(path) != path or {".", ".."} & set(path.split("/")):
            raise LeftoversError(f"leftovers.txt:{number}: {asked!r} is no plain path")
        if not area or not word:
            raise LeftoversError(f"leftovers.txt:{number}: {asked} comes before its list or its condition")
        entries.append(Entry(path, asked, word, area))
    return entries


def read_table(text: str) -> dict[str, set[str]]:
    """Path -> the sha256 of the contents that CaramOS wrote there. LeftoversError for anything but the shipped form."""

    table: dict[str, set[str]] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2 or not parts[0].startswith("/") or re.fullmatch("[0-9a-f]{64}", parts[1]) is None:
            raise LeftoversError(f"known-checksums.tsv:{number}: {line!r} is no path with a sha256")
        table.setdefault(parts[0], set()).add(parts[1])
    return table


def _read(root: Path, name: str) -> str:
    try:
        return (root / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise LeftoversError(f"/{name} cannot be read: {error}") from error


# --- dpkg ----------------------------------------------------------------------------------------------------------

def _dpkg_query(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        done = subprocess.run(["dpkg-query", *arguments], env={**os.environ, "LC_ALL": "C"},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                              timeout=DPKG_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise LeftoversError(f"dpkg-query did not answer: {error}") from error
    if done.returncode not in (0, 1):
        raise LeftoversError(f"dpkg-query {arguments[0]} ended with {done.returncode}")
    lost = LOST_FILE_LIST_RE.search(done.stderr)
    if lost:
        raise LeftoversError(f"dpkg has lost the list of files of {lost['package']}")
    return done


def package_states(packages: tuple[str, ...] = PACKAGES) -> dict[str, str]:
    """package -> dpkg's ${db:Status-Status}; "not-installed" for a package dpkg does not know."""

    done = _dpkg_query(["-W", "-f=${Package}\\t${db:Status-Status}\\n", "--", *packages])
    states: dict[str, str] = {}
    for line in done.stdout.splitlines():
        name, _, state = line.partition("\t")
        if name in packages and state:
            # One line per architecture: installed on one is installed.
            states[name] = state if states.get(name) != "installed" else "installed"
    for line in done.stderr.splitlines():
        if line.startswith(NO_PACKAGE) and line.removeprefix(NO_PACKAGE) in packages:
            states.setdefault(line.removeprefix(NO_PACKAGE), "not-installed")
    missing = [package for package in packages if package not in states]
    if missing:
        raise LeftoversError(f"dpkg-query said nothing about {missing[0]}")
    return states


def owners(asked: list[str]) -> dict[str, str | None]:
    """path (without a slash at its end) -> why a package holds it, or None. One dpkg-query call for all; it counts
    only when it names every asked path, as an owner's line, in "no path found matching pattern" or in a diversion."""

    if not asked:
        return {}
    done = _dpkg_query(["-S", "--", *asked])
    answered: set[str] = set()
    owned: dict[str, str] = {}
    diverted_here: set[str] = set()
    for line in done.stdout.splitlines():
        diversion = DIVERSION_RE.fullmatch(line)
        if diversion:
            path = diversion["path"].rstrip("/")
            answered.add(path)
            if diversion["side"] == "to":
                diverted_here.add(path)
            continue
        owner = OWNER_RE.fullmatch(line)
        if owner:
            path = owner["path"].rstrip("/")
            answered.add(path)
            owned[path] = owner["owners"]
    for line in done.stderr.splitlines():
        if line.startswith(NOT_FOUND):
            answered.add(line.removeprefix(NOT_FOUND).rstrip("/"))
    found: dict[str, str | None] = {}
    for path in asked:
        key = path.rstrip("/")
        if key not in answered:
            raise LeftoversError(f"dpkg-query said nothing about {path}")
        found[key] = DIVERTED_HERE if key in diverted_here else (f"owned by {owned[key]}" if key in owned else None)
    return found


def waits(states: dict[str, str]) -> dict[str, str | None]:
    """word -> why its paths wait, or None when they may go."""

    def configured(package: str) -> bool:
        return states.get(package) == "installed"

    def gone(package: str) -> bool:
        return states.get(package, "not-installed") in GONE

    base = None
    for package in (COMMON, BRANDING):
        if not configured(package):
            base = f"{package} is not configured"
            break
    cinnamon = base or (None if configured(SETTINGS_CINNAMON) or gone(CINNAMON) else
                        f"Cinnamon is installed, and {SETTINGS_CINNAMON} is not configured")
    xfce = base or (None if configured(SETTINGS_XFCE) or gone(XFCE) else
                    f"Xfce is installed, and {SETTINGS_XFCE} is not configured")
    no_cinnamon = base or (None if gone(CINNAMON) else "Cinnamon is installed")
    return {ALWAYS: base, ON_CINNAMON: cinnamon, NO_CINNAMON: no_cinnamon, ON_XFCE: xfce, UNNAMED: base}


# --- the files, below the root and never through a link -----------------------------------------------------------

@contextmanager
def _parent(root_fd: int, path: str) -> Iterator[tuple[int | None, str]]:
    """An open folder of the path's parent, opened one name after the other without following a link, and the last
    name. (None, name) when a folder on the way is missing or is a file: the path is not there. _Outside when one is a
    link or cannot be opened."""

    names = path.strip("/").split("/")
    fd = os.dup(root_fd)
    try:
        for name in names[:-1]:
            try:
                following = os.open(name, FOLDER_FLAGS, dir_fd=fd)
            except FileNotFoundError:
                yield None, names[-1]
                return
            except OSError as error:
                try:
                    mode = os.lstat(name, dir_fd=fd).st_mode
                except OSError:
                    raise _Outside() from error
                if stat.S_ISLNK(mode) or stat.S_ISDIR(mode):
                    raise _Outside() from error
                yield None, names[-1]
                return
            os.close(fd)
            fd = following
        yield fd, names[-1]
    finally:
        os.close(fd)


def _lstat(root_fd: int, path: str) -> os.stat_result | None:
    with _parent(root_fd, path) as (fd, name):
        if fd is None:
            return None
        try:
            return os.lstat(name, dir_fd=fd)
        except FileNotFoundError:
            return None


@dataclass(frozen=True)
class _Seen:
    """What a path was when it was looked at."""

    kind: int  # stat.S_IFMT of its mode
    # Another file, or the same one written to, has another of these. None for a folder: it changes as it is emptied.
    identity: tuple[int, ...] | None

    @classmethod
    def of(cls, there: os.stat_result) -> _Seen:
        kind = stat.S_IFMT(there.st_mode)
        if kind == stat.S_IFDIR:
            return cls(kind, None)
        return cls(kind, (there.st_dev, there.st_ino, there.st_size, there.st_mtime_ns, there.st_ctime_ns))


def _checksum(root_fd: int, path: str) -> tuple[str, _Seen] | None:
    """The sha256 of a link's target text or a regular file's content, and what it was just before that was read; None
    for anything else."""

    with _parent(root_fd, path) as (fd, name):
        if fd is None:
            return None
        there = os.lstat(name, dir_fd=fd)
        if stat.S_ISLNK(there.st_mode):
            return hashlib.sha256(os.fsencode(os.readlink(name, dir_fd=fd))).hexdigest(), _Seen.of(there)
        if not stat.S_ISREG(there.st_mode):
            return None  # never opened: opening a device can do something
        file = os.open(name, OPEN_FLAGS, dir_fd=fd)
        try:
            there = os.fstat(file)
            if not stat.S_ISREG(there.st_mode):
                return None
            digest = hashlib.sha256()
            while chunk := os.read(file, 1 << 20):
                digest.update(chunk)
            return digest.hexdigest(), _Seen.of(there)
        finally:
            os.close(file)


def _delete(root_fd: int, path: str, seen: _Seen) -> None:
    """Unlink a file or a link, or remove an empty folder. ValueError when it is no longer what was looked at: between
    the checksum and this moment a person or a program can have written to it, or put another one in its place."""

    with _parent(root_fd, path) as (fd, name):
        if fd is None:
            raise FileNotFoundError(errno.ENOENT, "gone", path)
        if _Seen.of(os.lstat(name, dir_fd=fd)) != seen:
            raise ValueError(CHANGED)
        if seen.kind == stat.S_IFDIR:
            os.rmdir(name, dir_fd=fd)
        else:
            os.unlink(name, dir_fd=fd)


# --- who still names a program -------------------------------------------------------------------------------------

def _texts_of_the_system(root: Path) -> Iterator[tuple[str, bytes | None]]:
    """(path, content) of every file under NAMING_FOLDERS; content None when it cannot be read."""

    for top in NAMING_FOLDERS:
        start = root / top.lstrip("/")
        seen: set[tuple[int, int]] = set()
        errors: list[OSError] = []
        for folder, folders, files in os.walk(start, followlinks=True, onerror=errors.append):
            try:
                here = os.stat(folder)
            except OSError:
                continue
            if (here.st_dev, here.st_ino) in seen:
                folders[:] = []
                continue
            seen.add((here.st_dev, here.st_ino))
            for name in files:
                full = os.path.join(folder, name)
                shown = "/" + os.path.relpath(full, root)
                try:
                    if not stat.S_ISREG(os.stat(full).st_mode):
                        continue  # never opened: opening a device can do something
                    file = os.open(full, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                except FileNotFoundError:
                    continue  # a link that leads nowhere
                except OSError:
                    yield shown, None
                    continue
                try:
                    if stat.S_ISREG(os.fstat(file).st_mode):
                        yield shown, _read_all(file)
                except OSError:
                    yield shown, None
                finally:
                    os.close(file)
        for error in errors:
            if not isinstance(error, FileNotFoundError):
                yield "/" + os.path.relpath(error.filename or str(start), root), None


def _read_all(file: int) -> bytes:
    chunks = []
    while chunk := os.read(file, 1 << 20):
        chunks.append(chunk)
    return b"".join(chunks)


def _homes(root: Path) -> list[Path]:
    """The homes of the accounts: those of /etc/passwd in the range of /etc/login.defs, and every folder in /home
    (an account of a directory server is not in /etc/passwd). A home on the network that is not mounted now looks like
    one without login entries: this step also runs at a start without network."""

    low, high = UID_RANGE
    try:
        for line in (root / "etc/login.defs").read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] in ("UID_MIN", "UID_MAX") and parts[1].isdigit():
                low, high = (int(parts[1]), high) if parts[0] == "UID_MIN" else (low, int(parts[1]))
    except OSError:
        pass
    homes: dict[Path, None] = {}
    try:
        passwd = (root / "etc/passwd").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        passwd = []
    for line in passwd:
        parts = line.split(":")
        if len(parts) >= 7 and parts[2].isdigit() and low <= int(parts[2]) <= high and parts[5].startswith("/"):
            homes[root / parts[5].lstrip("/")] = None
    try:
        for entry in os.scandir(root / "home"):
            if entry.is_dir(follow_symlinks=False):
                homes[Path(entry.path)] = None
    except OSError:
        pass
    return list(homes)


def _login_entries(home: Path) -> Iterator[bytes | None]:
    """The content of each regular file in ~/.config/autostart, opened without following a link; None once when the
    folder cannot be read that way. A link in the folder is passed over."""

    try:
        home_fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except FileNotFoundError:
        return
    except OSError:
        yield None
        return
    fds = [home_fd]
    try:
        fd = home_fd
        for name in (".config", "autostart"):
            try:
                fd = os.open(name, FOLDER_FLAGS, dir_fd=fd)
            except FileNotFoundError:
                if name == ".config" and any(_exists(home_fd, mark) for mark in ENCRYPTED_MARKS):
                    yield None
                return
            except OSError:
                mode = _mode(fd, name)
                if not mode or stat.S_ISLNK(mode) or stat.S_ISDIR(mode):
                    yield None  # a link, or a folder that cannot be opened; a plain file holds no entries
                return
            fds.append(fd)
        for name in os.listdir(fd):
            try:
                file = os.open(name, OPEN_FLAGS, dir_fd=fd)
            except OSError as error:
                if error.errno != errno.ELOOP and not stat.S_ISLNK(_mode(fd, name)):
                    yield None
                continue
            try:
                if stat.S_ISREG(os.fstat(file).st_mode):
                    yield _read_all(file)
            except OSError:
                yield None
            finally:
                os.close(file)
    except OSError:
        yield None
    finally:
        for fd in fds:
            os.close(fd)


def _exists(fd: int, name: str) -> bool:
    try:
        os.lstat(name, dir_fd=fd)
        return True
    except OSError:
        return False


def _mode(fd: int, name: str) -> int:
    try:
        return os.lstat(name, dir_fd=fd).st_mode
    except OSError:
        return 0


def named(root: Path, programs: list[str]) -> dict[str, str | None]:
    """program -> why it is still needed (the first file that names it, or an account that cannot be read), or None."""

    found: dict[str, str | None] = {program: None for program in programs}
    needles = {program: os.fsencode(program) for program in programs}

    def note(why: str, content: bytes | None) -> None:
        for program, needle in needles.items():
            if found[program] is None and (content is None or needle in content):
                found[program] = why

    for path, content in _texts_of_the_system(root):
        note(f"named in {path}" if content is not None else f"{path} cannot be read", content)
    for home in _homes(root):
        for content in _login_entries(home):
            note("named in the login entries of an account" if content is not None else ACCOUNT_UNREADABLE, content)
    return found


# --- the whole -----------------------------------------------------------------------------------------------------

def remove(root: Path = Path("/"), *, log: Callable[[str], None]) -> Result:
    """Delete the old files that the conditions allow. Raises LeftoversError, before anything is deleted, when the
    shipped list cannot be read or dpkg cannot say who owns the files; never for one path."""

    entries = read_list(_read(root, LIST_FILE))
    table = read_table(_read(root, TABLE_FILE))
    waiting = waits(package_states())
    result = Result()
    waited: dict[str, int] = {}

    def keep(path: str, why: str) -> None:
        result.kept.append((path, why))
        log(f"leftovers: kept {path}: {why}")

    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        present: list[tuple[Entry, os.stat_result]] = []
        for entry in entries:
            try:
                there = _lstat(root_fd, entry.path)
            except _Outside:
                keep(entry.path, OUTSIDE)
                continue
            except OSError as error:
                keep(entry.path, f"cannot be looked at: {error.strerror or error}")
                continue
            if there is None:
                continue
            why = waiting[entry.word]
            if why is not None:
                result.kept.append((entry.path, f"waits: {why}"))
                waited[why] = waited.get(why, 0) + 1
                continue
            present.append((entry, there))
        for why, count in waited.items():
            log(f"leftovers: {count} old files stay for now: {why}")

        holders = owners([entry.asked for entry, _ in present])

        # What may go, by kind; the paths of a link's target that will go.
        plan: dict[str, tuple[Entry, _Seen]] = {}
        for entry, there in present:
            holder = holders[entry.path]
            if holder is not None:
                keep(entry.path, holder)
            elif entry.folder:
                if stat.S_ISDIR(there.st_mode):
                    plan[entry.path] = (entry, _Seen.of(there))
                else:
                    keep(entry.path, NOT_A_FOLDER)
            else:
                try:
                    content = _checksum(root_fd, entry.path)
                except _Outside:
                    keep(entry.path, OUTSIDE)
                    continue
                except OSError as error:
                    keep(entry.path, f"cannot be read: {error.strerror or error}")
                    continue
                if content is None:
                    keep(entry.path, NOT_A_FILE)
                elif content[0] not in table.get(entry.path, ()):
                    keep(entry.path, UNKNOWN_CONTENT)
                else:
                    plan[entry.path] = (entry, content[1])

        # A link goes only when what it leads to goes too, or is not there: next to a file that stays it still has to
        # lead there.
        listed = {entry.path for entry in entries}
        for path, (_, seen) in list(plan.items()):
            if seen.kind != stat.S_IFLNK:
                continue
            try:
                with _parent(root_fd, path) as (fd, name):
                    text = os.readlink(name, dir_fd=fd) if fd is not None else ""
            except (OSError, _Outside):
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), text))
            if target in listed and target not in plan:
                try:
                    absent = _lstat(root_fd, target) is None
                except (OSError, _Outside):
                    absent = False
                if not absent:
                    del plan[path]
                    keep(path, f"it leads to {target}, which stays")

        def go(entry: Entry, seen: _Seen) -> None:
            try:
                _delete(root_fd, entry.path, seen)
            except FileNotFoundError:
                return
            except _Outside:
                keep(entry.path, OUTSIDE)
                return
            except ValueError:
                keep(entry.path, CHANGED)
                return
            except OSError as error:
                keep(entry.path, NOT_EMPTY if error.errno in (errno.ENOTEMPTY, errno.EEXIST)
                     else f"cannot be removed: {error.strerror or error}")
                return
            result.removed.append(entry.path)
            result.lists.add(entry.area)
            log(f"leftovers: removed {entry.path}")

        planned = list(plan.values())
        for entry, seen in planned:
            if seen.kind == stat.S_IFLNK and entry.word != UNNAMED:
                go(entry, seen)
        for entry, seen in planned:
            if seen.kind == stat.S_IFREG and entry.word != UNNAMED:
                go(entry, seen)
        programs = [(entry, seen) for entry, seen in planned if seen.kind != stat.S_IFDIR and entry.word == UNNAMED]
        if programs:
            needed = named(root, [entry.path for entry, _ in programs])
            for entry, seen in programs:
                if needed[entry.path] is not None:
                    keep(entry.path, needed[entry.path])
                else:
                    go(entry, seen)
        folders = [(entry, seen) for entry, seen in planned if seen.kind == stat.S_IFDIR]
        for entry, seen in sorted(folders, key=lambda item: item[0].path.count("/"), reverse=True):
            go(entry, seen)
    finally:
        os.close(root_fd)
    return result


# What caramos-branding writes once it has built the initrd with the boot files that are there now (its 20-boot.postinst).
BOOT_FILES = "var/lib/caramos/boot-files"
CHOSEN_BOOT_SCREEN = "usr/share/plymouth/themes/default.plymouth"
# Plymouth puts the folder of the chosen boot screen into the initrd, no other. The old pictures lie in this one.
OLD_BOOT_SCREEN = "usr/share/plymouth/themes/caramos"


def _initrd_is_new(root: Path) -> bool:
    """caramos-branding built the initrd in this handover, and with a boot screen that never held the old pictures:
    building it again, some ten seconds before the login screen, would give the same one."""

    try:
        chosen = (root / CHOSEN_BOOT_SCREEN).resolve(strict=True)
        return (root / BOOT_FILES).is_file() and (root / OLD_BOOT_SCREEN).resolve() not in chosen.parents
    except (OSError, RuntimeError):
        return False


def after(result: Result, *, context, root: Path = Path("/")) -> None:
    """The system reads what is left: schemas, units and, when a picture of the boot screen went that the initrd may
    hold, the initrd. A command that fails is one line of the log (design 4.5: a boot command that fails is not a failed
    handover)."""

    commands = [["glib-compile-schemas", "/usr/share/glib-2.0/schemas"], ["systemctl", "daemon-reload"]]
    if BOOT_LIST in result.lists and not _initrd_is_new(root):
        commands.append(["update-initramfs", "-u"])
    for command in commands:
        try:
            done = context.run_command(command, allow_fail=True)
        except (OSError, subprocess.SubprocessError, RuntimeError) as error:
            context.log(f"leftovers: {' '.join(command)} did not run ({error}); the step goes on")
            continue
        if done is not None and done.returncode != 0:
            detail = (done.stderr or "").strip().splitlines()[-1:] or [""]
            context.log(f"leftovers: {' '.join(command)} ended with {done.returncode} {detail[0]}".rstrip()
                        + "; the step goes on")
