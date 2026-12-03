"""CaramOS's own apps on the PPA update with CaramOS (owner, 2026-12-03: "tôi muốn nó tự cập nhật luôn").

At each check caramos-ota updates itself and the App Center (app_center.py). The other apps CaramOS writes are on the
same PPA: CaramOS Doanh nghiệp, Ký số and the Xfce taskbar plugin. Before, only the system's Update Manager offered
their new versions, and most people never open it. Now the check upgrades those that are installed when the PPA has a
newer version, in the same step.

It never installs an app that is not there. It leaves alone an app someone held with `apt-mark hold`, or one dpkg has
not finished installing. A failure is logged and never fails the check.
"""

from __future__ import annotations

import os
from collections.abc import Callable

from .apt import candidate_version, install_packages, package_status, run_command
from .logging_utils import log_error, log_info

# Packages CaramOS writes and publishes on its PPA, apart from caramos-ota (the self-update) and the App Center (from
# its GitHub Release). Third-party packages rebuilt for CaramOS (Veyon, Lotus, fastfetch...) stay with the migrations
# that need them.
OWN_APPS = ("caramos-business", "caramos-ky-so", "xfce4-caramos-plugin")


def version_gt(left: str, right: str) -> bool:
    return run_command(["dpkg", "--compare-versions", left, "gt", right], allow_fail=True).returncode == 0


def held_packages() -> set[str]:
    result = run_command(["apt-mark", "showhold"], capture=True, allow_fail=True)
    return set((result.stdout or "").split())


def upgradable_own_apps(status: Callable[[str], tuple[str, str]] = package_status,
                        candidate: Callable[[str], str] = candidate_version,
                        newer: Callable[[str, str], bool] = version_gt,
                        held: Callable[[], set[str]] = held_packages) -> list[str]:
    """The own apps installed here (fully: "ii") for which APT has a newer version, and that nobody held."""

    found = []
    holds: set[str] | None = None
    for package in OWN_APPS:
        state, installed = status(package)
        if not state.startswith("ii") or not installed:
            continue
        offered = candidate(package)
        if not offered or offered == "(none)" or not newer(offered, installed):
            continue
        if holds is None:
            holds = held()
        if package in holds:
            log_info(f"{package} is held: not updated ({installed}, the PPA has {offered})")
            continue
        found.append(package)
    return found


def update_installed_own_apps(install: Callable[[list[str]], bool] = install_packages,
                              find: Callable[[], list[str]] = upgradable_own_apps,
                              is_root: Callable[[], bool] = lambda: os.geteuid() == 0) -> list[str]:
    """Daily check: upgrade the installed own apps that have a newer version; the packages it upgraded. Never fails
    the OTA run."""

    if not is_root():
        return []
    try:
        packages = find()
        if not packages:
            return []
        log_info(f"Updating CaramOS apps: {', '.join(packages)}")
        if install(packages):
            return packages
        log_error(f"CaramOS apps not updated: apt-get could not install {', '.join(packages)}")
    except Exception as exc:  # noqa: BLE001 - this step must never stop the update of CaramOS itself
        log_error(f"CaramOS apps not updated: {exc}")
    return []
