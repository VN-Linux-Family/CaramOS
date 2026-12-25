"""The packages whose scripts have to run once more after a power cut.

dpkg waits until its own files are on the disk; the scripts of packages do not. What they wrote in the last half minute before
the cut can end in zeros, or be empty, while dpkg says that the package is installed: one line of settings of AppArmor was
enough, and no profile at all was in force any more.

The one copy for both programs: caramos-convert runs the scripts on the computer itself, caramos-upgrade (its again.py) in the
new release, through `inside`.
"""

from __future__ import annotations

import contextlib
import logging
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path

from . import locks
from .journal import replace_file
from .view import View, ViewError, package_environment

log = logging.getLogger("caramos_convert")

LOG, ADMIN = Path("var/log/dpkg.log"), Path("var/lib/dpkg")
# In the private cache, which goes at the end: a second cut must not make anybody forget what the first one has hit.
LIST = "scripts-again"
# The kernel writes a file after 30 seconds, and the file system can take some more.
WINDOW = timedelta(seconds=60)
# The shell takes a script without a first line for one of its own, as dpkg does, and one that cannot run is an answer for the
# log. Without a shell, either would end the whole stage.
CALL = ("sh", "-c", 'exec "$0" "$@"')
# A script that never ends would hold the start of the computer for ever: after this long it and what it started are ended,
# and that is a line in the log like a script that says no. A kernel's script that builds a driver for it takes some minutes,
# and more than a quarter of an hour on an old computer with a hard disk: ended there, the computer would miss its driver.
SECONDS = 45 * 60
LIMIT = ("timeout", "-k", "30", str(SECONDS))
LINE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) status ([a-z-]+) (\S+) \S+")


def note(view: View, own: Collection[str] = ("caramos-convert",)) -> list[str]:
    """Write down those that were done shortly before the last line in dpkg's log, with those of an earlier cut. At a start of
    the computer, before dpkg runs again. Nothing here may keep the start from its work. `own`: the program's own package,
    whose script starts it."""
    try:
        states = view.states()
        names = sorted((_done_last(view.root, states) | set(_noted(view))) - set(own))
        if names:
            replace_file(view.work / LIST, "".join(f"{name}\n" for name in names), None)
        return names
    except (OSError, ViewError) as error:
        log.warning("which scripts have to run once more is not known: %s", error)
        return []


def run(view: View, inside: Sequence[str] = (), environment: Mapping[str, str] | None = None,
        bar: Callable[[int], None] = lambda _percent: None) -> None:
    """Once the packages are whole. As dpkg itself runs the scripts after a cut, and not with dpkg-reconfigure, which asks a
    package's questions anew: that of the languages would take LANG out of the computer's settings. The package is whole for
    dpkg, and stays so when its script says no or does not end within SECONDS: that is a line in the log. `inside`: the
    command that runs a script in the system of view.root (chroot), which then sees its own paths; `environment` instead of
    the one of the computer; `bar` gets the percent of the scripts done. The list goes only when what they wrote is on the
    disk."""
    noted = _noted(view)
    if not noted:
        return
    try:
        states, there = view.states(), view._query("${Architecture} ${Version}")
        scripts = [(name, script, *there[name]) for name in noted
                   if states.get(name, ("", ""))[1] == "installed"
                   and (script := _script(view.root, name, there[name][0], bool(inside)))]
        if scripts:
            log.warning("configured shortly before the cut, so once more: %s", ", ".join(name for name, *_ in scripts))
            with locks.frontend(view.root, 600):
                for number, (name, script, architecture, version) in enumerate(scripts):
                    locks.run([*LIMIT, *inside, *CALL, script, "configure", version],
                              _environment(view.root, name, architecture, environment, bool(inside)), together=True)
                    bar(100 * (number + 1) // len(scripts))
            # What the scripts have asked other packages to do.
            locks.dpkg(view.root, ["--triggers-only", "--pending"])
            # Now they are on the disk, whatever comes.
            view.sync()
        (view.work / LIST).unlink(missing_ok=True)
    except (OSError, ViewError) as error:
        log.warning("not every script ran once more: %s", error)


def _done_last(root: Path, states: Mapping[str, tuple[str, str]]) -> set[str]:
    last: dict[str, tuple[datetime, str]] = {}
    end = None
    with contextlib.suppress(FileNotFoundError), open(root / LOG, encoding="utf-8", errors="replace") as lines:
        for found in filter(None, map(LINE.match, lines)):
            try:
                end = datetime.fromisoformat(found[1])
            except ValueError:
                continue
            # dpkg's log has the architecture with every name, and apt only with those of another one.
            name = found[3] if found[3] in states else found[3].partition(":")[0]
            last[name] = (end, found[2])
    if end is None:
        return set()
    # The log is no better off than those files: where it breaks off, a package is there and its last line says "unpacked".
    return {name for name, (when, state) in last.items() if states.get(name, ("", ""))[1] == "installed"
            and (when >= end - WINDOW if state == "installed" else state != "config-files")}


def _noted(view: View) -> list[str]:
    try:
        return (view.work / LIST).read_text(encoding="utf-8").split()
    except (OSError, UnicodeDecodeError):
        return []


def _script(root: Path, name: str, architecture: str, inside: bool = False) -> str:
    """Where it is, as the script is run (`inside`: in the system of root). Of a package that can be there for two
    architectures, the file has one in its name."""
    package = name.partition(":")[0]
    for file in (f"{package}:{architecture}", package):
        if (root / ADMIN / "info" / f"{file}.postinst").exists():
            return f"/{ADMIN}/info/{file}.postinst" if inside else str(root / ADMIN / "info" / f"{file}.postinst")
    return ""


def _environment(root: Path, name: str, architecture: str, environment: Mapping[str, str] | None = None,
                 inside: bool = False) -> dict[str, str]:
    base = dict(environment) if environment is not None else {**package_environment(root), **locks.UNATTENDED}
    return {**base, "DPKG_FRONTEND_LOCKED": "1",
            "DPKG_MAINTSCRIPT_PACKAGE": name.partition(":")[0], "DPKG_MAINTSCRIPT_ARCH": architecture, "DPKG_MAINTSCRIPT_NAME": "postinst",
            "DPKG_MAINTSCRIPT_PACKAGE_REFCOUNT": "1", "DPKG_ADMINDIR": f"/{ADMIN}" if inside else str(root / ADMIN),
            "DPKG_ROOT": "" if inside or root == Path("/") else str(root)}
