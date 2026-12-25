#!/usr/bin/python3 -I
"""Has Ubuntu or Mint a version of a package CaramOS rebuilds that would replace CaramOS's build? (design 4.1.2)

CaramOS rebuilds a few packages with its own patches (opensc, xfdesktop4, xfce4-panel, xfce4-settings, xfce4-taskmanager) and ships them from its PPA, at apt's
default priority 500. Which version a machine gets then follows Mint's pins, /etc/apt/preferences.d/
official-package-repositories.pref, committed byte for byte as tools/build/official-package-repositories.pref:

- A component pinned above 500 (today Mint's upstream, at 700) wins at any version: the PPA's newer builds are no
  longer upgrades, and a new install takes Mint's. It alerts as soon as it carries one of the row's binaries, unless
  a preferences file of caramos-desktop puts the PPA's build of that package above it (for Mint 27: xfdesktop4). Then
  the PPA's wins at any version, and a version above the row's base still alerts, because CaramOS's build is behind.
- Everything else (Ubuntu's release, -updates, -security, -backports; Mint's main, import and backport) is at 500,
  where the higher version wins. It alerts on a version above the row's base.
- <series>-proposed is printed on its own line, "proposed, machines never use it", and never alerts.

Ubuntu is read from Launchpad's getPublishedSources (as packages/fcitx5/tools/ubuntu-check.py), Mint only from its
signed Release (mint_archive.py: gpgv with keys/linuxmint-archive.gpg, then each Packages.gz against Release).
docs/caramos-1.7-packages/research/rebuild-alerts.md says which packages have a row and why. --dist is the codename of a
Mint that CaramOS is built for; caramos_ota/series.py names its Ubuntu series.

    python3 -I tools/qa/rebuild_alerts.py [--mirror http://packages.linuxmint.com] [--dist zena] [--probe]

Exit 0: nothing would replace a rebuild; 1: alerts printed, one line each; 2: Launchpad or Mint could not be read
(one "error: ..." line: a failed or broken download, a bad signature, a hash that differs, an answer that is not
Launchpad's). Any other error is a bug, and it exits 2 as well, with its traceback: the daily run turns red and
opens no issue. --probe prints what the Ubuntu series' pockets and Mint's four components carry of every package CaramOS
rebuilds, and exits 0 (or 2).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import traceback
import urllib.parse
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple


def _exit_red(kind: type[BaseException], value: BaseException, tb: object) -> None:
    """sys.excepthook when run as a script: a crash turns the daily run red (exit 2), never into an issue (exit 1)."""

    traceback.print_exception(kind, value, tb)  # type: ignore[arg-type]
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(2)


if __name__ == "__main__":
    sys.excepthook = _exit_red  # set before the imports below, so that a crash while importing exits 2 too

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _folder in (REPO / "packages/caramos-ota/usr/lib/python3/dist-packages", HERE):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))  # python3 -I leaves the script's own directory out of sys.path

import mint_archive  # noqa: E402
from caramos_ota import series as series_table  # noqa: E402

PREF = REPO / "tools/build/official-package-repositories.pref"
API = "https://api.launchpad.net/1.0/ubuntu/+archive/primary"
FIRST = series_table.ALL[0].ubuntu
USER_AGENT = "rebuild-alerts/1"
DEFAULT_PRIORITY = 500
# Launchpad's pockets, and the ending of the suite apt sees them as.
POCKETS = {"Release": "", "Updates": "-updates", "Security": "-security", "Backports": "-backports",
           "Proposed": "-proposed"}
PROPOSED = "Proposed"
DESKTOP = REPO / "packages/caramos-desktop"
# caramos-canon-capt-libs carries unchanged files of Ubuntu 24.04 to the later series, where Ubuntu no longer has them and
# apt never updates them: a security fix of noble reaches those computers only in a new version of that package.
BORROWING = "packages/caramos-canon-capt-libs/Makefile"
PPA_FIELDS = {"o": "LP-PPA-vietnamlinuxfamily-caram-os"}  # as Mint 22's and 27's apt see our PPA


class Row(NamedTuple):
    source: str
    binaries: tuple[str, ...]  # the binary packages CaramOS ships from source
    base: str  # the version a newer one must beat: Ubuntu's version the rebuild is made on, or CaramOS's own
    makefile: str  # where base is read, relative to the repository


class Pin(NamedTuple):
    packages: tuple[str, ...]  # the Package field's names or globs
    release: dict[str, str]  # the "Pin: release" fields (o, l, a, n, c, ...); a value may be a glob or /a regex/
    priority: int


class UbuntuSource(NamedTuple):
    version: str
    pocket: str  # Launchpad's: Release, Updates, Security, Backports, Proposed
    component: str


class Borrowed(NamedTuple):
    source: str  # Ubuntu's source package
    version: str  # the version of the files CaramOS carries


class LaunchpadError(Exception):
    """Launchpad's answer is not a list of published sources."""


def base_of(makefile: Path, series: str = FIRST) -> str:
    """UBUNTU_VERSION of makefile (a rebuild on top of Ubuntu's version), or of the recipe next to it for a later series
    (packages/series.mk), or else the version at the top of the debian/changelog there (a package CaramOS builds
    itself)."""

    recipe = makefile.parent / "series" / series / "recipe.mk"
    for file in (recipe, makefile) if recipe.is_file() else (makefile,):
        match = re.search(r"^UBUNTU_VERSION\s*:=\s*(\S+)\s*$", file.read_text(encoding="utf-8"), re.MULTILINE)
        if match:
            return match.group(1)
    top = (makefile.parent / "debian/changelog").read_text(encoding="utf-8").splitlines()[0]
    match = re.match(r"^\S+ \((\S+)\) ", top)
    if not match:
        raise ValueError(f"{makefile}: no UBUNTU_VERSION, and no version at the top of debian/changelog")
    return match.group(1)


# (source, binaries, makefile) of the rebuilt packages that Ubuntu or Mint carries in some version
# (research/rebuild-alerts.md, probe of 21/12/2026). fcitx5 keeps its own weekly workflow
# (.github/workflows/fcitx5-ubuntu.yml).
ALERTED: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("opensc", ("opensc", "opensc-pkcs11"), "packages/opensc/Makefile"),
    ("xfdesktop4", ("xfdesktop4", "xfdesktop4-data"), "packages/xfdesktop4/Makefile"),
    (
        "xfce4-panel",
        ("xfce4-panel", "libxfce4panel-2.0-4", "libxfce4panel-2.0-dev", "gir1.2-libxfce4panel-2.0"),
        "packages/xfce4-panel/Makefile",
    ),
    # noble has 4.7.5; machines have CaramOS's 4.11 build, so the base is that build's own version.
    (
        "veyon",
        ("veyon-master", "veyon-service", "veyon-configurator", "libveyon-core", "veyon-plugins"),
        "packages/veyon/4.11/Makefile",
    ),
    # Resolute alone (packages/README.md, "Hai series"): Debian's newer revision, because Ubuntu 26.04's does not build
    # for Linux 7.3. Ubuntu's next version wins by its number; for broadcom-sta it may lack the Modaliases field that
    # lets Driver Check offer the driver (packages/broadcom-sta/README.md), so it is worth knowing the day it comes.
    ("broadcom-sta", ("broadcom-sta-dkms", "broadcom-sta-common", "broadcom-sta-source"), "packages/broadcom-sta/Makefile"),
    ("evdi", ("evdi-dkms", "libevdi1", "libevdi-dev", "libevdi0-dev"), "packages/evdi/Makefile"),
)
# The rows of a package that is built for one series alone. In the other one computers have Ubuntu's or Mint's package as it
# is, and a newer version of it replaces nothing.
ONE_SERIES = {"broadcom-sta": "resolute", "evdi": "resolute"}
# The other packages of packages/ that CaramOS rebuilds or builds from upstream, for --probe. Neither noble nor Mint
# carries fastfetch, captdriver or xfce4-docklike-plugin (21/12/2026), so they have no row.
PROBED_ONLY: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("fastfetch", ("fastfetch",), "packages/fastfetch/Makefile"),
    ("printer-driver-captdriver", ("printer-driver-captdriver",), "packages/printer-driver-captdriver/Makefile"),
    ("xfce4-docklike-plugin", ("xfce4-docklike-plugin",), "packages/xfce4-docklike-plugin/Makefile"),
    # fcitx5's other binaries are found by their Source field (--probe matches by source too).
    ("fcitx5", ("fcitx5",), "packages/fcitx5/Makefile"),
)


# Alerted in one series alone. The Xfce ones are rebuilt for it only: noble has older ones, without the faults that these cure.
# fcitx5 and xfce4-docklike-plugin: resolute has both (5.1.19-1 and 0.5.1-2 on 25/12/2026) and ours sort just above them, so
# Ubuntu's next revision replaces our build on every 2.x computer. noble's fcitx5 has its own weekly workflow
# (.github/workflows/fcitx5-ubuntu.yml), and noble has no xfce4-docklike-plugin.
SERIES_ALERTED: dict[str, tuple[tuple[str, tuple[str, ...], str], ...]] = {
    "resolute": (("xfce4-settings", ("xfce4-settings", "xfce4-helpers"), "packages/xfce4-settings/Makefile"),
                 ("xfce4-taskmanager", ("xfce4-taskmanager",), "packages/xfce4-taskmanager/Makefile"),
                 ("fcitx5", ("fcitx5", "fcitx5-modules", "fcitx5-data", "libfcitx5core7"), "packages/fcitx5/Makefile"),
                 ("xfce4-docklike-plugin", ("xfce4-docklike-plugin",), "packages/xfce4-docklike-plugin/Makefile")),
}


def _rows(packages: Iterable[tuple[str, tuple[str, ...], str]], series: str) -> tuple[Row, ...]:
    return tuple(Row(source, names, base_of(REPO / makefile, series), makefile) for source, names, makefile in packages)


def alert_rows(series: str = FIRST) -> tuple[Row, ...]:
    """The rows that alert, each with its base read now (not at import, so that main() reports a missing one)."""

    rows = ALERTED + SERIES_ALERTED.get(series, ())
    return _rows((row for row in rows if ONE_SERIES.get(row[0], series) == series), series)


def rebuilt_rows(series: str = FIRST) -> tuple[Row, ...]:
    """Every package CaramOS rebuilds, for --probe: the rows, then the others."""

    alerted = ALERTED + SERIES_ALERTED.get(series, ())
    known = {source for source, _, _ in alerted}
    return _rows(alerted + tuple(row for row in PROBED_ONLY if row[0] not in known), series)


def pins(pref_text: str) -> list[Pin]:
    """The stanzas of an apt preferences file. Only "Pin: release ..." is understood; another kind raises
    ValueError, so a change of Mint's file that this code cannot read is seen, not skipped."""

    found = []
    for block in re.split(r"\n\s*\n", pref_text):
        fields = {}
        for line in block.splitlines():
            if line.startswith("#") or ":" not in line:
                continue
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
        if "Pin" not in fields:
            continue
        kind, _, spec = fields["Pin"].partition(" ")
        if kind != "release":
            raise ValueError(f"pin of kind {kind!r} is not understood: {fields['Pin']}")
        if "Pin-Priority" not in fields:
            raise ValueError(f"pin without Pin-Priority: {fields['Pin']}")
        release = dict(item.strip().split("=", 1) for item in spec.split(",") if "=" in item)
        found.append(Pin(tuple(fields.get("Package", "*").split()), release, int(fields["Pin-Priority"])))
    return found


def committed_pins(series: str = FIRST) -> list[Pin]:
    """Mint's pins as the 1.5.4 ISO and Mint 27 ship them (PREF), and those of caramos-desktop's packages for the
    series."""

    ours = sorted(file for folder in (DESKTOP, DESKTOP / "series" / series)
                  for file in folder.glob("payload/*/etc/apt/preferences.d/*.pref"))
    return [pin for file in (*ours, PREF) for pin in pins(file.read_text(encoding="utf-8"))]


def priority(pins: Iterable[Pin], fields: dict[str, str], package: str) -> int:
    """apt's priority for package from an archive with these release fields (o, l, a, n, c): the first pin that
    matches, else 500."""

    for pin in pins:
        if not any(fnmatch.fnmatchcase(package, name) for name in pin.packages):
            continue
        if all(key in fields and _value_matches(fields[key], value) for key, value in pin.release.items()):
            return pin.priority
    return DEFAULT_PRIORITY


def _value_matches(text: str, value: str) -> bool:
    """A value of "Pin: release" as apt reads it: a regular expression between slashes, else a glob."""

    if len(value) > 1 and value.startswith("/") and value.endswith("/"):
        return re.search(value[1:-1], text) is not None
    return fnmatch.fnmatchcase(text, value)


def _newer(left: str, right: str) -> bool:
    result = subprocess.run(["dpkg", "--compare-versions", left, "gt", right], check=False)
    if result.returncode not in (0, 1):
        raise ValueError(f"dpkg cannot compare versions {left!r} and {right!r}")
    return result.returncode == 0


def _ubuntu_fields(entry: UbuntuSource, series: str) -> dict[str, str]:
    return {"o": "Ubuntu", "l": "Ubuntu", "a": series + POCKETS[entry.pocket], "n": series, "c": entry.component}


def _mint_fields(mint: mint_archive.Dist, component: str) -> dict[str, str]:
    names = {"o": "Origin", "l": "Label", "a": "Suite", "n": "Codename"}
    return {key: mint.fields[name] for key, name in names.items() if name in mint.fields} | {"c": component}


def _verdict(row: Row, where: str, what: str, version: str, pinned: int, ours: int) -> str | None:
    """The alert line for version of what (a binary, or the source) found in where, or None. ours: the priority that the
    PPA's build has."""

    if pinned > ours:
        return (
            f"{row.source}: {where} has {what}, pinned at {pinned}: it wins at any version "
            f"(base {row.base}, {row.makefile})"
        )
    if _newer(version, row.base):
        return f"{row.source}: {where} has {what}, newer than the base {row.base} ({row.makefile})"
    return None


def check(
    rows: Iterable[Row],
    ubuntu: dict[str, list[UbuntuSource]],
    mint: mint_archive.Dist,
    pins: list[Pin] | None = None,
    series: str = FIRST,
) -> list[str]:
    """One line per version in the Ubuntu series (without -proposed) or Mint that would replace a row's build.

    ubuntu: source -> what Launchpad publishes for the series; mint: Mint's signed dist."""

    pins = pins if pins is not None else committed_pins()
    alerts: list[str] = []
    for row in rows:
        for entry in sorted(set(ubuntu.get(row.source, ()))):
            if entry.pocket == PROPOSED:
                continue
            pinned = max(priority(pins, _ubuntu_fields(entry, series), binary) for binary in row.binaries)
            ours = min(priority(pins, PPA_FIELDS, binary) for binary in row.binaries)
            line = _verdict(row, f"Ubuntu {series}{POCKETS[entry.pocket]}", entry.version, entry.version, pinned, ours)
            if line and line not in alerts:
                alerts.append(line)
        codename = mint.fields.get("Codename", "?")
        for component, text in mint.packages.items():
            for stanza in mint_archive.stanzas(text):
                package, version = stanza.get("Package"), stanza.get("Version")
                if package not in row.binaries or not version:
                    continue
                pinned = priority(pins, _mint_fields(mint, component), package)
                line = _verdict(row, f"Mint {codename} {component}", f"{package} {version}", version, pinned,
                                priority(pins, PPA_FIELDS, package))
                if line and line not in alerts:
                    alerts.append(line)
    return alerts


def proposed(rows: Iterable[Row], ubuntu: dict[str, list[UbuntuSource]], series: str = FIRST) -> list[str]:
    """One line per version in <series>-proposed above a row's base. Machines never use -proposed: never an alert."""

    lines = []
    for row in rows:
        for entry in sorted(set(ubuntu.get(row.source, ()))):
            if entry.pocket == PROPOSED and _newer(entry.version, row.base):
                lines.append(
                    f"{row.source}: Ubuntu {series}{POCKETS[PROPOSED]} has {entry.version}, newer than the base {row.base} "
                    "(proposed, machines never use it)"
                )
    return lines


def ubuntu_sources(source: str, fetch: Callable[[str], bytes], series: str = FIRST) -> list[UbuntuSource]:
    """Every source package named source that Launchpad lists as Published in the series, each pocket. Launchpad's
    answer is parsed in memory; a page link that leads away from API is refused."""

    query = urllib.parse.urlencode({
        "ws.op": "getPublishedSources", "source_name": source, "exact_match": "true",
        "distro_series": f"https://api.launchpad.net/1.0/ubuntu/{series}", "status": "Published",
    })
    url: str | None = f"{API}?{query}"
    found = []
    seen: set[str] = set()
    while url:
        if not url.startswith(f"{API}?") or url in seen:
            raise LaunchpadError(f"{source}: a page link that is not Launchpad's, or seen before: {url}")
        seen.add(url)
        try:
            page = json.loads(fetch(url))
            for entry in page["entries"]:
                version, pocket, component = (
                    entry[key] for key in ("source_package_version", "pocket", "component_name")
                )
                if not all(isinstance(value, str) for value in (version, pocket, component)) or pocket not in POCKETS:
                    raise LaunchpadError(f"{source}: an entry that is not a published source: {entry!r}")
                found.append(UbuntuSource(version, pocket, component))
            url = page.get("next_collection_link")
        except (ValueError, KeyError, TypeError) as exc:  # JSONDecodeError is a ValueError
            raise LaunchpadError(f"{source}: Launchpad's answer cannot be read ({type(exc).__name__}: {exc})") from exc
    return found


def borrowed(makefile: Path = REPO / BORROWING) -> tuple[Borrowed, ...]:
    """The sources and versions of the .deb files of Ubuntu 24.04 that NOBLE_DEBS of makefile names."""

    found = {Borrowed(source, version) for source, version in re.findall(
        r"^\t[0-9a-f]{64}:pool/[^/\s]+/[^/\s]+/([^/\s]+)/[^_/\s]+_([^_/\s]+)_[a-z0-9]+\.deb",
        makefile.read_text(encoding="utf-8"), re.MULTILINE)}
    if not found:
        raise ValueError(f"{makefile}: no .deb file of Ubuntu {FIRST} in NOBLE_DEBS")
    return tuple(sorted(found))


def behind(files: Iterable[Borrowed], ubuntu: dict[str, list[UbuntuSource]]) -> list[str]:
    """One line per version in noble (without -proposed) above the one CaramOS carries to the later series."""

    return [f"{one.source}: Ubuntu {FIRST}{POCKETS[entry.pocket]} has {entry.version}, newer than the {one.version} that "
            f"{BORROWING} carries to CaramOS 2.x"
            for one in files for entry in sorted(set(ubuntu.get(one.source, ())))
            if entry.pocket != PROPOSED and _newer(entry.version, one.version)]


def probe(
    rows: Iterable[Row], ubuntu: dict[str, list[UbuntuSource]], mint: mint_archive.Dist, pins: list[Pin],
    series: str = FIRST,
) -> list[str]:
    """What the Ubuntu series' pockets and Mint's components carry of each row: by source name, and by binary name."""

    codename = mint.fields.get("Codename", "?")
    lines = []
    for row in rows:
        lines.append(f"{row.source} (base {row.base}, {row.makefile}; binaries {', '.join(row.binaries)})")
        entries = sorted(set(ubuntu.get(row.source, ())), key=lambda entry: list(POCKETS).index(entry.pocket))
        if not entries:
            lines.append(f"  Ubuntu {series}: no source {row.source} in any pocket")
        for entry in entries:
            lines.append(f"  Ubuntu {series}{POCKETS[entry.pocket]}: {entry.version} ({entry.component})")
        for component, text in mint.packages.items():
            carried = []
            for stanza in mint_archive.stanzas(text):
                package, version = stanza.get("Package", ""), stanza.get("Version", "")
                source = stanza.get("Source", package).split()[0]
                if package in row.binaries or source == row.source:
                    carried.append(f"{package} {version}")
            pinned = priority(pins, _mint_fields(mint, component), row.binaries[0])
            label = f"Mint {codename} {component}" + (f" (pinned at {pinned})" if pinned != DEFAULT_PRIORITY else "")
            lines.append(f"  {label}: {', '.join(carried) if carried else '-'}")
    return lines


def main(
    argv: list[str] | None = None,
    fetch: Callable[[str], bytes] | None = None,
    keyring: Path = mint_archive.MINT_KEYRING,
    verify: Callable[[bytes, bytes, Path], str] = mint_archive.gpgv,
    rows: Iterable[Row] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mirror", default="http://packages.linuxmint.com")
    parser.add_argument("--dist", default="zena", choices=[series.mint for series in series_table.ALL])
    parser.add_argument(
        "--probe", action="store_true", help="print what Ubuntu and Mint carry of every rebuilt package"
    )
    args = parser.parse_args(argv)
    series = next(series.ubuntu for series in series_table.ALL if series.mint == args.dist)
    fetch = fetch or (lambda url: mint_archive.fetch(url, USER_AGENT))

    try:
        rows = list(rebuilt_rows(series) if args.probe else alert_rows(series) if rows is None else rows)
        pinned = committed_pins(series)
        ubuntu = {}
        for row in rows:
            ubuntu[row.source] = ubuntu_sources(row.source, fetch, series)
            if not ubuntu[row.source] and not args.probe:
                # Every row is a package that Ubuntu has (research/rebuild-alerts.md); nothing at all is a broken answer.
                raise LaunchpadError(f"Launchpad lists no published {row.source} for {series}")
        carried = () if series == FIRST or args.probe else borrowed()
        noble = {one.source: ubuntu_sources(one.source, fetch) for one in carried}
        if missing := [source for source, entries in noble.items() if not entries]:
            raise LaunchpadError(f"Launchpad lists no published {missing[0]} for {FIRST}")
        mint = mint_archive.dist(args.mirror.rstrip("/"), args.dist, fetch, keyring, verify)
        if args.probe:
            lines = probe(rows, ubuntu, mint, pinned, series)
        else:
            alerts = check(rows, ubuntu, mint, pinned, series) + behind(carried, noble)
            informed = proposed(rows, ubuntu, series)
    except (*mint_archive.BROKEN_DOWNLOAD, mint_archive.ReleaseError, LaunchpadError, ValueError) as exc:
        print(f"error: {str(exc) or type(exc).__name__}", file=sys.stderr)
        return 2

    print(f"Mint {args.dist} Release signed by {mint.signer}")
    if args.probe:
        print("\n".join(lines))
        return 0
    for line in alerts + informed:
        print(line)
    if alerts:
        return 1
    bases = ", ".join(f"{row.source} {row.base}" for row in rows)
    print(f"Ubuntu {series} and Mint {args.dist}: nothing newer that would replace {bases}")
    return 0


if __name__ == "__main__":
    sys.exit(main())  # an exception exits 2 through _exit_red
