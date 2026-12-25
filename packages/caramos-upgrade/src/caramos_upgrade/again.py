"""The packages whose scripts have to run once more after a power cut.

dpkg waits until its own files are on the disk; the scripts of packages do not. What they wrote in the last half minute before
the cut can end in zeros, or be empty, while dpkg says that the package is installed. On a computer of the lab it was one line of
settings of AppArmor, and no profile at all was in force any more.
"""

from __future__ import annotations

import contextlib
import logging
import re
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path

from caramos_convert import locks
from caramos_convert.journal import replace_file

from .view import UpgradeView

log = logging.getLogger(__name__)

LOG, ADMIN = Path("var/log/dpkg.log"), Path("var/lib/dpkg")
# In the folder of the downloads: a second cut must not make anybody forget what the first one has hit.
LIST = "scripts-again"
# The kernel writes a file after 30 seconds, and the file system can take some more.
WINDOW = timedelta(seconds=60)
# The shell takes a script without a first line for one of its own, as dpkg does (libxapp1 has one), and one that cannot run is
# an answer for the log. Without a shell, either would end the whole upgrade.
CALL = ("sh", "-c", 'exec "$0" "$@"')
LINE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) status ([a-z-]+) (\S+) \S+")


def note(view: UpgradeView) -> list[str]:
    """Those that were done shortly before the last line in dpkg's log, with those of an earlier cut. Before dpkg runs again."""
    states, last, end = view.states(), {}, None
    with contextlib.suppress(OSError):
        with open(view.root / LOG, encoding="utf-8", errors="replace") as lines:
            for found in filter(None, map(LINE.match, lines)):
                end = datetime.fromisoformat(found[1])
                last[_name(found[3], states)] = (end, found[2])
    if end is None:
        return _noted(view)
    since = end - WINDOW
    # The log is no better off than those files: where it breaks off, a package is there and its last line says "unpacked".
    fresh = {name for name, (when, state) in last.items()
             if states.get(name, ("", ""))[1] == "installed" and (when >= since if state == "installed" else state != "config-files")}
    names = sorted(fresh | set(_noted(view)))
    replace_file(view.work / LIST, "".join(f"{name}\n" for name in names), None)
    return names


def run(view: UpgradeView, inside: list[str], environment: Mapping[str, str], bar: Callable[[int], None]) -> None:
    """As dpkg itself runs them after a cut. Not with dpkg-reconfigure, which asks a package's questions anew: that of the
    languages took LANG out of the computer's settings, and a Vietnamese computer came up in English. The package is whole
    for dpkg, and stays so when its script says no: that is a line in the log."""
    states, there, scripts = view.states(), view._query("${Architecture} ${Version}"), []
    for name in _noted(view):
        if states.get(name, ("", ""))[1] == "installed" and (script := _script(view.root, name, there[name][0])):
            scripts.append((name, script, *there[name]))
    if scripts:
        log.warning("configured shortly before the cut, so once more: %s", ", ".join(name for name, *_ in scripts))
    for number, (name, script, architecture, version) in enumerate(scripts):
        told = {"DPKG_MAINTSCRIPT_PACKAGE": name.partition(":")[0], "DPKG_MAINTSCRIPT_ARCH": architecture,
                "DPKG_MAINTSCRIPT_NAME": "postinst", "DPKG_MAINTSCRIPT_PACKAGE_REFCOUNT": "1", "DPKG_ADMINDIR": f"/{ADMIN}", "DPKG_ROOT": ""}
        locks.run([*inside, *CALL, script, "configure", version], {**environment, **told}, together=True)
        bar(100 * (number + 1) // len(scripts))
    if scripts:
        # What the scripts have asked other packages to do.
        locks.dpkg(view.root, ["--triggers-only", "--pending"])
    (view.work / LIST).unlink(missing_ok=True)


def _noted(view: UpgradeView) -> list[str]:
    try:
        return (view.work / LIST).read_text(encoding="utf-8").split()
    except OSError:
        return []


def _name(name: str, states: Mapping[str, object]) -> str:
    """dpkg's log has the architecture with every name, and apt only with those of another one."""
    return name if name in states else name.partition(":")[0]


def _script(root: Path, name: str, architecture: str) -> str:
    """Where it is on the computer. Of a package that can be there for two architectures, the file has one in its name."""
    package = name.partition(":")[0]
    found = (f"/{ADMIN}/info/{file}.postinst" for file in (f"{package}:{architecture}", package))
    return next((script for script in found if (root / script[1:]).exists()), "")
