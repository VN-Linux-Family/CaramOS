#!/usr/bin/env python3
"""Stamp <base>~test<N>-0caramos1 on caramos-ota and caramos-desktop in a copy (design 4.8; tools/build/README.md).

Every build from caramos-1.7-packages is a test build: an ISO, a CI job or a VM build stamps the version in a copy,
never in the working tree and never in a commit. <base> is the version of caramos-desktop's newest real entry (1.7.0
today). A build with no upload uses N=0; tools/release/upload.py refuses N=0, so ~test0 can never be uploaded.

  stamp_test_build.py --tree DIR (--n N | --auto) [--series NAME]
  stamp_test_build.py --repo DIR --out DIR --package caramos-ota [--package caramos-desktop] (--n N | --auto) \
      [--series NAME]

Stamping prepends one entry to each changelog and changes no existing byte. --auto takes N from CARAMOS_TEST_N
(default 0) and stamps only while caramos-ota's newest real version is below <base>~, so it stops by itself once
1.7.0 is released. A series with a trial version (caramos-ota's series/<name>/TRIAL) is always stamped by --auto: people
install its ISO, and one with the number of the release itself would take no later test build. --series is the Ubuntu series the packages are built for, the distribution of the new entry: the one
of caramos-desktop's newest entry unless it is given, there or in $UBUNTU_SERIES (scripts/config.sh sets it). The version gets what caramos_ota/series.py puts at the end of
every version for that series (nothing for noble). With --series another than the changelog's, --auto always stamps: a
package of one series is never built with the entry of another. Exit 0, or 2 on a bad N, a missing or bad changelog, or
a bad package list.

A test build carries the package list of its own tree: when the tree has a real copy of caramos-ota's
ppa_packages.json, every single package whose released changelog (in the repository it copies, or in the tree itself)
is above its listed version, or not listed yet, goes in at that version; nothing goes down, and an UNRELEASED entry
stays as it is. A package whose changelog is not there keeps its listed version, and so do fcitx5, opensc and veyon,
whose binaries only the PPA's index names. A build that is not stamped (a release) keeps what git has.
"""

from __future__ import annotations

import argparse
import email.utils
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PACKAGES = ("caramos-ota", "caramos-desktop")
OTA_CHANGELOG = "packages/caramos-ota/debian/changelog"
DESKTOP_CHANGELOG = "packages/caramos-desktop/debian/changelog"
NOT_COPIED = ("dist", "dist-testkit")
PACKAGE_LIST = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"
# The table of the series CaramOS is built for: caramos-ota's.
SERIES_TABLE = Path(__file__).resolve().parents[2] / (
    "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/series.py"
)
# The one implementation of the list's numbers (raised, repository_versions), from this script's own repository.
PPA_PACKAGES_TOOL = Path(__file__).resolve().parents[2] / "packages/caramos-ota/tools/ppa-packages.py"
BULLET = "Test build from caramos-1.7-packages, not a release."
ENV_N = "CARAMOS_TEST_N"
ENV_SERIES = "UBUNTU_SERIES"

HEADER_RE = re.compile(r"^(?P<package>[a-z0-9][a-z0-9.+-]*) \((?P<version>[^()\s]+)\)( |$)", re.MULTILINE)
DISTRIBUTION_RE = re.compile(r"\S+ \([^()\s]+\) (?P<name>[a-z0-9-]+);")
TRAILER_RE = re.compile(r"^ -- (?P<maintainer>.+?>)  (?P<date>\S.*?)\s*$", re.MULTILINE)
# caramos-desktop may have been built again (-0caramos2, docs/release-version-tracking.md): the base stays.
BASE_RE = re.compile(r"^(?P<base>\d+(?:\.\d+)+)-0caramos[1-9][0-9]*$")
N_RE = re.compile(r"^(0|[1-9][0-9]*)$")


def _label(path: Path) -> str:
    """packages/<p>/debian/changelog for a changelog of the tree, so messages read the same in every tree."""
    parts = path.parts
    if len(parts) >= 4 and parts[-4] == "packages" and parts[-2:] == ("debian", "changelog"):
        return "/".join(parts[-4:])
    return str(path)


def _entries(changelog: Path) -> list[tuple[str, str]]:
    """(package, version) of every entry, newest first; ValueError when the file is missing or has none."""
    try:
        text = changelog.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"cannot read {_label(changelog)}: {error}") from error
    entries = [(match["package"], match["version"]) for match in HEADER_RE.finditer(text)]
    if not entries or not text.startswith(entries[0][0] + " ("):
        raise ValueError(f"{_label(changelog)} does not start with a changelog entry")
    return entries


def _is_test(version: str) -> bool:
    return "~test" in version


def read_version(changelog: Path) -> str:
    """The version of the first entry."""
    return _entries(changelog)[0][1]


def real_version(changelog: Path) -> str:
    """The version of the first entry that is not a test build (no ~test): the newest real number."""
    for _package, version in _entries(changelog):
        if not _is_test(version):
            return version
    raise ValueError(f"{_label(changelog)} has only test entries")


def base_version(desktop_changelog: Path) -> str:
    """<base> of <base>-0caramos<R>, the first entry of caramos-desktop's changelog that is not a test entry."""
    label = _label(desktop_changelog)
    try:
        version = real_version(desktop_changelog)
    except ValueError as error:
        raise ValueError(f"cannot read the 1.7 version from {label} (<v>-0caramos<R> on its first entry): {error}") \
            from error
    if "~" in version:
        raise ValueError(f"the 1.7 version {version.partition('-')[0]} in {label} already has a ~")
    match = BASE_RE.fullmatch(version)
    if not match:
        raise ValueError(f"cannot read the 1.7 version from {label} (<v>-0caramos<R> on its first entry, not "
                         f"{version})")
    return match["base"]


def test_version(base: str, n: int) -> str:
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError(f"the test number must be an integer from 0 up, not {n!r}")
    return f"{base}~test{n}-0caramos1"


def should_stamp(ota_version: str, base: str) -> bool:
    """True while caramos-ota's newest real version is below <base>~, that is, until <base> is released."""
    try:
        result = subprocess.run(["dpkg", "--compare-versions", ota_version, "lt", f"{base}~"],
                                capture_output=True, text=True, check=False)
    except OSError as error:
        raise ValueError(f"cannot run dpkg --compare-versions: {error}") from error
    if result.returncode not in (0, 1):
        raise ValueError(f"dpkg --compare-versions {ota_version} lt {base}~ failed: {result.stderr.strip()}")
    return result.returncode == 0


def in_trial(tree: Path, series: str) -> bool:
    """The test builds for this series are the trial version that people install."""
    return (Path(tree) / f"packages/caramos-ota/series/{series}/TRIAL").is_file()


def changelog_series(changelog: Path) -> str:
    """The distribution of the first entry."""
    match = DISTRIBUTION_RE.match(changelog.read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"{_label(changelog)} names no distribution on its first line")
    return match["name"]


def version_suffix(series: str, release: str) -> str:
    table = _load("series_for_stamp", SERIES_TABLE)
    known = table.BY_UBUNTU
    if series not in known:
        raise ValueError(f"CaramOS is not built for {series!r}, only for {', '.join(known)}")
    # A number of that series itself (2.0.0 for resolute) needs none: upload.py expects it without.
    return "" if table.of_release(release) == known[series] else known[series].version_suffix


def _new_entry(package: str, version: str, series: str, maintainer: str, after: datetime) -> str:
    """The stamped entry, dated now, or a minute after the entry below it when that one is dated later: prepare-release
    dates a release for the morning it goes out, and a test build of the evening before would otherwise be older than
    the entry it comes before (lintian's latest-debian-changelog-entry-without-new-date)."""

    when = max(datetime.now(timezone.utc).replace(microsecond=0), after + timedelta(minutes=1))
    date = email.utils.format_datetime(when)
    return f"{package} ({version}) {series}; urgency=medium\n\n  * {BULLET}\n\n -- {maintainer}  {date}\n\n"


def _maintainer(changelog: Path) -> tuple[str, datetime]:
    """The maintainer and the date of the newest entry."""

    match = TRAILER_RE.search(changelog.read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"{_label(changelog)} has no ' -- Name <email>  date' line")
    try:
        date = email.utils.parsedate_to_datetime(match["date"])
    except (TypeError, ValueError) as error:
        raise ValueError(f"{_label(changelog)}: the date {match['date']!r} of the newest entry cannot be read") \
            from error
    if date.tzinfo is None:
        raise ValueError(f"{_label(changelog)}: the date {match['date']!r} of the newest entry has no time zone")
    return match["maintainer"], date


def _load(name: str, path: Path):
    """The module at path, under a name of its own."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses looks its module up there
    spec.loader.exec_module(module)
    return module


def raised_list(tree: Path, top: Path, series: str) -> bytes | None:
    """The new text of the tree's package list with the single packages of `top` raised, or None to leave it. The
    versions are those of `series`: tools/release/upload.py waits for the same ones (check 8).

    None when the tree has no real copy of the list (a build of caramos-desktop alone, whose caramos-ota folder holds
    links into the repository) or when no number goes up."""
    tree = Path(tree)
    path = tree / PACKAGE_LIST
    if not path.is_file() or path.resolve() != tree.resolve() / PACKAGE_LIST:
        return None
    tool = _load("ppa_packages_for_stamp", PPA_PACKAGES_TOOL)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        tool.rp.parse(data)
        packages = tool.list_of_a_test_build(data["release"], data["packages"], Path(top),
                                             tool.series_table.BY_UBUNTU[series])
        if packages == data["packages"]:
            return None
        data["packages"] = packages
        tool.rp.parse(data)
    except (OSError, ValueError, RecursionError, tool.ToolError) as error:  # ReleasePackagesError is a ValueError
        raise ValueError(f"cannot carry the package list into the test build: {error}") from error
    return tool.render(data).encode("utf-8")


def stamp_tree(
    tree: Path, n: int, *, auto: bool, top: Path | None = None, series: str | None = None
) -> dict[str, str]:
    """Prepend a <base>~test<n>-0caramos1 entry, for `series` when it is given, to the two changelogs of `tree` that
    exist: package -> version.

    The desktop changelog must exist (it gives the base); with auto=True the caramos-ota one must too (it decides),
    and while caramos-ota's newest real version is not below <base>~, nothing changes and the answer is {}. The
    package list of the tree takes the single packages of `top` (default: the tree), see raised_list. Every check
    runs before the first write, so a refusal leaves every file as it was.
    """
    tree = Path(tree)
    desktop = tree / DESKTOP_CHANGELOG
    ota = tree / OTA_CHANGELOG
    if not desktop.is_file():
        raise ValueError(f"cannot read the 1.7 version from {DESKTOP_CHANGELOG}: it is missing")
    base = base_version(desktop)
    ours = changelog_series(desktop)
    series = series or ours
    version = test_version(base, n) + version_suffix(series, base)
    if auto and series == ours:
        if not ota.is_file():
            raise ValueError(f"{OTA_CHANGELOG} is missing: with --auto it decides whether to stamp")
        if not in_trial(tree, series) and not should_stamp(real_version(ota), base):
            return {}
    plan = []
    for package, path in (("caramos-ota", ota), ("caramos-desktop", desktop)):
        if not path.is_file():
            continue
        named = _entries(path)[0][0]
        if named != package:
            raise ValueError(f"{_label(path)} is the changelog of {named}, not {package}")
        plan.append((package, path, _new_entry(package, version, series, *_maintainer(path)).encode("utf-8")))
    listing = raised_list(tree, tree if top is None else top, series)
    stamped = {}
    for package, path, entry in plan:
        old = path.read_bytes()
        temporary = path.with_name(path.name + ".stamp-test-build")
        temporary.write_bytes(entry + old)
        os.replace(temporary, path)
        stamped[package] = version
    if listing is not None:
        path = tree / PACKAGE_LIST
        temporary = path.with_name(path.name + ".stamp-test-build")
        temporary.write_bytes(listing)
        os.chmod(temporary, path.stat().st_mode & 0o7777)
        os.replace(temporary, path)
    return stamped


def _mirror_to(repo: Path, out: Path, relative: str) -> None:
    """Make every folder on the way to `relative` real, with a symlink for each other entry, then copy `relative`."""
    parts = Path(relative).parts
    for depth in range(len(parts)):
        source_dir = repo.joinpath(*parts[:depth])
        target_dir = out.joinpath(*parts[:depth])
        if target_dir.is_symlink():
            target_dir.unlink()
        target_dir.mkdir(exist_ok=True)
        for entry in sorted(os.listdir(source_dir)):
            target = target_dir / entry
            if entry == parts[depth] or os.path.lexists(target):
                continue
            target.symlink_to(source_dir / entry)
    source, target = repo / relative, out / relative
    if os.path.lexists(target):
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink()
    if source.is_dir() and not source.is_symlink():
        top = source

        def ignore(folder: str, names: list[str]) -> list[str]:
            return [name for name in names if name in NOT_COPIED] if Path(folder) == top else []

        shutil.copytree(source, target, symlinks=True, ignore=ignore)
    else:
        shutil.copy2(source, target, follow_symlinks=False)


def make_stamped_tree(repo: Path, out: Path, packages: tuple[str, ...]) -> Path:
    """A tree at `out` with the repository's layout, ready for stamp_tree; the repository itself is never written.

    Real copies of packages/<p> for each package built (without dist/ and dist-testkit/), a real copy of the other
    package's debian/changelog (the folders on its way are real, holding symlinks for their other entries), and a
    symlink for every other top-level entry and every other packages/* entry.
    """
    repo, out = Path(repo).resolve(), Path(out)
    packages = tuple(dict.fromkeys(packages))
    if not packages or any(package not in PACKAGES for package in packages):
        raise ValueError(f"--package must be one of {', '.join(PACKAGES)}, not {', '.join(packages) or 'none'}")
    if not (repo / "packages").is_dir():
        raise ValueError(f"{repo} has no packages/ folder: it is not the CaramOS repository")
    if out.is_symlink() or (out.exists() and (not out.is_dir() or any(out.iterdir()))):
        raise ValueError(f"{out} must be an empty folder or not exist yet")
    out.mkdir(parents=True, exist_ok=True)
    for package in packages:
        if not (repo / "packages" / package).is_dir():
            raise ValueError(f"{repo}/packages/{package} does not exist")
        _mirror_to(repo, out, f"packages/{package}")
    for package in PACKAGES:
        if package not in packages and (repo / "packages" / package / "debian" / "changelog").is_file():
            _mirror_to(repo, out, f"packages/{package}/debian/changelog")
    return out


def _parse_n(value: str, what: str) -> int:
    if not N_RE.fullmatch(value):
        raise ValueError(f"{what} must be a whole number from 0 up, without a leading zero, not {value!r}")
    return int(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tree", type=Path, help="stamp this tree in place")
    parser.add_argument("--repo", type=Path, help="make the stamped tree from this repository first")
    parser.add_argument("--out", type=Path, help="where --repo makes the stamped tree (empty or new)")
    parser.add_argument("--package", action="append", default=[], choices=PACKAGES,
                        help="with --repo: a package that is built (a real copy); repeat for both")
    parser.add_argument("--series", default=os.environ.get(ENV_SERIES) or None,
                        help=f"the Ubuntu series to build for (default: ${ENV_SERIES}, or the changelog's)")
    number = parser.add_mutually_exclusive_group(required=True)
    number.add_argument("--n", help="the test number N")
    number.add_argument("--auto", action="store_true",
                        help=f"N from ${ENV_N} (default 0); stamp only while caramos-ota is below <base>~")
    args = parser.parse_args(argv)
    if args.tree is not None and (args.repo or args.out or args.package):
        parser.error("--tree goes alone; --repo, --out and --package make a new tree")
    if args.tree is None and not (args.repo and args.out and args.package):
        parser.error("give --tree, or --repo with --out and at least one --package")
    try:
        if args.auto:
            n = _parse_n(os.environ.get(ENV_N, "0"), ENV_N)
        else:
            n = _parse_n(args.n, "--n")
        tree = args.tree
        if tree is None:
            tree = make_stamped_tree(args.repo, args.out, tuple(args.package))
        stamped = stamp_tree(tree, n, auto=args.auto, top=args.repo, series=args.series)
        if not stamped:
            ota = real_version(tree / OTA_CHANGELOG)
            print(f"not stamped: caramos-ota {ota} is not below {base_version(tree / DESKTOP_CHANGELOG)}~")
        for package, version in stamped.items():
            print(f"{package} {version}")
    except (ValueError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
