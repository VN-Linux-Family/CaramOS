#!/usr/bin/env python3
"""file-owners: which package owns each path in an ISO's root file system (docs/caramos-1.7-packages, phase 0).

`file_owners.py ISO PATHS_FILE [--work DIR]` copies /casper/filesystem.squashfs out of the ISO with osirrox,
lists it with `unsquashfs -lls`, extracts only var/lib/dpkg, and prints one TSV row per path of PATHS_FILE:
its kind in the image (f file, d directory, l symlink, - absent), the packages whose info/*.list name it, whether
it is a conffile (info/*.conffiles) and which package diverts it (the diversions file, `local` for
`dpkg-divert --local`). A path below a symlinked directory is looked up where the link leads, as the kernel would.
No root is needed.

PATHS_FILE holds one absolute path per line; `#` starts a comment, blank lines are skipped. Without --work the
copied image goes into a temporary directory that is removed at the end; with --work it stays there and is
reused by the next run.

Nothing here runs on users' machines.
"""

from __future__ import annotations

import argparse
import posixpath
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

SQUASHFS_IN_ISO = "/casper/filesystem.squashfs"
LISTING_ROOT = "squashfs-root"
# `unsquashfs -lls`: mode, owner/group, size (or "major, minor" for devices), date, time, path [-> target].
LLS_LINE = re.compile(
    r"^(?P<mode>\S)\S{9}\s+\S+\s+(?:\d+,\s*\d+|\d+)\s+\d{4}-\d\d-\d\d \d\d:\d\d(?::\d\d)? (?P<path>.*)$"
)
KIND_BY_MODE = {"-": "f", "d": "d", "l": "l"}
# Top-level directories that are symlinks into /usr on a merged-/usr system; dpkg may record either spelling.
MERGED_USR = ("/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32")
# Symlinked directories followed before giving up on a path (as the kernel's limit for one lookup).
MAX_LINK_HOPS = 40
TSV_HEADER = ("path", "kind", "owners", "conffile", "diverted_by")


@dataclass(frozen=True)
class Row:
    path: str
    kind: str
    owners: list[str]
    conffile: bool
    diverted_by: str | None


# --- reading the image ------------------------------------------------------------------------------------------


def parse_listing(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """From an `unsquashfs -lls` listing: path -> f, d, l (or the mode letter of other types), and link -> target."""
    listing: dict[str, str] = {}
    links: dict[str, str] = {}
    for line in text.splitlines():
        match = LLS_LINE.match(line)
        if not match:
            continue
        path, target = match["path"], None
        if match["mode"] == "l":
            path, _, target = path.partition(" -> ")
        if path != LISTING_ROOT and not path.startswith(LISTING_ROOT + "/"):
            continue
        path = path[len(LISTING_ROOT):] or "/"
        listing[path] = KIND_BY_MODE.get(match["mode"], match["mode"])
        if target is not None:
            links[path] = target
    return listing, links


def list_tree(squashfs: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Path -> kind for every entry of a squashfs image, and link -> target for its symlinks."""
    result = subprocess.run(
        ["unsquashfs", "-lls", "-d", LISTING_ROOT, str(squashfs)], capture_output=True, text=True, check=True
    )
    return parse_listing(result.stdout)


def tree_listing(squashfs: Path) -> dict[str, str]:
    """Path -> kind for every entry of a squashfs image."""
    return list_tree(squashfs)[0]


# --- reading the dpkg database ----------------------------------------------------------------------------------


def _package_name(path: Path) -> str:
    return path.name.rsplit(".", 1)[0]


def dpkg_owners(admindir: Path) -> dict[str, list[str]]:
    """Path -> sorted packages whose info/*.list names it."""
    owners: dict[str, set[str]] = {}
    for list_file in sorted((admindir / "info").glob("*.list")):
        package = _package_name(list_file)
        for line in list_file.read_text(errors="replace").splitlines():
            if line.startswith("/"):
                owners.setdefault(line, set()).add(package)
    return {path: sorted(packages) for path, packages in owners.items()}


def dpkg_conffiles(admindir: Path) -> set[str]:
    """Every path listed in info/*.conffiles (a flag such as `remove-on-upgrade` may precede the path)."""
    conffiles: set[str] = set()
    for conffiles_file in (admindir / "info").glob("*.conffiles"):
        for line in conffiles_file.read_text(errors="replace").splitlines():
            start = line.find("/")
            if start >= 0:
                conffiles.add(line[start:].rstrip())
    return conffiles


def dpkg_diversions(admindir: Path) -> dict[str, tuple[str, str]]:
    """Diverted path -> (divert-to, package), from the three-line records of the diversions file."""
    path = admindir / "diversions"
    if not path.exists():
        return {}
    lines = path.read_text(errors="replace").splitlines()
    return {lines[i]: (lines[i + 1], lines[i + 2]) for i in range(0, len(lines) - 2, 3)}


def _diverter(package: str) -> str:
    """dpkg writes ":" for a diversion made with `dpkg-divert --local`."""
    return "local" if package == ":" else package


# --- describing paths -------------------------------------------------------------------------------------------


def _aliases(path: str) -> list[str]:
    """The path and its other spelling on a merged-/usr system (/lib/x <-> /usr/lib/x)."""
    for top in MERGED_USR:
        if path == top or path.startswith(top + "/"):
            return [path, "/usr" + path]
        if path == "/usr" + top or path.startswith("/usr" + top + "/"):
            return [path, path[len("/usr"):]]
    return [path]


def resolve(path: str, listing: dict[str, str], links: dict[str, str]) -> str:
    """The path with every symlinked directory above it replaced by its target; the last name is not followed."""
    parts = [part for part in path.split("/") if part]
    current = ""
    for _ in range(MAX_LINK_HOPS):
        for index, part in enumerate(parts[:-1]):
            candidate = f"{current}/{part}"
            if listing.get(candidate) == "l" and candidate in links:
                target = links[candidate]
                base = target if target.startswith("/") else posixpath.join(posixpath.dirname(candidate), target)
                parts = [p for p in posixpath.normpath(base).split("/") if p] + parts[index + 1:]
                current = ""
                break
            current = candidate
        else:
            return "/" + "/".join(parts)
    return path


def describe(
    paths: Iterable[str],
    listing: dict[str, str],
    owners: dict[str, list[str]],
    conffiles: set[str],
    diversions: dict[str, tuple[str, str]],
    links: dict[str, str] | None = None,
) -> list[Row]:
    """One Row per path. With links, a path under a symlinked directory is looked up where the link leads."""
    rows = []
    for path in paths:
        real = resolve(path, listing, links) if links and path not in listing else path
        names = list(dict.fromkeys(_aliases(path) + _aliases(real)))
        packages = sorted({package for name in names for package in owners.get(name, [])})
        diversion = next((diversions[name] for name in names if name in diversions), None)
        rows.append(
            Row(
                path=path,
                kind=listing.get(real, "-"),
                owners=packages,
                conffile=any(name in conffiles for name in names),
                diverted_by=_diverter(diversion[1]) if diversion else None,
            )
        )
    return rows


def to_tsv(rows: Iterable[Row]) -> str:
    lines = ["\t".join(TSV_HEADER)]
    for row in rows:
        owners = ",".join(row.owners) or "-"
        lines.append(f"{row.path}\t{row.kind}\t{owners}\t{'yes' if row.conffile else 'no'}\t{row.diverted_by or '-'}")
    return "\n".join(lines) + "\n"


def read_paths(path: Path) -> list[str]:
    """Absolute paths of PATHS_FILE in order, without comments, blank lines or repeats."""
    paths: dict[str, None] = {}
    for number, line in enumerate(path.read_text().splitlines(), 1):
        entry = line.split("#", 1)[0].strip()
        if not entry:
            continue
        if not entry.startswith("/"):
            raise ValueError(f"{path}, line {number}: {entry} is not an absolute path")
        paths.setdefault(entry)
    return list(paths)


# --- command line -----------------------------------------------------------------------------------------------


def _extract_image(iso: Path, work: Path) -> tuple[Path, Path]:
    """Copy the squashfs out of the ISO and unpack its dpkg database, unless a previous run did it already."""
    squashfs = work / "filesystem.squashfs"
    if not squashfs.exists():
        subprocess.run(
            ["osirrox", "-indev", str(iso), "-extract", SQUASHFS_IN_ISO, str(squashfs)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    root = work / "root"
    admindir = root / "var/lib/dpkg"
    if not admindir.is_dir():
        subprocess.run(
            ["unsquashfs", "-q", "-no-xattrs", "-d", str(root), str(squashfs), "var/lib/dpkg"],
            check=True, stdout=subprocess.DEVNULL,
        )
    return squashfs, admindir


def _run(iso: Path, paths_file: Path, work: Path) -> str:
    squashfs, admindir = _extract_image(iso, work)
    listing, links = list_tree(squashfs)
    rows = describe(
        read_paths(paths_file),
        listing,
        dpkg_owners(admindir),
        dpkg_conffiles(admindir),
        dpkg_diversions(admindir),
        links,
    )
    return to_tsv(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="file-owners", description=__doc__.split("\n\n")[0])
    parser.add_argument("iso", type=Path)
    parser.add_argument("paths_file", type=Path)
    parser.add_argument("--work", type=Path, help="keep the copied image here and reuse it (default: a temp dir)")
    args = parser.parse_args(argv)
    try:
        if args.work:
            args.work.mkdir(parents=True, exist_ok=True)
            output = _run(args.iso, args.paths_file, args.work)
        else:
            with tempfile.TemporaryDirectory(prefix="file-owners-") as work:
                output = _run(args.iso, args.paths_file, Path(work))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"file-owners: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
