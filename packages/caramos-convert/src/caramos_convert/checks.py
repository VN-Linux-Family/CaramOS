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

from . import homes, mint_upgrade, rehearse, series, texts, trial
from .offer import Offer, choose, input_methods
from .view import Simulation, View, ViewError, whose

# With one of these the person may go on. Every other code stops: the window has no "Bắt đầu" then.
WARNINGS = ("foreign-source", "battery", "metered", "home-unseen", "home-untried", "wayland")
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
# NetworkManager's answers "yes" and "guess yes", "no" and "guess no". 0 is "unknown".
METERED, NOT_METERED = ("u 1", "u 3"), ("u 2", "u 4")


@dataclass(frozen=True)
class Problem:
    """`detail` is no text for people but what the text needs, by code:

    source-line      <file>:<line>; one problem for each line
    source, foreign-source  the address, without user name and password; one problem for each
    dpkg-broken, held, removes, no-meta  names of packages, one space between them, ready for a command.
                     (dpkg-broken: dpkg's own words when it cannot read its database)
    disk             <folder> <bytes needed> <bytes free>; one problem for each file system. Without room for the view
                     itself nothing was read, so the bytes needed are the least: the packages come on top
    file-system      <folder> <kind>, for each one that the rehearsal cannot copy; without a rehearsal nothing begins
    solver           apt's own words
    not-out-yet      the same, while a release of CaramOS is halfway out: nothing to do but wait
    offline          empty, or `clock` when the reason is the clock of this computer, which is behind
    battery          the charge in percent
    live, metered, mint-target, mint-mirror  empty
    home             what speaks against the conversion of an account (homes.py), `<user>:<code>:<path>` for each,
                     what is locked in a tree after it (`:<path>` each, or `:*`), one space between them
                     (texts.home_detail); one problem for all accounts
    home-unseen      the accounts whose home nobody can read now, one space between them
    home-untried     those whose home is on a drive that the rehearsal's copy does not have, such as a network drive
    wayland          those who chose a Wayland session at their last login, where CaramOS's steps for an account do not run.
                     Only on a Mint 27: up to 22.3 such a session is a trial of Mint's
    home-none        no account can be tried at all: `closed:<user>` or `drive:<user>` for each, one space between them
    """

    code: str
    detail: str
    stops: bool


def run_checks(view: View, edition: str, root: Path | None = None) -> list[Problem]:
    """Look at the computer of the view, whose folder `root` is. Reads every package source anew, unless the disk is too
    full for that. dpkg must not be at work meanwhile (busy): its packages would seem to be broken."""
    if root not in (None, view.root):
        raise ValueError(f"the view reads {view.root}, not {root}")
    return _examine(view, edition).problems


def look(view: View, edition: str, release: str, codename: str = mint_upgrade.CODENAME, *, timeshift: str
         ) -> tuple[Offer, list[str]]:
    """The offer for this computer, and CaramOS's packages to fetch and install when the person says yes: none when a
    problem came before them. What else has to come first is in view.ahead, and its plan in view.upgrade. `edition`,
    `release` and `codename` come from support.sh: `cinnamon`, `22.1`, `xia`."""
    view.release = release
    mint_upgrade.use(view, None)
    found = _examine(view, edition, "" if release in series.READY else codename)
    offer = Offer(
        edition=edition,
        release=release,
        upgrade_first=release not in series.READY,
        download_bytes=found.simulation.download_bytes,
        # The rehearsal unpacks everything once more, and its copy goes again before the real one begins.
        disk_bytes=max(found.simulation.disk_bytes, found.copy_bytes),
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
    # What the rehearsal's copy takes.
    copy_bytes: int = 0

    def add(self, code: str, detail: str = "") -> None:
        self.problems.append(Problem(code, detail, code not in WARNINGS))


def _examine(view: View, edition: str, codename: str = "") -> _Found:
    """`codename`: of a Mint that has to go to 22.3 first."""
    found = _Found([], [], [], Simulation(), {})
    root = view.root
    if _live(root):
        # Its / is one that cannot be copied either.
        found.add("live")
    else:
        for detail in _not_copied(root):
            found.add("file-system", detail)
    # The view takes 320 MB on a real Mint. Where a conversion has no room in any case, it would fill the disk to the last
    # byte, and apt would then blame a server or itself. So only what writes nothing is asked there. Nothing of the view
    # is on /boot.
    too_full = _too_full(root, Simulation())
    room = all(folder == "/boot" for folder, _, _ in too_full)
    if room:
        for aside in view.prepare(release=view.release):
            if aside.line is not None:
                found.add("source-line", f"{aside.path}:{aside.line}")
    try:
        found.states = view.states()
        broken = _broken(root, found.states, view.check() if room else "")
    except ViewError as error:
        broken = str(error)
    if broken:
        found.add("dpkg-broken", broken)
    if room:
        _packages(view, edition, codename, found)
        found.copy_bytes = rehearse.room(view, found.simulation)
        too_full = _too_full(root, found.simulation, found.copy_bytes)
    for folder, needed, free in too_full:
        found.add("disk", f"{folder} {needed} {free}")
    _homes(root, edition, found)
    if series.of(view.release) is series.RESOLUTE and (names := _on_wayland(root)):
        found.add("wayland", " ".join(names))
    charge = _battery(root)
    if charge is not None and charge < LOW_BATTERY:
        found.add("battery", str(charge))
    if _metered(root):
        found.add("metered")
    return found


def _homes(root: Path, edition: str, found: _Found) -> None:
    """Every account that the conversion converts, only read (Task 15). One that stops is named with the place; one
    that the rehearsal cannot try is named too, and checked at its first login. When that is every one of them, nothing
    begins: a trial of nobody is none."""
    findings, people = homes.examine(root, edition)
    stopping = [(item.user, item.code, item.path, item.inside, item.many) for item in findings
                if item.code not in homes.CANNOT_BE_TRIED]
    untried = {code: list(dict.fromkeys(texts.printable(item.user) for item in findings if item.code == code))
               for code in homes.CANNOT_BE_TRIED}
    if stopping:
        found.add("home", texts.home_detail(stopping))
    if people and len({item.user for item in findings if item.code in homes.CANNOT_BE_TRIED}) == people:
        found.add("home-none", " ".join(f"{word}:{user}" for word, code in (("closed", homes.UNSEEN), ("drive", homes.UNTRIED))
                                        for user in untried[code]))
        return
    for code, users in untried.items():
        if users:
            found.add(f"home-{code}", " ".join(users))


def _on_wayland(root: Path) -> list[str]:
    """The accounts whose chosen session is there for Wayland only, from the files of AccountsService that LightDM asks."""
    x11, wayland = ({path.stem for path in (root / "usr/share" / folder).glob("*.desktop")}
                    for folder in ("xsessions", "wayland-sessions"))
    found = []
    for path in sorted((root / "var/lib/AccountsService/users").glob("*")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        chosen = re.findall(r"^X?Session=[ \t]*(\S+)[ \t]*$", text, re.MULTILINE)
        if chosen and chosen[0] in wayland - x11:
            found.append(texts.printable(path.name))
    return found


def _packages(view: View, edition: str, codename: str, found: _Found) -> None:
    """Whether the sources answer, and whether the packages can come from them. An older Mint has its own sources read for
    Mint's data only: what counts then are the new ones, so an old mirror that is gone hinders nobody who has the data."""
    view.update()
    error = ""
    if codename and found.states:
        try:
            mint_upgrade.plan(view, codename)
        except mint_upgrade.MintUpgradeError as other:
            found.add(other.code)
            return
        except ViewError as words:
            error = str(words)
    result = view.updated
    if result.offline:
        found.add("offline", "clock" if result.clock else "")
        return
    for address in result.failed:
        found.add("source" if _needed(address, view.addresses()[address]) else "foreign-source", address)
    if error:
        if not _explained(found):
            found.add("solver", error)
    elif view.upgrade and not _explained(found) and not mint_upgrade.leads_to_target(view):
        found.add("mint-target")
    elif found.states:
        found.names, found.skipped, simulation = choose(view, edition)
        found.simulation = view.with_sizes(simulation, [*view.ahead, *found.names])
        _solution(view, edition, found)


def _explained(found: _Found) -> bool:
    """Whether something is in the list already whose consequence an error of apt is."""
    return any(problem.code in ("source", "dpkg-broken") for problem in found.problems)


def _solution(view: View, edition: str, found: _Found) -> None:
    """What speaks against the packages that would come."""
    explained = _explained(found)
    simulation = found.simulation
    meta = f"mint-meta-{edition}"
    if meta in found.names:
        alone = view.simulate([*view.ahead, meta], sizes=False)
        if not set(alone.removals) <= set(view.allowed_removals) or alone.error and not explained:
            found.add("no-meta", meta)
            return
    held = {name for name, (want, _) in found.states.items() if want == "hold"}
    if simulation.error and held:
        # apt only says that something is held. What it would change without the holds are the names.
        free = view.simulate([*view.ahead, *found.names], ignore_holds=True, sizes=False)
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
        found.add("not-out-yet" if view.not_out_yet() else "solver", found.simulation.error)


def _live(root: Path) -> bool:
    """A system that runs from an installation medium, or from another one that forgets everything at the end."""
    try:
        lines = (root / "proc/mounts").read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        lines = []
    kinds = {fields[1]: fields[2] for fields in map(str.split, lines) if len(fields) > 2}
    from_medium = "/cdrom" in kinds and (root / "cdrom/casper").is_dir()
    return from_medium or (root / "run/live").is_dir() or kinds.get("/") in ("overlay", "aufs")


def _not_copied(root: Path) -> list[str]:
    """What the rehearsal would say after the whole download, such as of a /boot on vfat: the folder and the kind of each
    file system that packages write in and that gets no overlay."""
    try:
        everything = trial.mounts((root / "proc/self/mountinfo").read_text(encoding="utf-8", errors="replace"))
    except FileNotFoundError:
        return []
    return [f"{mount.place} {mount.kind}" for mount in trial.without_copy(everything, trial.wanted(everything, ()))]


def _broken(root: Path, states: dict[str, tuple[str, str]], unmet: str) -> str:
    """The packages that are half there or miss what they need (`unmet`: apt's words about those). Not everything that
    `dpkg --audit` prints: it also names a package without checksums, as some programs from elsewhere are, which hinders
    nobody and which neither `dpkg --configure -a` nor `apt --fix-broken install` ever puts right."""
    whole = ("installed", "config-files", "not-installed")
    names = [name for name, (_, state) in states.items() if state not in whole]
    names += re.findall(r"^ (\S+) : ", unmet, re.MULTILINE)
    # What dpkg writes here goes into its database at the end. After a cut in between, apt refuses every install until
    # `dpkg --configure -a`, also when all packages are whole. A file that names none was cut itself.
    for path in sorted((root / "var/lib/dpkg/updates").glob("*")):
        if re.fullmatch(r"[0-9]+", path.name):
            text = path.read_text(encoding="utf-8", errors="replace")
            names += re.findall(r"^Package: (\S+)", text, re.MULTILINE) or ["dpkg"]
    return " ".join(dict.fromkeys(names))


def _needed(address: str, files: set[str]) -> bool:
    """Whether a source is one of ours, of Mint or of Ubuntu: the packages come from those."""
    official = any(name.startswith(OFFICIAL_FILE) for name in files)
    return bool(whose(address) or official or OFFICIAL_HOST.match(address))


def _too_full(root: Path, simulation: Simulation, copy_bytes: int = 0) -> list[tuple[str, int, int]]:
    """Each file system without enough room: its first folder, the bytes it needs, the bytes that are free. `copy_bytes`:
    what the copy of the rehearsal takes, below /var, and gives back before the real one begins."""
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
    # The greater of the two: the rehearsal's copy, or what is there at the end.
    device, free = _file_system(root / "var")
    first, before, _ = systems[device]
    systems[device] = (first, max(before, SPARE + simulation.download_bytes + copy_bytes), free)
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
    return bool(metered(root))


def metered(root: Path) -> bool | None:
    """The same, and None when nobody could say so: caramos-upgrade tells the person."""
    socket = root / "run/dbus/system_bus_socket"
    if not socket.exists():
        return None
    name = "org.freedesktop.NetworkManager"
    command = ["busctl", f"--address=unix:path={socket}", "--timeout=5", "get-property", name, f"/{name.replace('.', '/')}",
               name, "Metered"]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    answer = result.stdout.strip()
    return True if answer in METERED else False if answer in NOT_METERED else None
