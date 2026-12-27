"""The computer itself, for checks.py: what it starts with, its driver, its part in a lab, and the homes."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from caramos_convert import accounts, homes, texts
from caramos_convert import checks as convert_checks
from caramos_convert.checks import MIB

# The last series of NVIDIA's driver that 26.04 does not have any more; 535 and newer are there.
NVIDIA_GONE = 470
# The packages that bring the driver itself. Its libraries alone can be left over from an older one.
NVIDIA = re.compile(r"(?:nvidia-(?:driver|dkms|kernel-source|headless)|linux-modules-nvidia)-(?:no-dkms-)?(\d+)\b.*")
NVIDIA_CARD = "0x10de"
NVIDIA_LOADED = re.compile(r"Kernel Module.*?\s(\d+)\.\d")
CGROUP = re.compile(r"(?<!\S)(systemd\.unified_cgroup_hierarchy=(?:0|no|n|false|f|off))(?!\S)", re.IGNORECASE)
LAB = Path("var/lib/caramos-ota/lab/state.json")
VEYON_KEYS = Path("etc/veyon/keys")
# "Veyon 4.7 (bản cũ)" of App Center: this file holds Veyon at the build of Ubuntu 24.04.
VEYON_PIN = Path("etc/apt/preferences.d/caramos-veyon-4-7.pref")
UNITS, AT_THE_START = Path("usr/lib/systemd/system"), Path("etc/systemd/system/multi-user.target.wants")
# What homes.py says of an account that stops here too: nobody could change a setting of such an account at its first login on
# CaramOS 2, or its files cannot be read. The other codes are about the copy of the old look, which only caramos-convert makes.
HOMES = (homes.FOREIGN_OWNER, homes.NOT_A_FOLDER, homes.READ_ONLY, homes.LOCKED, homes.NOT_WRITABLE, homes.UNREADABLE)
# A computer that starts by UEFI. GRUB writes some 5 MB on its small partition, the new files beside the old ones.
UEFI, EFI, EFI_BYTES = Path("sys/firmware/efi"), Path("boot/efi"), 20 * MIB
NO_LOGIN = ("/usr/sbin/nologin", "/sbin/nologin", "/bin/false", "/usr/bin/false")


def cgroup1(root: Path) -> str | None:
    """systemd 259 does not start with version 1 of the control groups. What counts is the next start, so the settings of
    GRUB count too."""
    places = [root / "proc/cmdline", root / "etc/default/grub", *sorted((root / "etc/default/grub.d").glob("*.cfg"))]
    for place in places:
        for line in convert_checks._word(place).splitlines():
            if not line.lstrip().startswith("#") and (match := CGROUP.search(re.sub("[\"']", " ", line))):
                return match[1]
    kind = homes._mounts(root).get("/sys/fs/cgroup")
    return "" if kind is not None and kind != "cgroup2" else None


def nvidia(root: Path, states: dict[str, tuple[str, str]]) -> int | None:
    """The series of a driver of NVIDIA's that the new release does not have, on a computer that needs it. The one that is
    loaded counts, also when it is from NVIDIA's own installer. While none is loaded a package counts, if there is a card."""
    if loaded := NVIDIA_LOADED.search(convert_checks._word(root / "proc/driver/nvidia/version")):
        series = [int(loaded[1])]
    elif any(convert_checks._word(path) == NVIDIA_CARD for path in (root / "sys/bus/pci/devices").glob("*/vendor")):
        series = [int(match[1]) for name, (_, state) in states.items()
                  if state == "installed" and (match := NVIDIA.fullmatch(name))]
    else:
        series = []
    return min((number for number in series if number <= NVIDIA_GONE), default=None)


def lab(root: Path) -> str | None:
    """The part of this computer in a school lab with Veyon, or None. Set up by CaramOS's lab program, or by hand: then
    the keys tell. The same rule as caramos-ota's (caramos_ota.upgrade_offer.lab_role), which decides whether the computer
    may go, so that the window's words agree with it: a lab program's file that cannot be read makes a pupil's computer,
    and anything in a folder of Veyon's keys counts."""
    if _lab_program_unreadable(root):
        return "student"
    software, role = _lab_program(root)
    if role:   # a lab with Epoptes is none with Veyon, whatever keys an earlier one left: epoptes() tells it
        return None if software == "epoptes" else role
    for role, folder in (("teacher", "private"), ("student", "public")):
        if any((root / VEYON_KEYS / folder).glob("*")):
            return role
    return None


def _lab_program_unreadable(root: Path) -> bool:
    """Whether the lab program's file is there but cannot be read as its state."""
    try:
        return not isinstance(json.loads((root / LAB).read_text(encoding="utf-8")), dict)
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True


def epoptes(root: Path) -> str | None:
    """The part of this computer in a lab with Epoptes, or None: Ubuntu 26.04 does not have it, and the teacher's window of
    the old one does not open there. By hand it is set up by its package alone, which starts it with the computer. That
    counts and not the package, which stays when a lab has changed to Veyon. The teacher's package brings the students' and
    starts it too, so where the teacher's is, the other says nothing."""
    software, role = _lab_program(root)
    if software:
        return (role or None) if software == "epoptes" else None
    for role, name in (("teacher", "epoptes.service"), ("student", "epoptes-client.service")):
        if (root / UNITS / name).is_file():
            return role if (root / AT_THE_START / name).is_symlink() else None
    return None


def _lab_program(root: Path) -> tuple[str, str]:
    """What CaramOS's lab program has set up here: the software and the part of this computer, or two empty words."""
    try:
        state = json.loads((root / LAB).read_text(encoding="utf-8"))
        software, role = state.get("backend"), state.get("role")
    except (OSError, ValueError, AttributeError):
        return "", ""
    return software if isinstance(software, str) else "", role if role in ("teacher", "student") else ""


def old_veyon(root: Path, states: dict[str, tuple[str, str]]) -> bool:
    """Whether App Center's pin holds the Veyon of Ubuntu 24.04 here. 26.04 cannot install that build (it asks for the very Qt
    of 24.04), so apt would leave it and its Qt as they are, on a system of another release."""
    return (root / VEYON_PIN).is_file() and states.get("veyon-service", ("", ""))[1] == "installed"


def closed_homes(root: Path) -> list[str]:
    try:
        people = accounts.people_at_home(root)
    except FileNotFoundError:
        return []
    return [texts.printable(user) for _, (user, home, _) in sorted(people.items()) if homes.closed(root, user, home)]


def unseen_homes(root: Path) -> list[str]:
    """Who has a home that nobody can look at: an account whose home is not there now, such as on a drive that is away, and
    a home without an account in this computer's list, because a server of an office or a school knows it."""
    try:
        lines = (root / "etc/passwd").read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    people = [fields for fields in (line.split(":") for line in lines)
              if len(fields) > 6 and fields[2].isascii() and fields[2].isdigit()]
    there = {home for _, home, _ in accounts.people_at_home(root).values()}
    away = [name for name, _, uid, _, _, home, shell in (fields[:7] for fields in people)
            if accounts.FIRST_UID <= int(uid) <= accounts.LAST_UID and shell not in NO_LOGIN and home not in there]
    return [texts.printable(name).replace(" ", "_") for name in dict.fromkeys([*away, *(home.name for home in homes_of_strangers(root))])]


def homes_of_strangers(root: Path) -> list[Path]:
    """The homes without an account in this computer's list."""
    people = [line.split(":") for line in (root / "etc/passwd").read_text(encoding="utf-8", errors="replace").splitlines()]
    people = [fields for fields in people if len(fields) > 6 and fields[2].isascii() and fields[2].isdigit()]
    numbers, homes_here = {int(fields[2]) for fields in people}, {root / fields[5].lstrip("/") for fields in people}
    strangers = []
    # /home/lan@school.edu, or /home/SCHOOL/lan in a folder that belongs to root.
    for folder in [*_folders(root / "home"), *(one for top in _folders(root / "home") if _owner(top) == 0 for one in _folders(top))]:
        uid = _owner(folder)
        if uid >= accounts.FIRST_UID and uid not in numbers and folder not in homes_here:
            strangers.append(folder)
    return strangers


def _folders(folder: Path) -> list[Path]:
    try:
        with os.scandir(folder) as listed:
            return sorted(Path(entry.path) for entry in listed if entry.name[0] != "." and entry.is_dir(follow_symlinks=False))
    except OSError:
        return []


def _owner(folder: Path) -> int:
    """A file system of an account's own (sshfs) says nothing, not even to root."""
    try:
        return folder.stat().st_uid
    except OSError:
        return -1


def efi(root: Path) -> str | None:
    """What is wrong with the partition that a computer with UEFI starts from. The rehearsal has no disks, and there GRUB is
    not written. On the computer its packages fail when it cannot be, and the upgrade would stop halfway."""
    if not (root / UEFI).is_dir():
        return None
    # The first question also mounts one that is mounted when somebody asks for it.
    _, free = convert_checks._file_system(root / EFI)
    options = None
    for line in convert_checks._word(root / "proc/self/mountinfo").splitlines():
        before, _, after = line.partition(" - ")
        if before.split()[4] == f"/{EFI}" and after.split()[0] != "autofs":
            options = {*before.split()[5].split(","), *after.split()[2].split(",")}
    if options is None:
        return "missing"
    if "ro" in options:
        return "read-only"
    return f"{EFI_BYTES} {free}" if free < EFI_BYTES else None
