"""Background system updates, the APT side: the Pkg list for system_update_plan.plan() and the apt-get command.

A thin adapter: the rules are in system_update_plan (no apt there). python3-apt is imported inside the function, so
importing this module costs nothing and tests need no apt.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from .constants import PPA_PATTERN
from .system_update_plan import Pkg, Plan

# apt waits up to this long for dpkg's lock instead of failing at once (the unit also runs after the computer starts,
# when Ubuntu's apt-daily may hold it).
LOCK_TIMEOUT_SECONDS = 600

# dpkg asks nothing: a configuration file someone changed stays as it is (--force-confold), any other takes the
# package's version (--force-confdef). Never confnew: CaramOS changes the configuration of Ubuntu and Mint packages.
APT_GET = ("apt-get",
           "-o", "Dpkg::Options::=--force-confdef",
           "-o", "Dpkg::Options::=--force-confold",
           "-o", f"DPkg::Lock::Timeout={LOCK_TIMEOUT_SECONDS}")

# The kernel the HWE meta package brings: linux-image-generic-hwe-24.04 depends on linux-image-<release>-generic.
KERNEL_META = "linux-image-generic-hwe-24.04"
KERNEL_IMAGE = re.compile(r"^linux-image-(?:unsigned-)?(\d+\.\d+\.\d+-\d+-generic)$")
NVIDIA_DKMS = re.compile(r"^nvidia-dkms-(\d+)")
NVIDIA_MODULES = "linux-modules-nvidia-"

# Shown in Pkg.removes when the upgrade leaves broken dependencies (a conflict): such a package is not installable.
BROKEN_DEPENDENCIES = "(broken dependencies)"


def command(plan: Plan) -> list[str]:
    """The apt-get command line that installs plan.install.

    --no-remove: the plan checked, package by package, that no upgrade removes anything; this keeps it so when the
    packages are installed together (apt's solver may remove a package to resolve a conflict that only shows up
    in the set). Then the install fails with exit 100 and nothing is removed, instead of a package going silently.
    Where apt-get dist-upgrade removes packages, this run never does.

    apt-get install marks every package it is given as manually installed, so the runner records auto_installed()
    before this command and runs restore_auto_command() after it.
    """

    if not plan.install:
        raise ValueError("nothing to install")
    return [*APT_GET, "install", "--no-remove", "-y", *plan.install]


def auto_installed(cache: Any) -> set[str]:
    """The names of the installed packages that APT has marked as automatically installed.

    The runner calls this before apt-get install, and keeps the names that are in the plan: apt-get install marks
    them as manual, and autoremove would never clean their old libraries later.
    """

    return {pkg.name for pkg in cache if pkg.installed is not None and pkg.is_auto_installed}


def restore_auto_command(names: Iterable[str]) -> list[str]:
    """The apt-mark command that marks these packages as automatically installed again (after apt-get install).

    names: the packages of the plan that were in auto_installed() before the install. The runner does not run this
    with no names.
    """

    return ["apt-mark", "auto", *sorted(names)]


def candidate_kernel_release(cache: Any) -> str | None:
    """The release (6.14.0-37-generic) of the kernel that the HWE meta package would install, or None."""

    try:
        candidate = cache[KERNEL_META].candidate
    except KeyError:
        return None
    for group in (candidate.dependencies if candidate is not None else ()):
        for base in group:
            found = KERNEL_IMAGE.match(base.name)
            if found:
                return found.group(1)
    return None


def prebuilt_module_packages(cache: Any, release: str | None) -> set[str]:
    """The names of the prebuilt NVIDIA module packages for that kernel (linux-modules-nvidia-580-6.14.0-37-generic)."""

    if release is None:
        return set()
    return {pkg.name for pkg in cache
            if pkg.name.startswith(NVIDIA_MODULES) and pkg.name.endswith(f"-{release}") and pkg.candidate is not None}


def _is_dkms(pkg: Any) -> bool:
    """The package is an NVIDIA DKMS driver (nvidia-dkms-*), the only one that has prebuilt modules to wait for.

    Other DKMS modules (Realtek/Broadcom Wi-Fi, v4l2loopback, VirtualBox) are rebuilt by DKMS for the new kernel as
    usual, so they must not block it.
    """

    return NVIDIA_DKMS.match(pkg.name) is not None


def _has_prebuilt(pkg: Any, prebuilt: set[str]) -> bool:
    """Only the NVIDIA drivers have prebuilt modules (Ubuntu's linux-modules-nvidia-<series>-<release>)."""

    found = NVIDIA_DKMS.match(pkg.name)
    return found is not None and any(name.startswith(f"{NVIDIA_MODULES}{found.group(1)}-") for name in prebuilt)


def from_caramos_ppa(version: Any) -> bool:
    """The version is in the CaramOS PPA or in its test PPA, also when Ubuntu has the very same version. The rule is
    the OTA path's (own_apps.candidate_from_ppa), an address with PPA_PATTERN in it, so the two agree behind an apt
    cache too (http://cache:3142/ppa.launchpadcontent.net/...)."""

    return any(PPA_PATTERN in uri for uri in version.uris)


def _pulled_from_ppa(cache: Any, asked: Iterable[Any]) -> list[str]:
    """The installed packages that the marks of these upgrades (none of them the CaramOS PPA's) upgrade from that PPA.

    A package of the PPA that is not installed yet does not count: the OTA path never installs a new one, so an
    upgrade that waited for it, a security fix too, would wait for ever.
    """

    names = {pkg.name for pkg in asked}
    return sorted(item.name for item in cache.get_changes() if item.installed is not None
                  and item.name not in names and not item.marked_delete and from_caramos_ppa(item.candidate))


def _removes(cache: Any, pkg: Any) -> tuple[str, ...]:
    """The packages APT removes to upgrade this one alone.

    An upgrade that cannot be resolved, or that leaves broken dependencies (a conflict), counts as removing: it
    could not be installed (apt-get install --no-remove would fail with exit 100 every day). So does one that upgrades
    an installed package of the CaramOS PPA, which is the OTA path's to upgrade.
    """

    try:
        pkg.mark_install(auto_fix=False, from_user=True)
        if cache.broken_count > 0:
            return (BROKEN_DEPENDENCIES,)
        removed = tuple(sorted(item.name for item in cache.get_changes() if item.marked_delete))
        pulled = ", ".join(_pulled_from_ppa(cache, [pkg]))
        return removed or ((f"(needs {pulled} from the CaramOS PPA)",) if pulled else ())
    except SystemError:
        return (f"(cannot resolve {pkg.name})",)
    finally:
        cache.clear()


def _bringing(cache: Any, wanted: Iterable[str]) -> set[str]:
    """The marked packages that bring in one of these. APT marks what an upgrade needs and no installed version
    satisfies, the upgrade of an installed version that it breaks, and all the packages of its source together."""

    brought_by: dict[str, set[str]] = defaultdict(set)
    source: dict[str, str] = {}
    of_source: dict[str, set[str]] = defaultdict(set)
    for item in cache.get_changes():
        if item.marked_delete:
            continue
        candidate = item.candidate
        source[item.name] = candidate.source_name
        of_source[candidate.source_name].add(item.name)
        brought = [version for dependency in candidate.get_dependencies("PreDepends", "Depends", "Recommends")
                   if not dependency.installed_target_versions for version in dependency.target_versions]
        brought += [version for dependency in candidate.get_dependencies("Breaks", "Conflicts")
                    for version in dependency.installed_target_versions]
        for version in brought:
            brought_by[version.package.name].add(item.name)
    found: set[str] = set()
    waiting = list(wanted)
    while waiting:
        name = waiting.pop()
        new = (brought_by[name] | of_source[source[name]]) - found
        found |= new
        waiting.extend(new)
    return found


def _mark_together(cache: Any, pkgs: list[Any]) -> tuple[bool, set[str]]:
    """Mark the upgrades all together, then unmark them: (they leave nothing broken, remove nothing and upgrade no
    package of the CaramOS PPA; the names of those that upgrade one)."""

    if not pkgs:
        return True, set()
    try:
        with cache.actiongroup():
            for pkg in pkgs:
                pkg.mark_install(auto_fix=False, from_user=True)
        pulled = _pulled_from_ppa(cache, pkgs)
        clean = (not pulled and cache.broken_count == 0
                 and not any(item.marked_delete for item in cache.get_changes()))
        return clean, _bringing(cache, pulled) & {pkg.name for pkg in pkgs} if pulled else set()
    except SystemError:
        return False, set()
    finally:
        cache.clear()


def _all_remove_nothing(cache: Any, pkgs: list[Any]) -> bool:
    """The upgrades marked all together leave nothing broken, remove nothing and upgrade no package of the CaramOS
    PPA: then none of them alone does either, and the slow one-by-one check (_removes: a cache.clear() each, about a
    second) is not needed. Measured on a 2 GB test VM with 523 waiting upgrades: 8 minutes one by one."""

    return _mark_together(cache, pkgs)[0]


def _to_check_alone(cache: Any, pkgs: list[Any]) -> set[str]:
    """The names of the upgrades that need the slow one-by-one check: none when all together are clean; only those
    that upgrade a package of the CaramOS PPA when the others together are clean; else all of them."""

    clean, pullers = _mark_together(cache, pkgs)
    if clean:
        return set()
    if pullers and _all_remove_nothing(cache, [pkg for pkg in pkgs if pkg.name not in pullers]):
        return pullers
    return {pkg.name for pkg in pkgs}


def build_packages(cache: Any = None) -> list[Pkg]:
    """The Pkg list from a python3-apt cache: the installed packages that have an upgrade, and the DKMS ones.

    The upgrades are first marked all together; only when that removes or breaks something is each one tried
    alone (mark, read what APT would remove, unmark), which takes minutes for the hundreds of packages of a new
    computer. The CaramOS PPA's own upgrades are in none of these checks: they never install here. When another
    upgrade brings one of them along, only that one is tried alone, if the others together are clean
    (_to_check_alone).
    """

    import apt
    import apt_pkg

    if cache is None:
        cache = apt.Cache()
    release = candidate_kernel_release(cache)
    prebuilt = prebuilt_module_packages(cache, release)
    found = []
    for pkg in cache:
        if pkg.installed is None:
            continue
        candidate = pkg.candidate
        upgradable = candidate is not None and candidate.version != pkg.installed.version
        dkms = _is_dkms(pkg)
        if upgradable or dkms:
            found.append((pkg, candidate, upgradable, dkms, candidate is not None and from_caramos_ppa(candidate)))
    alone = _to_check_alone(cache, [pkg for pkg, _candidate, upgradable, _dkms, ppa in found if upgradable and not ppa])
    packages: list[Pkg] = []
    for pkg, candidate, upgradable, dkms, ppa in found:
        packages.append(Pkg(
            name=pkg.name,
            installed=pkg.installed.version,
            candidate=candidate.version if candidate is not None else None,
            origins=tuple(origin.archive for origin in candidate.origins) if candidate is not None else (),
            # apt-mark hold sets the dpkg selection to hold.
            held=pkg._pkg.selected_state == apt_pkg.SELSTATE_HOLD,
            is_dkms=dkms,
            has_prebuilt_modules_for_candidate_kernel=_has_prebuilt(pkg, prebuilt),
            removes=_removes(cache, pkg) if pkg.name in alone else (),
            from_caramos_ppa=ppa,
        ))
    return packages
