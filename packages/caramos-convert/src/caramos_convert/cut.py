"""The named points at which a test cuts the power (TC-MS-22): one before every write of this package's own Python code.

What dpkg and the packages write has its own points, in the tests of caramos-desktop. Here a point does nothing, except
when $CARAMOS_CONVERT_CUT has its name and the computer is a folder of a test: then the process kills itself. `name:2` is
the second time that this process comes to the point `name`.
"""

from __future__ import annotations

import collections
import os
import signal
from pathlib import Path

VARIABLE = "CARAMOS_CONVERT_CUT"
POINTS = (
    "rehearsal", "journal", "source-moved", "accounts", "before-apt", "after-apt", "before-repair", "before-removal",
    "before-reinstall", "marked-manual", "put-back", "before-upgrade", "after-upgrade", "after-removals",
    "stage-caramos", "flag", "way-back", "converted-mark", "journal-removed", "before-purge", "before-result",
    "before-restart",
)
# How often this process came to each.
passed: collections.Counter[str] = collections.Counter()


def point(name: str, root: Path) -> None:
    """Right before a write below `root`, or a command that writes there."""
    if name not in POINTS:
        raise ValueError(f"{name!r} is no point of cut.POINTS")
    passed[name] += 1
    wanted, _, number = os.environ.get(VARIABLE, "").partition(":")
    if name == wanted and passed[name] == int(number or 1) and not os.path.samefile(root, "/"):
        os.kill(os.getpid(), signal.SIGKILL)


def start_counting() -> None:
    """For a test whose process is a fork of one that came to points already."""
    passed.clear()
