"""The way back itself: puts the copy of the system from before the upgrade in the place of what is there now.

This file lies beside the copy and needs nothing but Python. way-back.sh runs it before the system of the computer starts,
or on another one (a live USB), with the Python, the rsync and the other programs of the copy. A system that is replaced
while it runs would stand there with the libraries of one release and the programs of the other when the power goes, and
start no more. So nothing of the computer's own is used, and every step can be done again: after a cut the next start is
here again and goes on.

    aside      what the way back would lose is put aside: /etc as it is now, and the data of services. Until /etc is there
               and way.json says "restoring", nothing of the computer has changed
    files      rsync makes every drive of the system what the copy is. wayback.py wrote down what is not touched
    accounts   the people, their passwords, their networks and their drives are those of now
    loader     what starts the computer fits to its files on /boot

Exit codes: 0 done, 3 there is no whole copy and nothing was changed, 4 the disk has no room and nothing was changed, 1 it did not
come to its end.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

# Both below the root of the computer.
FOLDER = Path("var/lib/caramos-upgrade/before-2.0")
BOOT = Path("boot/caramos-before")
MARK, FLAG, ASIDE, KEPT = "way.json", "go", "after", "after-2.0"
# What the page of the next login says (endings.py, reminder.py).
TOLD = Path("var/lib/caramos/upgraded.json")
SCHEMA = 1
MADE, RESTORING, RESTORED = "made", "restoring", "restored"
# Times in nanoseconds: two files with the same size and the same second are not always the same.
RSYNC = ("rsync", "-aHAXS", "--numeric-ids", "--one-file-system", "--modify-window=-1")
# On the way back every file is written anew. What two releases built at the same date can have the same size and time and differ
# all the same. And after a power cut a file can have its size and its time while nothing of it is on the disk yet: there were
# 2308 of them on the first computer that went back.
ANEW = (*RSYNC, "--ignore-times")
# A partition of UEFI knows no owners and no rights, and only every second second: two loaders can look the same. It is small,
# so the sums are compared.
RSYNC_VFAT = ("rsync", "-rt", "--checksum", "--one-file-system", "--modify-window=2")
# A file that went away while rsync ran is no fault. For one that goes in the very moment it is opened rsync has another code.
VANISHED, PARTIAL = 24, 23
GONE = re.compile(r"file has vanished: |.*No such file or directory \(2\)$|rsync error: |rsync warning: ")
FIRST_UID, LAST_UID = 1000, 59999
ACCOUNTS = ("passwd", "shadow", "group", "gshadow", "subuid", "subgid")
# Networks that somebody has added are of no use to anybody when they are gone, least of all on the way to help.
NETWORKS = ("etc/NetworkManager/system-connections/*", "etc/netplan/90-NM-*.yaml")
# What programs have written into /var/lib since the upgrade is put aside. In these two is nobody's work, and they are large.
NO_DATA = ("dpkg", "apt")
# The right of a program for one thing that else only root may do (ping).
CAPABILITY = "security.capability"
# Room that has to stay beside the old data and the new, when they are large.
SPARE = 256 * 2**20
NO_ROOM = re.compile(r"No space left on device|Disk quota exceeded")
# The folders at the top that packages have files in, and what base-files and Debian's rules put right into two of them.
TOP = ("bin", "boot", "etc", "lib", "lib32", "lib64", "libx32", "opt", "sbin", "usr", "var")
KNOWN = {
    "usr": ("bin", "games", "include", "lib", "lib32", "lib64", "libexec", "libx32", "local", "sbin", "share", "src"),
    "var": ("backups", "cache", "crash", "games", "lib", "local", "lock", "log", "mail", "opt", "run", "snap", "spool", "tmp", "www"),
}
GRUB_MENU, ENTRY = "boot/grub/grub.cfg", "caramos-before"
# caramos-ota's /etc/X11/Xsession.d/97caramos-look-refresh compares these two, the second one in each home.
LOOK_MARK, LOOK_MADE = Path("var/lib/caramos-ota/look-sources-changed"), Path(".local/share/caramos/look/refreshed")
# What would make the computer that is back begin with the upgrade once more.
UPGRADE = ("var/lib/caramos/upgrading", "var/lib/caramos/.upgrading.new", "system-update", "etc/system-update")
EFI, EFI_MOUNT = "x86_64-efi", "/boot/efi"
BIOS = "i386-pc"
SBAT = "SbatLevelRT-605dab50-e046-4300-abb6-3dd810dd8b23"
SECURE = "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
NOTE = """\
Máy này đã lên CaramOS 2 rồi quay về CaramOS 1.7 lúc {time}.
Trong thư mục này là những gì chỉ có ở CaramOS 2 và không được đưa về:
- etc: cài đặt hệ thống lúc đang dùng CaramOS 2, ví dụ máy in thêm sau khi nâng (etc/cups).
- var/lib: dữ liệu lúc đó của các phần mềm, ví dụ cơ sở dữ liệu MySQL, PostgreSQL, và của những phần mềm cài thêm sau khi nâng.
Thư mục này tự mất sau 30 ngày.

This computer was upgraded to CaramOS 2 and went back to CaramOS 1.7 at {time}.
In this folder is what only CaramOS 2 had, and what did not come back:
- etc: the system settings of that time, such as printers that were added after the upgrade (etc/cups).
- var/lib: the data that programs had then, such as databases (MySQL, PostgreSQL), and that of programs installed after the upgrade.
The folder goes by itself after 30 days.
"""
WORDS = {
    "aside": "Đang cất những gì mới có từ khi nâng / Putting aside what is new",
    "files": "Đang đưa hệ thống về như cũ / Bringing the system back",
    "accounts": "Đang giữ lại tài khoản, mật khẩu, mạng và ổ đĩa / Keeping accounts, passwords, networks and drives",
    "loader": "Đang ghi lại phần khởi động / Writing what starts the computer",
}

Tell = Callable[[str, int], None]


class Failed(RuntimeError):
    """`untouched`: the computer is as it was. `room`: because the disk is full."""

    def __init__(self, message: str, untouched: bool = False, room: bool = False) -> None:
        super().__init__(message)
        self.untouched, self.room = untouched, room


def _point(name: str, target: Path) -> None:
    """caramos_convert.cut, which is not here: where a test cuts the power. On a computer the target is /mnt."""
    if os.environ.get("CARAMOS_WAY_BACK_CUT") == name and target != Path("/mnt"):
        os.kill(os.getpid(), signal.SIGKILL)


# -- shared with wayback.py ----------------------------------------------------------------------------------------------
def copy(command: Sequence[str], bar: Callable[[int], None] = lambda _: None) -> tuple[int, str]:
    """Run rsync. `bar` gets the percent; an exception from it ends rsync. The answer is its status and its last words."""
    command = ["setpriv", "--pdeathsig", "KILL", *command, "--info=progress2", "--no-inc-recursive", "--outbuf=N"]
    with open(os.memfd_create("err"), "w+", encoding="utf-8", errors="replace") as err:
        process = subprocess.Popen(command, env={**os.environ, "LC_ALL": "C.UTF-8"}, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=err)
        try:
            rest = b""
            while said := process.stdout.read1(4096):
                *lines, rest = re.split(rb"[\r\n]", rest + said)
                for line in lines:
                    if match := re.search(rb"\s(\d+)%", line):
                        bar(int(match[1]))
        except BaseException:
            process.kill()
            raise
        finally:
            code = process.wait()
            process.stdout.close()
        err.seek(0)
        words = [line for line in err.read().splitlines() if line.strip()]
    return (0 if only_gone(code, words) else code), "\n".join(words[-10:])


def only_gone(code: int, words: Sequence[str]) -> bool:
    """Whether rsync has nothing to say but that files went away before it came to them."""
    return code == VANISHED or (code == PARTIAL and bool(words) and all(map(GONE.match, words)))


def filters(rules: Sequence[str]) -> list[str]:
    return [f"--filter={rule}" for rule in rules]


def count(folder: Path) -> int:
    """How many files, folders and links are below it."""
    found, todo = 0, [os.fspath(folder)]
    while todo:
        with os.scandir(todo.pop()) as entries:
            for entry in entries:
                found += 1
                if entry.is_dir(follow_symlinks=False):
                    todo.append(entry.path)
    return found


def digest(path: Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def sbat(sys_folder: Path) -> str:
    """The oldest loaders that Secure Boot still takes on this computer: a new shim raises it, and then an old one is refused."""
    return _variable(sys_folder, SBAT)


def _variable(sys_folder: Path, name: str) -> str:
    try:
        return (sys_folder / "firmware/efi/efivars" / name).read_bytes()[4:].hex()
    except OSError:
        return ""


def packaged(target: Path) -> list[str]:
    """What belongs to packages in the two places of the person's own programs: what is right in /opt, and the files in
    /usr/local. The rest there somebody has put there by hand."""
    found = set()
    for path in (target / "var/lib/dpkg/info").glob("*.list"):
        with contextlib.suppress(OSError):
            for line in path.read_text(encoding="utf-8", errors="surrogateescape").splitlines():
                if line.startswith("/opt/"):
                    found.add("/".join(line.split("/")[:3]))
                elif line.startswith("/usr/local/") and not (target / line[1:]).is_dir():
                    found.add(line)
    return sorted(found)


def own(target: Path) -> list[str]:
    """Folders of people in the middle of the system's: homes of accounts, what fstab shows somewhere else with `bind`, what a
    link at the top leads to (/home -> /var/home), and what is right in /var or /usr and of no package."""
    found = []
    with contextlib.suppress(OSError):
        table = _table(target / "etc/passwd")
        people = _people(table)
        found += [line[5] for line in table if line[0] in people and len(line) > 5]
    found += [_unescape(words[0]) for words in _fstab(target / "etc/fstab") if {"bind", "rbind"} & set(words[3].split(","))]
    with contextlib.suppress(OSError):
        found += [f"/{path.name}" for path in target.iterdir()
                  if path.is_symlink() and path.name not in TOP and not path.name.startswith(("vmlinuz", "initrd.img"))]
    for place, known in KNOWN.items():
        with contextlib.suppress(OSError):
            found += [f"/{place}/{path.name}" for path in (target / place).iterdir()
                      if path.name not in (*known, "lost+found") and path.is_dir() and not path.is_symlink()]
    names = {_real(target, name) for name in found if name.startswith("/")}
    names = {name for name in names if name.count("/") > 1 and name.split("/")[1] in TOP}
    for path in (target / "var/lib/dpkg/info").glob("*.list"):
        with contextlib.suppress(OSError):
            names.difference_update(path.read_text(encoding="utf-8", errors="surrogateescape").splitlines())
    return sorted(names)


def _real(target: Path, name: str) -> str:
    """Where this leads to on the computer below `target`: its links are not those of the system that looks."""
    here, todo, links = Path("/"), [part for part in name.split("/") if part], 0
    while todo:
        part = todo.pop(0)
        if part == "..":
            here = here.parent
        elif part != ".":
            path = target / here.relative_to("/") / part
            if path.is_symlink() and links < 40:
                links += 1
                to = os.readlink(path)
                here = Path("/") if to.startswith("/") else here
                todo[:0] = [one for one in to.split("/") if one]
            else:
                here /= part
    return str(here)


def _fstab(path: Path) -> list[list[str]]:
    """The lines that mount something, in their words."""
    try:
        lines = path.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
    except OSError:
        return []
    # The options can be missing.
    return [words if len(words) > 3 else [*words, "defaults"] for words in map(str.split, lines)
            if len(words) > 2 and not words[0].startswith("#")]


def _unescape(name: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), name)


def plain(name: str) -> str:
    """For a filter of rsync, which takes a backslash for one only where there is a sign of a pattern."""
    return re.sub(r"([*?\[\\])", r"\\\1", name) if re.search(r"[*?\[]", name) else name


def replace(path: Path, text: str, mode: int = 0o600) -> None:
    """The whole file or the old one, on the disk."""
    new = path.with_name(f".{path.name}.new")
    new.unlink(missing_ok=True)
    with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8", errors="surrogateescape") as file:
        file.write(text)
        os.fchmod(file.fileno(), mode)
        file.flush()
        os.fsync(file.fileno())
    os.replace(new, path)
    sync_folder(path.parent)


def sync_folder(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


# -- the way back --------------------------------------------------------------------------------------------------------
class WayBack:
    """`target` is the computer. `source` is the root of the copy, when it is not beside this file (Timeshift's). `bare`:
    the target has no /dev, /proc and /sys of its own yet."""

    def __init__(self, target: Path, source: Path | None = None, *, sys_folder: Path = Path("/sys"), bare: bool = False,
                 tell: Tell = lambda *_: None) -> None:
        self.target, self.folder = target, target / FOLDER
        self.sys, self.bare, self.tell = sys_folder, bare, tell
        self.notes: list[str] = []
        try:
            self.way = json.loads((self.folder / MARK).read_text(encoding="utf-8"))
            self.drives = self.way["drives"]
            known = self.way["schema"] == SCHEMA and self.way["state"] in (MADE, RESTORING, RESTORED) and self.drives[0]["mount"] == "/"
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            raise Failed(f"no whole copy: {error}", untouched=True) from error
        if not known:
            raise Failed("no whole copy", untouched=True)
        self.source = source or self.folder / self.drives[0]["folder"]

    def run(self) -> None:
        if self.way["state"] == RESTORED:
            # The power went right before the flag did.
            return self._done()
        if self.way["state"] == MADE:
            self._whole()
            # From here on every start comes here, also when this one began at the menu.
            self._flag()
            self.tell("aside", 0)
            try:
                self.way["own"] = own(self.target)
                self._aside()
                self._mark(RESTORING)
            except (OSError, Failed) as error:
                with contextlib.suppress(OSError):
                    _remove(self.folder / f"{ASIDE}.new")
                room = NO_ROOM.search(str(error)) is not None or getattr(error, "room", False)
                raise Failed(str(error), untouched=True, room=room) from error
        # way-back.sh reads it when it cannot even open the drive with way.json: the computer is neither release now.
        self._flag(f"{RESTORING}\n")
        self._moves()
        self._files()
        self._capabilities()
        self.tell("accounts", 0)
        _point("accounts", self.target)
        self._accounts()
        self._networks()
        self._mounts()
        self._looks()
        for name in UPGRADE:
            (self.target / name).unlink(missing_ok=True)
        self.tell("loader", 0)
        _point("loader", self.target)
        self._loader()
        os.sync()
        _point("done", self.target)
        self._done()

    def _whole(self) -> None:
        for drive in self.drives:
            here = self._from(drive)
            if not here.is_dir() or ("entries" in drive and count(here) != drive["entries"]):
                raise Failed(f"the copy of {drive['mount']} is not whole", untouched=True)
        if not os.path.lexists(self.source / "etc/fstab"):
            raise Failed("the copy has no system", untouched=True)

    def _from(self, drive: dict) -> Path:
        return self.source if drive["mount"] == "/" else self.folder / drive["folder"]

    def _old(self, name: str) -> Path:
        """This file or folder of the computer in the copy, which has a folder for each drive."""
        drive = max((drive for drive in self.drives if f"/{name}/".startswith(f"{drive['mount'].rstrip('/')}/")),
                    key=lambda drive: len(drive["mount"]))
        return self._from(drive) / f"/{name}".removeprefix(drive["mount"].rstrip("/")).lstrip("/")

    def _flag(self, text: str = "") -> None:
        flag = self.target / BOOT / FLAG
        if flag.parent.is_dir() and (not flag.exists() or (text and flag.read_text(errors="replace") != text)):
            replace(flag, text)

    def _mark(self, state: str) -> None:
        self.way["state"] = state
        replace(self.folder / MARK, json.dumps(self.way, indent=1))

    def _aside(self) -> None:
        """Nothing of the computer changes in here, and it is all done once more after a cut."""
        needs = sum(_size(self._old(name) if self._can_move(name) else self.target / name) for name in self._services())
        needs += min(needs, SPARE)
        if needs and _free(self.folder) < needs:
            raise Failed(f"the data in /var/lib needs {needs // 10**6} MB", room=True)
        new = self.folder / f"{ASIDE}.new"
        new.mkdir(exist_ok=True)
        code, words = copy([*ANEW, "--delete", f"{self.target}/etc/", f"{new}/etc/"])
        if code:
            raise Failed(f"/etc could not be put aside: {words}")
        os.sync()
        _point("aside", self.target)
        _remove(self.folder / ASIDE)
        new.rename(self.folder / ASIDE)
        sync_folder(self.folder)
        _point("aside-mark", self.target)

    def _moves(self) -> None:
        """Data that the old system cannot read, or does not know, and programs that no list of the old one has. Once: later the
        same names are those of the copy."""
        if self.way.get("moved"):
            return
        aside = self.folder / ASIDE
        for name in self._services():
            data, kept = self.target / name, aside / name
            if os.path.lexists(kept):
                continue
            kept.parent.mkdir(parents=True, exist_ok=True)
            if self._can_move(name):
                data.rename(kept)
                continue
            half = kept.with_name(f".{kept.name}.new")
            code, words = copy([*ANEW, "--no-one-file-system", "--delete", f"{data}/", f"{half}/"])
            if code:
                raise Failed(f"/{name} could not be put aside: {words}")
            os.sync()
            half.rename(kept)
        # A program of a package that came after the upgrade. What somebody has put there by hand stays.
        for name in packaged(self.target):
            if name not in self.way.get("packaged", []):
                _remove(self.target / name[1:])
        os.sync()
        _point("moved", self.target)
        self.way["moved"] = True
        self._mark(RESTORING)

    def _left_out(self) -> list[str]:
        """What the person has told Timeshift to leave out. Nothing of it would come back, so it stays as it is."""
        try:
            lines = (self.folder / "exclude.list").read_text(encoding="utf-8", errors="surrogateescape").splitlines()
        except OSError:
            return []
        names = [re.sub(r"(/\*+)?/?$", "", line.removeprefix("- ").strip()) for line in lines] if self.way["source"] else []
        return [name for name in names if name.startswith("/")]

    def _services(self) -> list[str]:
        """The folders in /var/lib. The old system would write over what somebody has worked on with these programs, or delete it."""
        rules = {rule for drive in self.drives if drive["mount"] in ("/", "/var") for rule in drive["rules"]}
        mounts, left_out, found = {drive["mount"] for drive in self.drives}, self._left_out(), []
        for path in sorted((self.target / "var/lib").iterdir()):
            name = f"var/lib/{path.name}"
            # Also when only something in it stays, such as the images of virtual machines.
            stays = any(rule.startswith((f"- /{name}/", f"- /{name.removeprefix('var/')}/")) for rule in rules)
            inside = any(f"{one}/".startswith(f"/{name}/") for one in self.way.get("own", []))
            whole = any(f"/{name}/".startswith(f"{one}/") for one in left_out)
            if (path.name not in NO_DATA and path.is_dir() and not path.is_symlink() and not stays and not inside and not whole
                    and (_same_drive(path, self.folder) or f"/{name}" in mounts)):
                found.append(name)
        return found

    def _can_move(self, name: str) -> bool:
        """Else it is copied: a drive that is mounted in there would go along, and so would what has to stay."""
        there = [*(drive["mount"] for drive in self.drives), *self._left_out()]
        return _same_drive(self.target / name, self.folder) and not any(f"{one}/".startswith(f"/{name}/") for one in there)

    def _files(self) -> None:
        for number, drive in enumerate(self.drives):
            if drive["mount"] == EFI_MOUNT:
                continue
            _point(f"files{number or ''}", self.target)
            to = self.target / drive["mount"].strip("/")
            here = drive["mount"].rstrip("/")
            # People's folders that came after the copy was made are in no rule of it.
            theirs_now = [f"- {plain(name.removeprefix(here))}" for name in self.way.get("own", []) if name.startswith(f"{here}/")]
            rules = [*self._loaders(drive["mount"]), *theirs_now, *drive["rules"]]
            # What Timeshift has left out of its copy has to stay as it is, too.
            theirs = self.folder / "exclude.list"
            more = [f"--exclude-from={theirs}"] if drive["mount"] == "/" and self.way["source"] and theirs.exists() else []
            # First everything goes that is only there now, or a disk that is full has no room for the rest.
            command = [*ANEW, "--delete-before", *filters(rules), *more, f"{self._from(drive)}/", f"{to}/"]
            code, words = copy(command, lambda percent, number=number: self.tell("files", percent if number == 0 else 100))
            if code:
                raise Failed(f"{drive['mount']}: {words or code}")
            os.sync()
            _point(f"files-done{number or ''}", self.target)

    def _loaders(self, mount: str) -> list[str]:
        """GRUB's modules have to fit to its core on the disk: _loader does both. A menu of before that does not lead back here
        comes last of all."""
        if mount not in ("/", "/boot"):
            return []
        later = [EFI, BIOS] + ([] if self._leads_here(self._old(GRUB_MENU)) else [os.path.basename(GRUB_MENU)])
        return [f"- {'' if mount == '/boot' else '/boot'}/grub/{name}" for name in later]

    @staticmethod
    def _leads_here(menu: Path) -> bool:
        """Timeshift's snapshot is made before our entry is written. With its menu the next start after a cut would be that of a
        system which is half of each release."""
        return menu.is_file() and ENTRY in menu.read_text(encoding="utf-8", errors="replace")

    def _menu(self) -> None:
        old, now = self._old(GRUB_MENU), self.target / GRUB_MENU
        if old.is_file() and not self._leads_here(old):
            state = old.stat()
            replace(now, old.read_text(encoding="utf-8", errors="surrogateescape"), state.st_mode & 0o7777)
            _give(now, state)

    # -- what stays of now
    def _capabilities(self) -> None:
        """What Timeshift's copy has not got."""
        for name, value in self.way.get("capabilities", {}).items():
            path = self.target / name
            if path.is_file() and not path.is_symlink():
                try:
                    os.setxattr(path, CAPABILITY, bytes.fromhex(value))
                except OSError as error:
                    self.notes.append(f"{name}: {error}")

    def _accounts(self) -> None:
        """People, their passwords and their groups are those of now, and so is the password of root. The accounts of the
        system are those of the copy."""
        now, old = self.folder / ASIDE / "etc", self.source / "etc"
        tables = {name: (_table(now / name), _table(old / name)) for name in ACCOUNTS
                  if (now / name).is_file() and (old / name).is_file()}
        if "passwd" not in tables:
            return
        people_now = _people(tables["passwd"][0])
        people = people_now | _people(tables["passwd"][1])
        groups = _people(tables["group"][0]) | _people(tables["group"][1]) if "group" in tables else set()
        whose = {"passwd": people, "subuid": people, "subgid": people, "shadow": people | {"root"}, "group": groups, "gshadow": groups}
        for name, (new, before) in tables.items():
            mine = {line[0]: line for line in new if line[0] in whose[name]}
            # In the order that they had. Who is new comes last.
            lines = [mine.pop(line[0], None) if line[0] in whose[name] else line for line in before]
            lines = [line for line in lines if line] + list(mine.values())
            if name in ("group", "gshadow"):
                members = {line[0]: line[-1].split(",") for line in new}
                for line in lines:
                    if line[0] not in groups and line[0] in members:
                        line[-1] = ",".join([one for one in line[-1].split(",") if one and one not in people]
                                            + [one for one in members[line[0]] if one in people])
            if name == "passwd":
                for line in lines:
                    if line[0] in people_now and line[-1] and not os.path.lexists(self.target / line[-1].lstrip("/")):
                        # A shell that came after the upgrade: with it this person could not log in.
                        line[-1] = "/bin/bash"
            self._write(self.target / "etc" / name, "".join(f"{':'.join(line)}\n" for line in lines))

    def _write(self, path: Path, text: str) -> None:
        if path.read_text(encoding="utf-8", errors="surrogateescape") == text:
            return
        state = path.stat()
        replace(path, text, state.st_mode & 0o7777)
        _give(path, state)

    def _networks(self) -> None:
        now = self.folder / ASIDE
        for pattern in NETWORKS:
            for path in self.target.glob(pattern):
                path.unlink()
            for path in now.glob(pattern):
                to = self.target / path.relative_to(now)
                if path.is_file() and to.parent.is_dir():
                    shutil.copy2(path, to)
                    _give(to, path.stat())

    def _looks(self) -> None:
        """A look of an account runs copies of the desktop's applets in the home, made for the Cinnamon of now, and the one of
        before cannot read them: the taskbar and the calendar were gone. A login makes them anew when this mark of
        caramos-ota is newer than they are; the one that came back is older. The clock can be wrong this early."""
        mark = self.target / LOOK_MARK
        if not mark.parent.is_dir():
            return
        when = [time.time()]
        for line in _table(self.target / "etc/passwd"):
            if len(line) > 5:
                with contextlib.suppress(OSError):
                    when.append((self.target / _real(self.target, line[5]).lstrip("/") / LOOK_MADE).stat().st_mtime + 1)
        mark.touch()
        os.utime(mark, (max(when), max(when)))

    def _mounts(self) -> None:
        """The drives beside those of the system are those of now: with the table of before, /home on a drive that came later would
        look empty, and a start waits in vain for one that is gone. What the old system has never mounted may fail, and the
        computer starts all the same."""
        now, old = self.folder / ASIDE / "etc", self.source / "etc"
        table, before = _fstab(now / "fstab"), _fstab(old / "fstab")
        if not any(words[1] == "/" for words in table):
            return
        system = {drive["mount"] for drive in self.drives}
        lines = [words for words in before if words[1] in system]
        lines += [words if words in before else _may_fail(words, "fstab") for words in table if words[1] not in {one[1] for one in lines}]
        self._keep("fstab", lines, before)
        before = _crypttab(old / "crypttab")
        self._keep("crypttab", [words if words in before else _may_fail(words, "crypttab") for words in _crypttab(now / "crypttab")], before)

    def _keep(self, name: str, lines: list[list[str]], before: list[list[str]]) -> None:
        """The file of before with its remarks, when it says the same."""
        if sorted(lines) == sorted(before):
            return
        path, model = self.target / "etc" / name, next((one for one in (self.source / "etc" / name, self.folder / ASIDE / "etc" / name)
                                                        if one.exists()), None)
        if not lines:
            path.unlink(missing_ok=True)
        elif model:
            state = model.stat()
            replace(path, "".join(f"{' '.join(words)}\n" for words in lines), state.st_mode & 0o7777)
            _give(path, state)

    # -- what starts the computer
    def _loader(self) -> None:
        boot = next((self._from(drive) for drive in self.drives if drive["mount"] == "/boot"), self.source / "boot")
        efi = next((drive for drive in self.drives if drive["mount"] == EFI_MOUNT), None)
        if efi:
            firmware, why = self.sys / "firmware/efi", ""
            if firmware.is_dir() and not any(firmware.glob("efivars/*")):
                # Nobody knows what it takes. The new one starts the old system as well, in any case.
                why = "The firmware does not say whether it takes the old loader"
            elif _variable(self.sys, SECURE).endswith("01") and sbat(self.sys) != self.way.get("sbat", ""):
                why = "Secure Boot may no longer take the old loader"
            if why:
                self.notes.append(f"{why}: the one of CaramOS 2 stays")
            # Of one that stays only what is missing comes from the copy: with no loader at all nothing starts.
            how = ["--ignore-existing"] if why else ["--delete"]
            self._partition(efi, how)
            if (boot / "grub" / EFI).is_dir():
                self._sync(boot / "grub" / EFI, self.target / "boot/grub" / EFI, how)
        if (boot / "grub" / BIOS).is_dir():
            self._bios(boot / "grub" / BIOS)

    def _sync(self, source: Path, to: Path, how: Sequence[str] = ("--delete",)) -> None:
        code, words = copy([*ANEW, *how, f"{source}/", f"{to}/"])
        if code:
            raise Failed(f"{to}: {words or code}")

    def _partition(self, drive: dict, how: Sequence[str]) -> None:
        source, to = self._from(drive), self.target / EFI_MOUNT[1:]
        rules = list(drive["rules"])
        # EFI/BOOT can belong to Windows. It is ours when what is in it is our own loader.
        loaders = {digest(path) for path in to.glob("EFI/*/*.[eE][fF][iI]") if path.parent.name.upper() != "BOOT"}
        first = next(iter(to.glob("EFI/[Bb][Oo][Oo][Tt]/[Bb][Oo][Oo][Tt][Xx]64.[Ee][Ff][Ii]")), None)
        if first and digest(first) not in loaders:
            rules[:0] = [f"- /EFI/{first.parent.name}"]
        code, words = copy([*RSYNC_VFAT, *how, *filters(rules), f"{source}/", f"{to}/"])
        if code:
            raise Failed(f"{EFI_MOUNT}: {words or code}")

    def _bios(self, old: Path) -> None:
        """The core of GRUB is on the disk before the first partition, where no copy has it. grub-install of the old release
        writes it anew, together with the modules that fit. Where it cannot, core and modules stay those of now, and they
        read the old menu too."""
        now, kept = self.target / "boot/grub" / BIOS, self.folder / "loader"
        if _sums(now) == _sums(old):
            return
        if not kept.is_dir():
            self._sync(now, self.folder / "loader.new")
            os.sync()
            (self.folder / "loader.new").rename(kept)
        _point("loader-disk", self.target)
        with self._mounted():
            code, _, names = self._in_target("debconf-communicate", said="GET grub-pc/install_devices\n").stdout.strip().partition(" ")
            disks = [name for name in names.replace(",", " ").split() if (self.target / name.lstrip("/")).exists()] if code == "0" else []
            done = [self._in_target("grub-install", f"--target={BIOS}", disk) for disk in disks]
        if not done or any(one.returncode for one in done):
            self.notes.append("GRUB of CaramOS 2 stays on the disk: " + " ".join("".join(one.stdout for one in done).split())[-300:])
            self._sync(kept, now)
            return
        # The core may point to the blocks of a file in here, so nothing is written again. Only what the old one never had goes.
        for name in _sums(now).keys() - _sums(old).keys():
            (now / name).unlink()

    def _in_target(self, *command: str, said: str = "") -> subprocess.CompletedProcess[str]:
        environment = {**os.environ, "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"}
        return subprocess.run(["chroot", str(self.target), *command], input=said, env=environment, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace", check=False)

    @contextlib.contextmanager
    def _mounted(self) -> Iterator[None]:
        places = [name for name in ("dev", "proc", "sys") if self.bare]
        for name in places:
            subprocess.run(["mount", "--bind", f"/{name}", str(self.target / name)], check=True)
        try:
            yield
        finally:
            for name in reversed(places):
                subprocess.run(["umount", str(self.target / name)], check=False)

    def _done(self) -> None:
        kept, aside = self.folder.parent / KEPT, self.folder / ASIDE
        if aside.is_dir():
            _remove(kept)
            replace(aside / "DOC-TRUOC.txt", NOTE.format(time=time.strftime("%Y-%m-%d %H:%M")))
            aside.chmod(0o700)
            # Its age counts from now.
            os.utime(aside)
        # The page says where that is, and until when: wayback.tidy() takes it away 30 days after its time. After a cut
        # behind the rename below it has its new name already.
        there = aside if aside.is_dir() else kept
        _tell(self.target, "returned", notes=[f"{KEPT} {int(there.stat().st_mtime)}"] if there.is_dir() else [])
        self._mark(RESTORED)
        if aside.is_dir():
            aside.rename(kept)
            sync_folder(kept.parent)
        _point("restored", self.target)
        # The last of all: until here every start leads back to this program.
        self._menu()
        _point("menu", self.target)
        (self.target / BOOT / FLAG).unlink(missing_ok=True)
        os.sync()


def _tell(target: Path, code: str, detail: str = "", notes: Sequence[str] = ()) -> None:
    """For the page of the next login (reminder.py). It is worth no failure."""
    with contextlib.suppress(OSError):
        path = target / TOLD
        path.parent.mkdir(parents=True, exist_ok=True)
        replace(path, json.dumps({"type": "result", "ok": code == "returned", "code": code, "detail": detail, "notes": list(notes),
                                  "time": int(time.time())}), 0o644)


def _table(path: Path) -> list[list[str]]:
    return [line.split(":") for line in path.read_text(encoding="utf-8", errors="surrogateescape").splitlines() if line]


def _crypttab(path: Path) -> list[list[str]]:
    with contextlib.suppress(OSError):
        lines = path.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
        return [words for words in map(str.split, lines) if len(words) > 1 and not words[0].startswith("#")]
    return []


def _may_fail(words: list[str], table: str) -> list[str]:
    """The options are the fourth word in fstab and in crypttab. With `nofail` alone the desktop would not wait for the drive, and
    /home can be on it."""
    words = words + ["none", "luks"][len(words) - 2:] if len(words) < 4 else list(words)
    if "nofail" not in words[3].split(","):
        words[3] += ",nofail"
        if table == "fstab" and words[1].startswith("/"):
            words[3] += ",x-systemd.before=local-fs.target"
    return words


def _size(path: Path) -> int:
    return sum(one.lstat().st_size for one in path.rglob("*")) if path.is_dir() else 0


def _free(path: Path) -> int:
    free = os.statvfs(path)
    return free.f_bavail * free.f_frsize


def _same_drive(one: Path, other: Path) -> bool:
    return one.lstat().st_dev == other.stat().st_dev


def _people(table: list[list[str]]) -> set[str]:
    return {line[0] for line in table if len(line) > 2 and line[2].isdigit() and FIRST_UID <= int(line[2]) <= LAST_UID}


def _give(path: Path, state: os.stat_result) -> None:
    if os.geteuid() == 0:
        os.chown(path, state.st_uid, state.st_gid)


def _sums(folder: Path) -> dict[str, str]:
    return {path.name: digest(path) for path in folder.glob("*") if path.is_file()}


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


class _Screen:
    def __init__(self) -> None:
        self.stage, self.percent = "", -1

    def __call__(self, stage: str, percent: int) -> None:
        if stage != self.stage:
            print(("\n" if self.stage else "") + WORDS[stage], flush=True)
            self.stage, self.percent = stage, -1
        if stage == "files" and percent > self.percent:
            self.percent = percent
            print(f"\r  {percent}% ", end="", flush=True)


def main(argv: Sequence[str]) -> int:
    """back.py /mnt [SOURCE]"""
    try:
        work = WayBack(Path(argv[0]), Path(argv[1]) if len(argv) > 1 else None, bare=True, tell=_Screen())
        work.run()
    except Failed as error:
        print(f"\n{error}", flush=True)
        if error.untouched:
            _tell(Path(argv[0]), "return-failed", str(error))
        return (4 if error.room else 3) if error.untouched else 1
    except (OSError, subprocess.SubprocessError) as error:
        print(f"\n{error}", flush=True)
        return 1
    print("", *work.notes, sep="\n", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
