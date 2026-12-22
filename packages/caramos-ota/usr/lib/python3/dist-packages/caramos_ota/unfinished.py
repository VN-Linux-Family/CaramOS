"""What a power cut or a killed dpkg left unfinished in the CaramOS packages is repaired first (design 4.1.3).

A cut while dpkg unpacks leaves that package half-installed ("iHR" in dpkg-query's ${db:Status-Abbrev}), its files a
mix of two versions. The packages of caramos-desktop depend on each other with (= version) and are unpacked in one dpkg
run, so a cut also leaves some of them new and some old; the same holds for the other sets of the PPA (fcitx5 with its
modules and libraries, Veyon in a school lab). apt then refuses every install, caramos-ota's own update included, and
`dpkg --configure -a` does nothing for a package that needs to be reinstalled. For a cut between two packages of a set
not even `dpkg --audit` says anything: only `apt-get check` sees it.

repair() runs at the start of a check, first with the files apt already has (no network is needed: after a power cut
they are still in /var/cache/apt/archives), and again in the new caramos-ota once it has updated itself, whose list of
versions counts. It may
- install, reinstall and upgrade packages of the PPA up to the version that the installed caramos-ota lists, with
  `apt-get --fix-broken install`, and bring in from Ubuntu or Mint what that needs, when `apt-get check` names no broken
  package but CaramOS's;
- reinstall a package of the PPA that dpkg left half-installed while the dependencies are whole;
- reinstall the App Center from its signed release (app_center.py), with dpkg alone, which works while apt refuses.
It never removes a package, never changes caramos-ota or the App Center through apt, never goes above the list, never
changes anything outside the PPA while a package of someone else is broken too (that repair is not CaramOS's to
decide), and does nothing while another program installs. No rollout gate is asked up to the listed version: the
computer had begun with that release, and the old version is no longer on the PPA.

What it may not do is left as it is, with one line in the log. When the next release can repair it (everything the
simulation asks for is fine once caramos-ota and the PPA's packages may go above the list), the result names those
packages: they go in together with caramos-ota's next version (cli.py), which then does not wait for its turn in the
rollout. Anything else is tried again at each check, and caramos-ota still updates itself by its last way in
(apt.install_alone), which uses nothing of this module.

cli.py loads this module inside a call with a time limit (cli.repair_unfinished): when it is broken, the self-update
that brings its fix still runs.
"""

from __future__ import annotations

import os
import re

from . import app_center, auto_update, own_apps
from .apt import english_environment, finish_interrupted_dpkg, install_packages, repair_dpkg, run_command
from .logging_utils import log_info, log_warn

ENGINE = "caramos-ota"
# The second letter of ${db:Status-Abbrev}: half-installed, unpacked, half-configured, triggers-awaited,
# triggers-pending. A third letter R: dpkg wants the package reinstalled.
UNFINISHED = frozenset("HUFWt")
# A line of `apt-get check` (and of apt-get install) about a package with an unmet dependency:
#     " caramos-desktop-cinnamon : Depends: caramos-settings-cinnamon (= 2) but 1 is installed"
CHECK_LINE_RE = re.compile(r"^ +(?P<name>[a-z0-9][a-z0-9+.-]*)(?::[a-z0-9-]+)? : ")


def is_root() -> bool:
    return os.geteuid() == 0


def states() -> dict[str, tuple[str, str]]:
    """package → (${db:Status-Abbrev}, recorded version) of the packages dpkg did not finish: second letter one of
    HUFWt, or third letter R. From one dpkg-query; a name's architecture is dropped. The recorded version of a
    half-installed package is the one it had before."""

    result = run_command(["dpkg-query", "-W", "-f=${binary:Package}|${db:Status-Abbrev}|${Version}\\n"],
                         capture=True, allow_fail=True)
    if result.returncode != 0:
        raise OSError(f"dpkg-query failed (exit code {result.returncode})")
    found: dict[str, tuple[str, str]] = {}
    for line in (result.stdout or "").splitlines():
        parts = line.split("|")
        if len(parts) != 3:
            continue
        name, abbreviation, version = parts[0].split(":")[0], parts[1].rstrip(), parts[2].strip()
        if len(abbreviation) >= 2 and abbreviation[1] in UNFINISHED or abbreviation[2:3] == "R":
            found.setdefault(name, (abbreviation, version))
    return found


def needs_reinstall(abbreviation: str) -> bool:
    """dpkg left the package half-installed: only a reinstall finishes it."""

    return abbreviation[1:2] == "H" or abbreviation[2:3] == "R"


def dependencies() -> tuple[bool, frozenset[str]]:
    """(whether `apt-get check` is content, the packages whose dependencies it says are unmet). Without APT's locks:
    it changes nothing, and runs while another program holds them too."""

    result = run_command(["apt-get", "-o", "Debug::NoLocking=1", "check"], capture=True, allow_fail=True,
                         env=english_environment())
    names = frozenset(match["name"] for line in f"{result.stdout or ''}\n{result.stderr or ''}".splitlines()
                      if (match := CHECK_LINE_RE.match(line)))
    return result.returncode == 0, names


def repair(*, downloaded_only: bool) -> tuple[bool, dict[str, str]]:
    """(whether something of CaramOS was broken, what has to go in together with caramos-ota's next version: name →
    version). downloaded_only: with the package files apt already has, and without the App Center (no network).
    Never raises."""

    found = [False]
    try:
        return _repair(downloaded_only, found)
    except Exception as error:  # noqa: BLE001 - a repair that fails is tried again at the next check
        log_warn(f"CaramOS packages not repaired: {error or type(error).__name__}")
        return found[0], {}


def _repair(downloaded_only: bool, found: list[bool]) -> tuple[bool, dict[str, str]]:
    if not is_root():
        return False, {}
    if auto_update.apt_busy():
        # While another program installs, a package can look half-installed.
        log_info("Not looking for unfinished CaramOS packages: another program is installing software")
        return False, {}
    finish_interrupted_dpkg()
    seen = states()
    app_center_broken = app_center.PACKAGE in seen and needs_reinstall(seen[app_center.PACKAGE][0])
    if app_center_broken and not downloaded_only:
        found[0] = True
        log_warn("The App Center is half-installed: installing its signed release again")
        try:
            app_center.update_app_center(reinstall=True)
        except app_center.AppCenterUpdateError as error:
            log_warn(f"The App Center was not repaired: {error}")
        seen = states()
    whole, named = dependencies()
    if not seen and whole:
        return app_center_broken, {}
    ppa = own_apps.ppa_package_names()

    def ours(names: set[str] | frozenset[str]) -> set[str]:
        return {name for name in names if name == ENGINE or name in ppa}

    if not ours(set(seen) | named):
        # Someone else's package (a driver whose module never builds) is not tried again at every check.
        return app_center_broken, {}
    found[0] = True
    repair_dpkg()
    seen = states()
    whole, named = dependencies()
    broken = sorted(ours(set(seen) | named))
    if not broken:
        log_info("dpkg --configure -a finished the CaramOS packages")
        return True, {}
    others = sorted((set(seen) | named) - ours(set(seen) | named) - {app_center.PACKAGE})
    from .release_packages import load

    packages, engine = load(), own_apps.installed_engine()
    if not whole:
        return True, _repair_set(broken, others, packages, engine, ppa, downloaded_only)
    result = _reinstall_each(seen, packages, engine, ppa, downloaded_only)
    return True, result


def _not_repaired(names: list[str], why: str) -> None:
    log_warn(f"CaramOS packages are broken ({', '.join(names)}); not repaired now: {why}")


def _repair_set(broken: list[str], others: list[str], packages: object, engine: str, ppa: set[str],
                downloaded_only: bool) -> dict[str, str]:
    """The dependencies are broken: what `apt-get --fix-broken install` would do, when it may."""

    simulation = own_apps.simulate([], fix_broken=True, downloaded_only=downloaded_only)
    if simulation.ok and not simulation.installs and not simulation.removes:
        _not_repaired(broken, "apt-get --fix-broken install finds nothing to do")
        return {}
    candidates = own_apps.ppa_candidates(simulation.installs)
    why = own_apps.refusal(simulation, set(), packages, engine, candidates)
    outside = sorted(name for name, version in simulation.installs.items() if candidates.get(name) != version)
    if not why and others and outside:
        why = f"it would change {', '.join(outside)} while {', '.join(others)} is broken too"
    if not why:
        log_info("Repairing the CaramOS packages that an interrupted install left broken: "
                 + ", ".join(f"{name} {version}" for name, version in sorted(simulation.installs.items())))
        install_packages([], fix_broken=True, no_remove=True, downloaded_only=downloaded_only,
                         options=own_apps.KEEP_UNNEEDED)
        whole, _named = dependencies()
        if not whole:
            log_warn("apt-get --fix-broken install did not repair every CaramOS package")
        return {}
    _not_repaired(broken, why)
    if others or not simulation.ok:
        return {}
    free = frozenset({ENGINE, *ppa})
    if own_apps.refusal(simulation, set(), packages, engine, candidates, free=free):
        return {}
    result = {name: version for name, version in simulation.installs.items() if name != ENGINE}
    log_info("They go in with caramos-ota's next version: "
             + ", ".join(f"{name} {version}" for name, version in sorted(result.items())))
    return result


def _reinstall_each(seen: dict[str, tuple[str, str]], packages: object, engine: str, ppa: set[str],
                    downloaded_only: bool) -> dict[str, str]:
    """The dependencies are whole: each package of the PPA that dpkg left half-installed is installed again, alone."""

    result: dict[str, str] = {}
    held: set[str] | None = None
    for name, (abbreviation, recorded) in sorted(seen.items()):
        if name not in ppa and name != ENGINE or not needs_reinstall(abbreviation):
            continue
        offered = own_apps.ppa_candidates([name]).get(name)
        if name == ENGINE:
            # Left to the self-update, which reinstalls it (cli.install_ota).
            if offered and offered != recorded:
                result[name] = offered
            continue
        if held is None:
            held = own_apps.held_packages()
        if name in held:
            _not_repaired([name], "it is held")
            continue
        if abbreviation.startswith("r"):
            _not_repaired([name], "it is to be removed")
            continue
        if not offered:
            _not_repaired([name], "the CaramOS PPA does not offer the version apt would install")
            continue
        spec = f"{name}={offered}"
        simulation = own_apps.simulate([spec], reinstall=True, downloaded_only=downloaded_only)
        why = own_apps.refusal(simulation, {name}, packages, engine, own_apps.ppa_candidates(simulation.installs),
                               free=frozenset({name}))
        if why:
            _not_repaired([name], why)
            continue
        was_auto = own_apps.auto_installed([name])
        log_info(f"Installing {name} {offered} again: dpkg left {recorded} half-installed")
        install_packages([spec], no_remove=True, reinstall=True, downloaded_only=downloaded_only,
                         options=own_apps.KEEP_UNNEEDED)
        if was_auto:
            own_apps.mark_auto(sorted(was_auto))
    return result
