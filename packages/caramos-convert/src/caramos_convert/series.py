"""What differs between the two Ubuntus below Linux Mint: a Mint 22 becomes CaramOS 1.7, a Mint 27 CaramOS 2.

support.sh alone says which computer may be converted; here stands what the others need to know once it may. Everything that
is not in this table is the same for both.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Series:
    """`mint`: the release that CaramOS's packages stand on. `name`: what the computer becomes. `share`: the sources of
    CaramOS and Lotus in this package, and the pins that apt needs with them (`*.pref`); the keys are in SHARE for both.
    `rebuilt`: see offer.py. `extras`: what the ISO of CaramOS has beside its packages' recommendations, where a source has
    it. `app_center`: ask caramos-ota for the App Center, which no source has (finish.py)."""

    mint: str
    name: str
    share: str
    rebuilt: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    extras: tuple[str, ...] = ()
    app_center: bool = False


SHARE = "usr/share/caramos-convert/apt"
_XFCE = ("xfce4-panel", "libxfce4panel-2.0-4", "xfdesktop4", "xfdesktop4-data")
NOBLE = Series("22.3", "CaramOS 1.7", SHARE, {"xfce": _XFCE}, app_center=True)
RESOLUTE = Series("27", "CaramOS 2", f"{SHARE}-resolute",
                  {"xfce": (*_XFCE, "xfce4-settings", "xfce4-helpers", "xfce4-taskmanager")},
                  ("language-pack-vi", "language-pack-gnome-vi", "hunspell-vi"), app_center=True)
# A computer with one of these gets CaramOS's packages at once. Every other one that support.sh lets in goes to NOBLE's first.
READY = (NOBLE.mint, RESOLUTE.mint)


def of(release: str) -> Series:
    """For the release of Linux Mint as support.sh says it. An empty one is a view that nobody has told anything yet."""
    return RESOLUTE if release.partition(".")[0] == RESOLUTE.mint else NOBLE
