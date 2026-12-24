"""The upgrade proper: Mint's and CaramOS's packages, the sources of the computer, the kernel and the menu of the boot.

The rehearsal runs it in a copy of the computer, and later the real upgrade runs the same on the computer itself. Every step
can be done again after a cut: what is done already stays. How it can end (Outcome):

    ""        all of it is done, and finish.py has to look at it
    room      the disk is full
    apt       the packages did not come through, also after a repair; the detail has apt's words
    initrd    the files that start the new kernel could not be made
    grub      the menu of the boot could not be written
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

from caramos_convert import locks
from caramos_convert import view as convert_view
from caramos_convert.journal import sync_folder
from caramos_convert.texts import FULL
from caramos_convert.view import without_credentials

from . import sources
from .view import OUR_FILES, SHARE, UpgradeView

log = logging.getLogger("caramos_upgrade")

CODES = ("room", "apt", "initrd", "grub")
# How often the packages are begun. Between two times dpkg finishes what it can, and apt puts right what is half there.
TRIES = 3
KERNEL = re.compile(r"\blinux-image-(?:unsigned-)?(\d[\w.+~-]*)")
# Where GRUB's packages have written down which disk and which partition the computer starts from.
LOADER_PLACES = ("grub-pc/install_devices", "grub-efi/install_devices")
# Of the words of apt, what the report has room for.
LAST_LINES = 40


@dataclass(frozen=True)
class Outcome:
    code: str = ""
    detail: str = ""


def run(view: UpgradeView, names: Sequence[str], off: Collection[str], removals: Collection[str],
        bar: Callable[[int], None]) -> Outcome:
    """`names`, `off` and `removals` (what the plan takes away) are those of the look, and every file is in the cache. `bar`
    gets the percent."""
    forget_lost_disks(view.root)
    outcome = packages(view, names, removals, lambda percent: bar(percent * 9 // 10))
    if outcome.code:
        return outcome
    # After the packages: a file that is as its package brought it gets its new form from the package, and dpkg asks nothing.
    switch_sources(view.root, off)
    return boot(view.root)


def forget_lost_disks(root: Path) -> None:
    """A computer that got another disk, or whose disk is a clone, still has the name of the old one in debconf. With
    nobody there to answer, GRUB's packages fail over it, and so would the whole upgrade. Without a name the one for UEFI
    takes the partition at /boot/efi, and the one for BIOS leaves on the disk what starts the computer today. Of several
    disks those that are there stay written down."""
    for question in LOADER_PLACES:
        code, _, value = _debconf(root, f"GET {question}").partition(" ")
        names = value.replace(",", " ").split() if code == "0" else []
        there = [name for name in names if (root / name.lstrip("/")).exists()]
        if there != names:
            log.warning("%s names %s, which is not there", question, ", ".join(name for name in names if name not in there))
            _debconf(root, f"SET {question} {', '.join(there)}" if there else f"RESET {question}")


def _without_the_loader(view: UpgradeView) -> None:
    """grub-install can fail on a disk that is there, too: no room before the first partition. The package ends with 1 then,
    each time, and the computer would stay half upgraded over it. Without a disk it comes through, and the loader that is
    on the disk goes on starting the computer. In any other state than the one that a failed script leaves, the package
    only waits for another one, and its disk stays written down."""
    if view.states().get("grub-pc", ("", ""))[1] == "half-configured":
        log.warning("GRUB cannot be written on its disk: the one that is there stays")
        _debconf(view.root, f"RESET {LOADER_PLACES[0]}")


def _debconf(root: Path, order: str) -> str:
    done = subprocess.run([*_in(root), "debconf-communicate"], input=f"{order}\n", env={**os.environ, **locks.UNATTENDED},
                          capture_output=True, text=True, errors="replace", check=False)
    if done.returncode:
        log.warning("debconf, %s: %s", order, done.stderr.strip() or done.returncode)
    return done.stdout.strip()


def packages(view: UpgradeView, names: Sequence[str], removals: Collection[str], bar: Callable[[int], None]) -> Outcome:
    environment = {**view.environment(), **locks.UNATTENDED}
    words = ""
    for number in range(TRIES):
        if number:
            log.warning("the packages did not come through; repair number %s", number)
            _without_the_loader(view)
            locks.dpkg(view.root, ["--configure", "-a"])
            # Only what the person has read about may go. Without the repair the next try says what is wrong.
            if more := sorted(set(view.repair_takes()) - set(removals)):
                log.error("no repair by apt: it would take away %s", ", ".join(more))
            else:
                locks.run(view.repair_command(), environment, together=True)
        done = locks.run(view.upgrade_command(names), environment, bar, together=True)
        if done.returncode == 0:
            return Outcome()
        words = done.stdout
        if any(map(FULL.search, words.splitlines())):
            return Outcome("room")
    return Outcome("apt", "\n".join(without_credentials(words).splitlines()[-LAST_LINES:]))


def switch_sources(root: Path, off: Collection[str]) -> None:
    """The person's sources go to the new release as well, and those that have nothing for it are switched off. Ours are
    those of CaramOS 2 afterwards, also when somebody had changed the file."""
    folder = root / "etc/apt/sources.list.d"
    for path in (root / "etc/apt/sources.list", *convert_view._source_files(folder)):
        if path.is_file() and path.name not in OUR_FILES:
            _write(path, sources.switched(convert_view._read(path), path.suffix == ".sources", off))
    for name in OUR_FILES:
        path, wanted = folder / name, convert_view._read(root / SHARE / name)
        modern = path.suffix == ".sources"
        there = convert_view._entries(convert_view._read(path), modern) if path.is_file() else []
        if not {entry.uri for entry in convert_view._entries(wanted, modern)} <= {entry.uri for entry in there} \
                or sources.of_the_old_release(convert_view._read(path), modern):
            _write(path, wanted)


def _write(path: Path, text: str) -> None:
    """The whole file or the old one, also after a cut, with the rights that it had: a source can hold a password."""
    old = path.stat() if path.exists() else None
    if old and path.read_bytes() == text.encode("utf-8", "surrogateescape"):
        return
    # Through a link, which somebody may have made there.
    target = Path(os.path.realpath(path))
    new = target.with_name(f"{target.name}.caramos-new")
    new.unlink(missing_ok=True)
    with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(text.encode("utf-8", "surrogateescape"))
        os.fchmod(file.fileno(), old.st_mode & 0o7777 if old else 0o644)
        if old:
            os.fchown(file.fileno(), old.st_uid, old.st_gid)
        file.flush()
        os.fsync(file.fileno())
    os.replace(new, target)
    sync_folder(target.parent)
    log.info("%s is for the new release now", path)


def boot(root: Path) -> Outcome:
    """The packages have done both already, and a failure of theirs is easily lost among thousands of lines. Here it is
    asked for by itself, and an error is one."""
    kernel = new_kernel(root)
    if not kernel:
        return Outcome("initrd", "linux-image-generic names no kernel")
    environment = {**os.environ, **locks.UNATTENDED}
    for code, command in (("initrd", ["update-initramfs", "-u", "-k", kernel]), ("grub", ["update-grub"])):
        done = locks.run([*_in(root), *command], environment, together=True)
        if done.returncode:
            full = any(map(FULL.search, done.stdout.splitlines()))
            return Outcome("room" if full else code, "\n".join(done.stdout.splitlines()[-LAST_LINES:]))
    return Outcome()


def new_kernel(root: Path) -> str:
    """The kernel that the computer starts next, such as 7.0.0-56-generic, from what its package asks for: a computer that
    gets the newer kernels can have had the very same one before. Ubuntu has several lists of kernels, Mint asks for the
    first and a computer of 1.x has another: GRUB starts the newest of all."""
    shown = subprocess.run(["dpkg-query", f"--admindir={root / 'var/lib/dpkg'}", "--show", "--showformat=${Depends}\\n",
                            "linux-image-generic*"], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    return max(KERNEL.findall(shown.stdout), key=lambda release: [int(part) for part in re.findall(r"\d+", release)], default="")


def _in(root: Path) -> list[str]:
    return [] if root == Path("/") else ["chroot", str(root)]
