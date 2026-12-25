#!/usr/bin/env python3
"""Atomically stamp CaramOS product and package release metadata, and write the release's package list.

    prepare-release.py VERSION [--packages-file FILE]
    prepare-release.py --check VERSION
    prepare-release.py --rebuild PACKAGE --reason TEXT

The list (caramos_ota/ppa_packages.json, tools/ppa-packages.py) is written with the other files, all or nothing; it
names VERSION. FILE is a Packages index instead of the main PPA's, for tests. `--check` asks for one release number in
the stamped files and the list; what the list holds is checked by `make check-release` after it.

`--rebuild` is for a package of the release (caramos-ota or caramos-desktop) that Launchpad could not build, when
nothing changes on computers: one new changelog entry with the revision one higher (1.7.0-0caramos2) and TEXT as its
line, and TOOL_VERSION when it is caramos-ota. The release number stays, and so does the other package: machines take
every build of the release that their caramos-ota is of (caramos_ota.release_packages.listed). `--check` accepts any
revision, and VERSION again changes nothing. A change that computers get is a release of its own (1.7.0.1;
docs/release-version-tracking.md).

Exit 0; 1 when the repository stops the list (an UNRELEASED change of a package that machines have, or the PPA ahead
of git) or the files are not those of one release; 2 when the index or the list cannot be read.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
import tempfile
import textwrap
from datetime import datetime, timedelta
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path

# The numbers that the rollout gate can read (caramos_ota.rollout.RELEASE; a test keeps the two the same). A release
# with any other has no rollout and no stop: every computer takes it at once.
# No "~" anywhere: a ~testN version goes to the test PPA from a copy (make upload-test) and is never stamped or
# committed (docs/caramos-1.7-packages/qa.md 2.7).
VERSION_RE = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){1,3}")
# The first line of an entry of a release. The revision counts the builds of it: 1, and one more for each rebuild. Any
# urgency: an urgent fix is written with urgency=high, and Launchpad builds it before the others (1.6.0.1).
ENTRY_RE = re.compile(rf"(?P<package>\S+) \((?P<release>{VERSION_RE.pattern})-0caramos(?P<revision>[1-9][0-9]*)\) "
                      r"(?P<series>\S+); urgency=[a-z]+")
CHANGELOG_WIDTH = 79  # as the Release notes (tools/release-history.py); lintian counts a line above 80

PKG_DIR = Path(__file__).resolve().parents[1]
ROOT = PKG_DIR.parents[1]
CONFIG = ROOT / "scripts/config.sh"
CHANGELOG = PKG_DIR / "debian/changelog"
DESKTOP_CHANGELOG = ROOT / "packages/caramos-desktop/debian/changelog"
RELEASE_METADATA = PKG_DIR / "usr/lib/python3/dist-packages/caramos_ota/release_metadata.py"
CONSTANTS = PKG_DIR / "usr/lib/python3/dist-packages/caramos_ota/constants.py"
# Generated from the Release notes blocks of the changelog, after the changelog is stamped (tools/release-history.py).
RELEASE_HISTORY_MODULE = PKG_DIR / "usr/lib/python3/dist-packages/caramos_ota/release_history.py"

_SPEC = importlib.util.spec_from_file_location("release_history_tool", PKG_DIR / "tools/release-history.py")
assert _SPEC and _SPEC.loader
release_history = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(release_history)

_PPA_SPEC = importlib.util.spec_from_file_location("ppa_packages_tool", PKG_DIR / "tools/ppa-packages.py")
assert _PPA_SPEC and _PPA_SPEC.loader
ppa_packages = importlib.util.module_from_spec(_PPA_SPEC)
_PPA_SPEC.loader.exec_module(ppa_packages)
LIST_FILE = ppa_packages.LIST_FILE


def read_index(version: str, packages_file: Path | None = None) -> bytes:
    """The main PPA's Packages index for the series of this release, or `packages_file`."""
    return Path(packages_file).read_bytes() if packages_file else ppa_packages.fetch(ppa_packages.index_url(version))


def replace_once(source: str, pattern: str, replacement: str, path: Path) -> str:
    updated, count = re.subn(pattern, replacement, source, count=1, flags=re.MULTILINE)
    if count != 1:
        raise RuntimeError(f"expected one release marker in {path}: {pattern}")
    return updated


def update_config(source: str, version: str) -> str:
    return replace_once(
        source,
        r'^CARAMOS_VERSION="[^"]+"$',
        f'CARAMOS_VERSION="{version}"',
        CONFIG,
    )


def update_release_metadata(source: str, version: str) -> str:
    return replace_once(
        source,
        r'^PRODUCT_VERSION = "[^"]+"$',
        f'PRODUCT_VERSION = "{version}"',
        RELEASE_METADATA,
    )


def update_constants(source: str, package_version: str) -> str:
    return replace_once(
        source,
        r'^TOOL_VERSION = "[^"]+"$',
        f'TOOL_VERSION = "{package_version}"',
        CONSTANTS,
    )


def package_version(release: str, revision: int = 1) -> str:
    return f"{release}-0caramos{revision}"


def newest_build(source: str, package: str, path: Path) -> tuple[str, int] | None:
    """(release number, revision) of the newest entry of a changelog; None when it is not an entry of a release."""

    top = source.splitlines()[0] if source else ""
    expected_prefix = f"{package} ("
    if not top.startswith(expected_prefix):
        raise RuntimeError(f"unexpected first line in {path}: {top!r}, not \"{expected_prefix}<version>) ...\"")
    match = ENTRY_RE.fullmatch(top)
    if not match or match["series"] != ppa_packages.release_series(match["release"]).ubuntu:
        return None
    return match["release"], int(match["revision"])


def changelog_entry(package: str, version: str, timestamp: str, bullets: list[str]) -> str:
    """The number says the series: CaramOS 1.x is noble's, 2.x resolute's (caramos_ota/series.py)."""

    return (
        f"{package} ({version}) {ppa_packages.release_series(version).ubuntu}; urgency=medium\n\n"
        + "".join(f"{line}\n" for bullet in bullets for line in textwrap.wrap(
            bullet, width=CHANGELOG_WIDTH, initial_indent="  * ", subsequent_indent="    ", break_long_words=False,
            break_on_hyphens=False))
        + "\n -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  "
        f"{timestamp}\n\n"
    )


def not_before_the_last(timestamp: str, source: str) -> str:
    """The date of an entry on top of `source`: `timestamp`, or a minute after the newest entry when that is later. An
    entry may carry the planned hour of its release, and lintian calls an older one on top of it an error."""

    trailer = re.search(r"^ -- .*>  (\S.*)$", source, flags=re.MULTILINE)
    if trailer is None:
        return timestamp
    last = parsedate_to_datetime(trailer[1])
    return timestamp if parsedate_to_datetime(timestamp) > last else format_datetime(last + timedelta(minutes=1))


def update_changelog(source: str, package: str, version: str, timestamp: str, bullets: list[str], path: Path) -> str:
    """With an entry of this release on top. One that is there already stays, whichever build of the release it is."""

    newest = newest_build(source, package, path)
    if newest and newest[0] == version:
        return source
    return changelog_entry(package, package_version(version), not_before_the_last(timestamp, source), bullets) + source


def atomic_write(path: Path, content: str) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(content)
            handle.flush()
            temp.chmod(path.stat().st_mode)
            temp.replace(path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise


def write_all(original: dict[Path, str], updated: dict[Path, str]) -> list[Path]:
    """Write what differs, all or nothing, also when an error or a Ctrl-C comes in between; the files written."""

    written: list[Path] = []
    try:
        for path, content in updated.items():
            if content != original[path]:
                written.append(path)  # before: a Ctrl-C can come between the write and the next line
                atomic_write(path, content)
    except BaseException:
        for path in written:
            atomic_write(path, original[path])
        raise
    return written


def now() -> str:
    return format_datetime(datetime.now().astimezone())


def stamped(version: str, timestamp: str) -> tuple[dict[Path, str], dict[Path, str]]:
    """The files that name a release, as they are and as they have to be; without the list."""

    original = {path: path.read_text(encoding="utf-8") for path in
                (CONFIG, RELEASE_METADATA, CONSTANTS, CHANGELOG, DESKTOP_CHANGELOG, RELEASE_HISTORY_MODULE)}
    changelog = update_changelog(
        original[CHANGELOG], "caramos-ota", version, timestamp,
        [f"Release CaramOS {version}.", "Run all pending timestamp migrations by migration ID ledger."], CHANGELOG)
    newest = newest_build(changelog, "caramos-ota", CHANGELOG)
    assert newest is not None
    updated = {
        CONFIG: update_config(original[CONFIG], version),
        RELEASE_METADATA: update_release_metadata(original[RELEASE_METADATA], version),
        CONSTANTS: update_constants(original[CONSTANTS], package_version(*newest)),
        CHANGELOG: changelog,
        DESKTOP_CHANGELOG: update_changelog(original[DESKTOP_CHANGELOG], "caramos-desktop", version, timestamp,
                                            [f"Release CaramOS {version}."], DESKTOP_CHANGELOG),
        # RELEASE_HISTORY from the stamped changelog: a malformed notes block raises here, before anything is written.
        RELEASE_HISTORY_MODULE: release_history.render_module(release_history.parse_entries(changelog)),
    }
    return original, updated


def check_stamped(version: str) -> None:
    """RuntimeError, with the files, unless every file that names a release names this one, the list too."""

    original, updated = stamped(version, now())
    mismatched = [path for path in updated if updated[path] != original[path]]
    if ppa_packages.rp.load(LIST_FILE).release != version:
        mismatched.append(LIST_FILE)
    if mismatched:
        raise RuntimeError("release metadata is not stamped: "
                           + ", ".join(str(path.relative_to(ROOT)) for path in mismatched))


def prepare(version: str, *, check: bool, timestamp: str | None = None, packages_file: Path | None = None) -> None:
    if not VERSION_RE.fullmatch(version):
        raise ValueError(f"invalid CaramOS release version: {version!r}")
    if check:
        check_stamped(version)
        print(f"[OK] Release metadata matches {version}")
        return

    original, updated = stamped(version, timestamp or now())
    # The list of this release, from the index and the repository, before anything is written (review R2). The single
    # packages keep their own changelogs: the list takes the number at the top of each (TC-PKG-05).
    original[LIST_FILE] = LIST_FILE.read_text(encoding="utf-8")
    index = ppa_packages.read_index(version, lambda: read_index(version, packages_file))
    updated[LIST_FILE] = ppa_packages.render(ppa_packages.build(version, index, {}, LIST_FILE, ROOT))
    written = write_all(original, updated)
    print(f"[OK] Prepared CaramOS {version}")
    for path in written:
        print(f"  {path.relative_to(ROOT)}")


def rebuild(package: str, reason: str) -> None:
    """One more build of a package of the release that the repository is at; `reason` is the line of its entry."""

    if not reason.strip() or not reason.isprintable():
        raise ValueError("the reason of a rebuild is one line of text")
    path = {"caramos-ota": CHANGELOG, "caramos-desktop": DESKTOP_CHANGELOG}[package]
    source = path.read_text(encoding="utf-8")
    newest = newest_build(source, package, path)
    if newest is None:
        raise RuntimeError(f"{path.relative_to(ROOT)}: the newest entry is not one of a release: "
                           + source.splitlines()[0])
    release, revision = newest
    try:
        check_stamped(release)
    except RuntimeError as error:
        raise RuntimeError(f"{package} is at CaramOS {release}, but the repository is not: {error}") from error
    version = package_version(release, revision + 1)
    original, updated = {path: source}, {path: changelog_entry(
        package, version, not_before_the_last(now(), source), [reason.strip()]) + source}
    if package == "caramos-ota":
        release_history.parse_entries(updated[path])  # a reason that opens a notes block raises here
        original[CONSTANTS] = CONSTANTS.read_text(encoding="utf-8")
        updated[CONSTANTS] = update_constants(original[CONSTANTS], version)
    write_all(original, updated)
    print(f"[OK] {package} {version}: one more build of CaramOS {release}")
    for path in updated:
        print(f"  {path.relative_to(ROOT)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("version", nargs="?")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--packages-file", type=Path, help="a Packages or Packages.gz file instead of the main PPA")
    parser.add_argument("--rebuild", choices=("caramos-ota", "caramos-desktop"), metavar="PACKAGE",
                        help="caramos-ota or caramos-desktop: one more build of the same release")
    parser.add_argument("--reason", metavar="TEXT", help="why it is built again: the line of its changelog entry")
    args = parser.parse_args(argv)
    if args.rebuild:
        if args.version or args.check or args.packages_file or args.reason is None:
            parser.error("--rebuild PACKAGE goes with --reason TEXT and nothing else")
    elif args.version is None or args.reason is not None:
        parser.error("give a VERSION, or --rebuild PACKAGE with --reason TEXT")
    if args.check and args.packages_file:
        parser.error("--check compares the stamped files only: make check-release checks the list")
    unchanged = "" if args.check else "; nothing written"
    try:
        if args.rebuild:
            rebuild(args.rebuild, args.reason)
        else:
            prepare(args.version, check=args.check, packages_file=args.packages_file)
    except release_history.MalformedNotes as error:
        print(f"prepare-release: {CHANGELOG}: {error}", file=sys.stderr)
        return 2
    except ppa_packages.Stop as error:
        for line in str(error).splitlines():
            print(f"prepare-release: {line}", file=sys.stderr)
        print("prepare-release: nothing written", file=sys.stderr)
        return 1
    except (ppa_packages.ToolError, ppa_packages.rp.ReleasePackagesError) as error:
        print(f"prepare-release: the package list: {error}{unchanged}", file=sys.stderr)
        return 2
    except OSError as error:  # it names its file
        print(f"prepare-release: {error}{unchanged}", file=sys.stderr)
        return 2
    except (RuntimeError, ValueError) as error:
        print(f"prepare-release: {error}{unchanged}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
