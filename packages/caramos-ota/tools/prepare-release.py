#!/usr/bin/env python3
"""Atomically stamp CaramOS product and package release metadata, and write the release's package list.

    prepare-release.py VERSION [--packages-file FILE]
    prepare-release.py --check VERSION

The list (caramos_ota/ppa_packages.json, tools/ppa-packages.py) is written with the other files, all or nothing; it
names VERSION. FILE is a Packages index instead of the main PPA's, for tests. `--check` compares the stamped files
only; `make check-release` checks the list after it. Exit 0; 1 when the repository stops the list (an UNRELEASED
change of a package that machines have, or the PPA ahead of git); 2 when the index or the list cannot be read.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
import tempfile
from datetime import datetime
from email.utils import format_datetime
from pathlib import Path

# The numbers that the rollout gate can read (caramos_ota.rollout.RELEASE; a test keeps the two the same). A release
# with any other has no rollout and no stop: every computer takes it at once.
# No "~" anywhere: a ~testN version goes to the test PPA from a copy (make upload-test) and is never stamped or
# committed (docs/caramos-1.7-packages/qa.md 2.7).
VERSION_RE = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){1,3}")
PACKAGE_REVISION = "0caramos1"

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


def read_index(packages_file: Path | None = None) -> bytes:
    """The main PPA's Packages index, or `packages_file`."""
    return Path(packages_file).read_bytes() if packages_file else ppa_packages.fetch()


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


def update_changelog(
    source: str,
    package: str,
    package_version: str,
    version: str,
    timestamp: str,
    bullets: list[str],
    path: Path,
) -> str:
    top = source.splitlines()[0] if source else ""
    expected_prefix = f"{package} ("
    if not top.startswith(expected_prefix):
        raise RuntimeError(f"unexpected first line in {path}: {top!r}, not \"{expected_prefix}<version>) ...\"")
    header = f"{package} ({package_version}) noble; urgency=medium"
    if top == header:
        return source

    entry = (
        f"{header}\n\n"
        + "".join(f"  * {bullet}\n" for bullet in bullets)
        + "\n -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  "
        f"{timestamp}\n\n"
    )
    return entry + source


def atomic_write(path: Path, content: str) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(content)
        temp = Path(handle.name)
    temp.chmod(path.stat().st_mode)
    temp.replace(path)


def prepare(version: str, *, check: bool, timestamp: str | None = None, packages_file: Path | None = None) -> None:
    if not VERSION_RE.fullmatch(version):
        raise ValueError(f"invalid CaramOS release version: {version!r}")

    package_version = f"{version}-{PACKAGE_REVISION}"
    changelog_timestamp = timestamp or format_datetime(datetime.now().astimezone())
    original = {
        CONFIG: CONFIG.read_text(encoding="utf-8"),
        RELEASE_METADATA: RELEASE_METADATA.read_text(encoding="utf-8"),
        CONSTANTS: CONSTANTS.read_text(encoding="utf-8"),
        CHANGELOG: CHANGELOG.read_text(encoding="utf-8"),
        DESKTOP_CHANGELOG: DESKTOP_CHANGELOG.read_text(encoding="utf-8"),
        RELEASE_HISTORY_MODULE: RELEASE_HISTORY_MODULE.read_text(encoding="utf-8"),
    }
    updated = {
        CONFIG: update_config(original[CONFIG], version),
        RELEASE_METADATA: update_release_metadata(original[RELEASE_METADATA], version),
        CONSTANTS: update_constants(original[CONSTANTS], package_version),
        CHANGELOG: update_changelog(
            original[CHANGELOG],
            "caramos-ota",
            package_version,
            version,
            changelog_timestamp,
            [f"Release CaramOS {version}.", "Run all pending timestamp migrations by migration ID ledger."],
            CHANGELOG,
        ),
        DESKTOP_CHANGELOG: update_changelog(
            original[DESKTOP_CHANGELOG],
            "caramos-desktop",
            package_version,
            version,
            changelog_timestamp,
            [f"Release CaramOS {version}."],
            DESKTOP_CHANGELOG,
        ),
    }
    # RELEASE_HISTORY from the stamped changelog: a malformed notes block raises here, before anything is written.
    updated[RELEASE_HISTORY_MODULE] = release_history.render_module(release_history.parse_entries(updated[CHANGELOG]))
    if not check:
        # The list of this release, from the index and the repository, before anything is written (review R2). The
        # single packages keep their own changelogs: the list takes the number at the top of each (TC-PKG-05).
        original[LIST_FILE] = LIST_FILE.read_text(encoding="utf-8")
        index = ppa_packages.parse_index(read_index(packages_file))
        updated[LIST_FILE] = ppa_packages.render(ppa_packages.build(version, index, {}, LIST_FILE, ROOT))

    if check:
        mismatched = [str(path.relative_to(ROOT)) for path in updated if updated[path] != original[path]]
        if mismatched:
            raise RuntimeError("release metadata is not stamped: " + ", ".join(mismatched))
        print(f"[OK] Release metadata matches {version}")
        return

    written: list[Path] = []
    try:
        for path, content in updated.items():
            if content != original[path]:
                atomic_write(path, content)
                written.append(path)
    except Exception:
        for path in written:
            atomic_write(path, original[path])
        raise

    print(f"[OK] Prepared CaramOS {version} ({package_version})")
    for path in written:
        print(f"  {path.relative_to(ROOT)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("version")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--packages-file", type=Path, help="a Packages or Packages.gz file instead of the main PPA")
    args = parser.parse_args(argv)
    if args.check and args.packages_file:
        parser.error("--check compares the stamped files only: make check-release checks the list")
    try:
        prepare(args.version, check=args.check, packages_file=args.packages_file)
    except release_history.MalformedNotes as error:
        print(f"prepare-release: {CHANGELOG}: {error}", file=sys.stderr)
        return 2
    except ppa_packages.Stop as error:
        for line in str(error).splitlines():
            print(f"prepare-release: {line}", file=sys.stderr)
        print("prepare-release: nothing written", file=sys.stderr)
        return 1
    except (ppa_packages.ToolError, ppa_packages.rp.ReleasePackagesError, OSError) as error:
        print(f"prepare-release: the package list: {error}; nothing written", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
