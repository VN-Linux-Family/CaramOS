"""The files of the last 1.x ISO (CaramOS 1.6.0) that the migrations' tests read.

Migrations keep running on computers installed from a 1.x ISO after 1.7.0, so a test of a migration still means "the
migration ends where the last 1.x ISO started". Since 1.7.0 the ISO is built from packages and the overlay of the
repository (config/includes.chroot, config/includes.chroot.xfce, config/packages*.txt) is gone; the tests read this
copy instead. It is never built into anything.

COMMON holds what config/includes.chroot held (both editions), XFCE what config/includes.chroot.xfce held, under the
same relative paths. A merge of `main` that changes one of these files in the old overlay changes the copy too
(docs/caramos-1.7-packages/README.md, merge list).
"""

from __future__ import annotations

from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "iso-1x"
COMMON = DATA / "common"
XFCE = DATA / "xfce"

# config/packages.txt (both editions) and config/packages-xfce.txt (Xfce adds to it) of CaramOS 1.6.0, comments left out.
_PACKAGES_TXT = ("flameshot", "copyq", "ddcutil", "fonts-crosextra-carlito", "pst-utils")
_PACKAGES_XFCE_TXT = ("nemo", "nemo-fileroller", "cinnamon-l10n", "xcape")


def packages(edition: str) -> list[str]:
    """The packages the 1.x ISO of `edition` ("cinnamon" or "xfce") installed by name on top of Linux Mint."""
    if edition == "cinnamon":
        return list(_PACKAGES_TXT)
    if edition == "xfce":
        return list(_PACKAGES_TXT + _PACKAGES_XFCE_TXT)
    raise ValueError(f"no such edition: {edition}")
