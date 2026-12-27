"""What of a computer the way back is about: the drives that the packages write to, and what on them stays as the person
has it now, before the upgrade, after it and on the way back. wayback.py copies by these rules, room.py measures by them,
and they are written into the copy, so that back.py puts back exactly what was copied."""

from __future__ import annotations

import contextlib
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from caramos_convert.drives import unescape

from . import back
from .back import EFI_MOUNT, FOLDER, TOP, own, packaged, plain

# Beside the folders at the top that packages have files in (TOP) the links to the kernels. Everything else at the top is
# somebody's own (/data), or is made at each start (/run): the folder is copied, and what is in it stays.
TOP_LINKS = ("*.usr-is-merged", "initrd.img*", "vmlinuz*")
# The mount points of a system, and the folder that the way back mounts the computer at.
PLACES = ("dev", "home", "media", "mnt", "proc", "root", "run", "srv", "sys", "tmp")
# What stays below the folders above. Nothing of the upgrade changes it, or nobody wants it as it was:
STAYS = (
    # the person's own: programs that no package brought, pages, mail, tables of cron, paired devices, fingerprints
    "usr/local", "var/local", "var/www", "var/mail", "var/spool/cron/crontabs", "var/lib/bluetooth", "var/lib/fprint",
    # the data of what somebody has put into /opt
    "var/opt",
    # worlds of their own, often many gigabytes: containers, virtual machines, Flatpak and snap programs
    "var/lib/docker", "var/lib/containerd", "var/lib/containers", "var/lib/lxd", "var/lib/incus", "var/lib/machines",
    # of a virtual machine also what has to fit to its disk: its firmware, its TPM, its list of snapshots
    "var/lib/libvirt/images", "var/lib/libvirt/qemu", "var/lib/libvirt/swtpm", "var/lib/flatpak", "var/lib/snapd",
    # what can be made or fetched again. The other caches are copied: debconf has its answers in one of them.
    "var/tmp", "var/crash", "var/cache/apt/archives", "var/cache/caramos-upgrade", "var/cache/caramos-convert",
    # the log, which journald writes all the time: it goes on, and tells what has happened
    "var/log",
    # the copy itself, and what starts the way back
    "var/lib/caramos-upgrade", "boot/caramos-before",
)
# File systems on a drive that the way back can mount by itself.
KINDS = ("ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "jfs", "vfat")
# File systems that programs mount there for themselves.
VIRTUAL = ("autofs", "overlay", "squashfs", "tmpfs", "ramfs", "nsfs", "binfmt_misc", "fuse.portal", "fuse.lxcfs", "iso9660")
# On the partition of UEFI: the folders of our loader, in any case of letters. The others belong to Windows and its updates,
# or to another Linux.
EFI_FOLDERS = ("ubuntu", "linuxmint", "caramos", "boot")
NO_FOLDERS = ("lost+found", ".snapshots")


class UnknownDrive(RuntimeError):
    """A part of the system is on a drive that nobody could find or mount before the system runs. The message is its folder."""


@dataclass(frozen=True)
class Drive:
    mount: str
    uuid: str
    kind: str
    # For mount: the subvolume of btrfs.
    options: str = ""


def drives(root: Path) -> list[Drive]:
    """The drives that hold the system, that of / first. /boot/efi is one of them when it is mounted."""
    uuids = {}
    with contextlib.suppress(OSError):
        for link in (root / "dev/disk/by-uuid").iterdir():
            uuids[link.resolve().name] = link.name
    found, theirs = {}, own(root)
    for mount, inside, kind, device, options in _mounts(root):
        if kind in VIRTUAL or not _of_the_system(mount) or any(_below(mount, name) for name in theirs):
            continue
        volume = next((word for word in options.split(",") if word.startswith("subvol=")), "") if kind == "btrfs" else ""
        if kind != "btrfs" and inside != "/":
            # A folder that is there twice.
            continue
        uuid = uuids.get((root / device.lstrip("/")).resolve().name, "") if device.startswith("/dev/") else ""
        if kind not in KINDS or not uuid:
            raise UnknownDrive(mount)
        found[mount] = Drive(mount, uuid, kind, volume)
    return [found[mount] for mount in sorted(found)]


def _of_the_system(mount: str) -> bool:
    parts = mount.strip("/").split("/")
    return mount == "/" or (parts[0] in TOP and not any(_below(mount, f"/{name}") for name in STAYS)
                            and (parts[0] != "opt" or len(parts) == 1))


def _below(path: str, folder: str) -> bool:
    return f"{path}/".startswith(f"{folder}/")


def _mounts(root: Path) -> list[tuple[str, str, str, str, str]]:
    """Folder, the folder of the file system that is shown there, kind, device, options of the file system."""
    # /boot/efi can be one that is mounted when somebody looks at it.
    with contextlib.suppress(OSError):
        os.listdir(root / "boot/efi")
    try:
        lines = (root / "proc/self/mountinfo").read_text(encoding="utf-8", errors="surrogateescape").splitlines()
    except OSError:
        return []
    found = []
    for line in lines:
        before, _, after = line.partition(" - ")
        words, more = before.split(), after.split()
        found.append((unescape(words[4]), unescape(words[3]), more[0], unescape(more[1]), more[2] if len(more) > 2 else ""))
    return found


def rules(root: Path, mount: str = "/") -> list[str]:
    """The filters of rsync for one drive, in their order. What they leave out is neither copied nor put back nor deleted."""
    here = mount.rstrip("/")
    if here == EFI_MOUNT:
        ours = [path.name for path in sorted((root / here[1:] / "EFI").glob("*")) if path.name.lower() in EFI_FOLDERS]
        return ["+ /EFI", *(f"+ /EFI/{name}" for name in ours), "- /EFI/*", "- /*"]
    # Another file system in this one, whatever it is.
    left = [*(f"/{name}" for name in STAYS), *own(root), *_swap_files(root), *(name for name, *_ in _mounts(root) if name != mount)]
    # Of a folder the name is copied. Not that of a mount which only its owner may look at (gvfs): rsync would fail there.
    ours = packaged(root)
    found = _in_usr_local([name for name in ours if name.startswith("/usr/local/")], here) if here in ("", "/usr") else []
    found += [f"- {plain(name.removeprefix(here))}{'/*' if name[1:] in STAYS or os.path.isdir(root / name[1:]) else ''}"
             for name in dict.fromkeys(left) if name != here and _below(name, here)]
    found += [f"- /{name}" for name in NO_FOLDERS]
    if here in ("", "/opt"):
        found += [*(f"+ {plain(name.removeprefix(here))}" for name in ours if name.startswith("/opt/")),
                  f"- {'' if here else '/opt'}/*"]
    if not here:
        found += [*(f"- /{name}/*" for name in PLACES)]
        found += [f"+ /{name}" for name in (*TOP, *TOP_LINKS, *PLACES)] + ["- /*"]
    return found


def _in_usr_local(names: list[str], here: str) -> list[str]:
    """These files of packages, and of the folders that they are in nothing else."""
    folders = {str(folder) for name in names for folder in Path(name).parents if str(folder).startswith("/usr/local/")}
    return [*(f"+ {plain(name.removeprefix(here))}" for name in sorted(folders) + names),
            *(f"- {plain(name.removeprefix(here))}/*" for name in sorted(folders))]


def _swap_files(root: Path) -> list[str]:
    try:
        lines = (root / "proc/swaps").read_text(encoding="utf-8", errors="surrogateescape").splitlines()[1:]
    except OSError:
        return []
    return [unescape(words[0]) for words in map(str.split, lines) if len(words) > 1 and words[1] == "file"]


def capabilities(root: Path) -> dict[str, str]:
    """The programs with a right of their own. Timeshift does not copy it."""
    found = {}
    for place in ("usr", "opt"):
        for folder, _, names in os.walk(root / place):
            for name in names:
                path = os.path.join(folder, name)
                with contextlib.suppress(OSError):
                    found[os.path.relpath(path, root)] = os.getxattr(path, back.CAPABILITY, follow_symlinks=False).hex()
    return found


def size(root: Path) -> int | None:
    """What a copy takes, or None when nobody can tell."""
    places = [root / name for name in TOP if (root / name).is_dir() and not (root / name).is_symlink()]
    if (root / "opt") in places:
        places.remove(root / "opt")
        places += [root / name[1:] for name in packaged(root) if name.startswith("/opt/") and (root / name[1:]).exists()]
    if not places:
        return 0
    left = [*STAYS, *(name[1:] for name in _swap_files(root) + own(root))]
    others = [name[1:] for name, *_ in _mounts(root) if name != "/" and not _of_the_system(name)]
    command = ["du", "--summarize", "--total", "--one-file-system", "--block-size=1",
               *(f"--exclude={root / name}" for name in left + others), "--", *map(str, places)]
    # A file that goes away meanwhile is an error for du, and the sum is there all the same.
    done = subprocess.run(command, env={**os.environ, "LC_ALL": "C.UTF-8"}, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, errors="replace", check=False)
    last = done.stdout.strip().rpartition("\n")[2].split("\t")[0]
    return int(last) if last.isdigit() else None


def taken(root: Path) -> int:
    """What an earlier copy has already: whole or cut, the next one goes on with it."""
    return sum(size_of(path) for path in (root / FOLDER, root / f"{FOLDER}.new") if path.is_dir())


def size_of(folder: Path) -> int:
    done = subprocess.run(["du", "--summarize", "--block-size=1", str(folder)], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          errors="replace", check=False)
    first = done.stdout.split("\t")[0]
    return int(first) if first.isdigit() else 0
