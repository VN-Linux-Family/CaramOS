"""What the person is offered: which packages, what comes and goes, how much there is to download (design 4.6)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import series
from .view import Simulation, View

if TYPE_CHECKING:
    from .checks import Problem

# The release of Linux Mint that CaramOS 1.7 stands on. An older 22.x goes there first.
MINT = series.NOBLE.mint
# Vietnamese input methods other than Lotus, by the package of each.
INPUT_METHODS = {
    "ibus-bamboo": "Bamboo (IBus)",
    "ibus-unikey": "Unikey (IBus)",
    "fcitx5-unikey": "Unikey (Fcitx 5)",
    "fcitx5-bamboo": "Bamboo (Fcitx 5)",
    "fcitx-unikey": "Unikey (Fcitx)",
}


@dataclass(frozen=True)
class Offer:
    """`adds`, `removes`: names of packages. `skipped`: apps that CaramOS recommends and that cannot be installed here.
    `timeshift`: the state of Timeshift (`ready`, `off`, `missing`)."""

    edition: str
    release: str
    upgrade_first: bool
    download_bytes: int
    disk_bytes: int
    adds: tuple[str, ...]
    removes: tuple[str, ...]
    skipped: tuple[str, ...]
    input_methods: tuple[str, ...]
    problems: tuple[Problem, ...]
    timeshift: str


def packages(view: View, edition: str) -> tuple[list[str], list[str]]:
    """The packages to install by name, and the recommended ones that are left out because this computer cannot have them.

    The desktop package of the edition and what CaramOS's packages recommend, as the ISO build does it (design 4.7).
    apt's own recommends stay off: with them the packages below would bring theirs too."""
    names, skipped, _ = choose(view, edition)
    return names, skipped


def choose(view: View, edition: str) -> tuple[list[str], list[str], Simulation]:
    """What packages() says, and what apt would do with these names and with what is ahead of them (View.ahead), still
    without the sizes (View.with_sizes). On a real Mint every simulation takes seconds, so nobody has to ask for the same
    one again."""
    states = view.states()
    here = {name for name, (_, state) in states.items() if state == "installed"}
    held = {name for name, (want, _) in states.items() if want == "hold"}
    base = [f"caramos-desktop-{edition}"]
    if f"mint-meta-{edition}" not in here:
        base.append(f"mint-meta-{edition}")
    wanted, skipped = [], []
    for name in _recommended(view, edition, here):
        if name not in held:
            wanted.append(name)
        elif name not in here:
            # Naming a package goes over the person's hold. One that is installed and held is simply there already.
            skipped.append(name)
    ahead = view.ahead
    whole = view.simulate([*ahead, *base, *wanted], sizes=False)
    if not whole.error and set(whole.removals) <= set(view.allowed_removals):
        return [*base, *wanted], skipped, whole
    ground = view.simulate([*ahead, *base], sizes=False)
    if ground.error:
        return base, skipped, ground
    names, last = list(base), ground
    for name in wanted:
        tried = view.simulate([*ahead, *names, name], sizes=False)
        if tried.error or not set(tried.removals) <= {*ground.removals, *view.allowed_removals}:
            skipped.append(name)
        else:
            names.append(name)
            last = tried
    return names, skipped, last


def _recommended(view: View, edition: str, here: set[str]) -> list[str]:
    """What CaramOS's own packages recommend, each once. Of `a | b` the one that is here, else the first.

    And two kinds that no package of CaramOS asks for (series.py). `rebuilt`: packages of Ubuntu, there on every Mint of that
    edition, which our PPA has with cures: apt would leave the old ones in place. The ISO build names them too
    (scripts/packages.sh). `extras`: only those that a source has."""
    these = series.of(view.release)
    ours = [f"caramos-desktop-{edition}", "caramos-settings-common", f"caramos-settings-{edition}", "caramos-branding",
            "caramos-ota"]
    known = view.candidates(ours)
    found: dict[str, None] = {}
    for name in ours:
        for relation in known.get(name, {}).get("Recommends", "").split(","):
            choices = re.findall(r"(?:^|\|)\s*([a-z0-9][a-z0-9+.-]*)", relation)
            if choices:
                found[next((choice for choice in choices if choice in here), choices[0])] = None
    found |= dict.fromkeys(name for name in these.rebuilt.get(edition, ()) if name in here)
    if these.extras:
        there = view.candidates(list(these.extras))
        found |= dict.fromkeys(name for name in these.extras if name in there and name not in here)
    return [name for name in found if name not in ours]


def input_methods(states: dict[str, tuple[str, str]]) -> tuple[str, ...]:
    """The names of the other Vietnamese input methods that dpkg has installed."""
    return tuple(title for name, title in INPUT_METHODS.items() if states.get(name, ("", ""))[1] == "installed")
