"""The version of every PPA package that belongs to this release of caramos-ota (design 4.1.3).

The version script writes `ppa_packages.json` (tools/ppa-packages.py) into each release's caramos-ota. The OTA path
upgrades a PPA package only up to the version listed here, after caramos-ota has updated itself, so a machine outside
the rollout keeps its caramos-ota and with it the old versions of the packages.

Nothing that cli.py loads when it starts may import this module at module level (a broken list must never stop the
self-update that brings its fix). Standard library only, so the tool that writes the list can load it by path.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

LIST_FILE = Path(__file__).with_name("ppa_packages.json")
SCHEMA = 1

# Debian policy: package names are lowercase letters, digits and + - . and start with a letter or digit. A version has
# an optional epoch, an upstream part that starts with a digit and an optional revision; a test build has `~test`.
PACKAGE_NAME = re.compile(r"^[a-z0-9][a-z0-9+.-]+$")
# A colon is only allowed after a numeric epoch, and a revision (after the last hyphen) is never empty.
PACKAGE_VERSION = re.compile(r"^(?:[0-9]+:[0-9][A-Za-z0-9.+~:-]*|[0-9][A-Za-z0-9.+~-]*)(?<!-)$")
TEST_BUILD = "~test"
# The CaramOS number the list was written for: what tools/prepare-release.py takes (its VERSION_RE; a test keeps the
# two the same). caramos-ota's tests compare it with the package's own number, so an old list cannot be built into a
# new release (review R2).
RELEASE = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){1,3}")

NEVER_LISTED = frozenset({"caramos-ota", "caramos-app-center"})
KEYS = frozenset({"schema", "release", "with_this_release", "packages", "may_remove"})


class ReleasePackagesError(ValueError):
    """The list is unreadable or has a wrong form."""


@dataclass(frozen=True)
class ReleasePackages:
    with_this_release: frozenset[str]
    versions: Mapping[str, str]
    may_remove: Mapping[str, str]
    release: str


def valid_name(name: object) -> bool:
    return isinstance(name, str) and len(name) <= 200 and PACKAGE_NAME.fullmatch(name) is not None


def valid_version(version: object) -> bool:
    return isinstance(version, str) and len(version) <= 200 and PACKAGE_VERSION.fullmatch(version) is not None


def never_removable(name: str) -> bool:
    return name == "caramos-ota" or name.startswith(("caramos-desktop-", "mint-meta-"))


def parse(data: object) -> ReleasePackages:
    """Check the parsed JSON and build the list; raise ReleasePackagesError for anything out of form."""

    if not isinstance(data, dict):
        raise ReleasePackagesError("the list is not an object")
    if set(data) != KEYS:
        raise ReleasePackagesError(f"the list has the keys {sorted(data)}, expected {sorted(KEYS)}")
    schema = data["schema"]
    if type(schema) is not int or schema != SCHEMA:
        raise ReleasePackagesError(f"unknown schema {schema!r}")
    release = data["release"]
    if not isinstance(release, str) or not RELEASE.fullmatch(release):
        raise ReleasePackagesError(f"release {release!r} is not a CaramOS release number")

    desktop = data["with_this_release"]
    if not isinstance(desktop, list) or not all(valid_name(name) for name in desktop):
        raise ReleasePackagesError("with_this_release is not a list of package names")
    if len(set(desktop)) != len(desktop):
        raise ReleasePackagesError("with_this_release names a package twice")

    packages = data["packages"]
    if not isinstance(packages, dict):
        raise ReleasePackagesError("packages is not an object")
    for name, version in packages.items():
        if not valid_name(name):
            raise ReleasePackagesError(f"invalid package name {name!r}")
        if not valid_version(version):
            raise ReleasePackagesError(f"invalid version {version!r} of {name}")
        if TEST_BUILD in version:
            raise ReleasePackagesError(f"{name} {version} is a test build")
        if name in NEVER_LISTED:
            raise ReleasePackagesError(f"{name} never belongs in the list")
        if name in desktop:
            raise ReleasePackagesError(f"{name} is listed twice (with this release and alone)")

    may_remove = data["may_remove"]
    if not isinstance(may_remove, dict):
        raise ReleasePackagesError("may_remove is not an object")
    for name, needed_by in may_remove.items():
        if not valid_name(name):
            raise ReleasePackagesError(f"invalid package name {name!r} in may_remove")
        if never_removable(name):
            raise ReleasePackagesError(f"{name} may never be removed")
        if not isinstance(needed_by, str) or (needed_by not in packages and needed_by not in desktop):
            raise ReleasePackagesError(f"may_remove: {needed_by!r}, needed for {name}, is not listed")

    return ReleasePackages(frozenset(desktop), MappingProxyType(dict(packages)), MappingProxyType(dict(may_remove)),
                           release)


def load(path: Path | None = None) -> ReleasePackages:
    """Read the list; `path` defaults to LIST_FILE, read when called."""

    path = LIST_FILE if path is None else path
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        raise ReleasePackagesError(f"cannot read {path}: {error}") from error
    return parse(data)


def listed(packages: ReleasePackages, name: str, engine: str) -> str | None:
    """The limit up to which this release lets `name` go up, or None when the list does not name it. Something to
    compare a version with, never a version to install.

    `engine` is the installed version of the caramos-ota package. The packages of caramos-desktop follow its release
    number, not its Debian revision: Launchpad may need caramos-desktop built again (1.7.0-0caramos2) while caramos-ota
    stays at 1.7.0-0caramos1. Their limit is that number and a "+": above every build of the release, below 1.7.0.1 and
    its test builds. A single package goes up to the version that the list has for it.
    """

    if name in packages.with_this_release:
        release = engine.rpartition("-")[0] or engine
        return f"{release}+" if release else None
    return packages.versions.get(name)
