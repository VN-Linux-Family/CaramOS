"""The way back from CaramOS 2 to the CaramOS 1.7 that was there before (design of the upgrade, stage `snapshot`).

    choose(computer)               which way this computer can have, how much room it needs, and why this one
    make(way, tell)                makes it, or raises WayBackFailed and leaves nothing
    exists(root)                   the way back that is there, or None
    restore_at_next_start(root)    the next start of the computer goes back
    forget(root)                   takes it away, with all the room that it has

There are two kinds. `copy` is a copy of the system on its own disk, by the rules of system.py; on btrfs it is a snapshot.
`timeshift` is one of Timeshift's, when the person has set Timeshift up and it has room. The homes are in neither.

Beside the copy there is always a kernel with an initrd of its own in /boot/caramos-before and an entry in the menu of the
boot. So somebody can go back also when CaramOS 2 does not start, and the way back works without the system that it
replaces (back.py). The files in FOLDER:

    way.json           what the copy is. It is written last, and the folder gets its name after that: without both there is no copy
    root, drives/…     the copy of each drive of the system
    back.py            the program that puts it back; way-back.sh starts it, from the initrd or from a live USB (STARTER)

The computer is in use meanwhile. dpkg and caramos-ota are kept away, so their database fits to the files. A second and
short pass brings what has changed during the first one, and database servers stand still for it. What a program writes in
that moment can be old or new in the copy, as after a power cut. The log is not copied: it stays as it is on the way back.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import random
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from caramos_convert import cut, locks, stopping, timeshift
from caramos_convert.checks import SPARE
from caramos_convert.checks import _file_system as file_system
from caramos_convert.journal import replace_file, sync_folder
from caramos_convert.texts import FULL, language, size
from caramos_convert.view import Simulation

from . import back, endings, journal, only_one, room, system
from .back import BOOT, FLAG, FOLDER, KEPT, MARK, RSYNC, RSYNC_VFAT
from .steps import _in
from .view import WORK, UpgradeView

log = logging.getLogger("caramos_upgrade")

POINTS = ("way-boot", "way-copy", "way-checked", "way-mark", "way-name", "way-arm", "way-forget")
cut.POINTS += tuple(name for name in POINTS if name not in cut.POINTS)

TIMESHIFT, COPY, NONE = "timeshift", "copy", "none"
# Below the folder that everybody may look into, for somebody with a live USB.
STARTER = "quay-ve.sh"
ENTRY = Path("etc/grub.d/42_caramos_before")
SETTINGS = Path("etc/initramfs-tools.caramos-before")
LOOKED = Path("var/lib/caramos-upgrade/looked")
MENU = Path("boot/grub/grub.cfg")
RELEASE = "1.7"
COMMENT = "Trước khi lên CaramOS 2"
# Before the initrd asks for the passphrase of an encrypted disk, which it does in English and without a sign of what is typed.
PASSPHRASE = """\
#!/bin/sh
[ "$1" != prereqs ] || exit 0
grep -qsE '^[^#[:space:]]+[[:space:]]+[^[:space:]]+[[:space:]]+(none|-)([[:space:]]|$)' /cryptroot/crypttab || exit 0
echo
if setfont /caramos-before.psf 2>/dev/null; then
  echo "Ổ đĩa của máy này có mã hóa. Bạn gõ mật khẩu ổ đĩa rồi bấm Enter. Chữ gõ vào không hiện ra."
else
  echo "O dia cua may nay co ma hoa. Ban go mat khau o dia roi bam Enter. Chu go vao khong hien ra."
fi
echo "The disk of this computer is encrypted. Type its passphrase and press Enter. What you type is not shown."
echo
"""
# The letters for it. Without them the initrd is as good.
LETTERS = """\
#!/bin/sh
[ "$1" != prereqs ] || exit 0
. /usr/share/initramfs-tools/hook-functions
if zcat /usr/share/consolefonts/Vietnamese-Fixed16.psf.gz > "$DESTDIR/caramos-before.psf" 2>/dev/null; then
  copy_exec /usr/bin/setfont || true
fi
exit 0
"""
DAYS, HALF_DAYS, DAY = 30, 3, 86400
LOCK_SECONDS = 600
# So many files are read again and compared, besides those that a start needs.
SAMPLE = 400
# The time that the kernel writes on a file can be a little behind the clock.
CLOCK = 0.05
NEEDED = ("etc/passwd", "etc/shadow", "etc/fstab", "var/lib/dpkg/status", "usr/bin/dash", "usr/bin/rsync")
SERVERS = ("mysql.service", "mariadb.service", "postgresql.service", "mongod.service")
# The words of the kernel's line that are about one start, or about the picture during it.
NOT_AGAIN = re.compile(r"BOOT_IMAGE=.*|quiet|splash|vt\.handoff=.*|loglevel=.*|resume=.*|resume_offset=.*|noresume|single|recovery|systemd\..*|break(?:=.*)?|caramos\.before")
_HERE = Path(__file__).resolve().parent
SHARE = _HERE.parents[1] / "data" if _HERE.parent.name == "src" else Path("/usr/share/caramos-upgrade")

Tell = Callable[[int, int], None]


@dataclass(frozen=True)
class Way:
    """`needs_bytes` on the disk of the system, `why` a code of WHYS. `made` and `armed` are of one that is there."""

    kind: str
    needs_bytes: int = 0
    why: str = ""
    root: Path = field(default=Path("/"), compare=False)
    free_bytes: int = 0
    made: int = 0
    armed: bool = False

    @property
    def words(self) -> str:
        """Why this one, in the language of the computer."""
        return words(self, language(os.environ))

    def days_left(self, now: float | None = None) -> int:
        return max(0, min(DAYS, DAYS - int(((time.time() if now is None else now) - self.made) // DAY)))


class WayBackFailed(RuntimeError):
    """There is no way back, and nothing of one was left. `code`:

    none       choose() has found none
    room       the disk was full
    busy       another program installs software and does not end
    boot       the files that start the way back, or the menu, could not be written
    copy       rsync or btrfs has failed; the message has its words
    check      the copy is not what was copied
    timeshift  Timeshift has failed, and there is no room for a copy of our own
    gone       there is no way back that could be gone
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code, self.detail = code, detail


# Why this kind and no other; the sentences are for the window and the terminal.
WHYS = {
    TIMESHIFT: {
        "timeshift": ("Máy tạo một bản sao lưu bằng Timeshift trước khi nâng. Dùng CaramOS 2 thấy chưa hợp thì trong 30 ngày bạn quay về được.",
                      "A Timeshift snapshot is made before the upgrade. If CaramOS 2 is not for you, you can go back within 30 days."),
    },
    COPY: {
        "no-timeshift": ("Máy cất một bản sao hệ thống trước khi nâng, chiếm {needs}. Dùng CaramOS 2 thấy chưa hợp thì trong 30 "
                         "ngày bạn quay về được.",
                         "A copy of the system is put aside before the upgrade; it takes {needs}. If CaramOS 2 is not for you, you can "
                         "go back within 30 days."),
        "timeshift-full": ("Ổ đĩa không đủ chỗ cho Timeshift, nên máy tự cất một bản sao hệ thống nhỏ hơn, {needs}. Trong 30 ngày bạn "
                           "quay về được.",
                           "There is no room for a Timeshift snapshot, so a smaller copy of the system is put aside, {needs}. You can go "
                           "back within 30 days."),
        "btrfs": ("Máy chụp lại hệ thống trước khi nâng. Càng về sau bản chụp càng chiếm thêm chỗ, nhiều nhất {needs}. Trong 30 ngày bạn "
                  "quay về được.",
                  "A btrfs snapshot of the system is made before the upgrade. It takes up to {needs} with time. You can go back within 30 days."),
    },
    NONE: {
        "no-room": ("Ổ đĩa chưa đủ chỗ để cất bản sao hệ thống: cần {needs}, đang trống {free}. Bạn dọn bớt rồi thử lại.",
                    "There is no room for a copy of the system: it needs {needs}, and {free} are free. Free some space and try again."),
        "unmeasured": ("Máy không đo được hệ thống chiếm bao nhiêu chỗ, nên chưa cất được bản sao.",
                       "The size of the system could not be measured, so no copy can be made."),
        "drive": ("Một phần của hệ thống nằm trên ổ đĩa mà lúc khởi động máy không tự mở được, nên chưa cất được bản sao.",
                  "A part of the system is on a drive that cannot be opened at startup, so no copy can be made."),
    },
}
# For the button in the Update Center, and what it asks before.
OFFER = {
    "vi": ("Quay về CaramOS 1.7",
           "Máy khởi động lại rồi đưa hệ thống về như trước khi nâng, mất khoảng 10 đến 30 phút. Bạn đừng tắt máy trong lúc đó.\n"
           "Giữ nguyên: thư mục riêng của mọi người, tài khoản, mật khẩu, mạng Wi-Fi, các ổ đĩa.\n"
           "Không còn: ứng dụng, máy in và cài đặt chung của máy mà bạn thêm từ khi lên CaramOS 2.",
           "Còn {days} ngày để quay về. Sau đó bản sao tự mất và máy có thêm {size} trống."),
    "en": ("Go back to CaramOS 1.7",
           "The computer restarts and brings the system back to what it was before the upgrade, in about 10 to 30 minutes. Do not switch it "
           "off meanwhile.\nYou keep: everybody's files, accounts, passwords, Wi-Fi networks, drives.\n"
           "You lose: programs, printers and system settings that were added since CaramOS 2.",
           "You can go back for {days} more days. After that the copy is deleted automatically, which frees {size}."),
}


def words(way: Way, lang: str) -> str:
    return WHYS[way.kind][way.why][lang != "vi"].format(needs=size(lang, way.needs_bytes), free=size(lang, way.free_bytes))


def offer(way: Way, lang: str, taken: int, now: float | None = None) -> tuple[str, str, str]:
    """The name of the button, what going back means, and how long it can be done. `taken`: the bytes of the copy."""
    title, question, until = OFFER[lang if lang == "vi" else "en"]
    if not taken:   # nobody has measured it yet
        until = until.split(". ")[0].removesuffix(".") + "."
    return title, question, until.format(days=way.days_left(now), size=size(lang, taken))


# -- which one -----------------------------------------------------------------------------------------------------------
def choose(computer: object) -> Way:
    """`computer`: the root, or a View of it. Timeshift when the person has set it up and it has room, else our own copy."""
    root = computer if isinstance(computer, Path) else computer.root
    try:
        system.drives(root)
    except system.UnknownDrive as error:
        log.error("no way back: a part of the system is on %s", error)
        return Way(NONE, why="drive", root=root)
    free, why = _free(root), "no-timeshift"
    if timeshift.state(root) == timeshift.READY and _opens(root):
        needs = room.copy_bytes(root, True, Simulation())
        # On another disk only Timeshift knows. When it finds no room there, make() takes our copy.
        if needs is not None and free >= needs + SPARE:
            return Way(TIMESHIFT, needs, "timeshift", root, free)
        why = "timeshift-full"
    needs = system.size(root)
    if needs is None:
        return Way(NONE, why="unmeasured", root=root)
    needs = max(0, needs - system.taken(root))
    if free < needs + SPARE:
        return Way(NONE, needs + SPARE, "no-room", root, free)
    return Way(COPY, needs, "btrfs" if _can_snapshot(root) else why, root, free)


def _free(root: Path) -> int:
    return file_system(root / FOLDER)[1]


def _opens(root: Path) -> bool:
    """Whether Timeshift's drive can be mounted at a start. Another encrypted one than the computer's own cannot."""
    settings = json.loads((root / timeshift.SETTINGS).read_text(encoding="utf-8"))
    if not str(settings.get("parent_device_uuid") or "").strip():
        return True
    device = root / "dev/disk/by-uuid" / os.path.basename(settings["backup_device_uuid"].strip())
    return device.exists() and device.resolve().name in room._system_disks(root)


def _new(root: Path) -> Path:
    return root / f"{FOLDER}.new"


def _is_volume(path: Path) -> bool:
    """A subvolume of btrfs, which has the number 256 there."""
    if not path.is_dir() or path.stat().st_ino != 256:
        return False
    done = subprocess.run(["stat", "--file-system", "--format=%T", str(path)], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          check=False)
    return done.stdout.strip() == "btrfs"


def _can_snapshot(root: Path) -> bool:
    folder = (root / FOLDER).parents[1]
    return _is_volume(root) and folder.stat().st_dev == root.stat().st_dev and shutil.which("btrfs") is not None


# -- making it -----------------------------------------------------------------------------------------------------------
def make(way: Way, tell: Tell) -> None:
    """Takes caramos-ota's lock and dpkg's itself. `tell` gets how much is done of 100; an exception from it ends the work.
    What is copied stays then, and after a power cut, and the next time goes on with it. After a failure nothing stays."""
    root = way.root
    if way.kind == NONE:
        raise WayBackFailed("none", way.why)
    tell(0, 100)
    # The path of a snapshot of Timeshift's that was made for this.
    snapshots: list[str] = []
    try:
        with locks.ota(root, LOCK_SECONDS), locks.frontend(root, LOCK_SECONDS):
            _make(way, tell, snapshots)
    except TimeoutError as error:
        raise WayBackFailed("busy", str(error)) from error
    except Exception as error:
        log.exception("no way back was made")
        _give_up(root, snapshots, data=True)
        if isinstance(error, WayBackFailed):
            raise
        full = isinstance(error, OSError) and error.errno == 28
        raise WayBackFailed("room" if full else "copy", str(error)) from error
    except BaseException:
        _give_up(root, snapshots, data=False)
        raise
    tell(100, 100)


def _give_up(root: Path, snapshots: list[str], data: bool) -> None:
    with contextlib.suppress(Exception), stopping.to_the_end():
        for path in snapshots:
            _no_timeshift(path)
        if data:
            _remove(_new(root))
            (root / FOLDER).parent.joinpath(STARTER).unlink(missing_ok=True)
        _no_start(root)


def _make(way: Way, tell: Tell, snapshots: list[str]) -> None:
    root, new = way.root, _new(root := way.root)
    folder = root / FOLDER
    folder.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    if folder.exists():
        # The files of an older one are most of the new one. It is none from here on.
        older = _mark(root)
        (folder / MARK).unlink(missing_ok=True)
        sync_folder(folder)
        if older and older["source"]:
            _no_timeshift(older["source"]["path"])
        _remove(new)
        folder.rename(new)
    # After a power cut a file can have its size and its time without what was in it, and only its sum tells.
    careful = ["--checksum"] if new.is_dir() else []
    new.mkdir(mode=0o700, exist_ok=True)
    new.chmod(0o700)
    (new / MARK).unlink(missing_ok=True)
    for name in (back.ASIDE, f"{back.ASIDE}.new", "loader", "loader.new", "exclude.list"):
        _remove(new / name)
    drives = system.drives(root) or [system.Drive("/", "", "")]
    mark = {"schema": back.SCHEMA, "kind": way.kind, "state": back.MADE, "why": way.why, "release": RELEASE, "source": None,
            "packaged": system.packaged(root), "sbat": back.sbat(root / "sys"),
            "drives": [{"mount": drive.mount, "uuid": drive.uuid, "kind": drive.kind, "options": drive.options,
                        "folder": "root" if drive.mount == "/" else f"drives/{drive.mount.strip('/').replace('/', '-')}",
                        "rules": system.rules(root, drive.mount)} for drive in drives]}
    if way.kind == TIMESHIFT:
        try:
            mark["source"] = _timeshift(root)
            snapshots.append(mark["source"]["path"])
            mark["capabilities"] = system.capabilities(root)
            tell(80, 100)
        except timeshift.TimeshiftError as error:
            ours = _our_copy(root)
            if ours is None:
                raise WayBackFailed("timeshift", str(error)) from error
            log.warning("Timeshift: %s; a copy of our own is made", error)
            mark["kind"], mark["why"] = COPY, "timeshift-full"
    starter = _starter(mark)
    cut.point("way-boot", root)
    _start_files(root, starter)
    tell(5 if mark["source"] is None else 85, 100)
    _copies(root, new, mark, careful, tell)
    cut.point("way-checked", root)
    shutil.copyfile(back.__file__, new / "back.py")
    replace_file(folder.parent / STARTER, starter, None)
    mark["made"] = int(time.time())
    os.sync()
    cut.point("way-mark", root)
    back.replace(new / MARK, json.dumps(mark, indent=1))
    cut.point("way-name", root)
    _remove(folder)
    new.rename(folder)
    sync_folder(folder.parent)


def _our_copy(root: Path) -> int | None:
    needs = system.size(root)
    return needs if needs is not None and _free(root) >= max(0, needs - system.taken(root)) + SPARE else None


def _timeshift(root: Path) -> dict[str, str]:
    """Where its new snapshot lies, for way-back.sh."""
    name = timeshift.create(log, COMMENT)
    settings = json.loads((root / timeshift.SETTINGS).read_text(encoding="utf-8"))
    uuid = settings["backup_device_uuid"].strip()
    device = root / "dev/disk/by-uuid" / os.path.basename(uuid)
    if device.exists() and device.resolve().name in room._system_disks(root):
        # Of an encrypted disk Timeshift may name what lies below it.
        uuid = system.drives(root)[0].uuid
    if str(settings.get("btrfs_mode")).lower() == "true":
        return {"uuid": uuid, "options": "subvolid=5", "path": f"timeshift-btrfs/snapshots/{name}/@"}
    return {"uuid": uuid, "options": "", "path": f"timeshift/snapshots/{name}/localhost"}


def _starter(mark: dict) -> str:
    first, *others = mark["drives"]
    values = {"@ROOT@": "|".join(first[key] for key in ("uuid", "options", "kind")),
              "@SOURCE@": "|".join((mark["source"] or {}).values()),
              "@DRIVES@": "\n".join("|".join(drive[key] for key in ("uuid", "mount", "kind", "options", "folder")) for drive in others)}
    text = (SHARE / "way-back.sh").read_text(encoding="utf-8")
    for key, value in values.items():
        if "'" in value:
            raise WayBackFailed("boot", value)
        text = text.replace(f"'{key}'", f"'{value}'")
    return text


def _start_files(root: Path, starter: str) -> None:
    """A kernel that starts this computer now, an initrd with way-back.sh in it, and the entry in the menu."""
    boot, kernel = root / BOOT, _kernel(root)
    if not kernel:
        raise WayBackFailed("boot", "no kernel with its modules in /boot")
    # noresume: CaramOS 2 may sleep in the swap, and must not wake up while its files are replaced.
    line = [word for word in (root / "proc/cmdline").read_text(encoding="utf-8").split() if not NOT_AGAIN.fullmatch(word)]
    boot.mkdir(mode=0o755, parents=True, exist_ok=True)
    (boot / FLAG).unlink(missing_ok=True)
    _initrd(root, starter, kernel)
    shutil.copyfile(root / f"boot/vmlinuz-{kernel}", boot / "vmlinuz.new")
    for name in ("vmlinuz", "initrd.img"):
        os.replace(boot / f"{name}.new", boot / name)
    replace_file(boot / "cmdline", " ".join([*line, "loglevel=3", "noresume", "caramos.before"]) + "\n", None)
    os.sync()
    _entry(root)


def _initrd(root: Path, starter: str, kernel: str) -> None:
    """With settings beside the computer's own, and not among them: no other initrd gets the script. They cannot be in /run:
    nothing may be run from there, and then mkinitramfs leaves the script out without a word."""
    settings, look = root / SETTINGS, _new(root) / "initrd"
    for old in (settings, look):
        _remove(old)
    try:
        shutil.copytree(root / "etc/initramfs-tools", settings, symlinks=True)
        for place, text in (("hooks", LETTERS), ("scripts/init-premount", PASSPHRASE), ("scripts/local-bottom", starter)):
            script = settings / place / "caramos-before"
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_text(text, encoding="utf-8")
            script.chmod(0o755)
        _run(root, "mkinitramfs", "-d", f"/{SETTINGS}", "-o", f"/{BOOT}/initrd.img.new", kernel)
        # The list that the initrd works through. What comes before it are parts for the processor.
        _run(root, "unmkinitramfs", f"/{BOOT}/initrd.img.new", f"/{look.relative_to(root)}")
        if not any("caramos-before" in path.read_text(encoding="utf-8") for path in look.glob("**/scripts/local-bottom/ORDER")):
            raise WayBackFailed("boot", "the initrd would not start the way back")
    finally:
        for old in (settings, look):
            _remove(old)


def _entry(root: Path) -> None:
    entry = root / ENTRY
    shutil.copyfile(SHARE / ENTRY.name, entry)
    entry.chmod(0o755)
    _run(root, "update-grub")
    if "caramos-before" not in (root / MENU).read_text(encoding="utf-8", errors="replace"):
        raise WayBackFailed("boot", f"/{MENU} has no entry for the way back")


def _run(root: Path, *command: str) -> None:
    done = locks.run([*_in(root), *command], {**os.environ, **locks.UNATTENDED}, together=True)
    if done.returncode:
        text = "\n".join(done.stdout.splitlines()[-10:])
        raise WayBackFailed("room" if any(map(FULL.search, done.stdout.splitlines())) else "boot", text)


def _kernel(root: Path) -> str:
    """The one that runs, or else the newest."""
    there = {path.name.removeprefix("vmlinuz-") for path in (root / "boot").glob("vmlinuz-*")}
    there = {name for name in there if (root / "usr/lib/modules" / name / "modules.dep").exists()}
    if os.uname().release in there:
        return os.uname().release
    return max(there, key=lambda name: [int(part) for part in re.findall(r"\d+", name)], default="")


def _copies(root: Path, new: Path, mark: dict, careful: list[str], tell: Tell) -> None:
    """Every drive that is not in Timeshift's snapshot. `careful` is for the first pass over what is there already."""
    drives = [drive for drive in mark["drives"] if drive["mount"] != "/" or mark["source"] is None]
    if mark["source"] is not None:
        _remove(new / "root")
    big = drives[0]["mount"] == "/" if drives else False
    if big and _can_snapshot(root):
        cut.point("way-copy", root)
        _remove(new / "root")
        done = subprocess.run(["btrfs", "subvolume", "snapshot", str(root), str(new / "root")], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace", check=False)
        if done.returncode == 0:
            drives, big = drives[1:], False
        else:
            # btrfs takes none of a volume with a swap file in use.
            log.warning("btrfs: %s; a copy is made", done.stderr.strip())
            _remove(new / "root")
            if _our_copy(root) is None:
                raise WayBackFailed("room", done.stderr.strip())
            mark["why"] = "no-timeshift"
    elif _is_volume(new / "root"):
        _remove(new / "root")
    start = 5 if mark["source"] is None else 85

    def bar(percent: int) -> None:
        stopping.check()
        tell(max(start, start + (90 - start) * percent // 100), 100)

    highest = 0

    def rising(percent: int) -> None:
        nonlocal highest
        highest = max(highest, percent)
        bar(highest)

    for drive in drives:
        cut.point("way-copy", root)
        _rsync(root, new, drive, rising if drive["mount"] == "/" else lambda _: stopping.check(), *careful)
    tell(90, 100)
    with _standing_still(root):
        begun = time.time() - CLOCK
        for drive in drives:
            cut.point("way-copy", root)
            _rsync(root, new, drive, lambda _: stopping.check())
    tell(93, 100)
    for drive in drives:
        _check(root, new, drive, begun)
        drive["entries"] = back.count(new / drive["folder"])
    tell(99, 100)


def _command(root: Path, new: Path, drive: dict, *more: str) -> list[str]:
    how = RSYNC_VFAT if drive["kind"] == "vfat" else RSYNC
    return [*how, "--delete", "--delete-excluded", *more, *back.filters(drive["rules"]), f"{root / drive['mount'].strip('/')}/",
            f"{new / drive['folder']}/"]


def _rsync(root: Path, new: Path, drive: dict, bar: Callable[[int], None], *more: str) -> None:
    (new / drive["folder"]).mkdir(parents=True, exist_ok=True)
    code, said = back.copy(_command(root, new, drive, *more), bar)
    if code:
        log.error("rsync of %s ended with %s: %s", drive["mount"], code, said)
        # A receiver that dies of a full disk (10, 11, 12) does not always get its words through. choose() saw to SPARE.
        full = any(map(FULL.search, said.splitlines())) or (code in (10, 11, 12) and _free(root) < SPARE)
        raise WayBackFailed("room" if full else "copy", said or f"rsync ended with {code}")


@contextlib.contextmanager
def _standing_still(root: Path) -> Iterator[None]:
    """A database server writes several files that have to fit together. It stands still for the second, short pass."""
    running = []
    if root == Path("/"):
        running = [name for name in SERVERS
                   if subprocess.run(["systemctl", "--quiet", "is-active", name], stdin=subprocess.DEVNULL, check=False).returncode == 0]
    try:
        for name in running:
            subprocess.run(["systemctl", "stop", name], stdin=subprocess.DEVNULL, check=False)
        yield
    finally:
        for name in running:
            subprocess.run(["systemctl", "--no-block", "start", name], stdin=subprocess.DEVNULL, check=False)


def _check(root: Path, new: Path, drive: dict, begun: float) -> None:
    """rsync compares once more and writes nothing: every name, size, time, owner and right. Then the sums of a sample, for
    a disk that keeps something else than what it was given. Whatever a program has written since `begun` is no fault."""
    source, copy = root / drive["mount"].strip("/"), new / drive["folder"]
    done = subprocess.run([*_command(root, new, drive, "--dry-run", "--8-bit-output", "--out-format=%i|%n")], stdin=subprocess.DEVNULL,
                          env={**os.environ, "LC_ALL": "C.UTF-8"}, capture_output=True, check=False)
    said = [line for line in done.stderr.decode(errors="replace").splitlines() if line.strip()]
    if done.returncode and not back.only_gone(done.returncode, said):
        raise WayBackFailed("check", "\n".join(said[-10:]))
    wrong = []
    for line in done.stdout.split(b"\n"):
        name = os.fsdecode(re.sub(rb"\\#([0-7]{3})", lambda match: bytes([int(match[1], 8)]), line.partition(b"|")[2]))
        if name and not _is_new(source / name, begun):
            wrong.append(name)
    files = [path for path in _files(copy) if not path.name.startswith("lock")]
    some = random.sample(files, min(SAMPLE, len(files))) + [copy / name for name in NEEDED if drive["mount"] == "/" and (copy / name).is_file()]
    for path in some:
        original = source / path.relative_to(copy)
        try:
            same = back.digest(path) == back.digest(original)
        except FileNotFoundError:
            continue
        if not same and not _is_new(original, begun):
            wrong.append(str(path.relative_to(copy)))
    if wrong:
        raise WayBackFailed("check", f"{drive['mount']}: {len(wrong)} not as they were, such as {', '.join(sorted(set(wrong))[:5])}")


def _is_new(path: Path, begun: float) -> bool:
    try:
        return path.lstat().st_ctime >= begun
    except OSError:
        return True


def _files(folder: Path) -> list[Path]:
    return [Path(place, name) for place, _, names in os.walk(folder) for name in names
            if not os.path.islink(os.path.join(place, name)) and os.path.isfile(os.path.join(place, name))]


# -- afterwards ----------------------------------------------------------------------------------------------------------
def _mark(root: Path, folder: Path = FOLDER) -> dict | None:
    try:
        mark = json.loads((root / folder / MARK).read_text(encoding="utf-8"))
        known = mark["schema"] == back.SCHEMA and mark["kind"] in (COPY, TIMESHIFT) and mark["why"] in WHYS[mark["kind"]]
        return mark if known and isinstance(mark["made"], int) and mark["drives"][0]["mount"] == "/" else None
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def exists(root: Path) -> Way | None:
    """None also when the computer has gone back already."""
    mark = _mark(root)
    if mark is None or mark["state"] == back.RESTORED:
        return None
    return Way(mark["kind"], 0, mark["why"], root, made=mark["made"], armed=(root / BOOT / FLAG).exists())


def restore_at_next_start(root: Path) -> None:
    """The restart itself is for the caller. WayBackFailed when there is none, or nothing could start it."""
    if exists(root) is None:
        raise WayBackFailed("gone")
    if missing := [name for name in ("vmlinuz", "initrd.img", "cmdline") if not (root / BOOT / name).is_file()]:
        raise WayBackFailed("boot", f"/{BOOT}/{missing[0]} is not there")
    # Somebody may have written the menu without our entry.
    if not (root / MENU).is_file() or "caramos-before" not in (root / MENU).read_text(encoding="utf-8", errors="replace"):
        _entry(root)
    cut.point("way-arm", root)
    (root / BOOT / FLAG).touch()
    sync_folder(root / BOOT)
    os.sync()


def stay(root: Path) -> None:
    """Not at the next start after all."""
    (root / BOOT / FLAG).unlink(missing_ok=True)
    if (root / BOOT).is_dir():
        sync_folder(root / BOOT)


def forget(root: Path) -> None:
    folder = root / FOLDER
    going = folder.with_name(f"{folder.name}.going")
    # That of one that was cut on its way out has the name of Timeshift's snapshot as well.
    mark = _mark(root) or _mark(root, going)
    if folder.exists():
        cut.point("way-forget", root)
        # First it is none any more.
        _remove(going)
        folder.rename(going)
        sync_folder(folder.parent)
    cut.point("way-forget", root)
    _no_start(root)
    if mark and mark["source"]:
        _no_timeshift(mark["source"]["path"])
    cut.point("way-forget", root)
    _clear(root)


def _clear(root: Path) -> None:
    folder = root / FOLDER
    for name in (f"{folder.name}.going", f"{folder.name}.new"):
        _remove(folder.with_name(name))
    folder.with_name(STARTER).unlink(missing_ok=True)


def _no_start(root: Path) -> None:
    """The entry of the menu, and what it starts."""
    boot = root / BOOT
    (boot / FLAG).unlink(missing_ok=True)
    was = (root / ENTRY).exists() or boot.exists()
    (root / ENTRY).unlink(missing_ok=True)
    _remove(root / SETTINGS)
    _remove(boot)
    if was:
        with contextlib.suppress(WayBackFailed):
            _run(root, "update-grub")


def _no_timeshift(path: str) -> None:
    name = path.split("/")[2]
    try:
        done = subprocess.run(["timeshift", "--delete", "--snapshot", name, "--scripted"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace", check=False)
        log.info("timeshift: %s", done.stdout.strip())
    except OSError as error:
        log.warning("timeshift: %s", error)


def _remove(path: Path) -> None:
    """A file, or a folder with all that is in it, but nothing of another file system, and a snapshot of btrfs in it too."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        for volume in (path / "root", path):
            if _is_volume(volume):
                subprocess.run(["btrfs", "subvolume", "delete", str(volume)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=False)
        if path.exists():
            subprocess.run(["rm", "-rf", "--one-file-system", "--", str(path)], check=True)


def tidy(root: Path, now: float | None = None) -> None:
    """Once a day: a way back is forgotten after 30 days, or when the computer has gone back; a half copy after three. The
    downloads go when the computer has gone back, and 30 days after they were used last (_downloads)."""
    now = time.time() if now is None else now
    folder, mark = root / FOLDER, _mark(root)
    work = root / WORK.relative_to("/")
    if work.is_dir():
        # Where the last look is written down: a computer that has only downloaded has no copy, and so no such folder.
        (root / LOOKED).parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    # Over is what was over at the last look as well: a clock can be years ahead until the network has set it.
    over = min(now, _last_look(root, now)) - DAYS * DAY
    went_back = bool(mark) and mark["state"] == back.RESTORED
    # One that was asked for, or has begun, comes first.
    if mark and (went_back or (mark["made"] <= over and not (root / BOOT / FLAG).exists())):
        forget(root)
    _downloads(root, work, over, went_back)
    new, kept = _new(root), folder.with_name(KEPT)
    if new.exists() and now - new.stat().st_mtime >= HALF_DAYS * DAY:
        if not folder.exists():
            _no_start(root)
        _clear(root)
    if folder.with_name(f"{folder.name}.going").exists():
        forget(root)
    if kept.exists() and kept.stat().st_mtime <= over:
        _remove(kept)
    if not folder.exists() and not kept.exists() and not work.exists():
        (root / LOOKED).unlink(missing_ok=True)


def _downloads(root: Path, work: Path, over: float, went_back: bool) -> None:
    """Some gigabytes of the new release that nobody needs: after the way back to 1.7 (the copy leaves them out, system.py),
    or when nothing has used them for 30 days, such as after "Để sau". Never while an upgrade is armed or under way: its
    journal or the link of the offline update is there then. A look, a download or a rehearsal at work holds the lock that
    main() takes, so it is not here either."""
    if not work.is_dir() or any(os.path.lexists(root / name) for name in back.UPGRADE):
        return
    try:
        used = max(path.lstat().st_mtime for path in [work, *work.iterdir()])
    except OSError:
        return
    if went_back or used <= over:
        UpgradeView(root, work).forget()


def _last_look(root: Path, now: float) -> float:
    """When tidy() was here the last time by the clock of then. Now is written down for the next one."""
    path = root / LOOKED
    try:
        last = float(path.read_text(encoding="ascii"))
    except (OSError, ValueError):
        last = 0.0
    if path.parent.is_dir():
        replace_file(path, f"{now:.0f}\n", None)
    return last


def _for_everybody(root: Path) -> tuple[Way | None, int]:
    """The copy is for root alone, and the Update Center runs as the person. What the upgrade has written for the page of the
    first login says enough: the kind, until when, and how much it takes (after.py)."""
    try:
        told = json.loads((root / endings.RESULT).read_text(encoding="utf-8"))["way"]
        way = Way(told["kind"], made=int(told["until"]) - DAYS * DAY)
        there = way.kind in (COPY, TIMESHIFT) and time.time() < told["until"] and (root / FOLDER).is_dir()
        return (way if there else None), int(told.get("bytes", 0))
    except (OSError, KeyError, TypeError, ValueError):
        return None, 0


def main(argv: Sequence[str], root: Path = Path("/")) -> int:
    """way-back --state | --go-back | --restart | --forget | --tidy, for the Update Center, for the button of the page at the
    login, and for the timer. --state answers with JSON. --go-back has the next start bring the old system back, and
    --restart does that and restarts the computer. 0 done, 3 there is no way back, 5 the upgrade is at work."""
    if len(argv) != 1 or argv[0] not in ("--state", "--go-back", "--restart", "--forget", "--tidy"):
        print(main.__doc__, file=sys.stderr)
        return 2
    if argv[0] == "--state":
        way = exists(root)
        if way is None:
            way, taken = _for_everybody(root)
        else:
            taken = system.size_of(root / FOLDER)
        if way is None:
            print(json.dumps({"kind": NONE}))
            return 0
        title, question, until = offer(way, language(os.environ), taken)
        print(json.dumps({"kind": way.kind, "made": way.made, "days_left": way.days_left(), "bytes": taken, "armed": way.armed,
                          "title": title, "question": question, "until": until}))
        return 0
    made = journal.read(root)
    in_the_middle = made is not None and made.stage != journal.ARM
    with only_one.opened(root) as lock:
        if not (only_one.taken_from_the_engine(lock) if in_the_middle and argv[0] == "--restart" else only_one.taken(lock)):
            return 5
        try:
            if argv[0] in ("--go-back", "--restart"):
                if made is not None and not in_the_middle:
                    # The upgrade has yet to begin: it can be called off, and there is nothing to go back from.
                    return 5
                restore_at_next_start(root)
                if in_the_middle and made.edition:
                    # In the middle of the upgrade: a start that does not get there asks, and does not go on by itself.
                    made.stage = journal.BACK
                    journal.write(root, made)
                if argv[0] == "--restart":
                    subprocess.run(["systemctl", "--no-block", "reboot"], stdin=subprocess.DEVNULL, check=False)
            elif argv[0] == "--forget":
                forget(root)
            else:
                tidy(root)
        except WayBackFailed as error:
            print(error, file=sys.stderr)
            return 3
    return 0
