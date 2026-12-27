"""A copy of this computer that can be thrown away (design 4.6): the rehearsal converts it before the real one is touched.

Nothing is copied. Over every file system of the system and of the homes lies an overlay: reading goes through to the real
files, and what is written lands in a folder of ours. The copy has processes, a network, names and mounts of its own:

- no network device is up, and no socket of the host is in reach: /run, /tmp and /dev/shm are empty, so there is no
  system bus and no systemd, and maintainer scripts do what they do on a computer that is being installed;
- /dev has no disk, /boot/efi is an empty folder, and other disks and network drives are not there;
- the programs that write the boot loader, and the one that loads the profiles of AppArmor, are stand-ins, which note how
  they were called (STAND_INS);
- root in there may not mount, load a module or a profile of AppArmor, or set the clock.

Two things keep it from the real files, each without the other. Every command of the copy runs where the real / is not
mounted at all (enter): also /proc/1/root leads to nothing but the copy. And around the copy, where this module works,
all real mounts are read-only from the moment the overlays stand (build): a path that leads out of the copy, as an
absolute link does when it is followed from outside, ends in an error and not in a real file.

What stays open: it is the kernel of the computer, and its memory, processor and disk space. A script that uses a hole of
the kernel gets out, as from every container.

What it cannot show, because of all that: whether a service starts, whether the boot loader takes the new menu, and what a
session does with a screen.

A namespace ends with its first process, and that one ends with the engine, however the engine ends. Only then is the
folder deleted (clean): as long as the copy stands, a path in the folder could lead to the real side.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from .changes import Change, Layer, read

log = logging.getLogger("caramos_convert")

FOLDER = Path("var/cache/caramos-convert/rehearsal")
# How long the end of a namespace may take before its folder stays for the next start.
GONE_SECONDS = 15
# A disk of this computer that can lie under an overlay. An ecryptfs is somebody's encrypted home.
ENCRYPTED = "ecryptfs"
DISKS = ("bcachefs", "btrfs", "ext2", "ext3", "ext4", "f2fs", "jfs", "reiserfs", "tmpfs", "xfs", "zfs", ENCRYPTED)
# Where packages write. Another file system further down is one of the system too: /var/lib, /usr/local.
SYSTEM = tuple(map(Path, ("/boot", "/etc", "/home", "/opt", "/root", "/srv", "/usr", "/var")))
# /boot/efi is of no use without the boot loader, and Docker and Flatpak keep mounts of their own in /var.
NOT_THESE = tuple(map(Path, ("/boot/efi", "/var/lib/docker", "/var/lib/containers", "/var/lib/flatpak", "/var/snap", "/var/lib/snapd")))
# Without these there is no rehearsal: each has to be in a file system that gets an overlay.
NEEDED = tuple(map(Path, ("/", "/boot", "/etc", "/opt", "/usr", "/var", "/var/cache", "/var/lib", "/var/lib/dpkg")))
# nodev: a disk that somebody's folder has a device file for is not in reach either.
OVERLAY = "nodev,redirect_dir=on,index=off,metacopy=off,volatile"
# Made anew, by their numbers: a bind mount would be a way into the real /dev.
DEVICES = {"null": (1, 3), "zero": (1, 5), "full": (1, 7), "random": (1, 8), "urandom": (1, 9), "tty": (5, 0)}
# In its own processes the copy could still set the values of the real kernel.
READ_ONLY = ("proc/sys", "proc/sysrq-trigger", "proc/irq", "proc/bus", "proc/acpi", "proc/fs", "proc/scsi", "proc/mtrr")
# By their numbers in linux/capability.h. dac_read_search opens a file by its number, past every path; without it root
# still reads everything (dac_override).
FORBIDDEN = {"dac_read_search": 2, "linux_immutable": 9, "sys_module": 16, "sys_rawio": 17, "sys_admin": 21, "sys_boot": 22,
             "sys_time": 25, "mknod": 27, "audit_control": 30, "mac_override": 32, "mac_admin": 33, "syslog": 34,
             "perfmon": 38, "bpf": 39}
ENVIRONMENT = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LC_ALL": "C.UTF-8",
               "SHELL": "/bin/sh"}
# The nicest, and the disk only when nobody else wants it: the person goes on working meanwhile. setpriv has the kernel kill
# unshare when the engine dies, and unshare has it kill the first process of the namespace.
#
# slave, not private: the namespace has a copy of every mount of the computer. With private a USB stick that the person
# unmounts would stay mounted in here; the desktop says it can be pulled, and what was still in memory is not on it.
# slave takes over what the computer unmounts, and gives nothing back.
APART = ("nice", "-n", "19", "ionice", "-c", "3", "setpriv", "--pdeathsig", "KILL", "unshare", "--mount", "--propagation",
         "slave", "--pid", "--fork", "--kill-child=KILL", "--ipc", "--uts", "--net")
# The way of a command into the copy that stands, with processes and mounts of its own once more.
INTO = ("unshare", "--mount", "--propagation", "slave", "--pid", "--fork", "--kill-child=KILL", "/usr/bin/python3", "-IBc", """\
import sys
sys.path.insert(0, sys.argv[1])
from caramos_convert import trial
sys.exit(trial.enter(sys.argv[2], sys.argv[3:]))
""", str(Path(__file__).resolve().parents[1]))

CALLS = Path("run/caramos-convert/stand-ins")
# What each of these programs answers in the copy.
# grub-multi-install belongs to the signed GRUB of a computer with UEFI. It looks for the partition that the
# computer starts from, and the copy has no disks: the package would fail on every such computer.
# Nobody in the copy may load a profile of AppArmor. The scripts of Debian's packages go on without one; pgAdmin's ends with
# an error, and the computer would be refused although nothing is wrong with it.
STAND_INS = {"/usr/sbin/apparmor_parser": "", "/usr/sbin/update-grub": "", "/usr/sbin/grub-install": "", "/usr/lib/grub/grub-multi-install": "",
             "/usr/sbin/grub-probe": "ext2", "/usr/bin/efibootmgr": ""}
STAND_IN = """\
#!/bin/sh
# A rehearsal of caramos-convert: the computer itself stays as it is.
echo "$0 $*" >> /{calls}
echo "{answer}"
"""
# invoke-rc.d and systemctl's helpers ask it before they start or stop a service: 101 is "not allowed".
POLICY = Path("usr/sbin/policy-rc.d")
POLICY_TEXT = "#!/bin/sh\nexit 101\n"
# The folder of the copy on its stage.
NAME = "copy"


class TrialError(Exception):
    """There is no copy; the text says why."""


# -- which file systems ------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Mount:
    place: Path
    kind: str


def mounts(text: str) -> list[Mount]:
    """What /proc/self/mountinfo says. Of two mounts at one place the last one is seen."""
    found: dict[Path, str] = {}
    for line in text.splitlines():
        before, _, after = line.partition(" - ")
        place = re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), before.split()[4])
        found.pop(Path(place), None)
        found[Path(place)] = after.split()[0]
    return [Mount(place, kind) for place, kind in found.items()]


def wanted(all_mounts: Iterable[Mount], homes: Iterable[Path]) -> list[Mount]:
    """The file systems that get an overlay, each after the one it is mounted in."""
    all_mounts = sorted(all_mounts, key=lambda mount: len(mount.place.parts))
    holding = {holds(all_mounts, home) for home in homes}
    found: list[Mount] = []
    for mount in all_mounts:
        inside = any(mount.place.is_relative_to(folder) for folder in SYSTEM)
        if not (mount.place == Path("/") or inside or mount in holding):
            continue
        if mount.kind not in DISKS:
            log.info("the copy is without %s, a %s", mount.place, mount.kind)
            continue
        # The options of an overlay take none of these in a path.
        if any(letter in str(mount.place) for letter in ":,\\") or any(mount.place.is_relative_to(path) for path in NOT_THESE):
            log.info("the copy is without %s", mount.place)
            continue
        found.append(mount)
    return found


def _need_all(all_mounts: list[Mount], chosen: list[Mount]) -> None:
    """TrialError when packages write in a file system that gets no overlay: in the copy there would be an empty folder,
    and what a rehearsal says about that is worth nothing."""
    for mount in without_copy(all_mounts, chosen):
        raise TrialError(f"{mount.place} is a file system of the kind {mount.kind}, which cannot be copied so")


def without_copy(all_mounts: list[Mount], chosen: list[Mount]) -> list[Mount]:
    """The file systems without which there is no rehearsal, and that get no overlay. checks.py asks for them before the
    yes."""
    needed = dict.fromkeys(holds(all_mounts, path) for path in NEEDED)
    return [mount for mount in needed if mount is not None and mount not in chosen]


def _is_somebodys(place: Path) -> bool:
    """Whether a file system is that of one home, and the system can do without it."""
    return Path("/home") in place.parents or place != Path("/") and not any(place.is_relative_to(path) for path in SYSTEM)


def holds(all_mounts: Iterable[Mount], path: Path) -> Mount | None:
    """The file system that a path is in."""
    return max((mount for mount in all_mounts if path.is_relative_to(mount.place)), key=lambda mount: len(mount.place.parts),
               default=None)


# -- the copy ----------------------------------------------------------------------------------------------------------
class Copy:
    """A copy that stands. `root` is its / seen from outside, `inside` the same seen from a command in it, and `real` is
    the / of the computer that it is a copy of."""

    real, inside, environment = Path("/"), Path("/"), ENVIRONMENT

    def __init__(self, stage: Path, layers: list[Layer]) -> None:
        self.stage, self.root, self.layers = stage, stage / NAME, layers

    def changes(self, below: Path | None = None) -> Iterator[Change]:
        """All of them, or those on the way to a folder and below it."""
        for layer in self.layers:
            yield from read(layer, below)

    def reaches(self, home: Path) -> bool:
        """Whether a home, by its real path, is in one of the layers and not behind a mount that has none."""
        found = holds(_mounted(), home)
        return found is not None and any(layer.place == found.place for layer in self.layers)

    def command(self, *command: str) -> list[str]:
        """The command, in the copy."""
        return [*INTO, str(self.stage), *command]


def build(folder: Path, homes: Iterable[Path]) -> Copy:
    """Make the copy below `folder`. Only in a mount namespace of our own: APART. TrialError when the system has a file
    system that cannot be copied so. A home of its own that cannot is left out."""
    everything = _mounted()
    # systemd can lay one file over another, such as /etc/machine-id: the copy has the one below.
    chosen = [mount for mount in wanted(everything, homes) if mount.place.is_dir()]
    _need_all(everything, chosen)
    # The stage is all that a command of the copy could find outside of the copy: one folder, with the copy in it.
    stage, secret = folder / "stage", folder / "memory"
    for path in (stage, secret):
        path.mkdir(mode=0o700)
    _mount("-t", "tmpfs", "-o", "mode=755", "tmpfs", str(stage))
    root = stage / NAME
    root.mkdir()
    # What an encrypted home holds is never written to the disk in the clear.
    _mount("-t", "tmpfs", "-o", "mode=700", "tmpfs", str(secret))
    layers = []
    for number, mount in enumerate(chosen):
        below = (secret if mount.kind == ENCRYPTED else folder) / str(number)
        upper, work = below / "upper", below / "work"
        for path in (below, upper, work):
            path.mkdir(mode=0o700)
        shutil.copystat(mount.place, upper)
        os.chown(upper, mount.place.stat().st_uid, mount.place.stat().st_gid)
        layer = Layer(mount.place, mount.place, upper, _hide(folder, mount.place, upper, holds(chosen, folder) == mount))
        target = root / mount.place.relative_to("/")
        try:
            _mount("-t", "overlay", "-o", f"lowerdir={mount.place},upperdir={upper},workdir={work},{OVERLAY}", "overlay",
                   str(target))
        except TrialError as error:
            if not _is_somebodys(mount.place):
                raise TrialError(f"{mount.place}: {error}") from None
            log.warning("the copy is without %s: %s", mount.place, error)
            continue
        layers.append(layer)
    # An overlay has mounts of its own for its folders, so it goes on writing.
    _read_only(Path("/"), True)
    _read_only(stage, False)
    _own_folders(root)
    _mount("-o", "remount,bind,ro", str(stage))
    copy = Copy(stage, layers)
    _stand_ins(copy)
    return copy


def _mounted() -> list[Mount]:
    return mounts(Path("/proc/self/mountinfo").read_text(encoding="utf-8"))


def _hide(folder: Path, place: Path, upper: Path, holds_it: bool) -> Path | None:
    """The folder of the copy is not in the copy, which would go round in a circle: a device 0/0 in the upper layer says
    that it is gone."""
    if not holds_it:
        return None
    here = upper
    for part in folder.relative_to(place).parts[:-1]:
        below = place / (here / part).relative_to(upper)
        here = here / part
        here.mkdir()
        shutil.copystat(below, here)
        os.chown(here, below.stat().st_uid, below.stat().st_gid)
    os.mknod(here / folder.name, stat.S_IFCHR, 0)
    return folder


def _own_folders(root: Path) -> None:
    """/run, /tmp, /dev and /sys of the copy. Each command has a /proc of its own: enter()."""
    for name, mode in (("run", "755"), ("tmp", "1777"), ("dev", "755")):
        _mount("-t", "tmpfs", "-o", f"mode={mode},nosuid", "tmpfs", str(root / name))
    for name, mode in (("run/lock", 0o1777), ("run/user", 0o755), ("run/caramos-convert", 0o755), ("dev/shm", 0o1777),
                       ("dev/pts", 0o755)):
        (root / name).mkdir()
        (root / name).chmod(mode)
    _mount("-t", "tmpfs", "-o", "mode=1777,nosuid,nodev", "tmpfs", str(root / "dev/shm"))
    _mount("-t", "devpts", "-o", "newinstance,ptmxmode=0666,mode=620,nosuid,noexec", "devpts", str(root / "dev/pts"))
    for name, numbers in DEVICES.items():
        os.mknod(root / "dev" / name, stat.S_IFCHR, os.makedev(*numbers))
        (root / "dev" / name).chmod(0o666)
    for name, target in (("ptmx", "pts/ptmx"), ("fd", "/proc/self/fd"), ("stdin", "/proc/self/fd/0"),
                         ("stdout", "/proc/self/fd/1"), ("stderr", "/proc/self/fd/2")):
        (root / "dev" / name).symlink_to(target)
    _mount("-t", "sysfs", "-o", "ro,nosuid,nodev,noexec", "sysfs", str(root / "sys"))


def _stand_ins(copy: Copy) -> None:
    """Diverted, or an update of the package would bring the real program back in the middle of the rehearsal. Written by a
    command of the copy: seen from there, a link on the way leads to the file of the copy."""
    # Not written into the program: it can be a link to one that something else needs.
    lines = ["set -eu", 'put() { printf %s "$2" > "$1.new"; chmod 755 "$1.new"; mv -fT "$1.new" "$1"; }', f": > /{CALLS}"]
    for name, answer in STAND_INS.items():
        place, text = shlex.quote(name), shlex.quote(STAND_IN.format(calls=CALLS, answer=answer))
        lines.append(f"if [ -e {place} ] || [ -L {place} ]; then "
                     f"dpkg-divert --local --no-rename --divert {place}.caramos-convert --add {place} >&2 || :; put {place} {text}; fi")
    lines.append(f"put /{POLICY} {shlex.quote(POLICY_TEXT)}")
    done = subprocess.run(copy.command("sh", "-c", "\n".join(lines)), env=copy.environment, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, errors="replace", check=False)
    if done.returncode:
        raise TrialError(f"the stand-ins: {done.stderr.strip() or done.returncode}")
    # Such as another diversion of the same program.
    if done.stderr.strip():
        log.info("the stand-ins: %s", done.stderr.strip())


def calls(root: Path) -> list[str]:
    """How the programs of STAND_INS were called in the copy."""
    try:
        return (root / CALLS).read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []


def _mount(*arguments: str) -> None:
    done = subprocess.run(["mount", *arguments], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    if done.returncode:
        raise TrialError(done.stderr.strip() or f"mount {' '.join(arguments)}: {done.returncode}")


# -- what neither Python nor mount(8) of noble does ---------------------------------------------------------------------
# linux/mount.h, linux/prctl.h, linux/capability.h.
AT_FDCWD, AT_RECURSIVE, MOUNT_ATTR_RDONLY, MNT_DETACH = -100, 0x8000, 1, 2
PR_CAPBSET_DROP, CAPABILITY_VERSION_3 = 24, 0x20080522


class _MountAttributes(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in ("set", "clear", "propagation", "userns")]


def _call(name: str, *arguments: object) -> None:
    """A function of the C library that says -1 when it fails."""
    if getattr(ctypes.CDLL(None, use_errno=True), name)(*arguments) == -1:
        raise TrialError(f"{name}: {os.strerror(ctypes.get_errno())}")


def _read_only(place: Path, yes: bool) -> None:
    """This mount and all below it, in one step, also those that another mount covers and those that root may not look
    into (FUSE): it is asked of the mount and never of its file system, so there is no kind that cannot do it."""
    change = _MountAttributes(MOUNT_ATTR_RDONLY if yes else 0, 0 if yes else MOUNT_ATTR_RDONLY)
    _call("mount_setattr", AT_FDCWD, os.fsencode(place), AT_RECURSIVE, ctypes.byref(change), ctypes.c_size_t(ctypes.sizeof(change)))


def _give_up(numbers: Iterable[int]) -> None:
    """These capabilities, for this process and all that it starts."""
    header, data = (ctypes.c_uint32 * 2)(CAPABILITY_VERSION_3, 0), (ctypes.c_uint32 * 6)()
    _call("capget", header, data)
    for number in numbers:
        _call("prctl", PR_CAPBSET_DROP, ctypes.c_ulong(number), 0, 0, 0)
        # Three words (effective, permitted, inheritable) for the first 32 of them, then three for the others.
        for word in range(3):
            data[number // 32 * 3 + word] &= ~(1 << number % 32)
    _call("capset", header, data)


def enter(stage: str, command: list[str]) -> int:
    """Run a command in the copy, and say how it ended. This is the first process of its namespace (INTO), so nothing that
    the command has left in the background outlives it.

    Its / is the stage, the real one is gone from the namespace, and the command works in a chroot below it. So for a
    maintainer script it is what an installation has always been: /proc/1/root is another folder than its own /, and
    systemctl and ischroot take it for a chroot."""
    proc = Path(stage, NAME, "proc")
    _mount("-t", "proc", "-o", "nosuid,nodev,noexec", "proc", str(proc))
    for name in READ_ONLY:
        place = proc.parent / name
        if place.exists():
            _mount("--bind", str(place), str(place))
            _mount("-o", "remount,bind,ro", str(place))
    os.chdir(stage)
    # The old / lies on the new one then, and goes (pivot_root(2), "pivot_root(".", ".")").
    _call("pivot_root", b".", b".")
    _call("umount2", b".", MNT_DETACH)
    os.chdir("/")
    _give_up(FORBIDDEN.values())
    child = os.fork()
    if child == 0:
        try:
            os.chroot(NAME)
            os.chdir("/")
            os.execvp(command[0], command)
        except OSError as error:
            print(f"{command[0]}: {error.strerror}", file=sys.stderr, flush=True)
        finally:
            os._exit(127)
    while True:
        # Everybody whose parent has ended comes here too.
        ended, status = os.wait()
        if ended == child:
            code = os.waitstatus_to_exitcode(status)
            return code if code >= 0 else 128 - code


# -- the end -----------------------------------------------------------------------------------------------------------
def make_folder(root: Path, name: Path = FOLDER) -> Path:
    """The empty folder of a new rehearsal: nobody but root looks into it, for the settings of every account are in there.
    `name`: caramos-upgrade has one of its own."""
    folder = root / name
    folder.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    folder.mkdir(mode=0o700)
    return folder


def clean(root: Path, seconds: float = GONE_SECONDS, name: Path = FOLDER) -> bool:
    """Delete what a rehearsal has left, whenever and however it ended. False when its namespace still stands after
    `seconds`: nothing is deleted then, and the next start does it.

    rm follows no link and goes into no other file system. In here nothing of the copy is mounted in any case: its mounts
    were in a namespace that is gone."""
    folder = root / name
    if not os.path.lexists(folder):
        return True
    end = time.monotonic() + seconds
    while _stands(folder):
        if time.monotonic() >= end:
            log.error("the copy still stands, so %s stays", folder)
            return False
        time.sleep(0.1)
    done = subprocess.run(["rm", "-rf", "--one-file-system", "--preserve-root=all", "--", str(folder)], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, check=False)
    if done.returncode:
        log.error("rm: %s", done.stderr.strip())
    return done.returncode == 0


def _stands(folder: Path) -> bool:
    """Whether some process has a mount that uses the folder."""
    name = re.sub(r"[\s\\]", lambda match: f"\\{ord(match[0]):03o}", str(folder)).encode()
    for process in Path("/proc").iterdir():
        if process.name.isdigit():
            try:
                if name in (process / "mountinfo").read_bytes():
                    return True
            except OSError:
                # It has ended meanwhile.
                continue
    return False
