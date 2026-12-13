"""Which desktop this CaramOS runs: the Cinnamon edition or the Xfce edition (the light one, for 2 GB computers).

Migrations that change only Cinnamon (its panel, applets, Start Menu, keyboard shortcuts, Backgrounds) say so in
their manifest ("desktops": ["cinnamon"]); the runner skips them elsewhere and records them as done, so the Xfce
edition's ISO build and updates never touch Cinnamon files it does not have. A migration without the field runs
on every edition.

A migration for some computers only says so with "if_installed" (Phòng máy's Veyon upgrades: ["libveyon-core"]):
where none of those packages is installed it is no update and the Update Center does not list it (applies_here).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

CINNAMON = "cinnamon"
XFCE = "xfce"
KNOWN = (CINNAMON, XFCE)
# The session binary of each desktop, as installed by Linux Mint's editions (also inside the ISO build's chroot).
MARKERS = ((CINNAMON, Path("/usr/bin/cinnamon")), (XFCE, Path("/usr/bin/xfce4-session")))


def current_desktop(root: Path = Path("/")) -> str:
    """"cinnamon", "xfce" or "other". CARAMOS_OTA_DESKTOP overrides it (tests, special builds)."""

    forced = os.environ.get("CARAMOS_OTA_DESKTOP", "").strip()
    if forced:
        return forced
    for name, marker in MARKERS:
        if (root / marker.relative_to("/")).exists():
            return name
    return "other"


def applies(desktops, desktop: str | None = None) -> bool:
    """Whether a migration for these desktops (empty: all) applies here.

    Only a desktop known to be another edition skips it: an unknown one ("other": a package build, a chroot without
    a session) keeps the behaviour from before desktops existed, so nothing changes for CaramOS Cinnamon.
    """

    if not desktops:
        return True
    desktop = current_desktop() if desktop is None else desktop
    return desktop not in KNOWN or desktop in desktops


def installed(package: str) -> bool:
    """Whether dpkg has this package installed ("ii"); False when it cannot tell."""

    try:
        result = subprocess.run(["dpkg-query", "-W", "-f=${db:Status-Abbrev}", package], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and result.stdout.startswith("ii")


def applies_here(migration, desktop: str | None = None) -> bool:
    """Whether a pending migration changes something on this computer, so that it is an update here and the Update
    Center lists it: it is for this desktop (applies), and one of the packages in its "if_installed" is installed.

    Before 1.5.4.8 every computer listed Phòng máy's Veyon upgrades ("Veyon 4.11.7 (khoảng 2 MB)"), though only the
    lab computers that have Veyon change; on the Xfce edition that was all the 1.5.4.8 update had to show.
    """

    if not applies(migration.desktops, desktop):
        return False
    packages = getattr(migration, "if_installed", ())
    return not packages or any(installed(package) for package in packages)
