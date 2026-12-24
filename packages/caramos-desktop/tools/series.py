#!/usr/bin/env python3
"""Which Ubuntu series this source is built for, and which of its files that build takes.

The changelog says the series: the distribution of its newest entry, `noble` or `resolute`. An entry that is UNRELEASED
says none; the one before it counts then. debian/rules and the tools ask nothing else, so a build gives the same package
on every machine. (The tests read the committed source, and install
packages that were built from a stamped copy of it: `make test` names the copy's series in $CARAMOS_SERIES.)

  python3 -I tools/series.py here      the series to test on this machine: its own, or the changelog's when CaramOS
                                       is not built for it

A file of the source is the one for every series, but for what lies in series/<codename>/. That folder has the shape of
the package folder (debian/<binary>.d/, payload/<binary>/, patches/<name>/). A file there is added to the build of that
series; at a path that the package folder has as well it takes that file's place. series/README.md says when to use it.

Standard library only: Launchpad builds this source without the rest of the repository. The table of all names that go
with a series (Mint's codename, the PPA's suite) is caramos-ota's: caramos_ota/series.py.
"""

from __future__ import annotations

import os
import platform
import re
import sys
from pathlib import Path

FOLDER = "series"
VARIABLE = "CARAMOS_SERIES"  # for the tests only
# Folders debian/*.d/ that belong to no binary package.
OTHER_FOLDERS = ("build.d", "copyright.d")
# The first line of a changelog: <package> (<version>) <distribution>; <key>=<value>
HEADER_RE = re.compile(r"^\S+ \([^()\s]+\) (?P<distribution>[A-Za-z0-9-]+); ", re.MULTILINE)
UNRELEASED = "UNRELEASED"  # what `dch -i` writes until the release


class SeriesError(ValueError):
    """The changelog names no series that this source is built for."""


def of_changelog(package_dir: Path) -> str:
    """The distribution of the newest entry of debian/changelog that has one, or what the tests say."""
    if os.environ.get(VARIABLE):
        return os.environ[VARIABLE]
    path = package_dir / "debian/changelog"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    names = [match["distribution"] for match in HEADER_RE.finditer(text)] if HEADER_RE.match(text) else []
    name = next((name for name in names if name != UNRELEASED), None)
    if name is None:
        raise SeriesError("debian/changelog:1: write <package> (<version>) <Ubuntu series>; urgency=medium")
    return name


def known(package_dir: Path) -> list[str]:
    """The series this source is built for: one folder each in series/."""
    folder = package_dir / FOLDER
    return sorted(path.name for path in folder.iterdir() if path.is_dir()) if folder.is_dir() else []


def here(package_dir: Path) -> str:
    """The series of this machine when the source is built for it, else the changelog's."""
    try:
        machine = platform.freedesktop_os_release()
    except OSError:
        machine = {}
    # Linux Mint and CaramOS have Ubuntu's name in the first, and their own in the second.
    names = (machine.get("UBUNTU_CODENAME", ""), machine.get("VERSION_CODENAME", ""))
    return next((name for name in names if name in known(package_dir)), None) or of_changelog(package_dir)


def own_folder(package_dir: Path, name: str | None = None) -> Path | None:
    """series/<codename>/ of the series being built, or of the one that a check names; None for a source that has no
    folder series/ (small sources of the tests)."""
    names = known(package_dir)
    if not names:
        return None
    name = name or of_changelog(package_dir)
    if name not in names:
        raise SeriesError(f"debian/changelog:1: {name} is no series of this source, which has {', '.join(names)}: "
                          f"name one of them, or add {FOLDER}/{name}/ ({FOLDER}/README.md)")
    return package_dir / FOLDER / name


def both(package_dir: Path, relative: str, name: str | None = None) -> list[Path]:
    """Where a file or folder of the source can lie in this build: outside series/, then in the folder of the series.
    Neither need be there."""
    own = own_folder(package_dir, name)
    return [package_dir / relative, *([own / relative] if own is not None else [])]


def source(package_dir: Path, relative: str) -> Path:
    """Where the build takes a file from: the one of its own series, else the one for every series."""
    found = [path for path in both(package_dir, relative) if os.path.lexists(path)]
    return found[-1] if found else package_dir / relative


def entries(package_dir: Path, folder: str, name: str | None = None) -> dict[str, Path]:
    """Name -> path of everything directly in a folder of the source, as this build sees it."""
    found: dict[str, Path] = {}
    for place in both(package_dir, folder, name):
        if place.is_dir():
            found |= {path.name: path for path in place.iterdir()}
    return found


def tree(package_dir: Path, folder: str) -> dict[str, Path]:
    """Path below a folder of the source -> the file, link or folder, as this build sees it, in the order of the paths."""
    found: dict[Path, Path] = {}
    for place in both(package_dir, folder):
        found |= {path.relative_to(place): path for path in place.rglob("*")}
    return {path.as_posix(): found[path] for path in sorted(found)}


def folders_of_no_package(package_dir: Path) -> list[str]:
    """A mistake for every folder, of all series, whose name is no binary package: nothing would read it, and nobody
    would notice."""
    control = (package_dir / "debian/control").read_text(encoding="utf-8")
    binaries = re.findall(r"^Package:\s*(\S+)", control, re.MULTILINE)
    allowed = {f"debian/{name}" for name in (*OTHER_FOLDERS, *(f"{binary}.d" for binary in binaries))}
    allowed |= {f"payload/{binary}" for binary in binaries}
    return [
        f"{path.relative_to(package_dir).as_posix()}/: this is no package of debian/control; the packages are"
        f" {', '.join(binaries)}"
        for layer in (package_dir, *(package_dir / FOLDER / name for name in known(package_dir)))
        for pattern in ("debian/*.d", "payload/*")
        for path in sorted(layer.glob(pattern))
        if path.is_dir() and path.relative_to(layer).as_posix() not in allowed
    ]


if __name__ == "__main__":
    if sys.argv[1:] != ["here"]:
        sys.exit("usage: series.py here")
    print(here(Path(__file__).resolve().parents[1]))
