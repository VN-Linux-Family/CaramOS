"""Background system updates ("Tự cài bản vá hệ thống"): which of the waiting package upgrades caramos-ota installs now.

Pure Python on plain data: no GTK, no apt at module level, so the rules run in tests without apt. The adapter that
builds the Pkg list from APT's cache and the apt-get command line is caramos_ota.system_update_apt.

What plan() decides
    Two phases, one per run. "security": only the packages whose candidate comes from an origin ending in
    "-security" (noble-security); "rest": all the others. The first run on a new computer has about 500 packages
    waiting, so the security ones go first and the rest follows in later runs, a part each time.

What never installs here
    Held packages (apt-mark hold). An upgrade that needs another version of a held package, or that a held one does
    not go with, waits too, and the log names the held one; the others go in without it. caramos-ota and
    caramos-app-center (the OTA path updates them); the NVIDIA driver packages (nvidia-*, libnvidia-*,
    xserver-xorg-video-nvidia*: Driver Check looks after them). Every package whose candidate comes from the CaramOS
    PPA: the OTA path upgrades it (own_apps), at the percentage of its release, and this run must not go around that.
    An Ubuntu or Mint upgrade that would upgrade one of them along with it waits too, until the OTA path has done it. A
    package of the PPA that is not installed yet holds nothing back and comes in with the upgrade that needs it: the
    OTA path never installs a new one, so the wait, a security fix's too, would never end. Any package whose upgrade
    would remove another one, or cannot be installed (broken dependencies): unlike apt's dist-upgrade, this run removes
    nothing.

The kernel group
    The kernel meta packages, linux-image-*, linux-modules-* (with linux-modules-nvidia-*, the prebuilt NVIDIA
    modules), linux-headers-* and linux-hwe-* go all together or not at all: a kernel without its modules or headers
    left dpkg broken (ticket H-1094). The group waits (and the Update Center says why) when an NVIDIA DKMS driver
    (nvidia-dkms-*, the only DKMS package with prebuilt modules) is installed and has no prebuilt modules for the new
    kernel: the computer would start without its graphics driver. Other DKMS modules (Realtek/Broadcom Wi-Fi,
    v4l2loopback, VirtualBox) are rebuilt by DKMS for the new kernel as usual. Where that does not work the runner says
    so (dkms_trial, kernel_waits_for) and the group waits too: dpkg would stay broken. It also waits while /boot has no
    room for it. The group is the last in the order, and when it is in, the computer only says that it needs a restart
    (reboot_needed_if_installed); nothing restarts by itself.

How many
    At most max_packages a run. What does not fit is "deferred" and comes in a later run. The kernel group counts as
    its members and is never split: it goes in whole or waits whole.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase

from . import series

PHASE_SECURITY = "security"
PHASE_REST = "rest"
PHASES = (PHASE_SECURITY, PHASE_REST)
SECURITY_SUFFIX = "-security"

# One run installs at most this many packages (a package of the kernel group counts as one each).
MAX_PACKAGES = 150

# Why a package is not in the plan (Plan.skipped); the log names each one (system_update).
HELD = "held"
NEEDS_HELD = "needs-held"         # it cannot go in without a change of held packages: "needs-held: libcurl4t64"
PROTECTED = "protected"
CARAMOS_PPA = "caramos-ppa"       # the OTA path upgrades it
WOULD_REMOVE = "would-remove"     # it would remove a package, upgrade one of the CaramOS PPA's, or break (Pkg.removes)
DKMS_NO_PREBUILT = "dkms-no-prebuilt"   # in the runner's state with the driver: "dkms-no-prebuilt: NVIDIA 470"
DKMS_FAILS = "dkms-does-not-build"   # with the modules: "dkms-does-not-build: evdi/1.14.2"
DKMS_NOT_TRIED = "dkms-not-tried"    # the modules could not be tried (no network), with why: for the log
NO_ROOM = "no-room"                  # some or all wait for room, with the place and the MiB that are missing: "no-room: / 740"
NO_ROOM_KERNEL = "no-room-for-kernel"   # the same, but only the kernel waits: "no-room-for-kernel: /boot 120"
GROUP_BLOCKED = "group-blocked"   # another package of the kernel group is held or would remove something

# Never installed by this run: the OTA path and Driver Check look after them.
PROTECTED_NAMES = frozenset({"caramos-ota", "caramos-app-center"})
PROTECTED_PATTERNS = ("nvidia-*", "libnvidia-*", "xserver-xorg-video-nvidia*")

# The kernel group. linux-modules-nvidia-* is in linux-modules-*: it is no "nvidia-*" for PROTECTED_PATTERNS (those
# match from the start of the name), so the prebuilt NVIDIA modules go with the kernel and never alone.
# The meta packages are those of the computer's series (series.kernel), and those of Ubuntu's other lists: a computer that
# came from CaramOS 1.x has linux-generic-hwe-26.04 where the ISO of 2.x may have the -edge one.
KERNEL_NAMES = frozenset((*(f"{kind}-{series.here().kernel}" for kind in ("linux", "linux-image", "linux-headers")),
                          "linux-generic"))
# Every metapackage that needs a kernel's image, of Ubuntu's first list (6.8), OEM and lowlatency too: one that went in as
# an ordinary package would bring the kernel along although the group waits.
KERNEL_PATTERNS = ("linux-image-*", "linux-modules-*", "linux-headers-*", "linux-hwe-*", "linux-generic*",
                   "linux-lowlatency*", "linux-oem-*", "linux-virtual*")


@dataclass(frozen=True)
class Pkg:
    """One package as the planner sees it (the adapter reads these from APT's cache).

    installed is None when the package is not installed (it is no upgrade then, and no DKMS package that counts).
    origins are the archives the candidate version is in ("noble-security", "noble-updates"...). removes are the
    packages APT would remove to upgrade this one, or why this run cannot install it (see system_update_apt). is_dkms
    is true only for an NVIDIA DKMS driver (nvidia-dkms-*). from_caramos_ppa: the candidate is the CaramOS PPA's.
    needs_held: the held packages in the way of this upgrade.
    """

    name: str
    installed: str | None
    candidate: str | None
    origins: tuple[str, ...]
    held: bool
    is_dkms: bool
    has_prebuilt_modules_for_candidate_kernel: bool
    removes: tuple[str, ...]
    from_caramos_ppa: bool = False
    needs_held: tuple[str, ...] = ()


def without_modules(packages: Iterable[Pkg]) -> list[str]:
    """The installed NVIDIA DKMS drivers that have no prebuilt modules for the new kernel (held ones count)."""

    return sorted(pkg.name for pkg in packages if pkg.installed is not None and pkg.is_dkms
                  and not pkg.has_prebuilt_modules_for_candidate_kernel)


@dataclass
class Plan:
    """The run: install (sorted names), skipped {name: reason}, deferred (sorted names, for a later run)."""

    install: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)
    deferred: list[str] = field(default_factory=list)
    reboot_needed_if_installed: bool = False   # the kernel group is in install


def is_kernel_package(name: str) -> bool:
    """The name belongs to the kernel group."""

    return name in KERNEL_NAMES or any(fnmatchcase(name, pattern) for pattern in KERNEL_PATTERNS)


def is_protected(name: str) -> bool:
    """CaramOS' own update path or the NVIDIA driver (the kernel group's linux-modules-nvidia-* is not)."""

    return name in PROTECTED_NAMES or any(fnmatchcase(name, pattern) for pattern in PROTECTED_PATTERNS)


def _is_upgrade(pkg: Pkg) -> bool:
    return pkg.installed is not None and pkg.candidate is not None and pkg.candidate != pkg.installed


def is_security(pkg: Pkg) -> bool:
    """The candidate comes from a security archive (noble-security)."""

    return any(origin.endswith(SECURITY_SUFFIX) for origin in pkg.origins)


def _blocker(pkg: Pkg) -> str | None:
    """Why this package alone cannot install (the rules of every package, in the kernel group too); else None."""

    if is_protected(pkg.name):
        return PROTECTED
    if pkg.from_caramos_ppa:
        return CARAMOS_PPA
    if pkg.held:
        return HELD
    if pkg.needs_held:
        return f"{NEEDS_HELD}: {', '.join(pkg.needs_held)}"
    if pkg.removes:
        return WOULD_REMOVE
    return None


def plan(packages: Iterable[Pkg], *, phase: str, running_kernel: str, max_packages: int = MAX_PACKAGES,
         kernel_waits_for: str = "") -> Plan:
    """The packages to install in this run.

    packages: every installed package that has a candidate or is a DKMS package (the DKMS rule looks at all of them,
    upgrade or not); only the upgrades (installed and candidate differ) are planned. phase: "security" or "rest".
    running_kernel: the release now running (uname -r); no rule uses it yet, as the kernel packages are named by
    release and the adapter has already compared the DKMS modules with the candidate kernel. kernel_waits_for: why the
    kernel group stays out of this run, as the runner has found (DKMS_FAILS, NO_ROOM_KERNEL).
    """

    if phase not in PHASES:
        raise ValueError(f"phase must be one of {PHASES}, not {phase!r}")
    wanted_security = phase == PHASE_SECURITY
    by_name = {pkg.name: pkg for pkg in packages}

    # An NVIDIA DKMS driver without prebuilt modules for the new kernel: it would not load there.
    dkms_blocks_kernel = bool(without_modules(by_name.values()))

    upgrades = sorted((pkg for pkg in by_name.values() if _is_upgrade(pkg)), key=lambda pkg: pkg.name)
    kernel = [pkg for pkg in upgrades if is_kernel_package(pkg.name)]
    others = [pkg for pkg in upgrades if not is_kernel_package(pkg.name)]

    result = Plan()
    ordinary: list[str] = []
    for pkg in others:
        if is_security(pkg) != wanted_security:
            continue   # the other phase's
        reason = _blocker(pkg)
        if reason:
            result.skipped[pkg.name] = reason
        else:
            ordinary.append(pkg.name)

    # The kernel group is one thing and belongs to the security phase when any of its members comes from a security
    # origin: splitting it by phase would put a kernel in without its modules.
    group: list[str] = []
    if kernel and any(is_security(pkg) for pkg in kernel) == wanted_security:
        if dkms_blocks_kernel or kernel_waits_for:
            result.skipped.update({pkg.name: kernel_waits_for or DKMS_NO_PREBUILT for pkg in kernel})
        else:
            reasons = {pkg.name: reason for pkg in kernel if (reason := _blocker(pkg))}
            if reasons:
                result.skipped.update({pkg.name: reasons.get(pkg.name, GROUP_BLOCKED) for pkg in kernel})
            else:
                group = [pkg.name for pkg in kernel]

    limit = max(max_packages, 0)
    chosen, later = ordinary[:limit], ordinary[limit:]
    if group:
        if len(chosen) + len(group) <= limit:
            chosen += group
            result.reboot_needed_if_installed = True
        else:
            later += group
    result.install = sorted(chosen)
    result.deferred = sorted(later)
    return result
