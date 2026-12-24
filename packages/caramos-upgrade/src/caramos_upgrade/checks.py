"""What speaks against the upgrade of this computer, all of it at once, and what the person should know (design of the
upgrade, section 3). Everything here only reads: the one place that is written is the folder of the view."""

from __future__ import annotations

import gzip
import json
import os
import re
import subprocess
import zlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from caramos_convert import accounts, homes, rehearse, texts, timeshift
from caramos_convert import checks as base
from caramos_convert.checks import LOW_BATTERY, MIB, SPARE, Problem
from caramos_convert.view import Simulation, ViewError, _read, _source_files, whose

from . import dkms, mint, sources
from .view import Known, UpgradeView

# With one of these the person may go on. Every other code stops.
NOTES = ("foreign-src", "old-address", "local-pkg", "stays", "dropped", "encrypted-home", "unseen-home", "battery", "metered",
         "metered-unknown")
# The last series of NVIDIA's driver that 26.04 does not have any more; 535 and newer are there.
NVIDIA_GONE = 470
# The packages that bring the driver itself. Its libraries alone can be left over from an older one.
NVIDIA = re.compile(r"(?:nvidia-(?:driver|dkms|kernel-source|headless)|linux-modules-nvidia)-(?:no-dkms-)?(\d+)\b.*")
NVIDIA_CARD = "0x10de"
NVIDIA_LOADED = re.compile(r"Kernel Module.*?\s(\d+)\.\d")
CGROUP = re.compile(r"(?<!\S)(systemd\.unified_cgroup_hierarchy=(?:0|no|n|false|f|off))(?!\S)", re.IGNORECASE)
# For /boot: the new kernel with its lists, and two initrds, because the old one is written anew beside itself. Mint's tool
# takes the sizes that are there. Those of the new release are larger: an initrd of 82 MB became one of 95, and the kernel
# with its lists has 28 (2026-12-24). The initrd's is for a computer that has none yet.
KERNEL_BYTES, INITRD_BYTES, INITRD_MORE = 30 * MIB, 175 * MIB, 20
# How much more a whole upgrade takes on the disk than its packages say, in percent: each of 300,000 files ends in a block
# that is not full, and the programs of the packages write caches. It was 11 on a fresh CaramOS 1.7 (2026-12-24).
MORE = 15
LAB = Path("var/lib/caramos-ota/lab/state.json")
VEYON_KEYS = Path("etc/veyon/keys")
# What has to stay whatever apt thinks of it, beside Mint's own list.
OURS = re.compile(r"caramos-.*|fcitx5|fcitx5-lotus|xfce4-caramos-plugin|veyon-.*|opensc(?:-pkcs11)?|printer-driver-captdriver|fastfetch")
# These two are for the way itself: no CaramOS 2 has them.
FOR_THE_WAY = ("caramos-upgrade", "caramos-convert")
# What homes.py says of an account that stops here too: nobody could change a setting of such an account at its first login on
# CaramOS 2, or its files cannot be read. The other codes are about the copy of the old look, which only caramos-convert makes.
HOMES = (homes.FOREIGN_OWNER, homes.NOT_A_FOLDER, homes.READ_ONLY, homes.LOCKED, homes.NOT_WRITABLE, homes.UNREADABLE)
# What was on the computer when it was installed, as dpkg's status then.
MEDIUM = Path("var/log/installer/initial-status.gz")
# What starts the computer. Not grub-common: in 26.04 grub2-common has its files, and Mint takes the empty one away.
BOOT = re.compile(r"grub-pc|grub-efi-amd64(?:-signed)?|grub2-common|shim-signed")
# What the copy of the system before the upgrade leaves out. It can be made again, no package has files in it, or it is a
# world of its own that the upgrade does not touch.
COPY_LEAVES_OUT = ("home", "swapfile", "swap.img", "timeshift", "tmp", "lost+found", "var/tmp", "var/cache", "var/lib/caramos-upgrade",
                   "var/lib/flatpak", "var/lib/docker", "var/lib/libvirt/images", "var/lib/snapd")
# What Timeshift leaves out of its copies, unless the person has said otherwise: much less than we do. It copies Flatpak and
# snap programs, and the files that the upgrade has downloaded.
TIMESHIFT_LEAVES_OUT = ("home", "swapfile", "timeshift", "tmp", "lost+found", "var/lib/docker", "var/cache/apt/archives", "var/crash")
# A computer that starts by UEFI. GRUB writes some 5 MB on its small partition, the new files beside the old ones.
UEFI, EFI, EFI_BYTES = Path("sys/firmware/efi"), Path("boot/efi"), 20 * MIB
NO_LOGIN = ("/usr/sbin/nologin", "/sbin/nologin", "/bin/false", "/usr/bin/false")


@dataclass
class Found:
    """`detail` of a problem, by code, is what its text needs:

    dpkg-broken, held, removes, missing, behind, local-pkg, stays, dropped   names of packages, one space between them
    foreign-pkg      <address> <names>, one problem for each source
    source, foreign-src, old-address, mixed   the address, without user name and password, one problem for each
    disk             <folder> <bytes needed> <bytes free>, one for each file system
    boot             <bytes needed> <bytes free>
    efi              <bytes needed> <bytes free>, `missing` when nothing is mounted there, or `read-only`
    unmeasured       empty: nobody knows how much room a copy of the system takes
    file-system      <folder> <kind>
    nvidia470        the series of the driver
    cgroup1          the word on the kernel's command line, or empty when only its effect is seen
    veyon-lab        `teacher`, `student`, or empty when nobody can tell
    dkms             <module>/<version>, one space between them: kernel modules that nobody brings for the new kernel. One
                     that somebody has put there by hand has no version
    home             what homes.py found, as texts.home_detail of caramos-convert writes it
    encrypted-home, unseen-home   accounts, one space between them
    battery          percent
    offline          empty, or `clock`
    lists            apt's own words
    solver           apt's own words, or empty when it would upgrade nothing
    """

    problems: list[Problem] = field(default_factory=list)
    simulation: Simulation = field(default_factory=Simulation)
    # The addresses of the sources that have nothing for the new release, and are left out.
    off: list[str] = field(default_factory=list)
    timeshift: str = ""

    def add(self, code: str, detail: str = "") -> None:
        self.problems.append(Problem(code, detail, code not in NOTES))

    @property
    def stops(self) -> bool:
        return any(problem.stops for problem in self.problems)

    def has(self, *codes: str) -> bool:
        return any(problem.code in codes for problem in self.problems)


def examine(view: UpgradeView, edition: str) -> Found:
    """Look at the computer of the view. Reads the sources of the new release over the network, unless the disk is too
    full for that. dpkg must not be at work meanwhile (caramos_convert.checks.busy)."""
    root, found = view.root, Found(timeshift=timeshift.state(view.root))
    if base._live(root):
        found.add("live")
    else:
        for detail in base._not_copied(root):
            found.add("file-system", detail)
    if (word := _cgroup1(root)) is not None:
        found.add("cgroup1", word)
    if (role := _lab(root)) is not None:
        found.add("veyon-lab", role)
    if findings := [item for item in homes.look(root, edition) if item.code in HOMES]:
        found.add("home", texts.home_detail([(item.user, item.code, item.path, item.inside, item.many) for item in findings]))
    if closed := _closed_homes(root):
        found.add("encrypted-home", " ".join(closed))
    if unseen := _unseen_homes(root):
        found.add("unseen-home", " ".join(unseen))
    if (efi := _efi(root)) is not None:
        found.add("efi", efi)
    # The lists of the new release alone take some 300 MB: where there is no room in any case they are not read.
    too_full = _too_full(root, Simulation(), 0, 0)
    room = not any(folder != "/boot" for folder, _, _ in too_full)
    if room:
        view.point_at_target()
    try:
        states = view.states()
        broken = base._broken(root, states, view.check() if room else "")
    except ViewError as error:
        states, broken = {}, str(error)
    if broken:
        found.add("dpkg-broken", broken)
    if (series := _nvidia(root, states)) is not None:
        found.add("nvidia470", str(series))
    if room and states:
        _packages(view, edition, states, found)
        copy = _copy_bytes(root, found.timeshift == timeshift.READY, found.simulation)
        if copy is None:
            found.add("unmeasured")
        too_full = _too_full(root, found.simulation, _rehearsal_bytes(view, found.simulation), copy or 0)
    for folder, needed, free in too_full:
        found.add(*(("boot", f"{needed} {free}") if folder == "/boot" else ("disk", f"{folder} {needed} {free}")))
    charge = base._battery(root)
    if charge is not None and charge < LOW_BATTERY:
        found.add("battery", str(charge))
    metered = base.metered(root)
    if metered:
        found.add("metered")
    elif metered is None:
        found.add("metered-unknown")
    return found


# -- the packages -------------------------------------------------------------------------------------------------------
def _packages(view: UpgradeView, edition: str, states: dict[str, tuple[str, str]], found: Found) -> None:
    for address in _new_already(view.root):
        found.add("mixed", address)
    result = view.update()
    if result.offline:
        found.add("offline", "clock" if result.clock else "")
        return
    if view.trouble:
        found.add("lists", view.trouble)
        return
    known = view.addresses()
    for address in result.failed:
        if base._needed(address, known[address]):
            found.add("source", address)
        else:
            found.off.append(address)
            found.add("foreign-src", address)
    for address in known:
        if not whose(address) and sources.names_the_old_release(address):
            found.add("old-address", address)
    if found.has("source"):
        # Everything that comes from there would seem to be missing, and nothing below would be true.
        return
    if found.off:
        view.point_at_target(found.off)
    here = [name for name, (_, state) in states.items() if state == "installed"]
    then = view.known(here)
    held = [name for name in here if states[name][0] == "hold" and name in then
            and then[name].candidate not in ("(none)", then[name].installed)]
    if held:
        found.add("held", " ".join(held))
    left, dropped = _without_target(view, here, then, found)
    _modules(view, then, found)
    names, missing = view.wanted(edition)
    if missing:
        found.add("missing", " ".join(missing))
        return
    found.simulation = view.plan(names)
    if found.simulation.error:
        # A package that is held or half there is the reason, and is named already.
        if not found.has("held", "dpkg-broken"):
            found.add("solver", found.simulation.error)
        return
    if not found.simulation.upgrades:
        found.add("solver")
        return
    important = {*mint.table()["important"], f"mint-meta-{edition}"}
    used = _chosen(view.root, found.simulation.removals) | _in_the_menu(view.root, found.simulation.removals)
    used -= _replaced(view, found.simulation)
    unwanted = {*mint.removals(edition), *mint.table()["must_be_absent"]}
    lost = [name for name in found.simulation.removals if name not in unwanted and (name in important or OURS.fullmatch(name)
            or BOOT.fullmatch(name) or name in left or name in used)]
    if lost:
        found.add("removes", " ".join(lost))
    # What apt leaves at the version of the old release although there is another one: a pin of the person's, or a newer
    # version from a source that is gone.
    stay = [name for name in here if name in then and name not in held and name not in FOR_THE_WAY
            and name not in found.simulation.upgrades and name not in found.simulation.removals]
    old = [name for name in stay if then[name].left_behind() or OURS.fullmatch(name) and not then[name].addresses]
    behind = [name for name in old if OURS.fullmatch(name) or name in important]
    if behind:
        found.add("behind", " ".join(behind))
    if len(old) > len(behind):
        found.add("stays", " ".join(name for name in old if name not in behind))
    if gone := [name for name in dropped if name in stay]:
        found.add("dropped", " ".join(gone))


def _new_already(root: Path) -> list[str]:
    """Mint's and Ubuntu's servers where the computer's own sources give the new release: somebody has begun by hand, and what
    this computer is nobody can tell from its packages any more."""
    found = []
    for path in (root / "etc/apt/sources.list", *_source_files(root / "etc/apt/sources.list.d")):
        if path.is_file():
            found += [address for address in sources.of_the_new_release(_read(path), path.suffix == ".sources")
                      if base.OFFICIAL_HOST.match(address)]
    return list(dict.fromkeys(found))


def _chosen(root: Path, names: Iterable[str]) -> set[str]:
    """Those that somebody has asked for: no other package has brought them, and they did not come with the system. The
    installer gives no package of the medium apt's mark, so its own list of them counts too. Not a library, whose name
    changes with its version: what needed the old one is among the others."""
    with_the_system = _of_the_medium(root)
    marks = base._word(root / "var/lib/apt/extended_states")
    brought = set()
    for stanza in marks.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in stanza.splitlines() if ": " in line)
        if fields.get("Auto-Installed") == "1":
            name, architecture = fields.get("Package", ""), fields.get("Architecture", "")
            brought.add(name if architecture in ("", "all", "amd64") else f"{name}:{architecture}")
    return {name for name in names if name not in brought | with_the_system and not name.startswith("lib")}


def _in_the_menu(root: Path, names: Iterable[str]) -> set[str]:
    """Those that have a program in the menu. Firefox and LibreOffice came with the system, and people work with them."""
    found = set()
    for name in names:
        for form in (name, f"{name}:amd64"):
            if re.search(r"^/usr/share/applications/.+\.desktop$", base._word(root / f"var/lib/dpkg/info/{form}.list"), re.MULTILINE):
                found.add(name)
    return found


def _of_the_medium(root: Path) -> set[str]:
    try:
        with gzip.open(root / MEDIUM, "rt", encoding="utf-8", errors="replace") as text:
            return {line.split()[1] for line in text if line.startswith("Package: ")}
    except (OSError, EOFError, zlib.error):
        return set()


def _replaced(view: UpgradeView, simulation: Simulation) -> set[str]:
    """What goes because a package that comes is the same thing under another name."""
    if not simulation.removals:
        return set()
    coming = view.candidates([*simulation.installs, *simulation.upgrades])
    return {word for fields in coming.values() for part in fields.get("Replaces", "").split(",") if (word := part.split(" (")[0].strip())
            and word in fields.get("Provides", "")}


def _without_target(view: UpgradeView, here: Iterable[str], then: dict[str, Known], found: Found) -> tuple[set[str], set[str]]:
    """The packages of the person that no source of the new release has. One that came from a source stops, because its
    next version would never come, or only for the old release. One that somebody installed from a file stays as it is:
    these are the first names that come back. The others are what Mint or Ubuntu had and dropped, and the person has asked
    for."""
    alone = [name for name in here if name in then and not then[name].addresses
             and not OURS.fullmatch(name) and not name.startswith("linux-")]
    if not alone:
        return set(), set()
    now = view.known(here, here=True)
    files, official, foreign = [], [], {}
    for name in alone:
        addresses = now[name].addresses if name in now else frozenset()
        if not addresses:
            files.append(name)
        elif any(whose(address) or base.OFFICIAL_HOST.match(address) or address in _official(view) for address in addresses):
            official.append(name)
        else:
            foreign.setdefault(min(addresses), []).append(name)
    for address, names in sorted(foreign.items()):
        found.add("foreign-pkg", f"{address} {' '.join(names)}")
    # A computer whose own lists were never read, or were cleared, has no source for anything: that says nothing.
    if files and any(one.addresses for one in now.values()):
        found.add("local-pkg", " ".join(files))
    return set(files), _chosen(view.root, official)


def _modules(view: UpgradeView, then: dict[str, Known], found: Found) -> None:
    """The kernel modules that would not be there on the new kernel. Not those of a package that is named already."""
    named = " ".join(problem.detail for problem in found.problems if problem.code == "foreign-pkg").split()
    coming = {name for name, one in then.items() if one.addresses} | set(named)
    kernel = view.candidates(list(mint.table()["kernel"]))
    version = min((fields.get("Version", "") for fields in kernel.values()), default="")
    alone = dkms.look(view.root, coming, version)
    if alone:
        found.add("dkms", " ".join(f"{module.name}/{module.version}".rstrip("/") for module in alone))


def _official(view: UpgradeView) -> set[str]:
    """The mirrors that the person chose for Mint and Ubuntu."""
    return {address for address, files in view.addresses().items()
            if any(name.startswith(base.OFFICIAL_FILE) for name in files)}


# -- the computer -------------------------------------------------------------------------------------------------------
def _cgroup1(root: Path) -> str | None:
    """systemd 259 does not start with version 1 of the control groups. What counts is the next start, so the settings of
    GRUB count too."""
    places = [root / "proc/cmdline", root / "etc/default/grub", *sorted((root / "etc/default/grub.d").glob("*.cfg"))]
    for place in places:
        for line in base._word(place).splitlines():
            if not line.lstrip().startswith("#") and (match := CGROUP.search(re.sub("[\"']", " ", line))):
                return match[1]
    kind = homes._mounts(root).get("/sys/fs/cgroup")
    return "" if kind is not None and kind != "cgroup2" else None


def _nvidia(root: Path, states: dict[str, tuple[str, str]]) -> int | None:
    """The series of a driver of NVIDIA's that the new release does not have, on a computer that needs it. The one that is
    loaded counts, also when it is from NVIDIA's own installer. While none is loaded a package counts, if there is a card."""
    if loaded := NVIDIA_LOADED.search(base._word(root / "proc/driver/nvidia/version")):
        series = [int(loaded[1])]
    elif any(base._word(path) == NVIDIA_CARD for path in (root / "sys/bus/pci/devices").glob("*/vendor")):
        series = [int(match[1]) for name, (_, state) in states.items()
                  if state == "installed" and (match := NVIDIA.fullmatch(name))]
    else:
        series = []
    return min((number for number in series if number <= NVIDIA_GONE), default=None)


def _lab(root: Path) -> str | None:
    """The part of this computer in a school lab with Veyon, or None. Set up by CaramOS's lab program, or by hand: then
    the keys tell."""
    try:
        state = json.loads((root / LAB).read_text(encoding="utf-8"))
        if state.get("backend") == "veyon" and state.get("role") in ("teacher", "student"):
            return state["role"]
    except (OSError, ValueError, AttributeError):
        pass
    for role, folder in (("teacher", "private"), ("student", "public")):
        if any((root / VEYON_KEYS / folder).glob("*/key")):
            return role
    return None


def _closed_homes(root: Path) -> list[str]:
    try:
        people = accounts.people_at_home(root)
    except FileNotFoundError:
        return []
    return [texts.printable(user) for _, (user, home, _) in sorted(people.items()) if homes.closed(root, user, home)]


def _unseen_homes(root: Path) -> list[str]:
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
    numbers, homes_here = {int(fields[2]) for fields in people}, {root / fields[5].lstrip("/") for fields in people}
    strangers = []
    # /home/lan@school.edu, or /home/SCHOOL/lan in a folder that belongs to root.
    for folder in [*_folders(root / "home"), *(one for top in _folders(root / "home") if _owner(top) == 0 for one in _folders(top))]:
        uid = _owner(folder)
        if uid >= accounts.FIRST_UID and uid not in numbers and folder not in homes_here:
            strangers.append(folder.name)
    return [texts.printable(name).replace(" ", "_") for name in dict.fromkeys(away + strangers)]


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


def _efi(root: Path) -> str | None:
    """What is wrong with the partition that a computer with UEFI starts from. The rehearsal has no disks, and there GRUB is
    not written. On the computer its packages fail when it cannot be, and the upgrade would stop halfway."""
    if not (root / UEFI).is_dir():
        return None
    # The first question also mounts one that is mounted when somebody asks for it.
    _, free = base._file_system(root / EFI)
    options = None
    for line in base._word(root / "proc/self/mountinfo").splitlines():
        before, _, after = line.partition(" - ")
        if before.split()[4] == f"/{EFI}" and after.split()[0] != "autofs":
            options = {*before.split()[5].split(","), *after.split()[2].split(",")}
    if options is None:
        return "missing"
    if "ro" in options:
        return "read-only"
    return f"{EFI_BYTES} {free}" if free < EFI_BYTES else None


# -- the room -----------------------------------------------------------------------------------------------------------
def _rehearsal_bytes(view: UpgradeView, simulation: Simulation) -> int:
    return rehearse.room(view, simulation) * (100 + MORE) // 100


def _too_full(root: Path, simulation: Simulation, rehearsal: int, copy: int) -> list[tuple[str, int, int]]:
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
        device, free = base._file_system(root / folder[1:])
        name, before, after, _ = systems.get(device, (folder, 0, 0, 0))
        systems[device] = (name, before + first, after + then, free)
    return [(name, max(before, after), free) for name, before, after, free in systems.values() if free < max(before, after)]


def _copy_bytes(root: Path, with_timeshift: bool, simulation: Simulation) -> int | None:
    """What the copy of the system before the upgrade takes on the disk of the system. None when nobody can tell."""
    if not with_timeshift:
        return _system_bytes(root)
    if _timeshift_has_room(root):
        return 0
    size = _system_bytes(root, TIMESHIFT_LEAVES_OUT)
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


def _system_bytes(root: Path, without: Iterable[str] = COPY_LEAVES_OUT) -> int | None:
    """What a copy of the system takes, or None when nobody can tell. `du` stays on the file system of /, as the copy does."""
    command = ["du", "--summarize", "--one-file-system", "--block-size=1",
               *(f"--exclude={root / name}" for name in without), str(root)]
    # A file that goes away meanwhile is an error for du, and the sum is there all the same.
    done = subprocess.run(command, env={**os.environ, "LC_ALL": "C.UTF-8"}, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, errors="replace", check=False)
    size = done.stdout.split("\t")[0]
    return int(size) if size.isdigit() else None
