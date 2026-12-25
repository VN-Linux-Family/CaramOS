"""Whether the disks have room for an install, before it starts.

An install that runs out of room halfway leaves dpkg broken, and every later install fails until it is fixed. Driver
Check measures what APT will download and unpack (caramos_driver_check.helper.needs) and checks it here; automatic
updates (caramos_ota.auto_update) check a fixed estimate, as the migrations decide what they install.
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable
from dataclasses import dataclass

MIB = 1024 * 1024
# Room kept beyond APT's own figures: the NVIDIA modules are linked while installing and are in no
# Installed-Size (about 200 MiB for 580), and a nearly full file system (btrfs above all) fails before it
# reaches zero. Asking for a little too much only means freeing a little more; too little breaks dpkg.
ROOT_MARGIN = 1024 * MIB
BOOT_MARGIN = 32 * MIB
# vmlinuz, System.map and config of one kernel, which sit in /boot next to its initramfs.
KERNEL_FILES = 64 * MIB


@dataclass(frozen=True)
class Needs:
    """What an install takes, as APT resolves it: bytes to download, bytes unpacked, the kernels it adds, the most that
    one package has on the disk twice while dpkg unpacks it, and whether it brings a driver that DKMS builds."""

    download: int
    installed: int
    kernels: tuple[str, ...] = ()
    twice: int = 0
    drivers: bool = False


@dataclass(frozen=True)
class Shortage:
    """A file system (by its mount point) without room for the install."""

    path: str
    need: int
    free: int


def mount_point(path: str, stat: Callable = os.stat) -> str:
    """The mount point of the file system path is on: its highest parent on the same device."""

    path = os.path.abspath(path)
    device = stat(path).st_dev
    while path != "/":
        parent = os.path.dirname(path)
        if stat(parent).st_dev != device:
            break
        path = parent
    return path


def shortages(need: Needs, archives: str, initramfs: int, *, stat: Callable = os.stat,
              statvfs: Callable = os.statvfs, margin: int = ROOT_MARGIN,
              archives_margin: int = 0) -> list[Shortage]:
    """The file systems that lack room for the install.

    / takes the unpacked files, the archive cache the download, and /boot an initramfs for each new kernel plus
    the rebuilt one of the running kernel (the NVIDIA and DKMS packages rebuild it). When they share a file
    system, their needs add up there. margin: the room to keep on / beyond that. archives_margin: the same on the
    file system of the archive cache, when that is another one: dpkg writes its own files there too (/var).
    """

    wanted = (
        ("/", max(need.installed, 0) + margin),
        ("/boot", len(need.kernels) * (initramfs + KERNEL_FILES) + initramfs + BOOT_MARGIN),
        (archives, need.download),
    )
    totals: dict[int, list] = {}
    for path, size in wanted:
        try:
            device = stat(path).st_dev
        except OSError:
            continue
        if device in totals:
            totals[device][1] += size
        else:
            totals[device] = [path, size + (archives_margin if path == archives else 0)]
    found = []
    for path, size in totals.values():
        info = statvfs(path)
        free = info.f_bavail * info.f_frsize
        if size > free:
            found.append(Shortage(mount_point(path, stat), size, free))
    return found


def detail(shortages: list[Shortage]) -> str:
    """The first shortage as "<mount point> <MiB still needed>", rounded up: "/ 740". The Update Center (plan 4b
    Task 8) and the start-up path (Task 3) read it; "" when there is none."""

    if not shortages:
        return ""
    first = shortages[0]
    return f"{first.path} {math.ceil(max(first.need - first.free, 0) / MIB)}"


def megabytes_to_free(short: int) -> int:
    """The MB that a person is asked to free for a shortage of so many: a round number with some to spare. The shortage
    is measured right after apt's cache was emptied, and apt writes some 60 MB of it again: somebody who freed exactly
    404 MB was asked for 49 more (TC-HO-07a, 25/12/2026)."""

    return -(-(short + 100) // 50) * 50
