"""Everything the handover to the packages needs is on the disk before the start that installs it (design 4.5).

The step installs at a start, before the login screen, where there may be no network. So the automatic update prepares
it in the daytime. prepare() asks handover.check() whether the computer may go, makes room when a disk is too full, and
then
 1. downloads the set with apt, into apt's own folder: exactly what the start will install;
 2. finds the files of other packages (Cinnamon's calendar, Nemo's menu...) that CaramOS's patches change and that are
    in a form CaramOS does not know, and downloads their packages again, so that the start can put clean files back;
 3. packs the icons, pointers, fonts and themes that somebody changed into SET_ASIDE, because dpkg overwrites files
    outside /etc without a word;
 4. writes STATE, always last: with it, everything is there.
At the start ready_files() says whether all of it is still in place; it needs no network and no lock.

apt takes a file in its folder by its size alone. One without its content (a power cut, a worn disk) would stop dpkg in
the middle of the set, and apt would keep it and fail the same way at each repair. So prepare() and ready_files()
compare every file with the SHA-256 that apt's lists gave, and delete one that differs: the next check downloads it
again.

apt deletes downloaded files by itself: with Mint's settings (90mintsystem) after 7 days or above 500 MB. That is no
fault: the next check downloads them again, and the log says so. A computer with a prepared set does nothing again: no
download, no second look at the 46,000 pictures.

2 and 3 are read from the downloaded .deb files, a few members through a pipe, never unpacked to the disk. This runs in
caramos-ota-auto-update.service (no sandbox, the lowest priority for the disk) or in an update that somebody started,
never in caramos-ota-check.service. As handover.py, nothing that caramos_ota.cli loads at its start imports this module.
"""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import tarfile
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from caramos_ota_update.ledger import fsync_directory, open_temporary, replace_file

from . import auto_update, diskspace, handover, own_apps, release_packages
from .apt import (apt_get, broken_packages, english_environment, lock_held, noninteractive_environment, package_status,
                  run_command)
from .constants import NONINTERACTIVE_ENV, STATE_DIR
from .logging_utils import log_error, log_info, log_warn, now_iso
from .stopping import finishing_before_stopping

ROOT = Path("/")
ARCHIVES = auto_update.APT_ARCHIVES
STATE = STATE_DIR / "handover.json"
# Beside it: the day on which others_half_installed() first found the packages that stand half installed now.
HALF_INSTALLED_SINCE = "half-installed-since"
SCHEMA = 1
# Where the packages, too, put a person's files that they replace (packages/caramos-desktop/lib/adopt.sh): root only.
SET_ASIDE = Path("/var/lib/caramos/set-aside")
ARTWORK_ARCHIVE = "artwork.tar.xz"
ARTWORK_NAMES = "artwork.txt"
ARTWORK_LIMIT = 50 * 1024 * 1024
# The version of caramos-artwork whose pictures were compared with this computer's.
ARTWORK_SEEN = STATE_DIR / "handover-artwork"
ARTWORK_FOLDERS = ("usr/share/icons/", "usr/share/themes/", "usr/share/fonts/")
# A part of a style sheet that a migration of 1.x wrote: between its two marks, or a line that takes in a file of ours.
OUR_PART = re.compile(rb"/\* (CARAMOS_\d{14}_\w+)_START \*/.*?/\* \1_END \*/"
                      rb'|/\* CaramOS[^*\n]*\(caramos-ota\)\. \*/\n@import url\("file:///usr/share/caramos-ota/[^"\n]*"\);',
                      re.DOTALL)
# In caramos-settings-common, and in each package with patches (packages/caramos-desktop/tools/maintscripts.py).
CHECKSUMS = "usr/share/caramos/adoption/known-checksums.tsv"
MANIFEST = "usr/share/caramos/patches/{package}/manifest"

# The name apt gives a file in its folder: <name>_<version>_<architecture>.deb, the colon of an epoch as %3a.
DEB = re.compile(r"[a-z0-9][a-z0-9+.-]+_[A-Za-z0-9.+~%-]+_[a-z0-9-]+\.deb")
SPEC = re.compile(r"[a-z0-9][a-z0-9+.-]+=[A-Za-z0-9.+:~-]+")
# apt-get --print-uris: '<address>' <name in apt's folder> <size> <checksum>, an MD5 unless another one is asked for
URI_LINE = re.compile(r"'[^']*' (\S+) ([0-9]+) (?:SHA256:([0-9a-f]{64}))?")
PRINT_SHA256 = ("-o", "Acquire::ForceHash=SHA256")
# dpkg --verify: nine marks (the third is the content's), the letter of a configuration file, the path.
CHANGED = re.compile(r"..5.{6} . (/.*)")
# A package of one kernel: linux-image-6.14.0-29-generic, linux-hwe-6.14-headers-6.14.0-29,
# linux-modules-nvidia-580-6.14.0-29-generic. Not linux-generic-hwe-24.04, linux-firmware or linux-base.
KERNEL = re.compile(r"linux-(?:[a-z0-9.+-]+-)?(\d+\.\d+\.\d+-\d+)(?:-[a-z0-9]+)?")
KERNEL_RELEASE = re.compile(r"\d+\.\d+\.\d+-\d+")


# The names and sizes of files in apt's folder.
Files = tuple[tuple[str, int], ...]
# The SHA-256 of each, by name.
Sums = dict[str, str]


@dataclass(frozen=True)
class Readiness:
    """ready: everything is on the disk. Else reason is a code of auto_update.REASONS with its detail (both as in
    handover.Wait), or error says what went wrong."""

    ready: bool
    reason: str = ""
    detail: str = ""
    error: str = ""


@dataclass(frozen=True)
class Prepared:
    """What is on the disk. asked: name=version for apt-get install, reinstall: the same for --reinstall; files: the
    names and sizes in apt's archives folder of everything that both bring in."""

    release: str
    edition: str
    asked: tuple[str, ...]
    reinstall: tuple[str, ...]
    files: Files
    without_meta: bool


@dataclass(frozen=True)
class _State:
    """The state file: what is on the disk, and what only this module needs of it."""

    prepared: Prepared
    sha256: Sums
    # name=version of reinstalls whose download failed: the set is ready without them, each check tries them again.
    later: tuple[str, ...] = ()
    # False while the files are downloaded again: only what an earlier try found out still counts.
    complete: bool = True


class _NotYet(Exception):
    """The download did not end well; args[0] is a code of auto_update.REASONS."""


class _Damaged(Exception):
    """A .deb that cannot be read; args[0] is its path."""


# Preparing ------------------------------------------------------------------------------------------------------


def prepare(step: Any, *, manual: bool = False) -> Readiness:
    """Put everything for the handover on the disk; whether it is there now. Never raises, but for the SystemExit of a
    shutdown that waited for the removal of old kernels."""

    try:
        readiness = _prepare(step, manual)
        if readiness.ready:     # apt could plan it: nothing stands half installed any more
            _forget_half_installed()
        return readiness
    except handover.HandoverError as error:
        detail = others_half_installed()
        if detail:
            log_warn(f"Handover waits, other packages are not fully installed: {error}")
            return Readiness(False, auto_update.HALF_INSTALLED, detail)
        log_error(f"Handover: {error}")
        return Readiness(False, error=str(error))
    except _NotYet as wait:
        return Readiness(False, wait.args[0])
    except _Damaged as damaged:
        _delete_damaged(damaged.args[0])
        return Readiness(False, auto_update.NOT_DOWNLOADED)
    except Exception as error:  # noqa: BLE001 - one step of an update that has others
        if isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT):
            log_warn(f"Handover waits: {error}")
            return Readiness(False, auto_update.DISK, f"{_full_drive(error)} 50")
        log_error(f"Handover: preparing it failed: {type(error).__name__}: {error}")
        return Readiness(False, error=f"{type(error).__name__}: {error}")


def others_half_installed() -> str:
    """The detail of auto_update.HALF_INSTALLED while other packages stand half installed (the power went during the
    system's update), else "". apt installs nothing at all then. As a failure of the step that would end the handover
    for this release, and the next system update repairs them: the next check asks again. Not once the handover has
    begun. Never raises.

    The detail: the day since when, then the half-installed packages, "2026-12-24 bluez cups". No name when only
    `apt-get check` is not content (it cannot read its own files, say): the wait is right then too, but not the sentence
    about a program. The Update Center offers help by the day (ui.needs_help)."""

    try:
        from . import unfinished

        if handover.begun(ROOT) or unfinished.dependencies()[0]:
            _forget_half_installed()
            return ""
        return " ".join((_half_installed_since(), *_half_installed()))
    except Exception as error:  # noqa: BLE001 - then it is the error that it was
        log_warn(f"Handover: cannot tell whether other packages are half installed ({error or type(error).__name__})")
        return ""


def _forget_half_installed() -> None:
    with contextlib.suppress(OSError):
        STATE.with_name(HALF_INSTALLED_SINCE).unlink(missing_ok=True)


def _half_installed_since() -> str:
    """The day in HALF_INSTALLED_SINCE; today, which is written there, when it holds none."""

    path = STATE.with_name(HALF_INSTALLED_SINCE)
    with contextlib.suppress(OSError, ValueError):
        return date.fromisoformat(path.read_text(encoding="ascii").strip()).isoformat()
    today = date.today().isoformat()
    try:
        replace_file(path, f"{today}\n".encode("ascii"), ".tmp")
    except OSError as error:   # a full drive: the wait is as true without the note
        log_warn(f"Handover: the day of the half-installed packages is not written down ({error})")
    return today


def _half_installed() -> list[str]:
    """Those packages, ten at most, by dpkg's state of each. Not by the words of dpkg --audit: it also names a healthy
    package that came without checksums, as some programs from elsewhere do."""

    # Once each: a library of two architectures is two packages of one name to dpkg.
    return [name for name in dict.fromkeys(broken_packages()) if release_packages.valid_name(name)][:10]


def _full_drive(error: OSError) -> str:
    """The drive of the file that the error names; else that of /var/lib, where everything here is written but apt's
    empty folder."""

    named = [os.path.dirname(error.filename)] if isinstance(error.filename, str) else []
    for folder in (*named, str(ROOT / "var/lib")):
        with contextlib.suppress(OSError):
            return diskspace.mount_point(folder)
    return "/"


def _prepare(step: Any, manual: bool) -> Readiness:
    release = handover.release_of_step(step)
    chosen = _ask(step, manual)
    if isinstance(chosen, handover.Wait):
        return Readiness(False, chosen.reason, chosen.detail)

    ready = ready_files(step)
    state = _read_state()
    before = state if state is not None and _is_for(state.prepared, release, chosen) else None
    if before is None or ready is None or _missing(chosen.installs, ready.files):
        ready = None
        if before is not None and not _in_place(before.prepared.files):
            log_info("Handover: the downloaded packages are gone from apt's folder, downloading again")
        if state is not None and state.complete:
            # A cut from here on must not leave a state file that vouches for files nothing has compared or synced.
            _write_state(dataclasses.replace(state, complete=False))
        files, sums = _fetch(chosen.asked)
        missing = _missing(chosen.installs, files)
        if missing:
            log_warn(f"Handover {release}: apt-get offers no file of {' '.join(missing)}")
            raise _NotYet(auto_update.NOT_DOWNLOADED)
    elif before.later:
        files, sums = ready.files, before.sha256
    else:
        return Readiness(True)

    reinstall = _reinstalls(chosen, files, (*before.prepared.reinstall, *before.later) if before else ())
    later: tuple[str, ...] = ()
    if reinstall:
        try:
            more, more_sums = _fetch(reinstall, reinstall=True)
            files, sums = files + more, sums | more_sums
        except _NotYet as wait:
            if ready is None and wait.args[0] == auto_update.APT_BUSY:
                raise
            # Nothing is lost: such a file stays as it is, its feature with it, until its owner's next update.
            log_warn(f"Handover {release}: goes on without {' '.join(reinstall)}, the next check tries again")
            reinstall, later = (), reinstall
    _keep_artwork(files)
    _write_state(_State(Prepared(release, chosen.edition, chosen.asked, reinstall, files, chosen.without_meta), sums,
                        later))
    log_info(f"Handover {release}: {len(files)} packages are on the disk, the next start can install them")
    return Readiness(True)


def _is_for(prepared: Prepared, release: str, chosen: handover.Set) -> bool:
    return (prepared.release, prepared.edition, prepared.asked, prepared.without_meta) == \
        (release, chosen.edition, chosen.asked, chosen.without_meta)


# Room -----------------------------------------------------------------------------------------------------------


def _short(answer: handover.Set | handover.Wait) -> bool:
    """A disk that is too full; nothing can be deleted on a read-only /boot."""

    return isinstance(answer, handover.Wait) and answer.reason == auto_update.DISK and \
        answer.detail != handover.BOOT_READ_ONLY


def _ask(step: Any, manual: bool) -> handover.Set | handover.Wait:
    """handover.check(); when a disk is too full, room is made once and it is asked again. Also when it is so full that
    apt answers nothing and the check ends in an error."""

    def ask() -> handover.Set | handover.Wait:
        try:
            return handover.check(step, manual=manual)
        except handover.HandoverError as error:
            detail = handover.nearly_full()
            if not detail:
                raise
            log_warn(f"Handover waits, the drive is full: {error}")
            return handover.Wait(auto_update.DISK, detail)

    answer = ask()
    if not _short(answer):
        return answer

    def enough() -> bool:
        nonlocal answer
        answer = ask()
        return not _short(answer)

    make_room(enough)
    return answer


def make_room(enough: Callable[[], bool] = lambda: False) -> None:
    """Delete what nobody can miss: apt's downloaded packages and, unless enough() says that this did it, the old
    kernels that apt-get autoremove names. Nothing else that autoremove would take (H12). enough() is asked after each
    of the two. A handover that has begun keeps apt's packages: the next start finishes from them, without a network."""

    if handover.begun():
        log_info("Handover: it has begun, apt's downloaded packages stay")
    else:
        log_info("Handover: making room: apt's downloaded packages")
        if run_command(["apt-get", "clean"], capture=True, allow_fail=True).returncode != 0:
            log_warn("Handover: apt-get clean failed")
        if enough():
            return
    if _remove_old_kernels():
        enough()


def _simulated(*arguments: str) -> own_apps.Simulation:
    result = run_command(["apt-get", "-s", *arguments], capture=True, allow_fail=True, env=english_environment())
    if result.returncode != 0:
        return own_apps.Simulation(False, {}, frozenset())
    return own_apps.read_simulation(result.stdout or "")


def _kept_kernel() -> str:
    """old_kernel.kept(), "" when it cannot be asked."""

    try:
        from . import old_kernel

        return old_kernel.kept()
    except Exception as error:  # noqa: BLE001 - as without such a kernel
        log_warn(f"Cannot tell which kernel is kept for a driver ({error or type(error).__name__})")
        return ""


def _remove_old_kernels(who: str = "Handover") -> bool:
    """Remove the kernels that autoremove names, never the running one, nor the one that the computer goes on starting
    because of a driver (old_kernel.kept(); without it GRUB starts the newest one, in which that driver does not work);
    nothing when anything else would go or come with them. Whether apt-get was told to. `who` begins the log lines: the
    system update calls it too, while a handover has begun and its autoremove waits (system_update.cleanup)."""

    unneeded = _simulated("autoremove", "--yes")
    if not unneeded.ok:
        log_warn(f"{who}: apt-get autoremove cannot say which kernels are not needed")
        return False
    stay = {found[0] for release in (os.uname().release, _kept_kernel()) if (found := KERNEL_RELEASE.match(release))}
    names = []
    for name in sorted(unneeded.removes):
        kernel = KERNEL.fullmatch(name)
        if kernel and kernel[1] not in stay:
            names.append(name)
    if not names:
        return False
    change = _simulated("remove", "--yes", *own_apps.KEEP_UNNEEDED, "--", *names)
    if not change.ok or change.installs or change.removes != set(names):
        also = " ".join(sorted({*change.installs, *change.removes} - set(names)))
        log_info(f"{who}: the old kernels stay, removing {' '.join(names)} would change more: {also or 'unknown'}")
        return False
    log_info(f"{who}: making room: removing the old kernels {' '.join(names)}")
    # No waiting for another program's lock: what that one installs was not part of the simulation.
    # A shutdown waits for this one: dpkg cut in the middle fails every install after it. A download may end at once.
    with finishing_before_stopping("removing old kernels"):
        result = run_command(apt_get("remove", "--yes", *own_apps.KEEP_UNNEEDED, *own_apps.DO_NOT_WAIT, "--", *names),
                             allow_fail=True, env=noninteractive_environment())
    if result.returncode != 0:
        # They can be gone all the same: apt-get fails too when another package cannot be configured.
        log_warn(f"{who}: removing the old kernels ended with exit code {result.returncode}")
    return True


# The download ---------------------------------------------------------------------------------------------------


def _fetch(specs: Iterable[str], *, reinstall: bool = False) -> tuple[Files, Sums]:
    """Download what apt-get install of these name=version needs into apt's folder; the names, sizes and checksums of
    all its files, those that were there before too. _NotYet when that did not work or a file is damaged."""

    options = ("--yes", *handover.NO_RECOMMENDS, "--no-remove", *(("--reinstall",) if reinstall else ()),
               *own_apps.KEEP_UNNEEDED)
    environment = {**english_environment(), **NONINTERACTIVE_ENV}
    # apt names only the files that are not in its folder yet, so it is shown an empty one.
    with tempfile.TemporaryDirectory(prefix="caramos-ota-uris.") as empty:
        result = run_command(apt_get("install", "--print-uris", *options, *PRINT_SHA256,
                                     "-o", f"Dir::Cache::archives={empty}", "--", *specs),
                             capture=True, allow_fail=True, env=environment)
    if result.returncode != 0:
        raise _failed("apt-get --print-uris", result)
    files, sums = [], {}
    for line in (result.stdout or "").splitlines():
        match = URI_LINE.match(line)
        if not match:
            continue
        if not DEB.fullmatch(match[1]):
            raise handover.HandoverError(f"apt-get names a file that is no package: {match[1]}")
        if not match[3]:
            raise handover.HandoverError(f"apt-get gives no SHA256 of {match[1]}")
        files.append((match[1], int(match[2])))
        sums[match[1]] = match[3]

    size = sum(size for _name, size in files)
    log_info(f"Handover: downloading {size / diskspace.MIB:.1f} MiB in {len(files)} files, except those apt has")
    result = run_command(apt_get("install", "--download-only", *options, "--", *specs), capture=True, allow_fail=True,
                         env=environment)
    if result.returncode != 0:
        raise _failed("apt-get --download-only", result)
    for name, size in files:
        if not _in_place(((name, size),)):
            log_warn(f"Handover: {name} is not in apt's folder with its {size} bytes")
            raise _NotYet(auto_update.NOT_DOWNLOADED)
    if _damaged(files, sums):
        raise _NotYet(auto_update.NOT_DOWNLOADED)
    # Nothing syncs what apt downloads: a power cut could leave files of the right size without their content.
    for name, _size in files:
        with open(ARCHIVES / name, "rb") as handle:
            os.fsync(handle.fileno())
    if files:
        fsync_directory(ARCHIVES)
    return tuple(files), sums


def _failed(what: str, result: subprocess.CompletedProcess[str]) -> _NotYet:
    output = f"{result.stdout or ''}\n{result.stderr or ''}"
    words = "; ".join(line.strip() for line in output.splitlines() if line.startswith(("E:", "W:")))
    log_warn(f"Handover: {what} failed (exit code {result.returncode}): {words[:own_apps.APT_WORDS_LENGTH]}")
    return _NotYet(auto_update.APT_BUSY if lock_held(output) else auto_update.NOT_DOWNLOADED)


def _package_of(file: str) -> tuple[str, str]:
    """(name, version) of a file in apt's folder."""

    name, version, _architecture = file.split("_")
    return name, unquote(version)


def _missing(installs: Mapping[str, str], files: Files) -> list[str]:
    """What apt would install and has no file of."""

    there = {_package_of(name) for name, _size in files}
    return [f"{name}={version}" for name, version in sorted(installs.items()) if (name, version) not in there]


def _in_place(files: Files) -> bool:
    """Every file is in apt's folder, with its size."""

    for name, size in files:
        try:
            status = os.lstat(ARCHIVES / name)
        except OSError:
            return False
        if not stat.S_ISREG(status.st_mode) or status.st_size != size:
            return False
    return True


def _damaged(files: Iterable[tuple[str, int]], sums: Sums) -> bool:
    """Whether the content of a file is another than its checksum says, or cannot be read. Every such file is deleted:
    apt would keep it for ever."""

    found = False
    for name, _size in files:
        try:
            with open(ARCHIVES / name, "rb") as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() == sums.get(name):
                    continue
        except OSError as error:
            log_warn(f"Handover: {name} cannot be read: {error}")
        _delete_damaged(ARCHIVES / name)
        found = True
    return found


def _delete_damaged(deb: Path) -> None:
    log_warn(f"Handover: {deb.name} is damaged, deleting it: it is downloaded again")
    _unlink(deb)


# The state file -------------------------------------------------------------------------------------------------


def _write_state(state: _State) -> None:
    record = {"schema": SCHEMA, **dataclasses.asdict(state.prepared), "sha256": state.sha256, "later": state.later,
              "complete": state.complete, "at": now_iso()}
    STATE.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    replace_file(STATE, (json.dumps(record, sort_keys=True) + "\n").encode("utf-8"), ".tmp")


def _read_state() -> _State | None:
    """What _write_state wrote; None when it is not there or anything in it is out of form: its files are installed
    and deleted as root."""

    try:
        record = json.loads(STATE.read_text(encoding="utf-8"))
        if record["schema"] != SCHEMA or record["edition"] not in handover.EDITIONS or \
                not isinstance(record["release"], str) or not isinstance(record["without_meta"], bool) or \
                not isinstance(record["sha256"], dict):
            return None
        specs = {key: tuple(record[key]) for key in ("asked", "reinstall", "later")}
        files = tuple((name, size) for name, size in record["files"])
        if not specs["asked"] or not all(SPEC.fullmatch(spec) for found in specs.values() for spec in found) or \
                not all(DEB.fullmatch(name) and type(size) is int for name, size in files):
            return None
        return _State(Prepared(record["release"], record["edition"], specs["asked"], specs["reinstall"], files,
                               record["without_meta"]), record["sha256"], specs["later"], record["complete"] is True)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return None


def _candidates(names: Iterable[str]) -> dict[str, str]:
    """name → apt's candidate, from its lists."""

    result = run_command(["apt-cache", "policy", *sorted(names)], capture=True, allow_fail=True,
                         env=english_environment())
    found: dict[str, str] = {}
    name = ""
    for line in (result.stdout or "").splitlines():
        if line and not line.startswith(" "):
            name = line.rstrip(":")
        elif line.startswith("  Candidate: "):
            found[name] = line.split(": ", 1)[1].strip()
    return found


def ready_files(step: Any) -> Prepared | None:
    """What prepare() put on the disk for this step, when all of it is still there with its content and apt's lists
    offer no other version of any of it. A damaged file is deleted. A reinstall whose package was updated since is left
    out: the update brought the clean file. No network, no lock; None as well when the step cannot be read."""

    try:
        release = handover.release_of_step(step)
    except handover.HandoverError as error:
        log_warn(f"Handover: {error}")
        return None
    state = _read_state()
    if state is None or not state.complete or state.prepared.release != release:
        return None
    prepared = state.prepared
    reinstall = tuple(spec for spec in prepared.reinstall if _is_installed(spec))
    over = {spec.partition("=")[0] for spec in prepared.reinstall if spec not in reinstall}
    files = tuple((name, size) for name, size in prepared.files if _package_of(name)[0] not in over)
    if not _in_place(files):
        return None
    again = {spec.partition("=")[0] for spec in reinstall}
    wanted = dict(_package_of(name) for name, _size in files) | dict(spec.split("=", 1) for spec in prepared.asked)
    wanted = {name: version for name, version in wanted.items() if name not in again}
    offered = _candidates(wanted)
    changed = sorted(name for name, version in wanted.items() if offered.get(name) != version)
    if changed:
        log_info(f"Handover {release}: apt offers another version than the downloaded one of {' '.join(changed)}")
        return None
    if _damaged(files, state.sha256):
        return None
    return dataclasses.replace(prepared, reinstall=reinstall, files=files)


def prepared_files() -> set[str]:
    """The names of the files in apt's folder that the prepared handover counts on; ready_files() wants every one of them."""

    state = _read_state()
    return {name for name, _size in state.prepared.files} if state else set()


def _is_installed(spec: str) -> bool:
    """That version of the package is installed ("i" of any desired state: a hold keeps the same version), or was cut in
    its reinstall: then its file is needed all the more, and nothing else fetches it again."""

    name, _, version = spec.partition("=")
    status, installed = package_status(name)
    return (status[1:2] == "i" or handover._unfinished((status, installed))) and installed == version


def forget() -> None:
    """Delete the downloaded files and what this module noted; called after the done marker. The archive in SET_ASIDE
    stays: it is the person's. An error is a line in the log: the handover is done."""

    state = _read_state()
    for name, _size in state.prepared.files if state else ():
        _unlink(ARCHIVES / name)
    _unlink(STATE)
    _unlink(ARTWORK_SEEN)


def _unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        log_warn(f"Handover: {path} could not be deleted: {error}")


# Reading a .deb -------------------------------------------------------------------------------------------------


def _entries(deb: Path, part: str) -> Iterator[tuple[str, tarfile.TarInfo, tarfile.TarFile]]:
    """The members of a .deb one after the other, through a pipe; part: --fsys-tarfile or --ctrl-tarfile."""

    process = subprocess.Popen(["dpkg-deb", part, str(deb)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert process.stdout is not None
    try:
        with tarfile.open(fileobj=process.stdout, mode="r|") as tar:
            while (item := tar.next()) is not None:
                tar.members.clear()   # a stream cannot go back, and 46,000 of them are 50 MB
                yield item.name.removeprefix("./"), item, tar
        while process.stdout.read(1 << 16):
            pass
        if process.wait() != 0:
            raise _Damaged(deb)
    except tarfile.TarError as error:
        raise _Damaged(deb) from error
    finally:
        process.stdout.close()
        process.wait()


def _members(deb: Path, part: str, names: set[str]) -> dict[str, bytes]:
    """The content of these files of a .deb; those it does not have are left out."""

    found: dict[str, bytes] = {}
    with contextlib.closing(_entries(deb, part)) as entries:
        for name, item, tar in entries:
            if name in names and item.isfile():
                handle = tar.extractfile(item)
                try:
                    found[name] = handle.read() if handle else b""
                except tarfile.TarError as error:   # the data ends in the middle of this member
                    raise _Damaged(deb) from error
                if len(found) == len(names):
                    break
    return found


def _deb_of(package: str, files: Files) -> Path | None:
    return next((ARCHIVES / name for name, _size in files if _package_of(name)[0] == package), None)


def _shipped(package: str, files: Files, names: set[str]) -> dict[str, bytes]:
    """The content of these files of a package: from its downloaded .deb, or from the computer when that package is in
    already (a handover that was cut)."""

    deb = _deb_of(package, files)
    if deb is not None:
        return _members(deb, "--fsys-tarfile", names)
    found = {}
    for name in names:
        with contextlib.suppress(FileNotFoundError):
            found[name] = (ROOT / name).read_bytes()
    return found


# Files of other packages in a form that CaramOS does not know ----------------------------------------------------


def _patched(edition: str, files: Files) -> tuple[dict[str, str], dict[str, set[str]]]:
    """path → its package, of every file that CaramOS's packages patch, and path → the sha256 of each content that
    CaramOS is known to have written there. ({}, {}) without the table: then no form can be told."""

    targets: dict[str, str] = {}
    known: dict[str, set[str]] = {}
    for package in (handover.COMMON, f"caramos-settings-{edition}"):
        manifest = MANIFEST.format(package=package)
        content = _shipped(package, files, {manifest, CHECKSUMS} if package == handover.COMMON else {manifest})
        if package == handover.COMMON and CHECKSUMS not in content:
            log_warn(f"Handover: {package} has no {CHECKSUMS}: no patched file is looked at")
            return {}, {}
        for line in content.get(manifest, b"").decode("utf-8", "replace").splitlines():
            fields = line.split("\t")
            if len(fields) >= 3:
                targets[fields[1]] = fields[2]
        for line in content.get(CHECKSUMS, b"").decode("utf-8", "replace").splitlines():
            fields = line.split("\t")
            if len(fields) >= 2 and not line.startswith("#"):
                known.setdefault(fields[0], set()).add(fields[1])
    return targets, known


def _unknown_forms(chosen: handover.Set, files: Files) -> dict[str, str]:
    """name → installed version, of the packages with a patched file in a form CaramOS does not know. What the set
    brings in anyway comes clean. A file that a package has diverted already is not named by dpkg --verify."""

    targets, known = _patched(chosen.edition, files)
    installed = {}
    for owner in sorted(set(targets.values()) - set(chosen.installs)):
        status, version = package_status(owner)
        if status[1:2] == "i":
            installed[owner] = version
    if not installed:
        return {}
    result = run_command(["dpkg", "--verify", *installed], capture=True, allow_fail=True, env=english_environment())
    if result.returncode not in (0, 1):
        log_warn(f"Handover: dpkg --verify failed (exit code {result.returncode}): no patched file is looked at")
        return {}
    unknown = {}
    for line in (result.stdout or "").splitlines():
        match = CHANGED.fullmatch(line)
        owner = targets.get(match[1]) if match else None
        if match is None or owner not in installed:
            continue
        file = ROOT / match[1].lstrip("/")
        if not file.is_file() or file.is_symlink():
            continue
        if hashlib.sha256(file.read_bytes()).hexdigest() not in known.get(match[1], ()):
            log_info(f"Handover: {match[1]} is in a form that CaramOS does not know")
            unknown[owner] = installed[owner]
    return unknown


def _reinstalls(chosen: handover.Set, files: Files, before: Iterable[str]) -> tuple[str, ...]:
    """name=version of the packages to reinstall with the handover, those found in an earlier try too; one whose
    installed version is not offered any more is left to its owner's next update."""

    wanted = _unknown_forms(chosen, files)
    for spec in before:
        name, _, version = spec.partition("=")
        if name not in chosen.installs and _is_installed(spec):
            wanted.setdefault(name, version)
    found = []
    for name, version in sorted(wanted.items()):
        spec = f"{name}={version}"
        change = own_apps.simulate([spec], reinstall=True, options=handover.NO_RECOMMENDS)
        if change.ok and change.installs == {name: version} and not change.removes:
            found.append(spec)
        else:
            log_info(f"Handover: {name} {version} is not offered any more, its next update brings the clean file")
    return tuple(found)


# Pictures that somebody changed ---------------------------------------------------------------------------------


def _keep_artwork(files: Files) -> None:
    """Pack what differs from caramos-artwork's pictures into SET_ASIDE, once for each of its versions. Not again once
    the handover has begun: what is on the disk then can be the package's."""

    deb = _deb_of(handover.ARTWORK, files)
    if deb is None:
        return
    version = _package_of(deb.name)[1]
    try:
        seen = ARTWORK_SEEN.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        seen = ""
    if seen == version or (seen and handover.begun()):
        return
    changed = _changed_artwork(deb)
    if changed:
        owned = _owned(changed)
        written = _written_by_1x(changed, files)
        changed = [path for path in changed if path not in owned and path not in written]
    if changed:
        SET_ASIDE.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not _pack(changed):
            replace_file(SET_ASIDE / ARTWORK_NAMES, "".join(f"/{path}\n" for path in changed).encode("utf-8"), ".tmp")
            log_warn(f"Handover: {len(changed)} changed icons, fonts and themes are more than "
                     f"{ARTWORK_LIMIT // diskspace.MIB} MiB: only their names are in {SET_ASIDE / ARTWORK_NAMES}")
    ARTWORK_SEEN.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    replace_file(ARTWORK_SEEN, f"{version}\n".encode("utf-8"), ".tmp")


def _written_by_1x(paths: Iterable[str], files: Files) -> set[str]:
    """Those of these files that hold what CaramOS 1.x is known to have written there. The download comes before the
    migrations that an old computer still lacks: Cinnamon's style sheet of 1.4.0 is not a person's work."""

    table = _shipped(handover.COMMON, files, {CHECKSUMS}).get(CHECKSUMS, b"").decode("utf-8", "replace")
    known = {tuple(line.split("\t")[:2]) for line in table.splitlines()}
    written = set()
    for path in paths:
        file = ROOT / path
        with contextlib.suppress(OSError):
            if not file.is_symlink() and ("/" + path, hashlib.sha256(file.read_bytes()).hexdigest()) in known:
                written.add(path)
    return written


def _changed_artwork(deb: Path) -> list[str]:
    """The paths, without their first /, of the package's pictures that are something else on this computer: another
    content (md5sums), another link, a link for a file or a file for a link. One that is not there, or is a folder,
    does not count: dpkg takes nothing away. Nor does what 1.x itself wrote in another way: a link to the same place
    in other words (_leads_to), a style sheet without a part of ours (_lacks_only_ours)."""

    sums = {}
    for line in _members(deb, "--ctrl-tarfile", {"md5sums"}).get("md5sums", b"").decode("utf-8").splitlines():
        md5, _, path = line.partition("  ")
        sums[path] = md5
    changed = []
    with contextlib.closing(_entries(deb, "--fsys-tarfile")) as entries:
        for path, item, tar in entries:
            if not path.startswith(ARTWORK_FOLDERS) or item.isdir():
                continue
            file = ROOT / path
            try:
                status = os.lstat(file)
                if not stat.S_ISREG(status.st_mode) and not stat.S_ISLNK(status.st_mode):
                    continue
                if item.issym():
                    same = stat.S_ISLNK(status.st_mode) and \
                        _leads_to(path, os.readlink(file)) == _leads_to(path, item.linkname)
                else:
                    same = stat.S_ISREG(status.st_mode) and (item.islnk() or status.st_size == item.size) and \
                        hashlib.md5(file.read_bytes(), usedforsecurity=False).hexdigest() == sums.get(path)
                    if not same and path.endswith(".css") and stat.S_ISREG(status.st_mode) and item.isreg():
                        handle = tar.extractfile(item)
                        same = handle is not None and _lacks_only_ours(file.read_bytes(), handle.read())
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError as error:
                log_warn(f"Handover: /{path} cannot be compared: {error}")
                continue
            if not same:
                changed.append(path)
    return sorted(changed)


def _leads_to(path: str, link: str) -> str:
    """The place a link at this path leads to. Tela's install script wrote "./x.svg" and 1.x gave Lotus's icons whole
    paths; debhelper writes both the short way."""

    return os.path.normpath(os.path.join("/", os.path.dirname(path), link))


def _lacks_only_ours(here: bytes, shipped: bytes) -> bool:
    """A style sheet on this computer differs from the package's only in the parts that migrations of 1.x added, and
    lacks some of them: the one for Cinnamon's panel on Xfce computers, the one for Xfce's panel on Cinnamon ones."""

    parts = [match[0] for match in OUR_PART.finditer(here)]
    return OUR_PART.sub(b"", here).split() == OUR_PART.sub(b"", shipped).split() and all(x in shipped for x in parts)


def _owned(paths: Iterable[str]) -> set[str]:
    """The files in the folders of these paths that belong to a package. Empty when dpkg cannot say: rather too much
    is kept than too little."""

    folders = sorted({"/" + "/".join(path.split("/")[:4]) + "/*" for path in paths})
    result = run_command(["dpkg-query", "-S", *folders], capture=True, allow_fail=True, env=english_environment())
    if result.returncode not in (0, 1):
        log_warn(f"Handover: dpkg-query -S failed (exit code {result.returncode})")
        return set()
    owned = set()
    for line in (result.stdout or "").splitlines():
        owner, separator, path = line.partition(": /")
        if separator and not owner.startswith(("diversion by ", "local diversion ")):
            owned.add(path)
    return owned


def _pack(paths: Iterable[str]) -> bool:
    """Write these files into ARTWORK_ARCHIVE with their full paths (0600, synced, renamed); False when it would be
    larger than ARTWORK_LIMIT, and then nothing is left of it."""

    archive = SET_ASIDE / ARTWORK_ARCHIVE
    temporary = archive.with_name(f".{ARTWORK_ARCHIVE}.tmp")
    kept = 0
    try:
        with os.fdopen(open_temporary(temporary), "wb") as raw:
            os.fchmod(raw.fileno(), 0o600)
            with tarfile.open(fileobj=raw, mode="w:xz") as tar:
                for path in paths:
                    file = ROOT / path
                    try:
                        item = tar.gettarinfo(file, path)
                        if item.size > ARTWORK_LIMIT:
                            return False
                        data = file.read_bytes() if item.isreg() else b""   # else a link, a hard one too
                    except OSError as error:
                        log_warn(f"Handover: /{path} cannot be kept: {error}")
                        continue
                    item.size = len(data)
                    tar.addfile(item, io.BytesIO(data))
                    kept += 1
                    if raw.tell() > ARTWORK_LIMIT:
                        return False
            raw.flush()
            if raw.tell() > ARTWORK_LIMIT:
                return False
            os.fsync(raw.fileno())
        if kept:
            os.replace(temporary, archive)
            fsync_directory(SET_ASIDE)
            log_info(f"Handover: kept {kept} changed icons, fonts and themes in {archive}")
        return True
    finally:
        temporary.unlink(missing_ok=True)
