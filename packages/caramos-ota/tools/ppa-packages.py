#!/usr/bin/env python3
"""Write or check caramos_ota/ppa_packages.json, the version of every PPA package that belongs to a release.

    ppa-packages.py --write | --check --release X [--packages-file FILE] [--set NAME=VERSION ...]

`--release X` is the CaramOS number the list is written for (as prepare-release.py takes it); the list names it, so an
old list cannot be built into a new release (review R2). prepare-release.py writes the list with the other files of a
release, and `make check-release` runs `--check`.

The number says the Ubuntu series too (caramos_ota/series.py): 1.x is noble, 2.x resolute. A package that goes to both
has a version of its own for each: its Makefile says it (`make print-version SERIES=resolute`, packages/series.mk).

Reads the `Packages.gz` of ppa:vietnamlinuxfamily/caram-os (that series, amd64; one anonymous GET, no redirect
followed), or FILE (plain or gzip) for tests. The index is untrusted data: names and versions are checked before they
are used.

- Of each name it keeps the newest version. A version with `~test` is a test build and never belongs in a release's
  list: it is skipped (and said on stderr), so a name that has only test builds is left out of the list.
- It leaves out caramos-ota, caramos-app-center and the packages of caramos-desktop (the list's `with_this_release`).
- The repository wins over the index: every package folder whose changelog is released gives its binaries the version
  of that changelog (`repository_versions`), also a package that is not on the PPA yet. A repository version below
  the index's stops (exit 1): somebody uploaded something that is not in git.
- An `UNRELEASED` changelog of a source that the PPA has stops too (exit 1, `unreleased`): a change that was made
  would silently stay behind. Between two releases a change keeps its entry `UNRELEASED`; the one who prepares the
  release gives it its number (packages/README.md). A source that the PPA never had is only said and left out.
- `--set NAME=VERSION` wins over both: for a package that is not Published yet.
- `may_remove` is read from the existing list and kept as it is. It is written by hand: old package → the listed
  package whose upgrade needs it gone. That has to be a package the computers already have, never a new dependency
  that replaces the old one: the removal would never be allowed, and the upgrade would wait for good.
- `--write` writes the list (sorted keys). `--check` writes nothing and exits 1 with one line per difference.

Exit status: 0 = done / no difference, 1 = `--check` found differences, or the repository stops the list (both modes;
nothing is written), 2 = no usable index, bad argument, changelog or list.
Run with `python3 -I`; standard library only.
"""

from __future__ import annotations

import argparse
import gzip
import importlib.util
import http.client
import json
import os
import re
import subprocess
import sys
import urllib.error
import tempfile
import urllib.request
import zlib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NamedTuple

PACKAGE_DIR = Path(__file__).resolve().parents[1] / "usr/lib/python3/dist-packages/caramos_ota"
LIST_FILE = PACKAGE_DIR / "ppa_packages.json"
TOP = Path(__file__).resolve().parents[3]  # the repository
URL = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu/dists/{suite}/main/binary-amd64/Packages.gz"
USER_AGENT = "ppa-packages/1"
TIMEOUT = 60
MAX_BYTES = 64 * 1024 * 1024  # of the index, packed and unpacked
ARCHITECTURES = ("amd64", "all")

# The binaries of packages/caramos-desktop/debian/control (tools/qa/tests/test_ppa_package_list.py compares them).
WITH_THIS_RELEASE = [
    "caramos-branding",
    "caramos-desktop-cinnamon",
    "caramos-desktop-xfce",
    "caramos-settings-cinnamon",
    "caramos-settings-common",
    "caramos-settings-xfce",
]

# The binaries of the packages that have no debian/ in git (Ubuntu's, Debian's or Lotus's source, made into a source package by
# `make source`), as their .dsc names them, the same for noble and resolute. An index that has the source is asked first;
# this is for where there is none: a series before its first upload, and a test build, which is stamped without a network.
BINARIES = {
    "fcitx5": ("fcitx5", "fcitx5-data", "fcitx5-frontend-all", "fcitx5-modules", "fcitx5-modules-dev",
               "libfcitx5config-dev", "libfcitx5config6", "libfcitx5core-dev", "libfcitx5core7", "libfcitx5utils-dev",
               "libfcitx5utils2"),
    "fcitx5-lotus": ("fcitx5-lotus",),
    "opensc": ("opensc", "opensc-pkcs11"),
    # Debian's sources, for resolute alone.
    "broadcom-sta": ("broadcom-sta-common", "broadcom-sta-dkms", "broadcom-sta-source"),
    "evdi": ("evdi-dkms", "libevdi-dev", "libevdi0-dev", "libevdi1"),
}

# Never in a list, never on the PPA: phase 3 gives this package to people as a file (no chain, no `make upload`).
NOT_ON_THE_PPA = {"caramos-convert"}
# On the PPA, never in a list: caramos-upgrade is installed only by a click on the invitation to the next CaramOS, which
# takes the PPA's newest (caramos_ota.upgrade_offer.get_program), and no update brings it or moves it on.
ONLY_BY_A_CLICK = {"caramos-upgrade"}
# Source -> why it goes to no PPA yet: what waits for a word of the project's owner. It is in no list and in no chain, and
# upload.py refuses it. When the word is there, delete the line: the package is then like every other.
WAITING = {
    "broadcom-sta": "Broadcom's licence has a clause about indemnity, and the owner has not said yes to it",
}
# Packages of ours in an image that no PPA has: name -> where computers get them.
ELSEWHERE = {"caramos-app-center": "GitHub Release of its own repository (packages/caramos-app-center, a submodule)"}
# Package folders that are released in their own way: caramos-ota is the list's own package, caramos-desktop follows
# caramos-ota (with_this_release). Submodules (.gitmodules; App Center) have their own releases.
OWN_RELEASE = {"caramos-ota", "caramos-desktop"}
PRINT_VERSION_TIMEOUT = 60


def _load(name: str):
    # No __pycache__ in the package folder: dh_install would ship it in the .deb, and `python3 -I` ignores
    # PYTHONDONTWRITEBYTECODE.
    spec = importlib.util.spec_from_file_location(f"caramos_ota_{name}", PACKAGE_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses looks the module up here
    writes, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = writes
    return module


rp = _load("release_packages")
series_table = _load("series")
Series = series_table.Series
# The series that the changelogs in git name, also those of packages that go to a newer one as well.
OLDEST: Series = series_table.ALL[0]


class ToolError(Exception):
    """The index, an argument, a changelog or the list cannot be used."""


class NoSuite(ToolError):
    """The PPA has no index for that series, or an empty one: Launchpad makes it with the first package sent for it."""


class Stop(Exception):
    """The repository and the index disagree: no list may be written (exit 1)."""


def say(message: str) -> None:
    print(f"ppa-packages: {message}", file=sys.stderr)


# ---- Debian version order (policy 5.6.12) --------------------------------------------------------------------

def _order(char: str) -> int:
    if char == "~":
        return -1
    if char.isalpha():
        return ord(char)
    return ord(char) + 256


def _compare_part(left: str, right: str) -> int:
    while left or right:
        left_text = re.match(r"[^0-9]*", left).group()
        right_text = re.match(r"[^0-9]*", right).group()
        left, right = left[len(left_text):], right[len(right_text):]
        width = max(len(left_text), len(right_text))
        for index in range(width):
            a = _order(left_text[index]) if index < len(left_text) else 0
            b = _order(right_text[index]) if index < len(right_text) else 0
            if a != b:
                return -1 if a < b else 1
        left_num = re.match(r"[0-9]*", left).group()
        right_num = re.match(r"[0-9]*", right).group()
        left, right = left[len(left_num):], right[len(right_num):]
        a, b = int(left_num or 0), int(right_num or 0)
        if a != b:
            return -1 if a < b else 1
    return 0


def _split(version: str) -> tuple[int, str, str]:
    epoch = 0
    if ":" in version:
        head, version = version.split(":", 1)
        epoch = int(head)
    revision = ""
    if "-" in version:
        version, revision = version.rsplit("-", 1)
    return epoch, version, revision


def compare_versions(left: str, right: str) -> int:
    """-1, 0 or 1, as `dpkg --compare-versions` orders them."""

    (e1, u1, r1), (e2, u2, r2) = _split(left), _split(right)
    if e1 != e2:
        return -1 if e1 < e2 else 1
    return _compare_part(u1, u2) or _compare_part(r1, r2)


# ---- The index -----------------------------------------------------------------------------------------------

def unpack(raw: bytes) -> bytes:
    """The index as text bytes. A gzip stream must end properly (a cut download would drop packages silently)."""

    if raw[:2] != b"\x1f\x8b":
        if raw and not raw.endswith(b"\n"):
            raise ToolError("the index does not end with a newline (cut short?)")
        return raw
    decompressor = zlib.decompressobj(31)
    try:
        unpacked = decompressor.decompress(raw, MAX_BYTES + 1)
    except zlib.error as error:
        raise ToolError(f"the index is not valid gzip: {error}") from error
    if len(unpacked) > MAX_BYTES:
        raise ToolError("the index unpacks to more than the size limit")
    if not decompressor.eof:
        raise ToolError("the index is cut short (the gzip stream does not end)")
    if decompressor.unused_data or decompressor.unconsumed_tail:
        raise ToolError("the index has data after the end of its gzip stream")
    if unpacked and not unpacked.endswith(b"\n"):
        raise ToolError("the index does not end with a newline (cut short?)")
    return unpacked


def fetch(url: str) -> bytes:
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args: object, **kwargs: object) -> None:
            return None

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/gzip"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        with error:
            raise (NoSuite if error.code == 404 else ToolError)(f"cannot read {url}: {error}") from error
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
        raise ToolError(f"cannot read {url}: {error}") from error
    if len(raw) > MAX_BYTES:
        raise ToolError(f"{url} is larger than the size limit")
    return raw


def index_url(release: str) -> str:
    return URL.format(suite=release_series(release).ppa_suite)


class Index(NamedTuple):
    versions: dict[str, str]  # binary -> newest version that is not a test build
    sources: dict[str, str]   # binary -> its source, of every amd64 and all stanza


def parse_index(raw: bytes) -> Index:
    """Name -> newest non-test version of amd64 and all binaries, and name -> source. Skips are said on stderr."""

    try:
        text = unpack(raw).decode("utf-8")
    except UnicodeDecodeError as error:
        raise ToolError(f"the index is not text: {error}") from error
    newest: dict[str, str] = {}
    sources: dict[str, str] = {}
    only_tests: set[str] = set()
    seen = 0
    for block in re.split(r"\n\s*\n", text):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            if line[:1] in (" ", "\t") or ":" not in line:
                continue
            key, value = line.split(":", 1)
            fields.setdefault(key.strip(), value.strip())
        if not fields:
            continue
        name, version = fields.get("Package"), fields.get("Version")
        if not rp.valid_name(name) or not rp.valid_version(version):
            raise ToolError(f"the index has a stanza with the package {name!r} and the version {version!r}")
        if fields.get("Architecture") not in ARCHITECTURES:
            continue
        seen += 1
        source = fields.get("Source", name).split(" ", 1)[0]  # "Source: veyon (4.11.7-0caramos1)" when they differ
        if not rp.valid_name(source):
            raise ToolError(f"the index names the source {source!r} for {name}")
        sources[name] = source
        if rp.TEST_BUILD in version:
            only_tests.add(name)
            continue
        if name not in newest or compare_versions(version, newest[name]) > 0:
            newest[name] = version
    if not seen:
        raise NoSuite("the index holds no amd64 or all package")
    for name in sorted(only_tests - set(WITH_THIS_RELEASE) - rp.NEVER_LISTED):  # those are never listed anyway
        say(f"skipped the test build(s) of {name}" + ("" if name in newest else " (no other version: left out)"))
    return Index(newest, sources)


def read_index(release: str, read: Callable[[], bytes]) -> Index:
    """The index that `read` gives, for a release. A newer series than the first one has none on a PPA before its first
    package: then the list of its first release is made of the repository alone."""

    try:
        return parse_index(read())
    except NoSuite:
        series = release_series(release)
        if not series_table.may_have_nothing_yet(series):
            raise
        say(f"the PPA has nothing for {series.ubuntu} yet: the list is made of the repository alone")
        return Index({}, {})


def parse_set(values: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for value in values:
        name, separator, version = value.partition("=")
        if not separator or not rp.valid_name(name) or not rp.valid_version(version):
            raise ToolError(f"--set {value!r}: expected NAME=VERSION with a valid name and version")
        if rp.TEST_BUILD in version:
            raise ToolError(f"--set {value!r}: a test build never belongs in a release's list")
        result[name] = version
    return result


# ---- The repository ------------------------------------------------------------------------------------------

_ENTRY = re.compile(r"(?P<source>[a-z0-9][a-z0-9+.-]*) \((?P<version>[^()\s]+)\) (?P<distributions>[^;]+);")


class Folder(NamedTuple):
    path: str            # packages/<name> or packages/<name>/<name>
    source: str
    version: str
    released: bool       # the first changelog entry is not UNRELEASED
    binaries: tuple[str, ...] | None  # the Package: names of debian/control; None for a folder without debian/
    distributions: tuple[str, ...] = (OLDEST.ubuntu,)   # of the first changelog entry; without debian/, own_series


def _submodules(top: Path) -> set[str]:
    try:
        text = (top / ".gitmodules").read_text(encoding="utf-8")
    except FileNotFoundError:
        return set()
    except (OSError, UnicodeDecodeError) as error:
        raise ToolError(f"cannot read .gitmodules: {error}") from error
    return {path.strip().rstrip("/") for path in re.findall(r"^\s*path\s*=\s*(.+)$", text, re.MULTILINE)}


def _read(path: Path, top: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ToolError(f"cannot read {path.relative_to(top)}: {error}") from error


def _debian_folder(top: Path, folder: Path) -> Folder:
    label = str(folder.relative_to(top))
    match = _ENTRY.match(_read(folder / "debian/changelog", top))
    if not match or not rp.valid_version(match["version"]):
        raise ToolError(f"{label}/debian/changelog does not start with a changelog entry")
    binaries = re.findall(r"^Package:[ \t]*(\S+)[ \t]*$", _read(folder / "debian/control", top), re.MULTILINE)
    if not binaries or not all(rp.valid_name(name) for name in binaries):
        raise ToolError(f"{label}/debian/control names no valid binary package")
    distributions = tuple(match["distributions"].split())
    return Folder(label, match["source"], match["version"], "UNRELEASED" not in distributions, tuple(binaries),
                  distributions)


def _made_folder(top: Path, folder: Path, series: Series = OLDEST) -> Folder:
    """A folder of Ubuntu's source plus patches: `make print-version` says `<source> <version>`.

    Only PATH, HOME and the locale go to make: `make check-release VERSION=1.7.0` puts VERSION into MAKEFLAGS, and that
    would win over the Makefile's own VERSION."""

    label = str(folder.relative_to(top))
    environment = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/"), "LC_ALL": "C"}
    try:
        result = subprocess.run(["make", "--no-print-directory", "-s", "-C", str(folder), "print-version",
                                 *make_arguments(series)],
                                capture_output=True, text=True, env=environment, timeout=PRINT_VERSION_TIMEOUT,
                                check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise ToolError(f"cannot run make print-version in {label}: {error}") from error
    words = result.stdout.split()
    if result.returncode != 0 or len(words) != 2 or not rp.valid_name(words[0]) or not rp.valid_version(words[1]):
        raise ToolError(f"make print-version in {label} did not print '<source> <version>': "
                        f"{(result.stdout + result.stderr).strip()[:300]!r}")
    return Folder(label, words[0], words[1], True, None, (own_series(_read(folder / "Makefile", top)).ubuntu,))


def own_series(makefile: str) -> Series:
    """The series that a Makefile builds for without a word: that of its `SERIES_DEFAULT :=` (packages/series.mk;
    packages/fcitx5-lotus is made for resolute alone) or `SERIES ?=`, else the first one. For a folder without
    debian/, whose changelog would say it."""

    match = re.search(r"^SERIES(?:_DEFAULT[ \t]*:=|[ \t]*\?=)[ \t]*(\S+)[ \t]*$", makefile, re.MULTILINE)
    return series_table.BY_UBUNTU.get(match[1], OLDEST) if match else OLDEST


def make_arguments(series: Series) -> list[str]:
    """What the Makefile of a package is told: nothing for the first series, which it builds without a word."""

    return [] if series_table.is_first(series) else [f"SERIES={series.ubuntu}"]


def _reads_series_mk(makefile: str) -> bool:
    return re.search(r"^include[ \t]+\S*/series\.mk[ \t]*$", makefile, re.MULTILINE) is not None


def knows_series(folder: Path, top: Path) -> bool:
    """Whether this package can be built for a newer series than its own: its Makefile reads packages/series.mk."""

    return (folder / "Makefile").exists() and _reads_series_mk(_read(folder / "Makefile", top))


def _own_names(entry: Folder) -> list[str]:
    return [name for name in entry.distributions if name in series_table.BY_UBUNTU]


def _as_it_is(entry: Folder, series: Series) -> bool:
    return series.ubuntu in entry.distributions or (series_table.is_first(series) and not entry.released)


def _built_for(top: Path, entry: Folder, series: Series) -> bool:
    if _as_it_is(entry, series):
        return True
    if series_table.is_first(series) and _own_names(entry):
        return False   # made for a newer series only
    return knows_series(top / entry.path, top)


def in_series(top: Path, entry: Folder, series: Series) -> Folder | None:
    """That folder with its version for `series`; None when it is not built for it."""

    if not _built_for(top, entry, series):
        return None
    if _as_it_is(entry, series):
        return entry
    return entry._replace(version=_made_folder(top, top / entry.path, series).version)


def _own_folders(top: Path, makefiles: bool) -> list[Folder]:
    """Every package folder of the repository, released or not, as it is without a word about the series.

    packages/*/debian/changelog and packages/*/*/debian/changelog, and (with `makefiles`) packages/*/Makefile with a
    target print-version, its own or that of packages/series.mk, where packages/* has no debian/. Without caramos-ota,
    caramos-desktop, submodules and NOT_ON_THE_PPA."""

    left_out = {f"packages/{name}" for name in OWN_RELEASE} | _submodules(top)
    folders: list[Folder] = []
    patterns = ("packages/*/debian/changelog", "packages/*/*/debian/changelog")
    candidates = sorted({path.parent.parent for pattern in patterns for path in top.glob(pattern)})
    for folder in candidates:
        relative = str(folder.relative_to(top))
        if any(relative == other or relative.startswith(other + "/") for other in left_out):
            continue
        folders.append(_debian_folder(top, folder))
    for makefile in sorted(top.glob("packages/*/Makefile")) if makefiles else ():
        folder = makefile.parent
        if (folder / "debian").exists() or str(folder.relative_to(top)) in left_out:
            continue
        text = _read(makefile, top)
        if re.search(r"^print-version:", text, re.MULTILINE) or _reads_series_mk(text):
            folders.append(_made_folder(top, folder))
    return [folder for folder in folders if folder.source not in NOT_ON_THE_PPA]


def package_folders(top: Path, *, makefiles: bool = True, series: Series = OLDEST) -> list[Folder]:
    """Every package folder of the repository (_own_folders) that belongs in the list of `series`, with its version
    there. Without those of WAITING (waiting)."""

    top = Path(top)
    return [there for folder in _own_folders(top, makefiles)
            if folder.source not in WAITING and (there := in_series(top, folder, series))]


def waiting(top: Path, series: Series) -> list[tuple[str, str]]:
    """(folder, why) of every package for `series` that goes nowhere yet (WAITING)."""

    top = Path(top)
    return [(folder.path, WAITING[folder.source]) for folder in _own_folders(top, True)
            if folder.source in WAITING and in_series(top, folder, series)]


def binaries_for(top: Path, series: Series) -> dict[str, str]:
    """Binary package -> its folder, for everything that is sent to a PPA for `series`, caramos-ota and caramos-desktop too.
    Without versions, so that no Makefile runs: the check of an ISO asks this."""

    top = Path(top)
    found: dict[str, str] = {}
    for name in sorted(OWN_RELEASE):
        found.update(dict.fromkeys(_debian_folder(top, top / "packages" / name).binaries, f"packages/{name}"))
    for entry in _own_folders(top, False):
        if entry.source not in WAITING and _built_for(top, entry, series):
            found.update(dict.fromkeys(entry.binaries, entry.path))
    for source, names in BINARIES.items():
        makefile = top / "packages" / source / "Makefile"
        if source in WAITING or not makefile.exists():
            continue
        text = _read(makefile, top)
        if own_series(text) == series or (series_table.is_first(own_series(text)) and _reads_series_mk(text)):
            found.update(dict.fromkeys(names, f"packages/{source}"))
    return found


def looks_like_ours(name: str, version: str) -> bool:
    """By its name, or by the ending of its version: ...caramos2, ...+26.04.1. Ubuntu writes ~26.04.1."""

    return "caramos" in name or "caramos" in version or any(
        series.version_suffix and re.search(rf"{re.escape(series.version_suffix[:-1])}\d+$", version)
        for series in series_table.ALL)


def not_sent(top: Path, series: Series, packages: Mapping[str, str]) -> list[str]:
    """The packages of an image (name -> version) that are ours and that nobody sends to a PPA for `series`: a computer
    installed from it would never get an update of them."""

    there = binaries_for(top, series)
    return sorted(name for name, version in packages.items()
                  if looks_like_ours(name, version) and name not in there and name not in ELSEWHERE)


def not_built_for(top: Path, series: Series) -> list[tuple[str, str]]:
    """(folder, what it is built for) of every package that the computers of `series` get nothing of, by accident or on
    purpose: whoever makes a list or a chain reads it. Not a folder whose source another one makes (veyon, veyon/4.11)."""

    top = Path(top)
    there = package_folders(top, series=series)
    paths, sources = {folder.path for folder in there}, {folder.source for folder in there}
    return [(folder.path, " and ".join(folder.distributions) if folder.released else OLDEST.ubuntu)
            for folder in _own_folders(top, True)
            if folder.path not in paths and folder.source not in sources | WAITING.keys()]


def binaries_of(folder: Folder, sources: Mapping[str, str]) -> tuple[str, ...]:
    """The binaries of a package: those of its debian/control; without one those that the index has of its source
    (`sources`: binary -> source), or BINARIES while it has none."""

    return folder.binaries or tuple(name for name, source in sources.items() if source == folder.source) \
        or BINARIES.get(folder.source, ())


def repository_versions(top: Path, sources: Mapping[str, str], series: Series = OLDEST) -> dict[str, str]:
    """Binary -> the newest released version of its source in the repository.

    `sources` (binary -> source, from the index) names the binaries of a folder without debian/. With {} such a folder
    is left out for the first series, whose list in git has it, and BINARIES names them for a newer one. Two folders of
    one source (veyon, veyon/4.11): the higher version."""

    makefiles = bool(sources) or not series_table.is_first(series)
    return _versions(package_folders(top, makefiles=makefiles, series=series), sources)


def unreleased(top: Path, sources: Mapping[str, str], series: Series = OLDEST) -> list[str]:
    """The folders whose first changelog entry is UNRELEASED although the index has their source: a change that was
    made and would silently stay behind on every machine."""

    # A Makefile has no UNRELEASED.
    return _unreleased(package_folders(top, makefiles=False, series=series), sources)


def _versions(folders: list[Folder], sources: Mapping[str, str]) -> dict[str, str]:
    newest: dict[str, str] = {}
    binaries: dict[str, set[str]] = {}
    for folder in folders:
        if not folder.released:
            continue
        if folder.source not in newest or compare_versions(folder.version, newest[folder.source]) > 0:
            newest[folder.source] = folder.version
        binaries.setdefault(folder.source, set()).update(binaries_of(folder, sources))
    excluded = rp.NEVER_LISTED | set(WITH_THIS_RELEASE) | NOT_ON_THE_PPA | ONLY_BY_A_CLICK
    return {binary: newest[source] for source, names in binaries.items() for binary in sorted(names)
            if binary not in excluded}


def _unreleased(folders: list[Folder], sources: Mapping[str, str]) -> list[str]:
    known = set(sources.values())
    return [folder.path for folder in folders if not folder.released and folder.source in known]


def list_of_a_test_build(release: str, packages: Mapping[str, str], top: Path, series: Series) -> dict:
    """The list that a test build of the tree `top` for `series` carries. release, packages: the list in git. One of
    another series says nothing here: its versions are not on this suite. Then the folders without debian/ name their
    binaries themselves (BINARIES), for the first series too: no list in git has them for it. A noble build of a tree
    of 2.x would go without fcitx5 and opensc otherwise."""

    if release_series(release) == series:
        return raised(dict(packages), repository_versions(top, {}, series))
    return raised({}, _versions(package_folders(top, makefiles=True, series=series), {}))


def raised(packages: dict, versions: Mapping[str, str]) -> dict:
    """`packages` with every entry of `versions` that is above its listed version, or not listed yet; nothing goes
    down. A test build carries the list of its own tree with it (tools/build/stamp_test_build.py)."""

    result = dict(packages)
    for name, version in versions.items():
        if name not in result or compare_versions(version, result[name]) > 0:
            result[name] = version
    return result


# ---- The list ------------------------------------------------------------------------------------------------

def release_series(release: str) -> Series:
    found = series_table.of_release(release)
    if found is None:
        raise ToolError(f"{release}: no Ubuntu series has CaramOS releases of that number (caramos_ota/series.py)")
    return found


def build(release: str, index: Index, overrides: dict[str, str], list_file: Path, top: Path) -> dict:
    """The new list; ToolError for a bad argument, Stop when the repository and the index disagree."""

    if not isinstance(release, str) or not rp.RELEASE.fullmatch(release):
        raise ToolError(f"--release {release!r}: expected a CaramOS release number such as 1.7.0 or 1.7.0.1")
    series = release_series(release)
    may_remove: dict[str, str] = {}
    if list_file.exists():
        may_remove = dict(rp.load(list_file).may_remove)
    excluded = rp.NEVER_LISTED | set(WITH_THIS_RELEASE) | ONLY_BY_A_CLICK
    for name in overrides:
        if name in excluded:
            raise ToolError(f"--set {name}: it is never in the list of single packages")

    folders = package_folders(top, series=series)
    for path, built_for in not_built_for(top, series):
        say(f"left out {path}: it is built for {built_for} only, not for {series.ubuntu}")
    for path, why in waiting(top, series):
        say(f"left out {path}: {why}")
    # Before the first package of a series no index knows a source: every change that waits for its number would stay out.
    stopping = _unreleased(folders, index.sources) if index.sources else [
        folder.path for folder in folders if not folder.released]
    why = "but the PPA has the package" if index.sources else f"and the first release for {series.ubuntu} needs it"
    problems = [f"{path}: its changelog entry is UNRELEASED, {why}: change UNRELEASED to "
                f"{OLDEST.ubuntu}, and raise the number if the PPA has it already" for path in stopping]
    for folder in folders:
        if not folder.released and folder.path not in stopping:
            say(f"left out {folder.path}: UNRELEASED and never on the PPA")
    repository = _versions(folders, index.sources)
    for name, version in sorted(repository.items()):
        if name in index.versions and compare_versions(version, index.versions[name]) < 0:
            problems.append(f"{name}: the repository has {version}, the PPA has {index.versions[name]}, which is not "
                            "in git: bring that upload into git, with this number or a higher one (the changelog "
                            "entry, or VERSION in the Makefile of fcitx5, opensc and veyon), then run this again")
    if problems:
        raise Stop("\n".join(problems))

    packages = {name: version for name, version in index.versions.items() if name not in excluded}
    packages.update(repository)
    packages.update(overrides)
    data = {"schema": rp.SCHEMA, "release": release, "with_this_release": list(WITH_THIS_RELEASE),
            "packages": packages, "may_remove": may_remove}
    rp.parse(data)  # the same checks as the loader's, before anything is written
    return data


def render(data: dict) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def write_atomically(path: Path, text: str) -> None:
    handle, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def differences(old: rp.ReleasePackages, new: dict) -> list[str]:
    lines: list[str] = []
    if old.release != new["release"]:
        lines.append(f"release: {old.release} -> {new['release']}")
    before_desktop = sorted(old.with_this_release)
    if before_desktop != sorted(new["with_this_release"]):
        lines.append(f"with_this_release: {before_desktop} -> {sorted(new['with_this_release'])}")
    old_packages, new_packages = old.versions, new["packages"]
    for name in sorted(set(old_packages) | set(new_packages)):
        before, after = old_packages.get(name), new_packages.get(name)
        if before == after:
            continue
        if before is None:
            lines.append(f"{name}: not in the list, the release has {after}")
        elif after is None:
            lines.append(f"{name}: listed as {before}, neither the PPA nor the repository has it")
        else:
            lines.append(f"{name}: listed as {before}, the release has {after}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write or check the PPA package list of caramos-ota.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="write the list")
    mode.add_argument("--check", action="store_true", help="compare the list with the index and the repository; exit 1 on a difference")
    parser.add_argument("--release", required=True, help="the CaramOS number of the release, such as 1.7.0")
    parser.add_argument("--packages-file", type=Path, help="a Packages or Packages.gz file instead of the PPA")
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VERSION", help="a version that wins over the index")
    parser.add_argument("--list-file", type=Path, default=LIST_FILE, help=argparse.SUPPRESS)
    parser.add_argument("--top", type=Path, default=TOP, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        overrides = parse_set(args.set)
        index = read_index(args.release, args.packages_file.read_bytes if args.packages_file
                           else lambda: fetch(index_url(args.release)))
        new = build(args.release, index, overrides, args.list_file, args.top)
        if args.write:
            write_atomically(args.list_file, render(new))
            say(f"wrote {args.list_file}: {len(new['packages'])} packages")
            return 0
        old = rp.load(args.list_file)
        lines = differences(old, new)
        for line in lines:
            print(line)
        return 1 if lines else 0
    except Stop as error:
        for line in str(error).splitlines():
            say(line)
        say("nothing written" if args.write else "the list cannot be checked against this repository")
        return 1
    except (ToolError, rp.ReleasePackagesError, OSError) as error:
        say(str(error))
        return 2
    except Exception as error:  # never exit 1 ("the list differs") because the tool itself broke
        say(f"unexpected {type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
