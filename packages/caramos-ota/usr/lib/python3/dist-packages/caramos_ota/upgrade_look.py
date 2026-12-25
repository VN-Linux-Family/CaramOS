"""What on this computer stands in the way of the upgrade to the next CaramOS, as far as it can be seen in a moment.

caramos-upgrade has the real look: it reads the lists of the new release and tries the whole upgrade in a copy. This one
only reads a few files of the computer. It serves two: the Update Center does not invite a computer that would be refused
anyway, and the daily count tells the CaramOS site the codes, so that we know before the first invitation how many
computers have which hindrance. That second part happens only while the site asks for it (upgrade_offer.Offer.look), and
never when the person has switched the count off.

The codes are those of caramos-upgrade, only the ones that stop it. Never a name, a path or a number:

    handover      the computer does not get CaramOS from packages yet, or its handover is not finished
    edition       neither Cinnamon nor Xfce
    live          it runs from a USB stick, or its drive is frozen
    file-system   a part of the system is on a file system that cannot be copied for the trial run (/boot on FAT)
    cgroup1       the kernel is told to use version 1 of the control groups: the new systemd does not start with it
    epoptes-lab   it belongs to a Computer Lab with Epoptes, which the new release does not have
    veyon-old     App Center's pin holds Veyon 4.7, which the new release cannot install
A Computer Lab with Veyon 4.11 sends nothing for that: it goes one computer at a time, the teacher's computer and the
pupils' alike, for computers on 2.0 and on 1.7 work together in one room. Whether one is invited is upgrade_offer's.
    home          the home of an account belongs to somebody else, is no folder, or cannot be written
    efi           the partition that UEFI starts from is not there, cannot be written, or is full
    dpkg-broken   a package is only half installed
    nvidia470     the graphics card works with a driver that the new release does not have any more
    dkms          a driver was put in by hand, and nobody would bring it for the new kernel
    disk, boot    too little room
    held          somebody holds a package at its version
    mixed         the computer has sources of the new release already

What needs the network or minutes is left out: what goes, what is missing, what apt makes of it, the programs of others.

Nothing that caramos_ota.cli loads at its start may import this module (tests/test_self_update_gate.py)."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import upgrade_offer
from .constants import STATE_DIR
from .logging_utils import log_info
from .release import moved_by_mint, next_series, upgrading

FILE = STATE_DIR / "upgrade-look.json"
MOST_CODES = 16                       # the site takes no more in one report
MIB = 1024 * 1024
# What the upgrade downloaded and how much larger the system was after it (24/12/2026, the Cinnamon ISO of 1.7 with its
# updates), and what has to stay free. Beside it the way back needs a copy of the system, unless Timeshift has another
# drive for it.
DOWNLOAD, GROWTH, SPARE = 2650 * MIB, 3170 * MIB, 1024 * MIB
KERNEL, INITRD = 30 * MIB, 175 * MIB  # in /boot; the initrd's for a computer that has none
EFI_ROOM = 20 * MIB
NVIDIA_GONE = 470
NVIDIA = re.compile(r"(?:nvidia-(?:driver|dkms|kernel-source|headless)|linux-modules-nvidia)-(?:no-dkms-)?(\d+)\b.*")
NVIDIA_LOADED = re.compile(r"Kernel Module.*?\s(\d+)\.\d")
CGROUP = re.compile(r"(?<!\S)systemd\.unified_cgroup_hierarchy=(?:0|no|n|false|f|off)(?!\S)", re.IGNORECASE)
DISKS = ("ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "jfs")       # what an overlay can lie on
SYSTEM = ("/", "/usr", "/etc", "/var", "/boot", "/opt")
OFFICIAL = re.compile(r"\w+://(?:packages\.linuxmint\.com|security\.ubuntu\.com|(?:[\w.-]+\.)?archive\.ubuntu\.com)(?:[:/\s]|$)")
WHOLE = ("installed", "config-files", "not-installed")
# "Veyon 4.7 (bản cũ)" of App Center holds Veyon at the build of Ubuntu 24.04 with this file (caramos-upgrade's veyon-old).
VEYON_PIN = Path("etc/apt/preferences.d/caramos-veyon-4-7.pref")
SOURCE = re.compile(r"^/usr/src/([^/]+)/dkms\.conf$", re.MULTILINE)


def look(root: Path = Path("/")) -> list[str]:
    """The codes, in the order above. A question that fails is no hindrance: the real look comes later."""

    states = _states(root)
    found = []
    for code, asks in (("handover", lambda: _handover(root, states)), ("edition", lambda: not _edition(states)),
                       ("live", lambda: _live(root)), ("file-system", lambda: _file_system(root)),
                       ("cgroup1", lambda: _cgroup1(root)), ("epoptes-lab", lambda: _lab(root, "epoptes")),
                       ("veyon-old", lambda: (root / VEYON_PIN).is_file() and _installed(states, "veyon-service")), ("home", lambda: _home(root)),
                       ("efi", lambda: _efi(root)), ("dpkg-broken", lambda: _broken(root, states)),
                       ("nvidia470", lambda: _nvidia(root, states)), ("dkms", lambda: _dkms(root)),
                       ("disk", lambda: _disk(root)), ("boot", lambda: _boot(root)),
                       ("held", lambda: any(want == "hold" and state == "installed" for want, state in states.values())),
                       ("mixed", lambda: _mixed(root))):
        try:
            if asks():
                found.append(code)
        except (OSError, ValueError, IndexError):
            continue
    return found


def _word(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _states(root: Path) -> dict[str, tuple[str, str]]:
    """Package -> (what somebody wants of it, its state), from dpkg's database."""

    found = {}
    for stanza in _word(root / "var/lib/dpkg/status").split("\n\n"):
        name = re.search(r"^Package: (\S+)", stanza, re.MULTILINE)
        status = re.search(r"^Status: (\S+) \S+ (\S+)", stanza, re.MULTILINE)
        if name and status and found.get(name[1], ("", ""))[1] != "installed":   # i386 beside amd64
            found[name[1]] = (status[1], status[2])
    return found


def _installed(states: dict[str, tuple[str, str]], name: str) -> bool:
    return states.get(name, ("", ""))[1] == "installed"


def _mounts(root: Path) -> dict[str, tuple[str, set[str]]]:
    """Folder -> kind and options of the file system that is seen there."""

    found = {}
    for line in _word(root / "proc/self/mountinfo").splitlines():
        before, _, after = line.partition(" - ")
        words, more = before.split(), after.split()
        found[re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), words[4])] = (
            more[0], {*words[5].split(","), *(more[2].split(",") if len(more) > 2 else ())})
    return found


def _holds(mounts: dict[str, tuple[str, set[str]]], folder: str) -> str:
    """The mount that a folder is in, "" when nothing is known."""

    return max((mount for mount in mounts if f"{folder}/".startswith(f"{mount.rstrip('/')}/")), key=len, default="")


def _room(folder: Path) -> tuple[int, int]:
    """Which file system a folder is on, and the bytes that are free there."""

    while not folder.exists():
        folder = folder.parent
    state = os.statvfs(folder)
    return folder.stat().st_dev, state.f_bavail * state.f_frsize


# The questions ----------------------------------------------------------------------------------------------------


def _handover(root: Path, states: dict[str, tuple[str, str]]) -> bool:
    return not _installed(states, "caramos-settings-common") or (root / "var/lib/caramos-ota/handover-begun").exists() \
        or (root / "var/lib/caramos/converting").exists()


def _edition(states: dict[str, tuple[str, str]]) -> str:
    """Somebody can add the other desktop: the metapackage counts first, then the settings, then Mint's own mark."""

    left = ["cinnamon", "xfce"]
    for form in ("caramos-desktop-{}", "caramos-settings-{}", "mint-info-{}"):
        found = [edition for edition in left if _installed(states, form.format(edition))]
        if len(found) == 1:
            return found[0]
        left = found or left
    return ""


def _live(root: Path) -> bool:
    mounts = _mounts(root)
    return "/cdrom" in mounts and (root / "cdrom/casper").is_dir() or (root / "run/live").is_dir() \
        or mounts.get("/", ("",))[0] in ("overlay", "aufs")


def _file_system(root: Path) -> bool:
    mounts = _mounts(root)
    return any(mounts[place][0] not in DISKS for folder in SYSTEM if (place := _holds(mounts, folder))) and not _live(root)


def _cgroup1(root: Path) -> bool:
    """What counts is the next start, so the settings of GRUB count too."""

    for place in (root / "proc/cmdline", root / "etc/default/grub", *sorted((root / "etc/default/grub.d").glob("*.cfg"))):
        for line in _word(place).splitlines():
            if not line.lstrip().startswith("#") and CGROUP.search(re.sub("[\"']", " ", line)):
                return True
    return _mounts(root).get("/sys/fs/cgroup", ("cgroup2",))[0] != "cgroup2"


def _lab(root: Path, software: str) -> bool:
    try:
        state = json.loads(_word(root / upgrade_offer.LAB_STATE) or "{}")
    except ValueError:
        state = {}
    if isinstance(state, dict) and state.get("role") in (upgrade_offer.TEACHER, upgrade_offer.STUDENT):
        return (state.get("backend") == "epoptes") == (software == "epoptes")
    if software == "veyon":
        return bool(upgrade_offer.lab_role(root))
    wanted = root / "etc/systemd/system/multi-user.target.wants"
    return any((wanted / name).is_symlink() for name in ("epoptes.service", "epoptes-client.service"))


def _home(root: Path) -> bool:
    """Only homes on the drives of this computer: a server that does not answer would hold the look for minutes."""

    mounts = _mounts(root)
    for line in _word(root / "etc/passwd").splitlines():
        fields = line.split(":")
        if len(fields) < 7 or not fields[2].isascii() or not fields[2].isdigit() or not 1000 <= int(fields[2]) <= 60000 \
                or fields[6].rpartition("/")[2] in ("nologin", "false"):
            continue
        place = _holds(mounts, fields[5])
        if place and mounts[place][0] not in DISKS:
            continue
        home = root / fields[5].lstrip("/")
        if not os.path.lexists(home):
            continue
        state = home.stat()
        if not home.is_dir() or state.st_uid != int(fields[2]) or os.statvfs(home).f_flag & os.ST_RDONLY:
            return True
    return False


def _efi(root: Path) -> bool:
    if not (root / "sys/firmware/efi").is_dir():
        return False
    # The first question also mounts one that is mounted when somebody asks for it.
    free = _room(root / "boot/efi")[1]
    kind, options = _mounts(root).get("/boot/efi", ("", set()))
    return kind in ("", "autofs") or "ro" in options or free < EFI_ROOM


def _broken(root: Path, states: dict[str, tuple[str, str]]) -> bool:
    return any(state not in WHOLE for _want, state in states.values()) \
        or any(path.name.isdigit() for path in (root / "var/lib/dpkg/updates").glob("*"))


def _nvidia(root: Path, states: dict[str, tuple[str, str]]) -> bool:
    """The driver that is loaded counts, else a package on a computer that has such a card."""

    if loaded := NVIDIA_LOADED.search(_word(root / "proc/driver/nvidia/version")):
        return int(loaded[1]) <= NVIDIA_GONE
    if not any(_word(path).strip() == "0x10de" for path in (root / "sys/bus/pci/devices").glob("*/vendor")):
        return False
    return any(int(match[1]) <= NVIDIA_GONE for name in states
               if _installed(states, name) and (match := NVIDIA.fullmatch(name)))


def _dkms(root: Path) -> bool:
    """A module in DKMS that no package has brought."""

    here = {f"{path.parent.parent.name}-{path.parent.name}" for path in (root / "var/lib/dkms").glob("*/*/source")}
    if not here:
        return False
    owned = {match[1] for path in (root / "var/lib/dpkg/info").glob("*.list") for match in SOURCE.finditer(_word(path))}
    return bool(here - owned)


def _system_bytes(root: Path) -> int:
    """About what a copy of the system takes: what the packages say of themselves."""

    if json.loads(_word(root / "etc/timeshift/timeshift.json") or "{}").get("backup_device_uuid"):
        return 0    # Timeshift makes the copy, maybe on another drive
    return 1024 * sum(int(size) for size in re.findall(r"^Installed-Size: (\d+)$", _word(root / "var/lib/dpkg/status"),
                                                       re.MULTILINE))


def _disk(root: Path) -> bool:
    needs: dict[int, list[int]] = {}
    for folder, size in (("", SPARE), ("usr", GROWTH), ("var", DOWNLOAD + _system_bytes(root))):
        device, free = _room(root / folder)
        need = needs.setdefault(device, [0, free])
        need[0] += size
    return any(needed > free for needed, free in needs.values())


def _boot(root: Path) -> bool:
    """Only a /boot of its own: on the system's drive _disk() has asked."""

    device, free = _room(root / "boot")
    if device == _room(root)[0]:
        return False
    initrd = max((path.stat().st_size for path in (root / "boot").glob("initrd.img-*") if not path.is_symlink()),
                 default=INITRD)
    # The new kernel with its initrd, which is written beside itself once, and those of now for the way back.
    return free < 2 * KERNEL + initrd * 34 // 10


def _mixed(root: Path) -> bool:
    """Mint's or Ubuntu's own servers with the name of the new release: somebody has begun by hand."""

    to = next_series()
    names = re.compile(rf"\b(?:{to.ubuntu}|{to.mint})\b") if to else None
    return names is not None and any(names.search(source) and OFFICIAL.search(source) for source in _sources(root))


def _sources(root: Path) -> Iterator[str]:
    """Each source that is on: a line, or a stanza of the newer form."""

    folder = root / "etc/apt/sources.list.d"
    for path in (root / "etc/apt/sources.list", *folder.glob("*.list")):
        yield from (line for line in _word(path).splitlines() if line.lstrip().startswith("deb"))
    for path in folder.glob("*.sources"):
        for stanza in re.split(r"\n\s*\n", _word(path)):
            lines = [line for line in stanza.splitlines() if not line.startswith("#")]
            if not any(re.fullmatch(r"enabled:\s*(?:no|false|without|off|disable|0)\s*", line, re.IGNORECASE) for line in lines):
                yield "\n".join(lines)


# Once a day ---------------------------------------------------------------------------------------------------------


def _day(now: datetime | None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def after_count(*, now: datetime | None = None, root: Path = Path("/"), file: Path | None = None,
                opener: Callable | None = None) -> None:
    """After the daily count has gone out: ask the site whether it wants the look, and keep what it finds for the next
    count. As long as the site says no, nothing is looked at and nothing is written."""

    wanted = next_series() is not None and not moved_by_mint(root) and not upgrading(root) \
        and upgrade_offer.ask(opener=opener).look
    if not wanted:
        (file or FILE).unlink(missing_ok=True)
        return
    codes = look(root)[:MOST_CODES]
    _keep({"day": _day(now).strftime("%Y-%m-%d"), "codes": codes}, file or FILE)
    log_info(f"What stands in the way of the next CaramOS here: {', '.join(codes) or 'nothing'}")


def _keep(data: dict, file: Path) -> None:
    """Readable by everyone: the notices are chosen in the person's session."""

    file.parent.mkdir(parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix=f".{file.name}.", dir=file.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o644)
            json.dump(data, handle)
        os.replace(staging, file)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def last(*, now: datetime | None = None, file: Path | None = None) -> list[str] | None:
    """What the look of today or yesterday found; None without one. An older one says nothing about today, and the site
    may have closed since."""

    try:
        data = json.loads((file or FILE).read_text(encoding="utf-8"))
        day, codes = data["day"], data["codes"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    days = [(_day(now) - timedelta(days=back)).strftime("%Y-%m-%d") for back in (0, 1)]
    if day not in days or not isinstance(codes, list) \
            or not all(isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,31}", code) for code in codes):
        return None
    return codes[:MOST_CODES]
