"""A copy of this computer that can be thrown away (design 4.6): the rehearsal converts it before the real one is touched.

Nothing is copied. Over every file system of the system and of the homes lies an overlay: reading goes through to the real
files, and what is written lands in a folder of ours. The copy has processes, a network, names and mounts of its own:

- no network device is up, and no socket of the host is in reach: /run, /tmp and /dev/shm are empty, so there is no
  system bus and no systemd, and maintainer scripts do what they do on a computer that is being installed;
- /dev has no disk, /boot/efi is an empty folder, and other disks and network drives are not there;
- the programs that write the boot loader are stand-ins, which note how they were called (STAND_INS);
- root in there may not mount, load a module or a profile of AppArmor, or set the clock.

What it cannot show, because of that: whether a service starts, whether the boot loader takes the new menu, and what a
session does with a screen.

A namespace ends with its first process, and that one ends with the engine, however the engine ends. Only then is the
folder deleted (clean): as long as the copy stands, a path in the folder could lead to the real side.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import stat
import subprocess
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
OVERLAY = "redirect_dir=on,index=off,metacopy=off,volatile"
DEVICES = ("null", "zero", "full", "random", "urandom", "tty")
# In its own processes the copy could still set the values of the real kernel.
READ_ONLY = ("proc/sys", "proc/sysrq-trigger", "proc/irq", "proc/bus")
FORBIDDEN = ("sys_admin", "sys_module", "sys_rawio", "sys_boot", "sys_time", "mknod", "mac_admin", "mac_override", "syslog",
             "audit_control", "linux_immutable", "bpf", "perfmon")
ENVIRONMENT = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LC_ALL": "C.UTF-8",
               "SHELL": "/bin/sh"}
# The nicest, and the disk only when nobody else wants it: the person goes on working meanwhile. setpriv has the kernel kill
# unshare when the engine dies, and unshare has it kill the first process of the namespace.
APART = ("nice", "-n", "19", "ionice", "-c", "3", "setpriv", "--pdeathsig", "KILL", "unshare", "--mount", "--propagation",
         "private", "--pid", "--fork", "--kill-child=KILL", "--ipc", "--uts", "--net")

CALLS = Path("run/caramos-convert/stand-ins")
# What each program of the boot loader answers in the copy.
STAND_INS = {"/usr/sbin/update-grub": "", "/usr/sbin/grub-install": "", "/usr/sbin/grub-probe": "ext2", "/usr/bin/efibootmgr": ""}
STAND_IN = """\
#!/bin/sh
# A rehearsal of caramos-convert: the boot loader of the computer stays as it is.
echo "$0 $*" >> /{calls}
echo "{answer}"
"""
# invoke-rc.d and systemctl's helpers ask it before they start or stop a service: 101 is "not allowed".
POLICY = Path("usr/sbin/policy-rc.d")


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
        if mount.kind not in DISKS or not (mount.place == Path("/") or inside or mount in holding):
            continue
        # The options of an overlay take none of these in a path.
        if any(letter in str(mount.place) for letter in ":,\\") or any(mount.place.is_relative_to(path) for path in NOT_THESE):
            log.info("the copy is without %s", mount.place)
            continue
        found.append(mount)
    return found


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

    def __init__(self, root: Path, layers: list[Layer]) -> None:
        self.root, self.layers = root, layers

    def changes(self, below: Path | None = None) -> Iterator[Change]:
        """All of them, or those on the way to a folder and below it."""
        for layer in self.layers:
            yield from read(layer, below)

    def reaches(self, home: Path) -> bool:
        """Whether a home, by its real path, is in one of the layers and not behind a mount that has none."""
        found = holds(mounts(Path("/proc/self/mountinfo").read_text(encoding="utf-8")), home)
        return found is not None and any(layer.place == found.place for layer in self.layers)

    def command(self, *command: str) -> list[str]:
        """The command, in the copy."""
        return ["chroot", str(self.root), "setpriv", f"--bounding-set={','.join(f'-{name}' for name in FORBIDDEN)}", *command]


def build(folder: Path, homes: Iterable[Path]) -> Copy:
    """Make the copy below `folder`. Only in a mount namespace of our own: APART. TrialError when the system has a file
    system that cannot be copied so. A home of its own that cannot is left out."""
    everything = mounts(Path("/proc/self/mountinfo").read_text(encoding="utf-8"))
    chosen = wanted(everything, homes)
    root, secret = folder / "copy", folder / "memory"
    for path in (root, secret):
        path.mkdir(mode=0o700)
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
                raise
            log.warning("the copy is without %s: %s", mount.place, error)
            continue
        layers.append(layer)
    _own_folders(root)
    _stand_ins(root)
    return Copy(root, layers)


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
    """/run, /tmp, /dev, /proc and /sys of the copy."""
    for name, mode in (("run", "755"), ("tmp", "1777"), ("dev", "755")):
        _mount("-t", "tmpfs", "-o", f"mode={mode},nosuid", "tmpfs", str(root / name))
    for name, mode in (("run/lock", 0o1777), ("run/user", 0o755), ("run/caramos-convert", 0o755), ("dev/shm", 0o1777),
                       ("dev/pts", 0o755)):
        (root / name).mkdir()
        (root / name).chmod(mode)
    _mount("-t", "tmpfs", "-o", "mode=1777,nosuid,nodev", "tmpfs", str(root / "dev/shm"))
    _mount("-t", "devpts", "-o", "newinstance,ptmxmode=0666,mode=620,nosuid,noexec", "devpts", str(root / "dev/pts"))
    for name in DEVICES:
        (root / "dev" / name).touch()
        _mount("--bind", f"/dev/{name}", str(root / "dev" / name))
    for name, target in (("ptmx", "pts/ptmx"), ("fd", "/proc/self/fd"), ("stdin", "/proc/self/fd/0"),
                         ("stdout", "/proc/self/fd/1"), ("stderr", "/proc/self/fd/2")):
        (root / "dev" / name).symlink_to(target)
    _mount("-t", "proc", "-o", "nosuid,nodev,noexec", "proc", str(root / "proc"))
    for name in READ_ONLY:
        if (root / name).exists():
            _mount("--bind", str(root / name), str(root / name))
            _mount("-o", "remount,bind,ro", str(root / name))
    _mount("-t", "sysfs", "-o", "ro,nosuid,nodev,noexec", "sysfs", str(root / "sys"))


def _stand_ins(root: Path) -> None:
    """Diverted, or an update of the package would bring the real program back in the middle of the rehearsal."""
    for name, answer in STAND_INS.items():
        place = root / name.lstrip("/")
        if not os.path.lexists(place):
            continue
        done = subprocess.run(["chroot", str(root), "dpkg-divert", "--local", "--no-rename", "--divert", f"{name}.caramos-convert",
                               "--add", name], env=ENVIRONMENT, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
        if done.returncode:
            log.warning("%s has another diversion: %s", name, done.stderr.strip())
        _script(place, STAND_IN.format(calls=CALLS, answer=answer))
    (root / CALLS).touch()
    _script(root / POLICY, "#!/bin/sh\nexit 101\n")


def _script(place: Path, text: str) -> None:
    # Not written into: it can be a link to a program that something else needs.
    place.unlink(missing_ok=True)
    place.write_text(text, encoding="utf-8")
    place.chmod(0o755)


def calls(root: Path) -> list[str]:
    """How the programs of the boot loader were called in the copy."""
    try:
        return (root / CALLS).read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []


def _mount(*arguments: str) -> None:
    done = subprocess.run(["mount", *arguments], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    if done.returncode:
        raise TrialError(done.stderr.strip() or f"mount {' '.join(arguments)}: {done.returncode}")


# -- the end -----------------------------------------------------------------------------------------------------------
def make_folder(root: Path) -> Path:
    """The empty folder of a new rehearsal: nobody but root looks into it, for the settings of every account are in there."""
    folder = root / FOLDER
    folder.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    folder.mkdir(mode=0o700)
    return folder


def clean(root: Path, seconds: float = GONE_SECONDS) -> bool:
    """Delete what a rehearsal has left, whenever and however it ended. False when its namespace still stands after
    `seconds`: nothing is deleted then, and the next start does it.

    rm follows no link and goes into no other file system. In here nothing of the copy is mounted in any case: its mounts
    were in a namespace that is gone."""
    folder = root / FOLDER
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
