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
fails the check. All the upgradable packages go to apt-get in one command, so a package and the one it needs at the
same version (xfdesktop4 and xfdesktop4-data) upgrade together. That command never removes a package (--no-remove):
apt-get stops instead. When it fails, each package is tried alone, also without removals, so one package that cannot
be installed (a Launchpad build published halfway, a missing dependency) does not hold back the others. A package
alone still brings what its Depends need at the same version: xfdesktop4 upgrades xfdesktop4-data.

Phase 4a adds the per-release list: the version of each PPA package that the installed caramos-ota allows.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable
from pathlib import Path

from .apt import english_environment, install_packages, package_status, run_command
from .constants import PPA_PATTERN
from .logging_utils import log_error, log_info, log_warn

# The package lists of the CaramOS PPA and of its test PPA (caram-os-test), compressed or not.
PPA_LIST_GLOB = "*ppa.launchpadcontent.net_vietnamlinuxfamily_caram-os*_Packages*"
APT_LISTS_DIR = Path("/var/lib/apt/lists")
APT_HELPER = "/usr/lib/apt/apt-helper"
# The self-update installs caramos-ota; the App Center comes from its GitHub Release (app_center.py).
EXCLUDED = frozenset({"caramos-ota", "caramos-app-center"})
# A Debian package name (Policy 5.6.1). Anything else in a list is not passed to dpkg or apt.
PACKAGE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]+$")


def read_list(path: Path) -> str:
    """The text of an APT list; apt-helper cat-file decompresses .lz4, .gz, .xz... as apt does."""

    result = run_command([APT_HELPER, "cat-file", str(path)], capture=True, allow_fail=True)
    if result.returncode != 0:
        log_warn(f"Could not read the APT list {path} (exit code {result.returncode})")
        return ""
    return result.stdout or ""


def ppa_package_names(lists_dir: Path = APT_LISTS_DIR, read: Callable[[Path], str] = read_list) -> set[str]:
    """The Package: names in the CaramOS PPA lists that apt update fetched."""

    names: set[str] = set()
    for path in sorted(lists_dir.glob(PPA_LIST_GLOB)):
        for line in read(path).splitlines():
            field, _, value = line.partition(":")
            if field.lower() == "package" and PACKAGE_NAME_RE.match(value.strip()):
                names.add(value.strip())
    return names


def apt_policy(package: str) -> str:
    result = run_command(["apt-cache", "policy", package], capture=True, allow_fail=True, env=english_environment())
    return result.stdout or ""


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


def install_without_removals(packages: list[str]) -> bool:
    return install_packages(packages, no_remove=True)


def version_gt(left: str, right: str) -> bool:
    return run_command(["dpkg", "--compare-versions", left, "gt", right], allow_fail=True).returncode == 0


def held_packages() -> set[str]:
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


def upgradable_own_apps(status: Callable[[str], tuple[str, str]] = package_status,
                        candidate: Callable[[str], str | None] = candidate_from_ppa,
                        newer: Callable[[str, str], bool] = version_gt,
                        held: Callable[[], Iterable[str]] = held_packages,
                        names: Callable[[], set[str]] = ppa_package_names) -> list[str]:
    """The PPA packages installed here (fully: "ii") whose PPA candidate is newer, and that nobody held; sorted."""

    found = []
    holds: set[str] | None = None
    for package in sorted(set(names()) - EXCLUDED):
        state, installed = status(package)
        if not state.startswith("ii") or not installed:
            continue
        offered = candidate(package)
        if not offered or offered == "(none)" or not newer(offered, installed):
            continue
        if holds is None:
            holds = set(held())
        if package in holds:
            log_info(f"{package} is held: not updated ({installed}, the PPA has {offered})")
            continue
        found.append(package)
    return found


def install_one_by_one(packages: list[str], install: Callable[[list[str]], bool]) -> list[str]:
    """After the combined install failed: each package alone; the ones that went in."""

    done = []
    for package in packages:
        try:
            if install([package]):
                done.append(package)
                continue
            log_error(f"CaramOS package not updated: apt-get could not install {package}")
        except Exception as exc:  # noqa: BLE001 - one package must not stop the others
            log_error(f"CaramOS package not updated: {package}: {exc}")
    return done


def update_installed_own_apps(install: Callable[[list[str]], bool] = install_without_removals,
                              find: Callable[[], list[str]] = upgradable_own_apps,
                              is_root: Callable[[], bool] = lambda: os.geteuid() == 0,
                              auto: Callable[[list[str]], set[str]] = auto_installed,
                              mark_auto: Callable[[list[str]], None] = mark_auto) -> list[str]:
    """Daily check: upgrade the installed PPA packages that have a newer version, in one apt-get install, then one by
    one if that fails; the packages it upgraded. Never fails the OTA run."""

    if not is_root():
        return []
    try:
        packages = find()
        if not packages:
            return []
        was_auto = sorted(set(auto(packages)) & set(packages))
        log_info(f"Updating CaramOS packages: {', '.join(packages)}")
        try:
            if install(packages):
                return packages
            if len(packages) == 1:
                log_error(f"CaramOS package not updated: apt-get could not install {packages[0]}")
                return []
            log_warn(f"apt-get could not install {', '.join(packages)} together: trying each alone")
            return install_one_by_one(packages, install)
        finally:
            if was_auto:
                try:
                    mark_auto(was_auto)
                except Exception as exc:  # noqa: BLE001 - the upgrade itself is done
                    log_error(f"Could not mark {', '.join(was_auto)} as automatically installed again: {exc}")
    except Exception as exc:  # noqa: BLE001 - this step must never stop the update of CaramOS itself
        log_error(f"CaramOS packages not updated: {exc}")
    return []
