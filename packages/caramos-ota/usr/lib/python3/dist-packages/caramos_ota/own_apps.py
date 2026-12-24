"""The packages of the CaramOS PPA update with CaramOS (owner, 2026-12-03: "tôi muốn nó tự cập nhật luôn").

At each check caramos-ota updates itself and the App Center (app_center.py). Until 1.6.x this step then upgraded a
fixed list, OWN_APPS: CaramOS Doanh nghiệp, Ký số, the Xfce taskbar plugin and the CaramOS rebuild of xfdesktop4.
The other packages CaramOS rebuilds on the PPA (fcitx5 +caramos, Veyon, opensc, captdriver, fastfetch...) were left to
the migrations that needed them and to background system updates, which can be off.

Since 1.7.0 (design 4.1.3) it upgrades every installed package whose newer candidate comes from the CaramOS PPA: the
metas and settings packages, the former own apps and the rebuilt third-party packages. Once migrations stop, this is
how a release of the packages reaches the machines. The names are those of the PPA's own package lists in
/var/lib/apt/lists (the main PPA, and on test VMs the test PPA); a package counts only when APT's candidate for it is
the PPA's version, so a newer Ubuntu version of a rebuilt package is left to Ubuntu's updates. caramos-ota (the
self-update) and the App Center (its GitHub Release) have their own paths.

It never installs a package that is not there. It leaves alone a package someone held with `apt-mark hold`, or one
dpkg has not finished installing. apt-get install marks what it is given as manually installed, so the packages that
were automatically installed are marked so again afterwards (as system_update.py does). A failure is logged and never
fails the check.

What belongs to the release, and when it may go in:
- Each caramos-ota lists the version every PPA package has in its release (release_packages.py). A package goes up to
  that version and no further; one that is not listed stays. caramos-ota has updated itself before this step, so a
  release's packages land in the same check as its caramos-ota, and a computer whose turn has not come keeps its
  caramos-ota and with it the old packages.
- When there is something to upgrade and nobody started this run (the timer's check, the automatic update), it waits for
  the next check on a metered connection, on a low battery and with too little room on a disk (auto_update.conditions).
  Only this step does: the repair of what a power cut left (unfinished.py) and the self-update come before it.
- With automatic updates off, the packages of caramos-desktop, which are the CaramOS version that the person sees, wait
  until somebody clicks Update (cli.desktop_waits, from 1.7.0.1). The others go in as before, unless one would bring a
  waiting package along.
- Then the rollout gate is asked about the release of the installed caramos-ota
  (rollout.py). On "wait", or when the gate itself is broken, nothing is installed; the next check asks again.

One transaction, simulated first. All the packages go to apt-get in one command, by version (name=version), so a
package and the one it needs at the same version (xfdesktop4 and xfdesktop4-data) upgrade together. Before it runs,
`apt-get -s` says what it would do, and refusal() stops it when Depends would bring in caramos-ota, the App Center, or
a PPA package beyond the list, or when it would remove a package. A removal is allowed only when the list names that
package together with the listed package whose upgrade needs it gone (may_remove), and that one is being upgraded here.
It has to be a package the computers already have: with the name of a new dependency that replaces the old package, the
removal is never allowed and everything that needs it waits. Without a removal, the command has --no-remove. New
dependencies from Ubuntu or Mint are fine. When the set is refused or fails, each package is tried alone by the same
rules, so one that cannot be installed (a Launchpad build published halfway, a missing dependency) does not hold back
the others. A package alone still brings what its Depends need at the same version: xfdesktop4 upgrades
xfdesktop4-data.

cli.py loads this module when it starts, so rollout and release_packages are imported inside the functions that use
them: when one of them is broken, only this step fails, never the self-update that brings its fix.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from .apt import english_environment, install_packages, installed_version, is_installed, package_status, run_command
from .constants import PPA_PATTERN
from .logging_utils import log_error, log_info, log_warn

if TYPE_CHECKING:
    from .release_packages import ReleasePackages

# The package lists of the CaramOS PPA and of its test PPA (caram-os-test), compressed or not.
PPA_LIST_GLOB = "*ppa.launchpadcontent.net_vietnamlinuxfamily_caram-os*_Packages*"
APT_LISTS_DIR = Path("/var/lib/apt/lists")
APT_HELPER = "/usr/lib/apt/apt-helper"
# The self-update installs caramos-ota; the App Center comes from its GitHub Release (app_center.py).
EXCLUDED = frozenset({"caramos-ota", "caramos-app-center"})
# A Debian package name (Policy 5.6.1). Anything else in a list is not passed to dpkg or apt.
PACKAGE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]+$")
# What `apt-get -s` prints for each package it would put in or take out ("Purg" when apt.conf asks for purges):
#     Inst fcitx5 [5.1.7] (5.1.8 CaramOS Packages:<release> [amd64]) []
#     Remv old-plugin [1.0]
# The name of a package of another architecture ends with it (libc6:i386), a new package has no [old version], and the
# text after the new version is the repository's label, which can be edited on Launchpad: never read. A package that is
# taken out and put in again further down stays: apt does that with two that conflict with each other's old version,
# counts "0 to remove", and --no-remove lets it.
SIMULATED_WORDS = frozenset({"Inst", "Remv", "Purg"})
SIMULATED_INSTALL_RE = re.compile(r"^Inst ([a-z0-9][a-z0-9+.-]+)(:[a-z0-9-]+)?(?: \[[^\]\s]+\])? \((\S+) ")
SIMULATED_REMOVAL_RE = re.compile(r"^(?:Remv|Purg) ([a-z0-9][a-z0-9+.-]+)(:[a-z0-9-]+)?(?: |$)")
# apt's own words in the log, cut here: a computer with many broken packages gets pages of them.
APT_WORDS_LENGTH = 1500
# With APT::Get::AutomaticRemove in someone's apt.conf, every install would also remove what is no longer needed.
KEEP_UNNEEDED = ("-o", "APT::Get::AutomaticRemove=false")
# apt-get waits for dpkg's lock (apt.apt_get) and works out its transaction only then. What another program installed
# meanwhile was not simulated, and without --no-remove it could be removed. So an install that may remove something
# does not wait: when another program is busy, it fails, and the next check does it. Nor does a repair (unfinished.py):
# --fix-broken names no package, so nothing ties it to what was simulated.
DO_NOT_WAIT = ("-o", "DPkg::Lock::Timeout=0")
# ${db:Status-Abbrev} of a package this step may upgrade: installed, unpacked, half-configured (and no "R").
UPGRADABLE_STATES = frozenset({"ii", "iU", "iF"})


@dataclass(frozen=True)
class Upgrade:
    """An installed package, its version and the PPA's newer one."""

    name: str
    installed: str
    offered: str

    @property
    def spec(self) -> str:
        """What apt-get install is given: exactly the version that was looked at."""

        return f"{self.name}={self.offered}"


@dataclass(frozen=True)
class Simulation:
    """What an apt-get install would do: package names without their architecture, and the versions it puts in."""

    ok: bool
    installs: dict[str, str]
    removes: frozenset[str]
    # Why apt-get refused, on one line (_apt_words): its unmet dependencies, then its errors. Empty when it did not.
    words: str = ""


def read_list(path: Path) -> str:
    """The text of an APT list; apt-helper cat-file decompresses .lz4, .gz, .xz... as apt does. OSError when it cannot
    be read: a package missing from the names would count as one of Ubuntu's (refusal)."""

    result = run_command([APT_HELPER, "cat-file", str(path)], capture=True, allow_fail=True)
    if result.returncode != 0:
        raise OSError(f"could not read the APT list {path} (exit code {result.returncode})")
    return result.stdout or ""


def ppa_package_names(lists_dir: Path | None = None, read: Callable[[Path], str] = read_list) -> set[str]:
    """The Package: names in the CaramOS PPA lists that apt update fetched (in APT_LISTS_DIR, read when called)."""

    names: set[str] = set()
    for path in sorted((APT_LISTS_DIR if lists_dir is None else lists_dir).glob(PPA_LIST_GLOB)):
        for line in read(path).splitlines():
            field, _, value = line.partition(":")
            if field.lower() == "package" and PACKAGE_NAME_RE.match(value.strip()):
                names.add(value.strip())
    return names


def apt_policy(package: str) -> str:
    """What apt-cache policy says about a package that is in an APT list; OSError when it does not say it."""

    result = run_command(["apt-cache", "policy", package], capture=True, allow_fail=True, env=english_environment())
    text = result.stdout or ""
    if result.returncode != 0 or "\n  Candidate: " not in text:
        raise OSError(f"apt-cache policy {package} gave no candidate (exit code {result.returncode})")
    return text


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def candidate_from_ppa(package: str, policy: Callable[[str], str] = apt_policy) -> str | None:
    """APT's candidate version of the package when one of its sources is the CaramOS PPA, else None.

    In apt-cache policy's version table a version line is indented 5 columns (" *** " marks the installed one) and
    its sources, one per line, at least 7.
    """

    candidate = ""
    in_table = False
    in_candidate = False
    for line in policy(package).splitlines():
        stripped = line.strip()
        if not in_table:
            if stripped.startswith("Candidate:"):
                candidate = stripped.split(":", 1)[1].strip()
            elif stripped == "Version table:":
                in_table = True
            continue
        if not stripped:
            continue
        if line.startswith(" *** ") or _indent(line) <= 5:
            version = stripped.removeprefix("***").split()
            in_candidate = bool(version) and version[0] == candidate
        elif in_candidate and PPA_PATTERN in stripped:
            # Also when Mint (or Ubuntu) has the very same version: apt may fetch it from there, the files are the same.
            return candidate
    return None


def ppa_candidates(names: Iterable[str]) -> dict[str, str]:
    """Name → version, for those of the names whose candidate comes from the CaramOS PPA. OSError when the PPA's lists
    or a candidate cannot be read, never a shorter answer: refusal() lets in what is missing here."""

    on_the_ppa = ppa_package_names()
    if not on_the_ppa:
        raise OSError("APT has no package list of the CaramOS PPA")
    found = {name: candidate_from_ppa(name) for name in sorted(on_the_ppa.intersection(names))}
    return {name: version for name, version in found.items() if version}


def version_gt(left: str, right: str) -> bool:
    return run_command(["dpkg", "--compare-versions", left, "gt", right], allow_fail=True).returncode == 0


def installed_engine() -> str:
    """The version of the caramos-ota package. Not PRODUCT_VERSION: in a test build that is the branch's."""

    return installed_version("caramos-ota")


def held_packages() -> set[str]:
    """What apt-mark says; nothing when it fails, so who would overrule a hold asks dpkg too (package_status: "h")."""

    result = run_command(["apt-mark", "showhold"], capture=True, allow_fail=True)
    return set((result.stdout or "").split())


def auto_installed(names: list[str]) -> set[str]:
    """Those of the names that APT marked as automatically installed. Raises when apt-mark fails: without the marks
    an upgrade would turn automatic packages into manual ones."""

    result = run_command(["apt-mark", "showauto", *names], capture=True, allow_fail=True)
    if result.returncode != 0:
        raise OSError(f"apt-mark showauto failed (exit code {result.returncode})")
    return set((result.stdout or "").split()) & set(names)


def mark_auto(names: list[str]) -> None:
    result = run_command(["apt-mark", "auto", *names], capture=True, allow_fail=True)
    if result.returncode != 0:
        log_warn(f"Could not mark {', '.join(names)} as automatically installed again "
                 f"(exit code {result.returncode})")


def mark_manual(names: list[str]) -> set[str]:
    """apt-mark manual; those of the names that have the mark afterwards. apt-mark is asked, its exit code says too
    little: a package whose change is still in dpkg's journal (a killed dpkg) "can not be marked as it is not
    installed", and it ends with 0. Asked with showmanual: showauto is silent about such a package too, although its
    automatic mark stands in apt's file and counts again as soon as dpkg has finished. apt 2.8's apt-mark takes no lock,
    so an apt-get that runs meanwhile can write its own marks over these when it ends."""

    for action in ("manual", "showmanual"):
        result = run_command(["apt-mark", action, *names], capture=True, allow_fail=True, env=english_environment())
        if result.returncode != 0:
            words = " ".join((result.stderr or "").split())
            log_warn(f"apt-mark {action} {' '.join(names)} failed (exit code {result.returncode}): {words}")
            return set()
    return set((result.stdout or "").split()) & set(names)


def upgradable_own_apps(status: Callable[[str], tuple[str, str]] = package_status,
                        candidate: Callable[[str], str | None] = candidate_from_ppa,
                        newer: Callable[[str, str], bool] = version_gt,
                        held: Callable[[], Iterable[str]] = held_packages,
                        names: Callable[[], set[str]] = ppa_package_names,
                        *, allowed: Callable[[str], str | None]) -> list[Upgrade]:
    """The PPA packages installed here whose PPA candidate is newer, not above the version that allowed(name) gives
    (None: the release does not list it), and that nobody held; sorted by name.

    Installed means "ii", and also unpacked ("iU") or half-configured ("iF"): a newer version is how a release repairs
    its own script that failed (fcitx5-lotus 3.5.6, ticket H-1100). A package dpkg left half-installed ("H", "R") is
    unfinished.py's."""

    found: list[Upgrade] = []
    holds: set[str] | None = None
    for package in sorted(set(names()) - EXCLUDED):
        state, installed = status(package)
        if state.strip() not in UPGRADABLE_STATES or not installed:
            continue
        offered = candidate(package)
        if not offered or offered == "(none)" or not newer(offered, installed):
            continue
        limit = allowed(package)
        if limit is None or newer(offered, limit):
            log_info(f"{package} {offered} is on the PPA, but this caramos-ota does not list it: "
                     f"not updated ({installed})")
            continue
        if holds is None:
            holds = set(held())
        if package in holds:
            log_info(f"{package} is held: not updated ({installed}, the PPA has {offered})")
            continue
        found.append(Upgrade(package, installed, offered))
    return found


def _apt_words(stdout: str, stderr: str) -> str:
    """Why apt-get refused, on one line: the dependencies it could not meet, then its errors."""

    unmet = stdout.partition("have unmet dependencies:\n")[2]
    lines = [line.strip() for line in f"{unmet}\n{stderr}".split("\n")]
    return "; ".join(line for line in lines if line)[:APT_WORDS_LENGTH]


def simulate(specs: list[str], *, reinstall: bool = False, downloaded_only: bool = False,
             fix_broken: bool = False, options: tuple[str, ...] = ()) -> Simulation:
    """What `apt-get install` of these packages (name=version) would do, changing nothing. reinstall, downloaded_only
    and fix_broken add --reinstall, --no-download and --fix-broken (then specs is empty), as apt.install_packages.
    options: more of apt-get's own, before `--` (the handover's --no-install-recommends).

    Without --no-remove: with it, apt-get only says that something would have to go, not what. ok is false when
    apt-get refuses (a version that is gone, a conflict, a held package that would change), and also when
    read_simulation cannot read what it prints."""

    flags = [flag for flag, wanted in (("--reinstall", reinstall), ("--no-download", downloaded_only),
                                       ("--fix-broken", fix_broken)) if wanted]
    result = run_command(["apt-get", "-s", "install", "--yes", *flags, *KEEP_UNNEEDED, *options, "--", *specs],
                         capture=True, allow_fail=True, env=english_environment())
    if result.returncode != 0:
        words = _apt_words(result.stdout or "", result.stderr or "")
        log_info(f"apt-get -s install {' '.join(specs)}: exit code {result.returncode}: {words}")
        return Simulation(False, {}, frozenset(), words)
    return read_simulation(result.stdout or "")


def read_simulation(output: str) -> Simulation:
    """What the Inst, Remv and Purg lines of an apt-get -s that ended well say (also of a remove or an autoremove:
    handover_download.py). ok is false when one has a form this code does not know: what it would do is not known
    then."""

    installs: dict[str, str] = {}
    removes: set[tuple[str, str]] = set()
    for line in output.split("\n"):
        if line.split(" ", 1)[0] not in SIMULATED_WORDS:
            continue
        install, removal = SIMULATED_INSTALL_RE.match(line), SIMULATED_REMOVAL_RE.match(line)
        if install:
            name, foreign, version = install.groups(default="")
            removes.discard((name, foreign))
            if foreign:
                # The PPA's candidate (apt-cache policy) is the native package's: that one counts when both are there.
                installs.setdefault(name, version)
            else:
                installs[name] = version
        elif removal:
            removes.add(removal.groups(default=""))
        else:
            log_warn(f"apt-get -s printed a line that caramos-ota cannot read: {line}")
            words = f"apt-get printed a line that cannot be read: {line}"
            return Simulation(False, {}, frozenset(), words[:APT_WORDS_LENGTH])
    return Simulation(True, installs, frozenset(name for name, _foreign in removes))


def refusal(simulation: Simulation, asked: set[str], packages: ReleasePackages, engine: str,
            ppa: dict[str, str], free: frozenset[str] = frozenset()) -> str:
    """Why this transaction may not run, in words for the log; "" when it may.

    asked: the packages it was asked for by name. engine: the installed version of caramos-ota. ppa: the PPA's
    candidate of each package that has one there (ppa_candidates); a package that goes in at another version comes from
    Ubuntu or Mint, and those are free, except what was asked for: that is always the PPA's. free: names that may go
    above their listed version (a repair, unfinished.py); caramos-ota may change only when it is one of them."""

    from .release_packages import listed

    if not simulation.ok:
        return "apt-get cannot do it"
    for name, version in sorted(simulation.installs.items()):
        if name in EXCLUDED and name not in free:
            return f"it would bring in {name} {version}"
        if ppa.get(name) != version:
            if name in asked:
                return f"{name} {version} is not what the PPA offers"
            continue
        if name in free:
            continue
        limit = listed(packages, name, engine)
        if limit is None:
            return f"it would bring in {name} {version}, which this caramos-ota does not list"
        if version_gt(version, limit):
            return f"it would bring in {name} {version}, and this caramos-ota lists {limit}"
    for name in sorted(simulation.removes):
        if packages.may_remove.get(name) not in asked:
            return f"it would remove {name}"
    return ""


def install_if_allowed(upgrades: list[Upgrade], packages: ReleasePackages, engine: str, *,
                       simulate: Callable[[list[str]], Simulation], ppa: Callable[[Iterable[str]], dict[str, str]],
                       install: Callable[..., bool],
                       went_in: Callable[[str, str], bool] = lambda _name, _version: False) -> str:
    """Simulate these upgrades as one transaction, then install them unless it is refused; "" when they are in,
    else why not. Whether they went in is dpkg's word (went_in: apt.is_installed at the version), not only apt-get's
    exit code: that is 100 as soon as any package on the computer is left unconfigured, also when these went in."""

    specs = [upgrade.spec for upgrade in upgrades]
    simulation = simulate(specs)
    why = refusal(simulation, {upgrade.name for upgrade in upgrades}, packages, engine, ppa(simulation.installs))
    if why:
        return why
    options = KEEP_UNNEEDED
    if simulation.removes:
        log_info(f"This removes {', '.join(sorted(simulation.removes))}, as this release's list allows")
        options += DO_NOT_WAIT
    done = install(specs, no_remove=not simulation.removes, options=options)
    if not done and all(went_in(upgrade.name, upgrade.offered) for upgrade in upgrades):
        log_warn(f"apt-get failed, but dpkg has {', '.join(upgrade.spec for upgrade in upgrades)}: another package "
                 "is not fully installed")
        done = True
    return "" if done else "apt-get could not install it"


def install_one_by_one(upgrades: list[Upgrade], put_in: Callable[[list[Upgrade]], str]) -> list[str]:
    """After the set was refused or failed: each package alone; the names of the ones that went in."""

    done = []
    for upgrade in upgrades:
        why = put_in([upgrade])
        if why:
            log_error(f"CaramOS package not updated: {upgrade.name} {upgrade.offered}: {why}")
        else:
            done.append(upgrade.name)
    return done


def ask_gate(release: str) -> object:
    """The rollout gate's decision about the packages of this release, with cli.gate's time limit; None when the gate
    is broken in any way (it cannot be loaded, raises, ends the program or does not answer in time)."""

    from .cli import gate

    # rollout.PACKAGES, written out: rollout is imported inside the limited call only.
    return gate("decide", release, asker="packages", default=None)


def turn_of(decision: object) -> str:
    """What a click on Update would meet at the gate (ask_gate's decision): "" when it goes ahead, else the gate's
    reason, ROLLOUT_UNREACHABLE when it did not answer."""

    from .auto_update import ROLLOUT_UNREACHABLE

    if decision is None:
        return ROLLOUT_UNREACHABLE
    return "" if getattr(decision, "go", False) else str(getattr(decision, "reason", "") or "")


def automatic_conditions() -> tuple[str, str] | None:
    """What the automatic update waits for too: a metered connection, a low battery, a full disk."""

    from .auto_update import conditions

    return conditions()


def update_installed_own_apps(install: Callable[..., bool] = install_packages,
                              find: Callable[..., list[Upgrade]] = upgradable_own_apps,
                              is_root: Callable[[], bool] = lambda: os.geteuid() == 0,
                              auto: Callable[[list[str]], set[str]] = auto_installed,
                              mark_auto: Callable[[list[str]], None] = mark_auto,
                              simulate: Callable[[list[str]], Simulation] = simulate,
                              ppa: Callable[[Iterable[str]], dict[str, str]] = ppa_candidates,
                              engine: Callable[[], str] = installed_engine,
                              went_in: Callable[[str, str], bool] = is_installed,
                              decide: Callable[[str], object] | None = None,
                              conditions: Callable[[], tuple[str, str] | None] = automatic_conditions,
                              status: Callable[[str], tuple[str, str]] = package_status,
                              by_hand: bool = False, desktop_waits: bool = False,
                              left_out: list[str] | None = None, held: dict[str, object] | None = None) -> list[str]:
    """Daily check: upgrade the installed PPA packages to the versions of this release, when the rollout gate says go,
    in one apt-get install, then one by one if that is refused or fails; the packages it upgraded. Never fails the OTA
    run: not even a module of it that ends the program (SystemExit). by_hand: somebody started this run and does not
    wait for the conditions. desktop_waits: the packages of caramos-desktop wait for the person (cli.desktop_waits), but
    not when dpkg has not finished one of them: a newer version is its repair. left_out gets the names of those that
    were tried and did not go in. held gets why the packages of caramos-desktop, which were to come, were not tried:
    "reason" and "detail" of a wait (auto_update.REASONS; "" when they wait for the person), or "error"; an Update must
    then not raise the version without them (cli.update_own_apps). When they wait for the person, "turn" is what a click
    on Update would meet at the rollout gate: its reason (also ROLLOUT_UNREACHABLE when the gate does not answer), or ""
    when it would go ahead; the login does not offer an Update that only waits (auto_update.record_turn)."""

    desktop: set[str] | None = None   # None: not known yet
    asked: list[object] = []

    def hold(**why: str) -> None:
        if held is not None and desktop != set():
            held.update(why, names=sorted(desktop or ()))

    def gate_now() -> object:
        """The gate's decision about this release, asked once a run."""

        if not asked:
            asked.append((decide or ask_gate)(release))
        return asked[0]

    if not is_root():
        return []
    try:
        from .release_packages import listed, load

        release = engine()
        packages = load()
        upgrades = find(allowed=lambda name: listed(packages, name, release))
        desktop = {upgrade.name for upgrade in upgrades} & packages.with_this_release
        if desktop and desktop_waits and all(status(name)[0].strip() == "ii" for name in desktop):
            log_info(f"Automatic updates are off: {', '.join(sorted(desktop))} wait until somebody clicks Update")
            hold(reason="", detail="", turn=turn_of(gate_now()))
            upgrades = [upgrade for upgrade in upgrades if upgrade.name not in desktop]
            # Not listed any more: refusal() then stops a package that would bring one of them along.
            packages, desktop = replace(packages, with_this_release=frozenset()), set()
        if not upgrades:
            return []
        wait = None if by_hand else conditions()
        if wait:
            log_info(f"CaramOS packages wait: {wait[0]} ({wait[1]})")
            hold(reason=wait[0], detail=wait[1])
            return []

        decision = gate_now()
        if decision is None:
            log_error("CaramOS packages not updated: the rollout gate did not answer")
            from .auto_update import ROLLOUT_UNREACHABLE

            hold(reason=ROLLOUT_UNREACHABLE, detail="")
            return []
        if not getattr(decision, "go", False):
            log_info(f"CaramOS packages wait: {getattr(decision, 'reason', '')} ({getattr(decision, 'why', '')})")
            hold(reason=str(getattr(decision, "reason", "") or ""), detail="")
            return []

        def put_in(chosen: list[Upgrade]) -> str:
            try:
                return install_if_allowed(chosen, packages, release, simulate=simulate, ppa=ppa, install=install,
                                          went_in=went_in)
            except Exception as exc:  # noqa: BLE001 - neither the set nor one package may stop the others
                return str(exc) or type(exc).__name__

        names = [upgrade.name for upgrade in upgrades]
        was_auto = sorted(set(auto(names)) & set(names))
        log_info("Updating CaramOS packages: "
                 + ", ".join(f"{upgrade.name} {upgrade.installed} → {upgrade.offered}" for upgrade in upgrades))
        try:
            if len(upgrades) > 1:
                why = put_in(upgrades)
                if not why:
                    return names
                log_warn(f"CaramOS packages not updated together: {why}; trying each alone")
            done = install_one_by_one(upgrades, put_in)
            if left_out is not None:
                left_out.extend(sorted(desktop.difference(done)))
            return done
        finally:
            if was_auto:
                try:
                    mark_auto(was_auto)
                except Exception as exc:  # noqa: BLE001 - the upgrade itself is done
                    log_error(f"Could not mark {', '.join(was_auto)} as automatically installed again: {exc}")
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - this step must never stop the update of CaramOS itself
        log_error(f"CaramOS packages not updated: {exc if isinstance(exc, Exception) else type(exc).__name__}")
        hold(error=str(exc) or type(exc).__name__)
    return []
