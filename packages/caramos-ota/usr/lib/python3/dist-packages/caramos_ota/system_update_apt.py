"""Background system updates, the APT side: the Pkg list for system_update_plan.plan() and the apt-get command.

A thin adapter: the rules are in system_update_plan (no apt there). python3-apt is imported inside the function, so
importing this module costs nothing and tests need no apt.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from . import series
from .constants import PPA_PATTERN
from .diskspace import Needs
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

# The kernel the meta package brings: linux-image-generic-hwe-24.04 depends on linux-image-<release>-generic.
KERNEL_META = f"linux-image-{series.here().kernel}"
KERNEL_LISTS = re.compile(r"^linux-image-generic(?:-hwe-\d+\.\d+(?:-edge)?)?$")
KERNEL_IMAGE = re.compile(r"^linux-image-(?:unsigned-)?(\d+\.\d+\.\d+-\d+-[a-z][a-z0-9]*)$")
NVIDIA_DKMS = re.compile(r"^nvidia-dkms-(\d+)")
NVIDIA_MODULES = "linux-modules-nvidia-"

# Shown in Pkg.removes when the upgrade leaves broken dependencies (a conflict): such a package is not installable.
BROKEN_DEPENDENCIES = "(broken dependencies)"
# Also in Pkg.removes: it goes in alone, but APT leaves it out when all the upgrades are marked together.
LEFT_OUT = "(does not go in with the other upgrades)"

# APT's option (apt.conf) to treat packages on hold like all others.
IGNORE_HOLD = "APT::Ignore-Hold"

# The fields of what a package needs. APT also brings in what it newly recommends, but goes on without it.
NEEDS = ("PreDepends", "Depends")
BRINGS = (*NEEDS, "Recommends")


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


def needs(cache: Any, names: Iterable[str]) -> Needs:
    """What the install of these packages takes, as APT reckons it, with the kernels that come with them."""

    try:
        with cache.actiongroup():
            for name in names:
                cache[name].mark_install(auto_fix=False, from_user=False)
        kernels = tuple(sorted(found.group(1) for pkg in cache.get_changes()
                               if pkg.marked_install and (found := KERNEL_IMAGE.match(pkg.name))))
        # dpkg writes all the new files of a package before the old ones go: that much is there twice for a moment, and
        # required_space, the difference of the two, does not know it.
        twice = max((min(pkg.candidate.installed_size, pkg.installed.installed_size) for pkg in cache.get_changes()
                     if pkg.installed is not None and not pkg.marked_delete), default=0)
        return Needs(int(cache.required_download), int(cache.required_space), kernels, twice,
                     any(_builds_driver(pkg) for pkg in cache.get_changes() if not pkg.marked_delete))
    finally:
        cache.clear()


def _builds_driver(pkg: Any) -> bool:
    """The package depends on dkms: DKMS builds its module while it is installed (as builds_drivers)."""

    try:
        return any(version.package.name == "dkms" for dependency in pkg.candidate.get_dependencies(*NEEDS)
                   for version in dependency.target_versions)
    except AttributeError:
        return False


def _brings_others(cache: Any, group: list[str]) -> bool:
    """Whether these upgrades need a package that is not here, or not new enough, and is none of them."""

    return any(not wanted.installed_target_versions
               and not any(version.package.name in group for version in wanted.target_versions)
               for name in group
               for wanted in cache[name].candidate.get_dependencies("PreDepends", "Depends", "Recommends"))


def sources_by_size(cache: Any, names: Iterable[str]) -> list[list[str]]:
    """These upgrades, those of one source package together (a library and what is built with it go in as one), the
    source that takes least room first: what is downloaded, and the new files, which lie beside the old ones for a
    moment (needs). What they bring along counts: the new linux-firmware is a few KB and needs 740 MB of packages that
    it was split into. As the smallest of all it kept every other fix away."""

    size: dict[str, int] = defaultdict(int)
    members: dict[str, list[str]] = defaultdict(list)
    for name in names:
        new = cache[name].candidate
        members[new.source_name].append(name)
        size[new.source_name] += new.size + new.installed_size
    for source, group in members.items():
        try:
            if _brings_others(cache, group):   # only then: needs() takes a third of a second and there can be 200 sources
                need = needs(cache, group)
                size[source] = max(size[source], need.download + need.installed)
        except Exception:  # noqa: BLE001 - apt cannot resolve it alone: it comes last, and the others still go in
            size[source] = sys.maxsize
    return [members[source] for source in sorted(members, key=lambda source: (size[source], source))]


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


def kernel_meta(cache: Any) -> Any | None:
    """The meta package of the kernel that this computer follows: that of its series, or, where that is not installed, the
    newest one of Ubuntu's other lists that is. The NVIDIA modules must be of the kernel that really comes."""

    try:
        own = cache[KERNEL_META]
    except KeyError:
        own = None
    if own is not None and own.installed is not None:
        return own
    others = [pkg for pkg in cache if KERNEL_LISTS.match(pkg.name) and pkg.installed is not None and pkg.candidate is not None]
    return max(others, key=lambda pkg: pkg.candidate, default=own)


def candidate_kernel_release(cache: Any) -> str | None:
    """The release (6.14.0-37-generic) of the kernel that the HWE meta package would install, or None."""

    meta = kernel_meta(cache)
    candidate = meta.candidate if meta is not None else None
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


def _on_hold(pkg: Any) -> bool:
    """apt-mark hold: it sets the dpkg selection to hold, also of a package that is not installed."""

    import apt_pkg

    return pkg._pkg.selected_state == apt_pkg.SELSTATE_HOLD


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
    could not be installed (apt-get install --no-remove would fail with exit 100 every day). So does one that APT does
    not mark at all: it says nothing then, and nothing is broken. And one that upgrades an installed package of the
    CaramOS PPA, which is the OTA path's to upgrade.
    """

    try:
        pkg.mark_install(auto_fix=False, from_user=True)
        changes = cache.get_changes()
        if cache.broken_count > 0 or pkg.name not in {item.name for item in changes}:
            return (BROKEN_DEPENDENCIES,)
        removed = tuple(sorted(item.name for item in changes if item.marked_delete))
        pulled = ", ".join(_pulled_from_ppa(cache, [pkg]))
        return removed or ((f"(needs {pulled} from the CaramOS PPA)",) if pulled else ())
    except SystemError:
        return (f"(cannot resolve {pkg.name})",)
    finally:
        cache.clear()


def _bringing(cache: Any, wanted: Iterable[str], fields: tuple[str, ...] = BRINGS) -> set[str]:
    """The marked packages that bring in one of these. APT marks what an upgrade needs and no installed version
    satisfies, the upgrade of an installed version that it breaks or that needs it as it was, and all the packages of
    its source together."""

    brought_by: dict[str, set[str]] = defaultdict(set)
    marked: dict[str, Any] = {}
    of_source: dict[str, set[str]] = defaultdict(set)
    for item in cache.get_changes():
        if item.marked_delete:
            continue
        candidate = item.candidate
        marked[item.name] = candidate
        of_source[candidate.source_name].add(item.name)
        brought = [version for dependency in candidate.get_dependencies(*fields)
                   if not dependency.installed_target_versions for version in dependency.target_versions]
        brought += [version for dependency in candidate.get_dependencies("Breaks", "Conflicts")
                    for version in dependency.installed_target_versions]
        for version in brought:
            brought_by[version.package.name].add(item.name)
    found: set[str] = set()
    waiting = list(wanted)
    while waiting:
        name = waiting.pop()
        new = (brought_by[name] | of_source[marked[name].source_name] | _outgrown(cache[name], marked)) - found
        found |= new
        waiting.extend(new)
    return found


def _outgrown(pkg: Any, marked: dict[str, Any]) -> set[str]:
    """The marked packages whose old version the installed version of this one needs."""

    found: set[str] = set()
    for dependency in pkg.installed.get_dependencies(*NEEDS) if pkg.installed is not None else ():
        old = {version.package.name for version in dependency.installed_target_versions}
        if old and old <= marked.keys() and not any(marked.get(version.package.name) == version
                                                    for version in dependency.target_versions):
            found |= old
    return found


def _of_the_same_source(cache: Any, pkgs: list[Any], names: Iterable[str]) -> set[str]:
    """The names of these upgrades whose source is that of one of `names`: APT tries to bring all of them along."""

    sources = {cache[name].candidate.source_name for name in names}
    return {pkg.name for pkg in pkgs if pkg.candidate.source_name in sources}


def _mark_all(cache: Any, pkgs: list[Any]) -> set[str]:
    """Mark the upgrades all together; the names of the packages that APT would install or upgrade then."""

    with cache.actiongroup():
        for pkg in pkgs:
            pkg.mark_install(auto_fix=False, from_user=True)
    return {item.name for item in cache.get_changes() if not item.marked_delete}


def _mark_together(cache: Any, pkgs: list[Any], left_out: Iterable[str] = (),
                   holds: bool = False) -> tuple[bool, set[str], set[str]]:
    """Mark the upgrades all together, then unmark them: (all of them are marked, leave nothing broken, remove nothing
    and upgrade no package of the CaramOS PPA; the names of those that cannot go in with the others; the names of those
    that upgrade a package of the PPA).

    left_out: the upgrades that were already found not to go in; what brings one of them back cannot go in either.
    holds: some package is on hold, and what is broken may be its doing. Then APT itself takes away as many marks as it
    must until nothing is broken or removed, as in apt-get upgrade, and what it takes away cannot go in.
    """

    if not pkgs:
        return True, set(), set()
    asked = {pkg.name for pkg in pkgs}
    try:
        marked = _mark_all(cache, pkgs)
        pulled = _pulled_from_ppa(cache, pkgs)
        removed = [item for item in cache.get_changes() if item.marked_delete]
        out = asked - marked
        if not (out or pulled or removed or cache.broken_count > 0):
            return True, set(), set()
        pullers = _bringing(cache, pulled) & asked if pulled else set()
        if back := marked.intersection(left_out):
            # Its source first: _bringing reads what every upgrade needs, which takes seconds.
            out |= _of_the_same_source(cache, pkgs, back) or _bringing(cache, back, NEEDS) & asked
        if holds and (removed or cache.broken_count > 0):
            import apt

            for item in removed:
                item.mark_keep()
            apt.ProblemResolver(cache).resolve_by_keep()
            out |= asked - {item.name for item in cache.get_changes()}
        return False, out, pullers - out
    except SystemError:
        return False, set(), set()
    finally:
        cache.clear()


def _all_remove_nothing(cache: Any, pkgs: list[Any]) -> bool:
    """The upgrades marked all together are all marked, leave nothing broken, remove nothing and upgrade no package of
    the CaramOS PPA: then none of them alone does either, and the slow one-by-one check (_removes: a cache.clear()
    each, about a second) is not needed. Measured on a 2 GB test VM with 523 waiting upgrades: 8 minutes one by one."""

    return _mark_together(cache, pkgs)[0]


def _sort_out(cache: Any, pkgs: list[Any], holds: bool) -> tuple[set[str], set[str]]:
    """(the names of the upgrades that cannot go in with the others, the names of those that need the slow one-by-one
    check). What cannot go in, and what upgrades a package of the CaramOS PPA, is taken out until the others together
    are clean. When they are not and nothing says which of them it is, all of them need the check."""

    left_out: set[str] = set()
    alone: set[str] = set()
    rest = pkgs
    while True:
        clean, out, pullers = _mark_together(cache, rest, left_out, holds)
        if clean:
            return left_out, alone
        if not out and not pullers:
            # APT tries to bring along what was left out with the rest of its source, and may give it up only after it
            # has removed something for it (Mesa in noble, with libdrm-amdgpu1 on hold). Alone, each one shows it.
            pullers = _of_the_same_source(cache, rest, left_out)
        if not out and not pullers:
            return left_out, {pkg.name for pkg in pkgs} - left_out
        left_out |= out
        alone |= pullers
        rest = [pkg for pkg in rest if pkg.name not in left_out and pkg.name not in alone]


def builds_drivers(cache: Any, names: Iterable[str]) -> list[str]:
    """The packages that these upgrades bring, themselves too, whose kernel module DKMS builds on this computer."""

    try:
        _mark_all(cache, [cache[name] for name in names])
        return sorted(item.name for item in cache.get_changes() if not item.marked_delete
                      and any(version.package.name == "dkms" for dependency in item.candidate.get_dependencies(*NEEDS)
                              for version in dependency.target_versions))
    finally:
        cache.clear()


def without(cache: Any, names: Iterable[str], out: Iterable[str]) -> list[str]:
    """These upgrades less the ones in `out` and those that would bring one of them back."""

    out = set(out)
    rest = [name for name in names if name not in out]
    while rest:
        try:
            back = out & _mark_all(cache, [cache[name] for name in rest])
            if not back:
                return rest
            bringing = _bringing(cache, back)
        finally:
            cache.clear()
        fewer = [name for name in rest if name not in bringing]
        if len(fewer) == len(rest):
            return []   # APT does not say which one it is
        rest = fewer
    return rest


def _held_in_the_way(cache: Any, pkgs: list[Any]) -> dict[str, tuple[str, ...]]:
    """{name: the packages on hold that this upgrade would change}, of the upgrades that go in when APT ignores every
    hold."""

    import apt_pkg

    before = apt_pkg.config.find(IGNORE_HOLD)
    apt_pkg.config.set(IGNORE_HOLD, "true")
    try:
        marked = _mark_all(cache, pkgs)
        going_in = {pkg.name for pkg in pkgs if pkg.name in marked and not pkg.is_inst_broken}
        found: dict[str, tuple[str, ...]] = {}
        for held in sorted(name for name in marked if _on_hold(cache[name])):
            for name in _bringing(cache, [held], NEEDS) & going_in:
                found[name] = (*found.get(name, ()), held)
        return found
    except SystemError:
        return {}
    finally:
        apt_pkg.config.set(IGNORE_HOLD, before)
        cache.clear()


def _why_they_wait(cache: Any, pkgs: list[Any], holds: bool) -> tuple[dict[str, tuple[str, ...]],
                                                                      dict[str, tuple[str, ...]]]:
    """(Pkg.removes, Pkg.needs_held) by name, of the upgrades that cannot install. An upgrade that APT leaves out for a
    package on hold is not tried alone: a held library that 40 others need would take a minute."""

    left_out, alone = _sort_out(cache, pkgs, holds)
    waiting = [pkg for pkg in pkgs if pkg.name in left_out or pkg.name in alone]
    needs_held = _held_in_the_way(cache, waiting) if waiting and holds else {}
    removes = {}
    for pkg in waiting:
        if pkg.name in left_out and pkg.name in needs_held:
            continue
        removes[pkg.name] = _removes(cache, pkg) or ((LEFT_OUT,) if pkg.name in left_out else ())
        if removes[pkg.name] != (BROKEN_DEPENDENCIES,):
            needs_held.pop(pkg.name, None)   # it does go in, or waits for something else
    return removes, needs_held


def build_packages(cache: Any = None) -> list[Pkg]:
    """The Pkg list from a python3-apt cache: the installed packages that have an upgrade, and the DKMS ones.

    The upgrades are first marked all together; only when that removes or breaks something is each one tried
    alone (mark, read what APT would remove, unmark), which takes minutes for the hundreds of packages of a new
    computer. The CaramOS PPA's own upgrades and the held packages are in none of these checks: they never install
    here. When another upgrade brings one of the PPA's along, only that one is tried alone, if the others together are
    clean; and one that cannot go in, for a package on hold most of the time, is left out of the plan without keeping
    the others from it (_sort_out).
    """

    if cache is None:
        import apt

        cache = apt.Cache()
    release = candidate_kernel_release(cache)
    prebuilt = prebuilt_module_packages(cache, release)
    found = []
    holds = False
    for pkg in cache:
        held = _on_hold(pkg)
        holds = holds or held
        if pkg.installed is None:
            continue
        candidate = pkg.candidate
        upgradable = candidate is not None and candidate.version != pkg.installed.version
        dkms = _is_dkms(pkg)
        if upgradable or dkms:
            ppa = candidate is not None and from_caramos_ppa(candidate)
            found.append((pkg, candidate, upgradable, dkms, held, ppa))
    asked = [pkg for pkg, _candidate, upgradable, _dkms, held, ppa in found if upgradable and not (held or ppa)]
    removes, needs_held = _why_they_wait(cache, asked, holds)
    return [Pkg(
        name=pkg.name,
        installed=pkg.installed.version,
        candidate=candidate.version if candidate is not None else None,
        origins=tuple(origin.archive for origin in candidate.origins) if candidate is not None else (),
        held=held,
        is_dkms=dkms,
        has_prebuilt_modules_for_candidate_kernel=_has_prebuilt(pkg, prebuilt),
        removes=removes.get(pkg.name, ()),
        from_caramos_ppa=ppa,
        needs_held=needs_held.get(pkg.name, ()),
    ) for pkg, candidate, upgradable, dkms, held, ppa in found]
