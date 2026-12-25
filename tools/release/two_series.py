"""Which version of a CaramOS package goes to the computers of which Ubuntu series. The table of the series is
caramos_ota/series.py; packages/series.mk builds what this file asks for.

A PPA takes a version of a source once, whatever its series, and the computers of a series are offered only what is on
their suite. So:

- caramos-ota and caramos-desktop: CaramOS 1.x is for noble, 2.x for resolute, by the first number of the release. Both
  numbers stand in the changelog as they are.
- Every other package: the version in git is noble's. The build for resolute has the same content and `+26.04.1` at the
  end of its version, or a version of its own that the package's `series/resolute/` names.

README.md ("Two series") has the examples, tests/test_two_series.py asks dpkg about each. Standard library only.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import ppa


def of_changelog(text: str | None) -> ppa.Series:
    """The series that the newest entry names; the oldest when it is UNRELEASED or there is no debian/changelog."""

    match = re.match(r"\S+ \([^()\s]+\) (?P<name>[a-z]+);", text or "")
    return ppa.BY_UBUNTU.get(match["name"], ppa.OLDEST) if match else ppa.OLDEST


def of_folder(changelog: str | None, makefile: str | None) -> ppa.Series:
    """The series that a package is built for without a word: its changelog says it, or its Makefile where it has no
    debian/ in git."""

    return ppa._list_tool.own_series(makefile or "") if changelog is None else of_changelog(changelog)


def named(name: str) -> ppa.Series:
    if name not in ppa.BY_UBUNTU:
        raise ValueError(f"CaramOS is not built for {name!r}, only for {', '.join(ppa.BY_UBUNTU)}")
    return ppa.BY_UBUNTU[name]


def wrong_release(version: str, series: ppa.Series) -> str | None:
    """Why caramos-ota or caramos-desktop of this version does not go to the computers of `series`, or None."""

    theirs = ppa._list_tool.series_table.of_release(version)
    if theirs == series:
        return None
    return (f"{version} is not for {series.ubuntu}: CaramOS {series.caramos}.x is"
            + (f", and {theirs.caramos}.x is for {theirs.ubuntu}" if theirs else ""))


def shared_makefiles(top: Path, commit: str,
                     git: Callable[..., subprocess.CompletedProcess]) -> list[str]:
    """packages/*.mk at that commit: what the Makefiles of the packages read beside their own folder."""

    listing = git(top, "ls-tree", "--name-only", commit, "packages/")
    return [path for path in listing.stdout.splitlines() if path.endswith(".mk")]
