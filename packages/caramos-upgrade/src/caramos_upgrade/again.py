"""The packages whose scripts have to run once more after a power cut: caramos-convert's again.py, the one copy of it.

Here the list lies in the folder of the downloads, and the scripts run in the new release (steps.packages(), `inside`). On a
computer of the lab it was one line of settings of AppArmor, and no profile at all was in force any more. Not with
dpkg-reconfigure, which asks a package's questions anew: that of the languages took LANG out of the computer's settings, and a
Vietnamese computer came up in English.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from caramos_convert import again as _again
from caramos_convert.again import CALL, LIST, LOG, WINDOW  # noqa: F401  (the names that the tests and the cuts read)

from .view import UpgradeView


def note(view: UpgradeView) -> list[str]:
    """Those that were done shortly before the last line in dpkg's log, with those of an earlier cut. Before dpkg runs again."""
    return _again.note(view, own=())


def run(view: UpgradeView, inside: list[str], environment: Mapping[str, str], bar: Callable[[int], None]) -> None:
    """As dpkg itself runs them after a cut, in the system that `inside` enters. A script that says no is a line in the log, and
    so is one that could not run: neither ends the upgrade. The list goes only when what they wrote is on the disk."""
    _again.run(view, inside, environment, bar)
