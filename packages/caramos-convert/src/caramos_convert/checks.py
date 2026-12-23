"""The checks before the yes: whatever speaks against a conversion of this computer, all of it at once (design 4.6).

Nothing here repairs anything. What was broken was broken before CaramOS came, so the person gets the names and the
command, and decides."""

from __future__ import annotations

import fcntl
import os
import re
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .offer import MINT, Offer, input_methods, packages
from .view import Simulation, View, ViewError, whose

# With one of these the person may go on. Every other code stops: the window has no "Bắt đầu" then.
WARNINGS = ("foreign-source", "battery", "metered")
MIB = 1024 * 1024
# What the install needs beyond the files: dpkg's own data, logs, the copy of the old sources.
SPARE = 1024 * MIB
BOOT_SPARE = 32 * MIB
# The file that Mint's program for software sources writes. Whatever mirror the person chose, it stands there.
OFFICIAL_FILE = "official-package-repositories."
OFFICIAL_HOST = re.compile(
    r"\w+://(?:packages\.linuxmint\.com|security\.ubuntu\.com|(?:[\w.-]+\.)?archive\.ubuntu\.com)(?:[:/]|$)"
)
LOW_BATTERY = 50
# NetworkManager's answers "yes" and "guess yes".
METERED = ("u 1", "u 3")


@dataclass(frozen=True)
class Problem:
    """`detail` is no text for people but what the text needs, by code:

    source-line      <file>:<line>; one problem for each line
    source, foreign-source  the address, without user name and password; one problem for each
    dpkg-broken, held, removes, no-meta  names of packages, one space between them, ready for a command.
                     (dpkg-broken: dpkg's own words when it cannot read its database)
    disk             <folder> <bytes needed> <bytes free>; one problem for each file system
    solver           apt's own words
    battery          the charge in percent
    live, offline, metered  empty
    """

    code: str
    detail: str
    stops: bool


def run_checks(view: View, edition: str, root: Path | None = None) -> list[Problem]:
    """Look at the computer of the view, whose folder `root` is. Reads every package source anew. dpkg must not be at
    work meanwhile (busy): its packages would seem to be broken."""
    if root not in (None, view.root):
        raise ValueError(f"the view reads {view.root}, not {root}")
    return _examine(view, edition).problems


def look(view: View, edition: str, release: str, *, timeshift: str) -> tuple[Offer, list[str]]:
    """The offer for this computer, and the packages to fetch and install when the person says yes. `edition` and
    `release` come from support.sh: `cinnamon`, `22.3`."""
    view.release = release
    found = _examine(view, edition)
    offer = Offer(
        edition=edition,
        release=release,
        upgrade_first=release != MINT,
        download_bytes=found.simulation.download_bytes,
        disk_bytes=found.simulation.disk_bytes,
        adds=found.simulation.installs,
        removes=found.simulation.removals,
        skipped=tuple(found.skipped),
        input_methods=input_methods(found.states),
        problems=tuple(found.problems),
        timeshift=timeshift,
    )
    return offer, found.names


def busy(root: Path = Path("/")) -> bool:
    """Whether another program holds a lock of dpkg. Only asks for it, so nobody is kept waiting by us."""
    for name in ("lock-frontend", "lock"):
        try:
            with open(root / "var/lib/dpkg" / name, "rb") as file:
                # struct flock: type, whence, start, length (0: to the end), pid.
                asked = struct.pack("hhqqi4x", fcntl.F_WRLCK, 0, 0, 0, 0)
                kind = struct.unpack("hhqqi4x", fcntl.fcntl(file, fcntl.F_GETLK, asked))[0]
        except FileNotFoundError:
            continue
        if kind != fcntl.F_UNLCK:
            return True
    return False


@dataclass
class _Found:
    problems: list[Problem]
    names: list[str]
    skipped: list[str]
    simulation: Simulation
    states: dict[str, tuple[str, str]]

    def add(self, code: str, detail: str = "") -> None:
        self.problems.append(Problem(code, detail, code not in WARNINGS))


def _examine(view: View, edition: str) -> _Found:
    found = _Found([], [], [], Simulation(), {})
    root = view.root
    if _live(root):
        found.add("live")
    for aside in view.prepare(release=view.release):
        if aside.line is not None:
            found.add("source-line", f"{aside.path}:{aside.line}")
    try:
        found.states = view.states()
        broken = _broken(view, found.states)
    except ViewError as error:
        broken = str(error)
    if broken:
        found.add("dpkg-broken", broken)
    result = view.update()
    if result.offline:
        found.add("offline")
    else:
        for address in result.failed:
            found.add("source" if _needed(address, view.addresses()[address]) else "foreign-source", address)
        if found.states:
            found.names, found.skipped = packages(view, edition)
            found.simulation = view.simulate(found.names)
            _solution(view, edition, found)
    for folder, needed, free in _too_full(root, found.simulation):
        found.add("disk", f"{folder} {needed} {free}")
    charge = _battery(root)
    if charge is not None and charge < LOW_BATTERY:
        found.add("battery", str(charge))
    if _metered(root):
        found.add("metered")
    return found


def _solution(view: View, edition: str, found: _Found) -> None:
    """What speaks against the packages that would come. When apt finds no way, and something is in the list already that
    explains it, apt's words would only name the consequence."""
    explained = any(problem.code in ("source", "dpkg-broken") for problem in found.problems)
    simulation = found.simulation
    meta = f"mint-meta-{edition}"
    if meta in found.names:
        alone = view.simulate([meta], sizes=False)
        if alone.removals or alone.error and not explained:
            found.add("no-meta", meta)
            return
    held = {name for name, (want, _) in found.states.items() if want == "hold"}
    if simulation.error and held:
        # apt only says that something is held. What it would change without the holds are the names.
        free = view.simulate(found.names, ignore_holds=True, sizes=False)
        simulation = simulation if free.error else free
    changed = [name for name in (*simulation.installs, *simulation.upgrades, *simulation.removals) if name in held]
    if changed:
        found.add("held", " ".join(changed))
    # apt also wants to take away what is only half there.
    broken = " ".join(problem.detail for problem in found.problems if problem.code == "dpkg-broken").split()
    removed = [name for name in simulation.removals if name not in (*view.allowed_removals, *changed, *broken)]
    if removed:
        found.add("removes", " ".join(removed))
    if found.simulation.error and not (changed or removed or explained):
        found.add("solver", found.simulation.error)


def _live(root: Path) -> bool:
    """A system that runs from an installation medium, or from another one that forgets everything at the end."""
    try:
        lines = (root / "proc/mounts").read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        lines = []
    kinds = {fields[1]: fields[2] for fields in map(str.split, lines) if len(fields) > 2}
    from_medium = "/cdrom" in kinds and (root / "cdrom/casper").is_dir()
    return from_medium or (root / "run/live").is_dir() or kinds.get("/") in ("overlay", "aufs")


def _broken(view: View, states: dict[str, tuple[str, str]]) -> str:
    """The packages that are half there or miss what they need. Not everything that `dpkg --audit` prints: it also names
    a package without checksums, as some programs from elsewhere are, which hinders nobody and which neither
    `dpkg --configure -a` nor `apt --fix-broken install` ever puts right."""
    whole = ("installed", "config-files", "not-installed")
    names = [name for name, (_, state) in states.items() if state not in whole]
    names += re.findall(r"^ (\S+) : ", view.check(), re.MULTILINE)
    return " ".join(dict.fromkeys(names))


def _needed(address: str, files: set[str]) -> bool:
    """Whether a source is one of ours, of Mint or of Ubuntu: the packages come from those."""
    official = any(name.startswith(OFFICIAL_FILE) for name in files)
    return bool(whose(address) or official or OFFICIAL_HOST.match(address))


def _too_full(root: Path, simulation: Simulation) -> list[tuple[str, int, int]]:
    """Each file system without enough room: its first folder, the bytes it needs, the bytes that are free."""
    # The boot splash changes, and a new initrd is written beside the old one before that goes.
    initrd = max((path.stat().st_size for path in (root / "boot").glob("initrd.img-*")), default=0)
    needs = {"/": 0, "/var": simulation.download_bytes, "/usr": max(0, simulation.disk_bytes)}
    systems: dict[int, tuple[str, int, int]] = {}
    for folder, needed in needs.items():
        device, free = _file_system(root / folder[1:])
        first, before, _ = systems.get(device, (folder, SPARE, 0))
        systems[device] = (first, before + needed, free)
    device, free = _file_system(root / "boot")
    first, before, _ = systems.get(device, ("/boot", 0, 0))
    systems[device] = (first, before + BOOT_SPARE + initrd, free)
    return [(folder, needed, free) for folder, needed, free in systems.values() if free < needed]


def _file_system(folder: Path) -> tuple[int, int]:
    """Which file system a folder is on, and the bytes that are free there for everybody."""
    while not folder.exists():
        folder = folder.parent
    state = os.statvfs(folder)
    return folder.stat().st_dev, state.f_bavail * state.f_frsize


def _battery(root: Path) -> int | None:
    """The charge in percent of a computer that runs on its battery, else None. A mouse has a battery too, of the scope
    Device."""
    charges = []
    for supply in sorted((root / "sys/class/power_supply").glob("*")):
        kind = _word(supply / "type")
        if kind != "Battery" and _word(supply / "online") == "1":
            return None
        if kind == "Battery" and _word(supply / "scope") != "Device" and _word(supply / "capacity").isdigit():
            charges.append((_word(supply / "status"), int(_word(supply / "capacity"))))
    if not any(status == "Discharging" for status, _ in charges):
        return None
    return sum(charge for _, charge in charges) // len(charges)


def _word(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _metered(root: Path) -> bool:
    """Whether NetworkManager says that somebody pays for this connection by the megabyte."""
    socket = root / "run/dbus/system_bus_socket"
    if not socket.exists():
        return False
    name = "org.freedesktop.NetworkManager"
    command = ["busctl", f"--address=unix:path={socket}", "--timeout=5", "get-property", name, f"/{name.replace('.', '/')}",
               name, "Metered"]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.stdout.strip() in METERED
