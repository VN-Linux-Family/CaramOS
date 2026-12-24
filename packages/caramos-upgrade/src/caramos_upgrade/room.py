"""The room on the disks, for checks.py: what the trial run and the upgrade need, and what a copy of the system takes."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Iterable
from pathlib import Path

from caramos_convert import checks as convert_checks
from caramos_convert import rehearse, timeshift
from caramos_convert.checks import MIB, SPARE
from caramos_convert.view import Simulation

from .view import UpgradeView

# For /boot: the new kernel with its lists, and two initrds, because the old one is written anew beside itself. Mint's tool
# takes the sizes that are there. Those of the new release are larger: an initrd of 82 MB became one of 95, and the kernel
# with its lists has 28 (2026-12-24). The initrd's is for a computer that has none yet.
KERNEL_BYTES, INITRD_BYTES, INITRD_MORE = 30 * MIB, 175 * MIB, 20
# How much more a whole upgrade takes on the disk than its packages say, in percent: each of 300,000 files ends in a block
# that is not full, and the programs of the packages write caches. It was 11 on a fresh CaramOS 1.7 (2026-12-24).
MORE = 15
# What the copy of the system before the upgrade leaves out. It can be made again, no package has files in it, or it is a
# world of its own that the upgrade does not touch.
COPY_LEAVES_OUT = ("home", "swapfile", "swap.img", "timeshift", "tmp", "lost+found", "var/tmp", "var/cache", "var/lib/caramos-upgrade",
                   "var/lib/flatpak", "var/lib/docker", "var/lib/libvirt/images", "var/lib/snapd")
# What Timeshift leaves out of its copies, unless the person has said otherwise: much less than we do. It copies Flatpak and
# snap programs, and the files that the upgrade has downloaded.
TIMESHIFT_LEAVES_OUT = ("home", "swapfile", "timeshift", "tmp", "lost+found", "var/lib/docker", "var/cache/apt/archives", "var/crash")


def rehearsal_bytes(view: UpgradeView, simulation: Simulation) -> int:
    return rehearse.room(view, simulation) * (100 + MORE) // 100


def too_full(root: Path, simulation: Simulation, rehearsal: int, copy: int) -> list[tuple[str, int, int]]:
    """Each file system without enough room: its first folder, the bytes it needs, the bytes that are free.

    The files that were downloaded stay to the end. Beside them there is first the copy of the rehearsal, which goes
    again, and then the copy of the system (`copy`) with what the new packages take more: the greater one counts."""
    download, growth = simulation.download_bytes, max(0, simulation.disk_bytes)
    initrd = max((path.stat().st_size for path in (root / "boot").glob("initrd.img-*") if not path.is_symlink()),
                 default=INITRD_BYTES)
    boot = KERNEL_BYTES + 2 * initrd * (100 + INITRD_MORE) // 100
    # Folder -> bytes while the rehearsal runs, and while the upgrade does.
    needs = {"/": (SPARE, SPARE), "/usr": (0, growth), "/var": (download + rehearsal, download + copy), "/boot": (0, boot)}
    systems: dict[int, tuple[str, int, int, int]] = {}
    for folder, (first, then) in needs.items():
        device, free = convert_checks._file_system(root / folder[1:])
        name, before, after, _ = systems.get(device, (folder, 0, 0, 0))
        systems[device] = (name, before + first, after + then, free)
    return [(name, max(before, after), free) for name, before, after, free in systems.values() if free < max(before, after)]


def copy_bytes(root: Path, with_timeshift: bool, simulation: Simulation) -> int | None:
    """What the copy of the system before the upgrade takes on the disk of the system. None when nobody can tell."""
    if not with_timeshift:
        return system_bytes(root)
    if _timeshift_has_room(root):
        return 0
    size = system_bytes(root, TIMESHIFT_LEAVES_OUT)
    # The files that are still to come lie on the disk by then, and it copies them too.
    return None if size is None else size + simulation.download_bytes


def _timeshift_has_room(root: Path) -> bool:
    """Whether Timeshift's copy needs no room on the disk of the system: it goes to another disk that is here, there is one
    already and the next takes only what is new, or the copies are btrfs's own."""
    settings = json.loads((root / timeshift.SETTINGS).read_text(encoding="utf-8"))
    if str(settings.get("btrfs_mode")).lower() == "true":
        return True
    device = root / "dev/disk/by-uuid" / os.path.basename(settings["backup_device_uuid"].strip())
    if not device.exists():
        return False
    if device.resolve().name not in _system_disks(root):
        return True
    snapshots = root / "timeshift/snapshots"
    return snapshots.is_dir() and any(path.is_dir() for path in snapshots.iterdir())


def _system_disks(root: Path) -> set[str]:
    """The names in /dev of what / is on: with an encrypted disk or LVM also what lies below it."""
    names: set[str] = set()
    try:
        lines = (root / "proc/self/mountinfo").read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return names
    for line in lines:
        before, _, after = line.partition(" - ")
        if before.split()[4] == "/":
            names = {(root / after.split()[1].lstrip("/")).resolve().name}
    new = set(names)
    while new:
        new = {path.name for name in new for path in (root / "sys/class/block" / name / "slaves").glob("*")} - names
        names |= new
    return names


def system_bytes(root: Path, without: Iterable[str] = COPY_LEAVES_OUT) -> int | None:
    """What a copy of the system takes, or None when nobody can tell. `du` stays on the file system of /, as the copy does."""
    command = ["du", "--summarize", "--one-file-system", "--block-size=1",
               *(f"--exclude={root / name}" for name in without), str(root)]
    # A file that goes away meanwhile is an error for du, and the sum is there all the same.
    done = subprocess.run(command, env={**os.environ, "LC_ALL": "C.UTF-8"}, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, errors="replace", check=False)
    size = done.stdout.split("\t")[0]
    return int(size) if size.isdigit() else None
