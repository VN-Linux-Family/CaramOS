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
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from caramos_convert import install, locks
from caramos_convert import view as convert_view
from caramos_convert.journal import sync_folder
from caramos_convert.texts import FULL
from caramos_convert.view import ViewError, without_credentials

from . import again, cuts, sources
from .view import CLASHES, OUR_FILES, OVERWRITE, SHARE, UpgradeView

log = logging.getLogger("caramos_upgrade")

CODES = ("room", "apt", "initrd", "grub")
# How often the packages are begun. Between two times dpkg finishes what it can, and apt puts right what is half there.
TRIES = 3
KERNEL = re.compile(r"\blinux-image-(?:unsigned-)?(\d[\w.+~-]*)")
# Where GRUB's packages have written down which disk and which partition the computer starts from.
LOADER_PLACES = ("grub-pc/install_devices", "grub-efi/install_devices")
NO_PARTITION = "grub-efi/install_devices_empty"
# Of the words of apt, what the report has room for.
LAST_LINES = 40
# Before the names, when the plan would cost more than the person has read about.
TAKES = "it would take away "
# What dpkg says when a new package has a file of another one that is still there and does not say Replaces:
#  trying to overwrite '/usr/lib/x86_64-linux-gnu/libmpi.so.40', which is also in package libopenmpi3t64:amd64 (4.1.6-7ubuntu2)
# Of a package for all architectures it says `libold 1`. As a warning it has not stopped dpkg (view.CLASHES), and is no reason for anything.
CLASH = re.compile(r"\s*trying to overwrite '(?P<path>.*)', which is also in package (?P<name>[^\s:]+)(?::(?P<architecture>\S+))?(?: |$)")
WARNING = "dpkg: warning: "


@dataclass(frozen=True)
class Outcome:
    code: str = ""
    detail: str = ""


def run(view: UpgradeView, names: Sequence[str], off: Collection[str], removals: Collection[str],
        bar: Callable[[int], None], *, repair: bool = False, moved: Mapping[str, str] = sources.NOWHERE,
        added: Collection[str] = ()) -> Outcome:
    """`names`, `off` and `removals` (what the plan takes away) are those of the look, and every file is in the cache. `bar`
    gets the percent. `added`: what the plan brings that was not there. `repair`: an upgrade was cut here, and what is half there is made whole first."""
    forget_lost_disks(view.root)
    outcome = packages(view, names, removals, lambda percent: bar(percent * 9 // 10), repair=repair, added=added)
    if outcome.code:
        return outcome
    # After the packages: a file that is as its package brought it gets its new form from the package, and dpkg asks nothing.
    cuts.point("sources", view.root)
    switch_sources(view.root, off, moved)
    return boot(view.root)


def forget_lost_disks(root: Path) -> None:
    """A computer that got another disk, or whose disk is a clone, still has the name of the old one in debconf. With
    nobody there to answer, GRUB's packages fail over it, and so would the whole upgrade. Without a name the one for UEFI
    takes the partition at /boot/efi, and the one for BIOS leaves on the disk what starts the computer today. Of several
    disks those that are there stay written down.
    A computer with a BIOS can have the packages for UEFI, GRUB's folder for it, and no partition at /boot/efi. They ask then
    whether that is right, and fail as well when nobody answers. It is: what starts the computer today goes on doing so."""
    for question in LOADER_PLACES:
        code, _, value = _debconf(root, f"GET {question}").partition(" ")
        names = value.replace(",", " ").split() if code == "0" else []
        there = [name for name in names if (root / name.lstrip("/")).exists()]
        if there != names:
            log.warning("%s names %s, which is not there", question, ", ".join(name for name in names if name not in there))
            _debconf(root, f"SET {question} {', '.join(there)}" if there else f"RESET {question}")
    _debconf(root, f"SET {NO_PARTITION} true")
    _debconf(root, f"FSET {NO_PARTITION} seen true")


def _without_the_loader(view: UpgradeView) -> None:
    """grub-install can fail on a disk that is there, too: no room before the first partition. The package ends with 1 then,
    each time, and the computer would stay half upgraded over it. Without a disk it comes through, and the loader that is
    on the disk goes on starting the computer. In any other state than the one that a failed script leaves, the package
    only waits for another one, and its disk stays written down. packages() calls it only after a try of its own has
    failed: before the first repair after a cut, "half-configured" says no more than that the power went while the script
    ran, and the disk has room. Taken away then, no later update of GRUB would ever reach that disk."""
    if view.states().get("grub-pc", ("", ""))[1] == "half-configured":
        log.warning("GRUB cannot be written on its disk: the one that is there stays")
        _debconf(view.root, f"RESET {LOADER_PLACES[0]}")


def _debconf(root: Path, order: str) -> str:
    done = subprocess.run([*_in(root), "debconf-communicate"], input=f"{order}\n", env={**os.environ, **locks.UNATTENDED},
                          capture_output=True, text=True, errors="replace", check=False)
    if done.returncode:
        log.warning("debconf, %s: %s", order, done.stderr.strip() or done.returncode)
    return done.stdout.strip()


def packages(view: UpgradeView, names: Sequence[str], removals: Collection[str], bar: Callable[[int], None], *,
             repair: bool = False, added: Collection[str] = ()) -> Outcome:
    environment = {**view.environment(), **locks.UNATTENDED}
    words, shown = "", 0
    heard: list[str] = []

    def share(low: int, high: int) -> Callable[[int], None]:
        """A part of the bar, which never goes back. A repair can take as long as all the rest: somebody who sees the same
        number for ten minutes switches the computer off once more."""
        def part(percent: int) -> None:
            nonlocal shown
            shown = max(shown, low + (high - low) * percent // 100)
            bar(shown)
        return part

    hit = again.note(view) if repair else []
    for number in range(TRIES):
        half = 50 if number or repair else 0
        there = view.states()
        if not number:
            # After a cut as well: what is there says whether the old package can still be in the way.
            here = {name.partition(":")[0] for name, (_, state) in there.items() if state not in ("config-files", "not-installed")}
            view.overwrite = any(old in here and new in {*here, *added} for old, new in CLASHES)
        if half:
            log.warning("the packages did not come through; repair number %s", number)
            cuts.point("before-repair", view.root)
            if number:
                _without_the_loader(view)
            _whole_again(view, [OVERWRITE] if view.overwrite else [])
            locks.dpkg(view.root, ["--configure", "-a"], bar=share(0, half // 2), packages=len(install.unclean(there)))
            files = _the_files(view, anew=False)
            # Only what the person has read about may go. Without the repair the next try says what is wrong.
            if more := sorted(set(view.takes(view.repair_command())) - set(removals)):
                log.error("no repair by apt: it would take away %s", ", ".join(more))
            else:
                heard += locks.run(view.repair_command(), environment, share(half // 2, half), together=True).stdout.splitlines()
            command = view.rest_command(_rest(names, removals, added, files, view.states()))
            if more := sorted(set(view.takes(command)) - set(removals)):
                log.error("no upgrade by apt: it would take away %s", ", ".join(more))
                words = f"{TAKES}{', '.join(more)}"
                continue
        else:
            _the_files(view, anew=True)
            # What had to go (`name-`) can have gone before a cut. When the new release has no such package, apt would do nothing at all.
            command = view.upgrade_command([name for name in names if not name.endswith("-") or name[:-1] in there])
        cuts.point("before-apt", view.root)
        done = locks.run(command, environment, share(half, 90 if hit else 100), together=True)
        heard += done.stdout.splitlines()
        if done.returncode == 0:
            if view.overwrite and (unknown := _of_others(view, heard)):
                log.error("a new package took a file of one that nobody knows of: %s", "\n".join(unknown))
                # The trial run has to say so. After a cut in the upgrade itself everything is in its place, and stopping helps nobody.
                if not repair:
                    return Outcome("apt", "\n".join(unknown))
            if half:
                _nobody_asked(view, names, added, environment)
            if hit:
                again.run(view, _in(view.root), environment, share(90, 100))
            return Outcome()
        words = done.stdout
        if any(map(FULL.search, words.splitlines())):
            return Outcome("room")
    said = without_credentials(words).splitlines()
    # dpkg goes on with the other packages after a file that two of them have, and its words can be far above the end.
    clashes = [line for line in said[:-LAST_LINES] if CLASH.match(line)]
    return Outcome("apt", "\n".join([*clashes, *said[-LAST_LINES:]]))


def _of_others(view: UpgradeView, lines: Collection[str]) -> list[str]:
    """What dpkg said of the files that a package has taken of another one, where the two are not in CLASHES. A file that belongs
    to nobody else as far as dpkg tells (it cuts a long path off, and reads `[` as a pattern) is one that nobody knows, too."""
    found = []
    for line in dict.fromkeys(line.removeprefix(WARNING) for line in lines if line.startswith(WARNING)):
        if match := CLASH.match(line):
            new = view.owners(match["path"]) - {match["name"]}
            if not any((match["name"], name) in CLASHES for name in new):
                found.append(line)
    return found


def _whole_again(view: UpgradeView, force: Sequence[str] = ()) -> None:
    """Twice, because one of them can wait for another one to be configured (python3-minimal for python3.14-minimal)."""
    for _ in range(2):
        if not (torn := view.torn()):
            return
        log.warning("unpacked once more: %s", ", ".join(Path(file).name for file in torn))
        locks.dpkg(view.root, [*force, "--unpack", *torn])
        locks.dpkg(view.root, ["--configure", "-a"])


def _the_files(view: UpgradeView, *, anew: bool) -> set[str]:
    """The names of the packages that were downloaded, when apt can be told to see nothing else. Without that the sources of the
    new release have to do, as for the first try."""
    try:
        return (set() if anew else view.in_the_files()) or view.only_the_files()
    except (OSError, ViewError) as error:
        log.warning("apt cannot be kept to the files of the download: %s", error)
        return set()


def _rest(names: Sequence[str], removals: Collection[str], added: Collection[str], files: Collection[str],
          states: Mapping[str, tuple[str, str]]) -> list[str]:
    """All of the plan by name, so that apt has nothing to find out from a state that nobody has planned: what comes, and
    what goes. What is there already apt brings to its new version by itself."""
    there = {name for name, (_, state) in states.items() if state not in ("config-files", "not-installed")}
    known = {*there, *files}
    comes = [name for name in names if not name.endswith("-") and (not files or name.partition("=")[0] in known)]
    asked = {name.partition("=")[0] for name in comes}
    goes = {*removals, *(name[:-1] for name in names if name.endswith("-"))} - set(added)
    return [*comes, *sorted(name for name in set(added) - asked if not files or name in known), *sorted(f"{name}-" for name in goes & there)]


def _nobody_asked(view: UpgradeView, names: Sequence[str], added: Collection[str], environment: Mapping[str, str]) -> None:
    """What the plan brings along with other packages may go with them later, as if nothing had been cut. Not what has taken the
    place of a package that somebody asked for: apt has seen to that itself."""
    asked, states = {name.partition("=")[0] for name in names} | view.heirs(), view.states()
    if along := sorted(name for name in set(added) - asked if states.get(name, ("", ""))[1] == "installed"):
        locks.run(view.auto_command(along), environment, together=True)


def switch_sources(root: Path, off: Collection[str], moved: Mapping[str, str] = sources.NOWHERE) -> None:
    """The person's sources go to the new release as well, and those that have nothing for it are switched off. Ours are
    those of CaramOS 2 afterwards, also when somebody had changed the file."""
    folder = root / "etc/apt/sources.list.d"
    for path in (root / "etc/apt/sources.list", *convert_view._source_files(folder)):
        if path.is_file() and path.name not in OUR_FILES:
            _write(path, sources.switched(convert_view._read(path), path.suffix == ".sources", off, moved))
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
        cuts.point(code, root)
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
